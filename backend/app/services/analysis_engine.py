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
    * Listing highlights are keyword mentions; negation ("not durable") is not
      detected there. Requirement checks do handle it (requirement_language.py).
    * The high-price threshold is a single fixed INR amount (see
      ``HIGH_PRICE_THRESHOLDS``). It is only applied to prices in a currency
      with a defined threshold; there is no currency conversion.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Mapping, NamedTuple, Sequence

from app.services.normalization import normalize_currency, to_finite_float, to_positive_float
from app.services.numeric_requirements import (
    evaluate_requirement as evaluate_numeric_requirement,
    states_comparable_value,
)
from app.services.requirement_language import (
    Requirement,
    Segment,
    evaluate_count,
    evaluate_feature,
    evaluate_price,
    parse_request,
    parse_units,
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
# Requirements (the language rules live in requirement_language.py)
# --------------------------------------------------------------------------- #

#: Product-scoped sources the deterministic matcher reads, in reporting order.
#: The general page body is deliberately not one of them: it also carries
#: other products (recommendations, "compare with"), whose values must not
#: satisfy or contradict this product's requirements.
REQUIREMENT_SOURCES: tuple[str, ...] = ("title", "description", "specifications")


class RequirementMatch(NamedTuple):
    """Result of comparing requirement keywords against product text."""

    score: float | None
    matched: list[str]
    unmatched: list[str]
    #: Per item: requirement, method (numeric/keyword/phrase), status, the
    #: sources that state it and short evidence excerpts from those sources.
    items: tuple[dict[str, Any], ...] = ()
    #: Counts behind ``score`` (see ``summarize_requirement_statuses``).
    summary: dict[str, Any] | None = None


#: Requirement scoring (documented in SCORING.md):
#:   satisfied   = items with status ``met``
#:   unsatisfied = items with status ``not_met``
#:   unverified  = everything else (``unknown``, ``contradicted``)
#:   score       = satisfied / (satisfied + unsatisfied) * 10, one decimal
#: Unverified items are excluded from the score instead of counting as
#: failures; when nothing could be evaluated the score is ``None`` and the
#: status is ``insufficient_evidence`` (never 0/10). A requirement the buyer
#: calls a preference counts half as much as a required one.
REQUIREMENT_SCORE_FORMULA = (
    "met / (met + not_met) * 10; unknown and contradicted excluded; preferences count half"
)
PREFERENCE_WEIGHT = 0.5


def summarize_requirement_statuses(
    statuses: Sequence[str], preferred: Sequence[bool] | None = None
) -> dict[str, Any]:
    """Counts, score and status for a list of per-requirement statuses."""
    flags = list(preferred) if preferred is not None else [False] * len(statuses)
    total = len(statuses)

    def counted(status: str, group: bool | None = None) -> int:
        return sum(s == status and (group is None or flag is group) for s, flag in zip(statuses, flags))

    met, not_met = counted("met"), counted("not_met")
    evaluated = met + not_met
    if total == 0:
        state = "not_requested"
    elif evaluated == 0:
        state = "insufficient_evidence"
    else:
        state = "assessed"
    points = counted("met", False) + PREFERENCE_WEIGHT * counted("met", True)
    possible = points + counted("not_met", False) + PREFERENCE_WEIGHT * counted("not_met", True)
    return {
        "status": state,
        "total": total,
        "met": met,
        "not_met": not_met,
        "unverified": total - evaluated,
        "evaluated": evaluated,
        "required_total": flags.count(False),
        "required_met": counted("met", False),
        "required_not_met": counted("not_met", False),
        "preferred_total": flags.count(True),
        "score": _round_score(points / possible * 10.0) if evaluated else None,
        "formula": REQUIREMENT_SCORE_FORMULA,
    }


def _scored_match(items: Sequence[dict[str, Any]]) -> RequirementMatch:
    summary = summarize_requirement_statuses(
        [item["status"] for item in items], [item.get("priority") == "preferred" for item in items]
    )
    return RequirementMatch(
        score=summary["score"],
        matched=[item["requirement"] for item in items if item["status"] == "met"],
        unmatched=[item["requirement"] for item in items if item["status"] != "met"],
        items=tuple(items),
        summary=summary,
    )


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
    specifications: Mapping[str, Any] | None = None,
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
        requirement_override: Validated requirement assessments from the AI
            evidence workflow (``ai_assessments``, or the older
            ``matched_requirements`` / ``denied_requirements`` /
            ``contradicted_requirements`` lists). They are merged with the
            deterministic result one requirement at a time
            (``merge_requirement_assessments``); they never replace it
            wholesale. Other keys are passed through.
        specifications: Extracted product specifications (name -> value).
            The requirement matcher reads them together with the title and
            description, and reports which of these sources stated each item.

    Returns:
        A dictionary with the following keys:

        * ``requirement_match`` (``float | None``): ``met / (met + not_met)
          * 10`` over the requirement items that could be evaluated. ``None``
          when no requirements were given, or when none of them could be
          evaluated (see ``requirement_summary["status"]``).
        * ``requirement_summary`` (``dict``, when requirements were given):
          status (``assessed`` / ``insufficient_evidence``), counts of met,
          not_met and unverified items, and the score.
        * ``requirement_assessments`` (``list``): one entry per requirement
          item with its status, method, sources and evidence excerpts.
        * ``requirements_assessed`` (``bool``: a score was computed),
          ``matched_requirements`` and ``unmatched_requirements`` (``list[str]``;
          "unmatched" includes unverified items).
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
    merged: dict[str, Any] = {}
    if requirement_override is not None:
        requirement_result, merged = merge_requirement_assessments(
            requirement_override, title=title, description=description, specifications=specifications,
            price=price, price_currency=price_currency)
    else:
        requirement_result = _compute_requirement_match(
            title, description, requirements, specifications, price=price, price_currency=price_currency)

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
                       "requirements_assessed", "ai_assessments")
    }
    extra.update(merged)
    if requirement_result.score is not None and "requirement_method" not in extra:
        extra["requirement_method"] = "lexical"
    if requirement_result.items:
        extra["requirement_assessments"] = [dict(item) for item in requirement_result.items]
    if requirement_result.summary is not None and requirement_result.summary["total"]:
        extra["requirement_summary"] = dict(requirement_result.summary)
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


