"""
Product analysis engine.

Sits between the product extractor and the verdict engine and turns raw
product fields into explainable, structured insights:

    extractor -> analysis_engine -> verdict_engine

This module is **deterministic Python only**: no LLMs, no external ML
libraries, no randomness, and no I/O. The same input always produces the
same output, and every insight can be traced back to a keyword, a threshold,
or a rating tier defined in this file.

Public API:
    analyze_product: Produce listing highlights/concerns, risk flags,
        requirement match, a rating assessment and a human-readable
        explanation for one product.

What this module does NOT do:
    * It does not compute review sentiment. Review text is not collected, and
      a star rating is not sentiment, so ``review_sentiment`` is always
      reported as ``not_available``. (The former ``sentiment_score`` was a
      rescaled star rating and has been removed.)
    * "Pros" and "cons" are keyword mentions in the listing text, not
      verified product strengths or weaknesses.

Known limitations (by design, to keep behaviour predictable and explainable):
    * Keyword matching is lexical. Negation ("not durable") is not detected.
    * The high-price threshold is a single fixed INR amount (see
      ``HIGH_PRICE_THRESHOLDS``). It is only applied to prices in a currency
      with a defined threshold; there is no currency conversion.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, NamedTuple, Sequence

from app.services.normalization import (
    contains_affirmed_only,
    normalize_currency,
    to_finite_float,
)
from app.services.numeric_requirements import (
    evaluate_requirement as evaluate_numeric_requirement,
    parse_constraints as parse_numeric_constraints,
    requirement_clauses,
)

# --------------------------------------------------------------------------- #
# Tunable constants
# --------------------------------------------------------------------------- #

#: Rating tiers (inclusive lower bounds on a 0-5 scale).
RATING_HIGH: float = 4.5
RATING_GOOD: float = 4.0
RATING_AVERAGE: float = 3.0

#: A rating strictly below this value raises the ``low_rating`` risk flag.
LOW_RATING_THRESHOLD: float = 3.5

#: A price at or above the threshold for its currency raises the
#: ``high_price`` risk flag. Prices in other currencies are not flagged.
HIGH_PRICE_THRESHOLDS: dict[str, float] = {"INR": 50_000.0}

#: Upper bound on the number of pros / cons returned, to keep output readable.
MAX_INSIGHTS: int = 5

#: Maximum number of highlighted labels quoted inside the explanation.
MAX_EXPLAINED_LABELS: int = 3

RISK_HIGH_PRICE: str = "high_price"
RISK_LOW_RATING: str = "low_rating"
RISK_MISSING_DESCRIPTION: str = "missing_description"
RISK_MISSING_RATING: str = "missing_rating"


# --------------------------------------------------------------------------- #
# Keyword signal tables
# --------------------------------------------------------------------------- #


@dataclass(frozen=True, slots=True)
class _Signal:
    """A keyword rule that maps matched text to a readable insight."""

    label: str
    pattern: re.Pattern[str]
    message: str


def _signal(label: str, regex: str, message: str) -> _Signal:
    """Build a ``_Signal`` with a case-insensitive compiled pattern."""
    return _Signal(label=label, pattern=re.compile(regex, re.IGNORECASE), message=message)


_PRO_SIGNALS: tuple[_Signal, ...] = (
    _signal("battery", r"\bbatter(?:y|ies)\b", "Listing mentions battery features"),
    _signal("camera", r"\bcameras?\b", "Listing mentions camera features"),
    _signal("performance", r"\bperformance\b", "Listing highlights performance"),
    _signal("display", r"\bdisplays?\b", "Listing highlights the display"),
    _signal("premium", r"\bpremium\b", "Listing describes the product as premium"),
    _signal("durable", r"\bdurab(?:le|ility)\b", "Listing emphasises durability"),
    _signal("fast", r"\bfast(?:er|est)?\b", "Listing mentions speed"),
    _signal("lightweight", r"\blight[\s-]?weight\b", "Listing mentions a lightweight design"),
    _signal("comfortable", r"\bcomfort(?:able|ably)?\b", "Listing mentions comfort"),
)

_CON_SIGNALS: tuple[_Signal, ...] = (
    _signal("heavy", r"\bheav(?:y|ier|iest)\b", "Listing text mentions weight or bulk"),
    _signal("expensive", r"\b(?:expensive|costly)\b", "Listing text describes it as expensive or costly"),
    _signal("slow", r"\bslow(?:er|est|ly)?\b", "Listing text mentions slowness"),
    _signal("limited", r"\blimited\b", "Listing text mentions limitations"),
    _signal("basic", r"\bbasic\b", "Listing text describes features as basic"),
    _signal("poor", r"\bpoor(?:ly)?\b", "Listing text mentions poor quality or performance"),
    # "low latency / low power / low weight / low price" are positives, so skip them.
    _signal(
        "low",
        r"\blow(?:er|est)?\b(?!\s*[-\s]?(?:latency|power|weight|price|cost|noise|lag))",
        "Listing text mentions a low specification",
    ),
)

_PRO_LABEL_BY_MESSAGE: dict[str, str] = {s.message: s.label for s in _PRO_SIGNALS}
_CON_LABEL_BY_MESSAGE: dict[str, str] = {s.message: s.label for s in _CON_SIGNALS}


# --------------------------------------------------------------------------- #
# Requirement vocabulary
# --------------------------------------------------------------------------- #

#: Canonical requirement keyword -> words/phrases that satisfy it in product text.
_REQUIREMENT_SYNONYMS: dict[str, tuple[str, ...]] = {
    "gaming": ("gaming", "gamer", "gamers", "game", "games", "gpu", "fps", "refresh rate"),
    "camera": ("camera", "cameras", "photo", "photos", "photography", "megapixel", "lens"),
    "battery": ("battery", "batteries", "mah", "charging", "long lasting"),
    "student": ("student", "students", "study", "college", "school", "learning"),
    "budget": ("budget", "affordable", "value", "cheap", "economical"),
    "office": ("office", "work", "productivity", "business", "professional"),
    "travel": ("travel", "portable", "compact", "lightweight"),
    "music": ("music", "audio", "sound", "speaker", "speakers"),
    "performance": ("performance", "fast", "powerful", "speed"),
    "display": ("display", "screen", "amoled", "oled", "lcd"),
}

#: Any variant word -> canonical requirement keyword (built once at import).
_REQUIREMENT_ALIASES: dict[str, str] = {
    variant: canonical
    for canonical, variants in _REQUIREMENT_SYNONYMS.items()
    for variant in (canonical, *variants)
    if " " not in variant
}

_REQUIREMENT_STOPWORDS: frozenset[str] = frozenset(
    {
        "a", "an", "and", "or", "the", "for", "to", "of", "in", "on", "with", "my",
        "i", "me", "need", "needs", "want", "wants", "good", "best", "great", "use",
        "using", "something", "that", "is", "are", "be", "it", "this", "very", "also",
    }
)

_TOKEN_RE: re.Pattern[str] = re.compile(r"[a-z0-9]+")


class RequirementMatch(NamedTuple):
    """Result of comparing requirement keywords against product text."""

    score: float | None
    matched: list[str]
    unmatched: list[str]


# --------------------------------------------------------------------------- #
# Public API
# --------------------------------------------------------------------------- #


def analyze_product(
    title: str | None,
    description: str | None,
    price: float | None,
    rating: float | None,
    requirements: str | None = None,
    price_currency: str | None = None,
    requirement_override: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Analyze a product and return explainable, deterministic insights.

    Args:
        title: Product title, if known.
        description: Product description, if known.
        price: Parsed numeric product amount, with no implicit currency or
            scale conversion.
        rating: Customer rating on a 0-5 scale, if known.
        requirements: Optional free-text user requirements, for example
            ``"gaming camera battery"``.
        price_currency: ISO currency of ``price``; used only to decide
            whether the ``high_price`` threshold applies.
        requirement_override: Validated requirement assessment from another
            source (the AI evidence workflow) with ``requirement_match``,
            ``matched_requirements`` and ``unmatched_requirements``. When given,
            it replaces the lexical keyword match, including in the
            explanation; extra keys are passed through.

    Returns:
        A dictionary with the following keys:

        * ``requirement_match`` (``float | None``): 0-10 share of the user's
          requirement keywords found in the listing text, or ``None`` when no
          requirements were given (unknown, not neutral).
        * ``requirements_assessed`` (``bool``), ``matched_requirements`` and
          ``unmatched_requirements`` (``list[str]``).
        * ``rating_assessment`` (``dict``): the published rating and its tier.
        * ``review_sentiment`` (``dict``): always ``status="not_available"``
          because review text is not collected.
        * ``pros`` (``list[str]``): Positive keyword mentions in the listing.
        * ``cons`` (``list[str]``): Negative keyword mentions in the listing.
        * ``risk_flags`` (``list[str]``): Any of ``high_price``, ``low_rating``,
          ``missing_description``, ``missing_rating``.
        * ``explanation`` (``str``): A human-readable summary paragraph.
    """
    clean_price = to_finite_float(price)
    clean_rating = _coerce_rating(rating)

    pros = _extract_pros(title, description)
    cons = _extract_cons(title, description)
    risk_flags = _detect_risks(
        description, clean_price, normalize_currency(price_currency), clean_rating
    )
    if requirement_override is not None:
        requirement_result = RequirementMatch(
            score=requirement_override.get("requirement_match"),
            matched=list(requirement_override.get("matched_requirements") or []),
            unmatched=list(requirement_override.get("unmatched_requirements") or []),
        )
    else:
        requirement_result = _compute_requirement_match(title, description, requirements)

    explanation = _build_explanation(
        rating=clean_rating,
        pros=pros,
        cons=cons,
        risk_flags=risk_flags,
        requirement_result=requirement_result,
    )

    extra = {
        key: value for key, value in (requirement_override or {}).items()
        if key not in ("requirement_match", "matched_requirements", "unmatched_requirements",
                       "requirements_assessed")
    }
    if requirement_result.score is not None and "requirement_method" not in extra:
        extra["requirement_method"] = "lexical"
    return {
        **extra,
        "requirement_match": requirement_result.score,
        "requirements_assessed": requirement_result.score is not None,
        "matched_requirements": requirement_result.matched,
        "unmatched_requirements": requirement_result.unmatched,
        "rating_assessment": {
            "rating": clean_rating,
            "scale": 5,
            "tier": _rating_tier(clean_rating),
        },
        "review_sentiment": dict(REVIEW_SENTIMENT_NOT_AVAILABLE),
        "pros": pros,
        "cons": cons,
        "risk_flags": risk_flags,
        "explanation": explanation,
    }