#: How one requirement's final status was decided when AI assessments are merged.
#: ``conflict``: deterministic and AI evidence gave different definite statuses,
#: so the requirement is UNKNOWN (never resolved in favour of "met").
_MERGE_DECISIONS = ("both", "deterministic", "ai", "conflict", "none")


def _ai_statuses(override: Mapping[str, Any]) -> list[tuple[str, str]]:
    """(requirement, AI status) pairs, in order, from a requirement override."""
    items = override.get("ai_assessments")
    if isinstance(items, list):
        return [(str(item.get("requirement")), str(item.get("status") or "unknown"))
                for item in items if isinstance(item, Mapping) and item.get("requirement")]
    by_list = (("matched_requirements", "met"), ("denied_requirements", "not_met"),
               ("contradicted_requirements", "contradicted"))
    pairs: list[tuple[str, str]] = []
    for requirement in [*(override.get("matched_requirements") or []),
                        *(override.get("unmatched_requirements") or [])]:
        if requirement in (r for r, _ in pairs):
            continue
        status = next((st for key, st in by_list if requirement in (override.get(key) or [])), "unknown")
        pairs.append((requirement, status))
    return pairs


def merge_requirement_assessments(
    override: Mapping[str, Any],
    *,
    title: str | None,
    description: str | None,
    specifications: Mapping[str, Any] | None = None,
    price: float | None = None,
    price_currency: str | None = None,
) -> tuple[RequirementMatch, dict[str, Any]]:
    """
    Merge validated AI assessments with deterministic ones, per requirement.

    For each requirement phrase the AI assessed (its quotes and contradiction
    claims have already passed ``app.ai.validation``):

    * AI ``unknown``: the deterministic status stands, so validated numeric or
      keyword evidence is never downgraded by an AI that found nothing;
    * deterministic ``unknown``: the AI status is used;
    * both definite and equal: that status;
    * both definite and different: ``unknown``, recorded as a conflict.

    Returns the requirement match (scored like the deterministic matcher:
    ``met / (met + not_met) * 10``, unverified excluded) and the extra
    analysis keys: status lists and per-requirement provenance and evidence.
    AI evidence is shown only for an AI status that was used or agreed with.
    """
    rows: list[dict[str, Any]] = []
    ai_quotes = _ai_quotes(override)
    for requirement, ai_status in _ai_statuses(override):
        deterministic = assess_requirement(requirement, title=title, description=description,
                                           specifications=specifications, price=price,
                                           price_currency=price_currency)
        det_status = deterministic["status"]
        if ai_status == "unknown":
            status, decided_by = det_status, ("deterministic" if det_status != "unknown" else "none")
        elif det_status == "unknown":
            status, decided_by = ai_status, "ai"
        elif det_status == ai_status:
            status, decided_by = det_status, "both"
        else:
            status, decided_by = "unknown", "conflict"
        evidence = [dict(item, origin="deterministic") for item in deterministic["evidence"]]
        if decided_by in ("ai", "both", "conflict"):
            evidence += [dict(quote, origin="ai") for quote in ai_quotes.get(requirement, [])]
        rows.append({
            "requirement": requirement, "status": status, "decided_by": decided_by,
            "method": deterministic["method"] if decided_by in ("deterministic", "none") else "ai_validated",
            "sources": deterministic["sources"],
            "evidence": evidence,
            "deterministic": {"status": det_status, "method": deterministic["method"],
                              "sources": deterministic["sources"]},
            "ai": {"status": ai_status},
            **{key: deterministic[key] for key in ("priority", "polarity", "note") if key in deterministic},
        })
    if not rows:
        return RequirementMatch(score=None, matched=[], unmatched=[]), {}
    result = _scored_match(rows)

    def having(st: str) -> list[str]:
        return [row["requirement"] for row in rows if row["status"] == st]

    extra = {
        "denied_requirements": having("not_met"),
        "contradicted_requirements": having("contradicted"),
        "unknown_requirements": having("unknown"),
        "conflicting_requirements": [row["requirement"] for row in rows if row["decided_by"] == "conflict"],
        "requirement_assessments": rows,
    }
    return result, extra