#: Review sentiment is not computed: review text is not collected, and a star
#: rating is not sentiment. Shared by the analyze and history responses.
REVIEW_SENTIMENT_NOT_AVAILABLE: dict[str, Any] = {
    "status": "not_available",
    "score": None,
    "reason": "Review text is not collected, so review sentiment is not assessed. "
    "Star ratings are reported separately and are not treated as sentiment.",
}


# --------------------------------------------------------------------------- #
# Core helpers
# --------------------------------------------------------------------------- #


def _rating_tier(rating: float | None) -> str:
    """Classify a 0-5 rating as high / good / average / poor, or unknown."""
    if rating is None:
        return "unknown"
    if rating >= RATING_HIGH:
        return "high"
    if rating >= RATING_GOOD:
        return "good"
    if rating >= RATING_AVERAGE:
        return "average"
    return "poor"


def _extract_pros(title: str | None, description: str | None) -> list[str]:
    """
    Extract readable strengths by searching the title and description.

    Keywords searched: battery, camera, performance, display, premium,
    durable, fast, lightweight, comfortable.

    Args:
        title: Product title, if known.
        description: Product description, if known.

    Returns:
        Up to ``MAX_INSIGHTS`` readable pro statements, in a stable order
        that follows the keyword table (not the order of appearance).
    """
    corpus = _build_corpus(title, description)
    return [s.message for s in _find_signals(corpus, _PRO_SIGNALS)][:MAX_INSIGHTS]


def _extract_cons(title: str | None, description: str | None) -> list[str]:
    """
    Extract readable drawbacks by searching the title and description.

    Keywords searched: heavy, expensive, slow, limited, basic, poor, low.

    Args:
        title: Product title, if known.
        description: Product description, if known.

    Returns:
        Up to ``MAX_INSIGHTS`` readable con statements, in a stable order
        that follows the keyword table.
    """
    corpus = _build_corpus(title, description)
    return [s.message for s in _find_signals(corpus, _CON_SIGNALS)][:MAX_INSIGHTS]


def _detect_risks(
    description: str | None,
    price: float | None,
    price_currency: str | None,
    rating: float | None,
) -> list[str]:
    """
    Detect risk flags from the structured product fields.

    Flags:
        * ``high_price``: price is at or above the threshold for its
          currency in ``HIGH_PRICE_THRESHOLDS``.
        * ``low_rating``: rating is below ``LOW_RATING_THRESHOLD``.
        * ``missing_description``: description is empty or absent.
        * ``missing_rating``: no usable rating is available.

    Args:
        description: Product description, if known.
        price: Cleaned price, or ``None``.
        price_currency: Normalized ISO currency of ``price``, or ``None``.
        rating: Cleaned rating, or ``None``.

    Returns:
        Applicable risk flags in a fixed, deterministic order.
    """
    flags: list[str] = []

    threshold = HIGH_PRICE_THRESHOLDS.get(price_currency or "")
    if price is not None and threshold is not None and price >= threshold:
        flags.append(RISK_HIGH_PRICE)
    if rating is not None and rating < LOW_RATING_THRESHOLD:
        flags.append(RISK_LOW_RATING)
    if not _normalise_text(description):
        flags.append(RISK_MISSING_DESCRIPTION)
    if rating is None:
        flags.append(RISK_MISSING_RATING)

    return flags