def _ai_quotes(override: Mapping[str, Any]) -> dict[str, list[dict[str, str]]]:
    """Validated AI quotes per requirement, as {source, text} excerpts."""
    quotes: dict[str, list[dict[str, str]]] = {}
    for item in override.get("ai_assessments") or []:
        if not isinstance(item, Mapping) or not item.get("requirement"):
            continue
        for quote in item.get("quotes") or []:
            if isinstance(quote, Mapping) and isinstance(quote.get("text"), str) and quote["text"].strip():
                quotes.setdefault(str(item["requirement"]), []).append(
                    {"source": str(quote.get("location") or "page_text"),
                     "text": _clip(quote["text"])})
    return quotes


def assess_requirement(
    requirement: str,
    *,
    title: str | None,
    description: str | None,
    specifications: Mapping[str, Any] | None = None,
    price: float | None = None,
    price_currency: str | None = None,
) -> dict[str, Any]:
    """
    Deterministic status of one requirement phrase, as ``/analyze`` matches it.

    ``status`` is ``not_met`` when any item is ruled out by a stated value or
    an explicit denial, ``met`` when every item is met, and otherwise
    ``unknown`` (missing, ambiguous or conflicting evidence). An absent word
    is never a denial. ``sources`` lists the product sources (title,
    description, specifications) that stated it.
    """
    match = _compute_requirement_match(title, description, requirement, specifications,
                                       price=price, price_currency=price_currency)
    statuses = {item["status"] for item in match.items}
    if "not_met" in statuses:
        status = "not_met"
    elif statuses == {"met"}:
        status = "met"
    else:
        status = "unknown"
    sources = [name for name in REQUIREMENT_SOURCES
               if any(name in item["sources"] for item in match.items)]
    methods = sorted({item["method"] for item in match.items})
    evidence: list[dict[str, str]] = []
    for item in match.items:
        for excerpt in item.get("evidence", []):
            if excerpt not in evidence:
                evidence.append(excerpt)
    return {"requirement": requirement, "status": status, "method": "+".join(methods) or None,
            "sources": sources, "evidence": evidence[:MAX_EVIDENCE_EXCERPTS],
            "items": [dict(item) for item in match.items],
            **({key: match.items[0][key] for key in ("priority", "polarity", "note") if key in match.items[0]}
               if match.items else {})}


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
    specifications: Mapping[str, Any] | None = None,
    *,
    price: float | None = None,
    price_currency: str | None = None,
) -> RequirementMatch:
    """
    Check each requirement in the buyer's text against this product.

    Features are read with ``requirement_language`` (negation, denial and
    equivalent wordings), numbers with ``numeric_requirements``, and price
    limits against the extracted price. The score covers only what could be
    decided; ``None`` means nothing was asked, or nothing could be decided
    (``insufficient_evidence``).
    """
    sources = _requirement_sources(title, description, specifications)
    segments = [Segment(name, segment.strip()) for name, text in sources
                for segment in _segments(name, text) if segment.strip()]
    amount, currency = to_positive_float(price), normalize_currency(price_currency)
    items = [_requirement_item(requirement, sources, segments, amount, currency)
             for requirement in parse_request(requirements)]
    if not items:
        return RequirementMatch(score=None, matched=[], unmatched=[])
    return _scored_match(items)