def _compute_requirement_match(
    title: str | None,
    description: str | None,
    requirements: str | None,
) -> RequirementMatch:
    """
    Score how well the title and description cover the user's requirements.

    Requirement text is tokenised, stop words are removed, and each remaining
    keyword is canonicalised through the synonym table (for example ``game``
    becomes ``gaming``). A keyword counts as matched when the product text
    contains the keyword or any of its synonyms.

    Args:
        title: Product title, if known.
        description: Product description, if known.
        requirements: Free-text user requirements, if any.

    Returns:
        A ``RequirementMatch`` whose ``score`` is ``matched / total * 10``
        rounded to one decimal place. When no usable requirement keywords are
        given, the score is ``None`` (not assessed) and both lists are empty.
    """
    if parse_numeric_constraints(requirements or ""):
        return _compute_mixed_requirement_match(title, description, requirements or "")

    keywords = _parse_requirements(requirements)
    if not keywords:
        return RequirementMatch(score=None, matched=[], unmatched=[])

    corpus = _build_corpus(title, description)
    matched: list[str] = []
    unmatched: list[str] = []

    for keyword in keywords:
        if corpus and _keyword_in_text(keyword, corpus):
            matched.append(keyword)
        else:
            unmatched.append(keyword)

    score = _round_score(len(matched) / len(keywords) * 10.0)
    return RequirementMatch(score=score, matched=matched, unmatched=unmatched)


def _compute_mixed_requirement_match(
    title: str | None, description: str | None, requirements: str
) -> RequirementMatch:
    """
    Requirements containing numeric constraints ("minimum capacity 120 kg").

    Each clause with a number and unit is one requirement item, compared by
    value (``numeric_requirements``): it is matched only when the listing
    states a satisfying, non-conflicting value. Missing, incompatible or
    conflicting values leave it unmatched, exactly like a missing keyword.
    Other clauses are tokenised into keywords as before.
    """
    numeric_text = "\n".join(part for part in (title, description) if isinstance(part, str))
    corpus = _build_corpus(title, description)
    items: list[tuple[str, bool]] = []
    for clause in requirement_clauses(requirements):
        status = evaluate_numeric_requirement(clause, numeric_text)
        if status is not None:
            if clause not in (label for label, _ in items):
                items.append((clause, status == "met"))
            continue
        for keyword in _parse_requirements(clause):
            if keyword not in (label for label, _ in items):
                items.append((keyword, bool(corpus) and _keyword_in_text(keyword, corpus)))
    if not items:
        return RequirementMatch(score=None, matched=[], unmatched=[])
    matched = [label for label, ok in items if ok]
    unmatched = [label for label, ok in items if not ok]
    return RequirementMatch(score=_round_score(len(matched) / len(items) * 10.0),
                            matched=matched, unmatched=unmatched)


def _build_explanation(
    rating: float | None,
    pros: Sequence[str],
    cons: Sequence[str],
    risk_flags: Sequence[str],
    requirement_result: RequirementMatch,
) -> str:
    """
    Compose a human-readable paragraph that explains the analysis.

    The paragraph covers, in order: requirement suitability, the published
    rating, listing highlights, listing concerns, and risks.

    Args:
        rating: Cleaned rating, or ``None``.
        pros: Pro statements from ``_extract_pros``.
        cons: Con statements from ``_extract_cons``.
        risk_flags: Flags from ``_detect_risks``.
        requirement_result: Result from ``_compute_requirement_match``.

    Returns:
        A single paragraph of plain English.
    """
    sentences: list[str] = []

    # 1. Requirement suitability.
    matched = requirement_result.matched
    unmatched = requirement_result.unmatched
    if matched:
        sentences.append(
            f"This product appears suitable for users prioritizing {_join_natural(matched)}."
        )
        if unmatched:
            sentences.append(
                f"It does not clearly mention {_join_natural(unmatched)}."
            )
    elif unmatched:
        sentences.append(
            "This product does not clearly address the stated requirements "
            f"({_join_natural(unmatched)})."
        )
    else:
        sentences.append("This product was assessed from its listing details alone.")

    # 2. Published rating (not review sentiment).
    sentences.append(_describe_rating(rating))

    # 3. Strengths and drawbacks.
    pro_labels = [_PRO_LABEL_BY_MESSAGE[p] for p in pros if p in _PRO_LABEL_BY_MESSAGE]
    if pro_labels:
        sentences.append(
            f"The listing highlights {_join_natural(pro_labels[:MAX_EXPLAINED_LABELS])}."
        )
    con_labels = [_CON_LABEL_BY_MESSAGE[c] for c in cons if c in _CON_LABEL_BY_MESSAGE]
    if con_labels:
        sentences.append(
            "The listing text also mentions possible drawbacks: "
            f"{_join_natural(con_labels[:MAX_EXPLAINED_LABELS])}."
        )

    # 4. Risks.
    if RISK_HIGH_PRICE in risk_flags:
        sentences.append(
            "The price is high for budget-focused buyers."
        )
    if RISK_LOW_RATING in risk_flags:
        sentences.append("The low customer rating is a notable risk.")
    if RISK_MISSING_DESCRIPTION in risk_flags:
        sentences.append(
            "The listing has no description, which limits the depth of this analysis."
        )

    return " ".join(sentences)