def _requirement_item(
    requirement: Requirement, sources: list[tuple[str, str]], segments: list[Segment],
    price: float | None, currency: str | None,
) -> dict[str, Any]:
    note = requirement.note
    status, support = "unknown", []
    method = requirement.kind
    if requirement.kind == "feature":
        method = "phrase" if len(requirement.units) > 1 or requirement.units[0].known else "keyword"
        if note is None:
            status, support, note = evaluate_feature(requirement, segments)
    elif requirement.kind == "count" and note is None:
        status, support = evaluate_count(requirement, segments)
    elif requirement.kind == "price" and note is None:
        status, note = evaluate_price(requirement, price, currency)
    if requirement.kind == "numeric":
        item = _numeric_item(requirement.label, "unknown", sources)
        if note is None:
            text = "\n".join(text for _, text in sources)
            item["status"] = evaluate_numeric_requirement(requirement.label, text) or "unknown"
    else:
        item = {
            "requirement": requirement.label,
            "method": method,
            "status": status,
            "sources": [name for name in REQUIREMENT_SOURCES if any(s.source == name for s in support)],
            "evidence": _first_per_source(support),
        }
        if requirement.kind == "price" and price is not None and status != "unknown":
            item["sources"] = ["price"]
            item["evidence"] = [{"source": "price", "text": f"{currency} {price:,.2f}"}]
    if requirement.avoid:
        item["polarity"] = "avoid"
    if requirement.preferred:
        item["priority"] = "preferred"
    if note:
        item["note"] = note
    return item


def _first_per_source(support: Sequence[Segment]) -> list[dict[str, str]]:
    """Excerpts, one per source first, so a contradiction shows both sides."""
    chosen = list(support) if len({s.source for s in support}) == 1 else list({s.source: s for s in reversed(support)}.values())[::-1]
    return [{"source": segment.source, "text": _clip(segment.raw)} for segment in chosen[:MAX_EVIDENCE_EXCERPTS]]