# --------------------------------------------------------------------------- #
# Internal utilities
# --------------------------------------------------------------------------- #


def _describe_rating(rating: float | None) -> str:
    """Return one sentence describing the published rating tier."""
    if rating is None:
        return "No published rating is available for this listing."
    article = {"high": "a strong", "good": "a good", "average": "an average", "poor": "a poor"}
    return (
        f"It has {article[_rating_tier(rating)]} published rating of "
        f"{rating:.1f}/5. Review text was not analysed."
    )


def _find_signals(text: str, signals: Sequence[_Signal]) -> list[_Signal]:
    """Return every signal whose pattern occurs in ``text``, in table order."""
    if not text:
        return []
    return [signal for signal in signals if signal.pattern.search(text)]


def _parse_requirements(requirements: str | None) -> list[str]:
    """
    Tokenise requirement text into unique canonical keywords.

    Stop words and single-character tokens are dropped, variants are mapped
    to their canonical keyword, and the original order is preserved.
    """
    text = _normalise_text(requirements)
    if not text:
        return []

    keywords: list[str] = []
    for token in _TOKEN_RE.findall(text):
        if len(token) < 2 or token in _REQUIREMENT_STOPWORDS:
            continue
        canonical = _REQUIREMENT_ALIASES.get(token)
        if canonical is None:
            canonical = token
        if canonical not in keywords:
            keywords.append(canonical)
    return keywords


def _keyword_in_text(keyword: str, text: str) -> bool:
    """
    Check whether ``keyword`` or any of its synonyms appears in ``text``.

    Unknown keywords are matched as whole words, allowing a plural suffix.
    Negated mentions ("not waterproof", "not suitable for gaming") do not
    count as a match.
    """
    variants = _REQUIREMENT_SYNONYMS.get(keyword)
    if variants is None:
        pattern = rf"\b{re.escape(keyword)}(?:s|es)?\b"
        return contains_affirmed_only(pattern, text)

    for variant in (keyword, *variants):
        parts = [re.escape(part) for part in variant.split()]
        pattern = rf"\b{r'[\s-]+'.join(parts)}\b"
        if contains_affirmed_only(pattern, text):
            return True
    return False


def _build_corpus(title: str | None, description: str | None) -> str:
    """Join the title and description into one normalised, searchable string."""
    return " ".join(
        part for part in (_normalise_text(title), _normalise_text(description)) if part
    )


def _normalise_text(value: str | None) -> str:
    """Return a stripped, lower-cased string; ``None`` or non-strings become ``""``."""
    if not isinstance(value, str):
        return ""
    return value.strip().lower()


def _coerce_rating(value: Any) -> float | None:
    """Return ``value`` as a finite rating clamped to the 0-5 range, or ``None``."""
    number = to_finite_float(value)
    if number is None:
        return None
    return min(max(number, 0.0), 5.0)


def _round_score(value: float) -> float:
    """Clamp a score to the 0-10 range and round it to one decimal place."""
    return round(min(max(value, 0.0), 10.0), 1)


def _join_natural(items: Sequence[str]) -> str:
    """Join items as natural English: ``"a"``, ``"a and b"``, ``"a, b and c"``."""
    values = list(items)
    if not values:
        return ""
    if len(values) == 1:
        return values[0]
    return f"{', '.join(values[:-1])} and {values[-1]}"