def _requirement_sources(
    title: str | None, description: str | None, specifications: Mapping[str, Any] | None
) -> list[tuple[str, str]]:
    """(source name, raw text) for each non-empty product-scoped source."""
    texts = {
        "title": title if isinstance(title, str) else "",
        "description": description if isinstance(description, str) else "",
        "specifications": _specification_text(specifications),
    }
    return [(name, texts[name]) for name in REQUIREMENT_SOURCES if texts[name].strip()]


def _specification_text(specifications: Mapping[str, Any] | None) -> str:
    """One "name: value" line per specification (numeric clauses split on lines)."""
    if not isinstance(specifications, Mapping):
        return ""
    return "\n".join(
        f"{name}: {value}" for name, value in specifications.items()
        if isinstance(name, str) and isinstance(value, (str, int, float)) and not isinstance(value, bool)
    )


def _numeric_item(clause: str, status: str, sources: list[tuple[str, str]]) -> dict[str, Any]:
    """A numeric item. ``sources`` lists every source with a comparable value,
    including conflicting ones, so an "unknown" can be traced to its cause."""
    stating = [(name, text) for name, text in sources if states_comparable_value(clause, text)]
    return {
        "requirement": clause,
        "method": "numeric",
        "status": status,
        "sources": [name for name, _ in stating],
        "evidence": _excerpts(stating, lambda segment: states_comparable_value(clause, segment)),
    }


MAX_EVIDENCE_EXCERPTS = 3
MAX_EXCERPT_CHARS = 200
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+|\n+")


def _clip(text: str) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= MAX_EXCERPT_CHARS else text[: MAX_EXCERPT_CHARS - 1].rstrip() + "…"


def _segments(name: str, text: str) -> list[str]:
    """Specification rows, description sentences, or the title as a whole."""
    if name == "specifications":
        return text.split("\n")
    return _SENTENCE_SPLIT_RE.split(text) if name == "description" else [text]


def _excerpts(stating: Sequence[tuple[str, str]], states: Any) -> list[dict[str, str]]:
    """The first segment of each stating source for which ``states`` holds."""
    found: list[dict[str, str]] = []
    for name, text in stating:
        for segment in _segments(name, text):
            if segment.strip() and states(segment):
                found.append({"source": name, "text": _clip(segment)})
                break
        if len(found) >= MAX_EVIDENCE_EXCERPTS:
            break
    return found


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
    summary = requirement_result.summary
    if summary is not None and summary["total"]:
        sentences.extend(_requirement_sentences(requirement_result.items, summary))
    elif matched:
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


def _requirement_sentences(items: Sequence[dict[str, Any]], summary: Mapping[str, Any]) -> list[str]:
    met = [item["requirement"] for item in items if item["status"] == "met"]
    not_met = [item["requirement"] for item in items if item["status"] == "not_met"]
    unverified = [item["requirement"] for item in items if item["status"] not in ("met", "not_met")]
    sentences: list[str] = []
    if met:
        sentences.append(f"This product appears suitable for users prioritizing {_join_natural(met)}.")
    if not_met:
        sentences.append(f"The listing states details that do not meet {_join_natural(not_met)}.")
    if unverified:
        sentences.append(f"The listing does not clearly confirm {_join_natural(unverified)}, "
                         "so these were not counted for or against it.")
    if summary["status"] == "insufficient_evidence":
        sentences.append("There is not enough evidence in the listing to score the stated requirements.")
    return sentences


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
    """The searchable words and phrases in ``requirements``, without filler."""
    return [unit.label for unit in parse_units(_normalise_text(requirements))]


def _build_corpus(
    title: str | None, description: str | None, specifications: Mapping[str, Any] | None = None
) -> str:
    """
    Join the title, description and specification lines into one normalised,
    searchable string. Specifications go on their own lines, so a negation in
    the description never reaches into them.
    """
    text = " ".join(
        part for part in (_normalise_text(title), _normalise_text(description)) if part
    )
    specs = _normalise_text(_specification_text(specifications))
    return "\n".join(part for part in (text, specs) if part)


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