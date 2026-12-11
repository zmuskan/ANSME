"""
Mechanical validation of model-produced product evidence.

Nothing the model says is trusted on its own. Each check is deterministic:

* **Quote grounding** – every quote must occur in the page text that was sent
  to the model (after whitespace/case/punctuation normalization). A quote
  marked ``structured_data`` must occur in the page's JSON-LD text.
* **Value-in-quote** – a price, rating or review count must appear as a number
  inside one of its own quotes; a specification value must appear in its
  quote.
* **Negation** – a feature claimed ``present`` or a requirement claimed
  ``met`` must not be supported only by negated mentions ("not waterproof");
  ``absent`` / ``not_met`` claims need a negation cue in their quote.
* **Shape** – ``contradicted`` needs two distinct valid quotes; ``unknown``
  and ``not_found`` claims carry no value.

``validate_evidence`` reports issues; ``sanitize_evidence`` removes or
neutralizes every claim that failed, so only supported claims flow on.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from app.ai.schemas import (
    NumberClaim,
    PriceClaim,
    ProductEvidence,
    Quote,
    TextClaim,
    ValidationIssue,
    ValidationReport,
)
from app.services.normalization import (
    KNOWN_CURRENCY_SYMBOLS,
    contains_unnegated,
    currency_from_text,
)
from app.services.numeric_requirements import evaluate_requirement as evaluate_numeric_requirement

__all__ = ["SourceDocument", "normalize_for_match", "sanitize_evidence", "validate_evidence"]

MIN_QUOTE_CHARS = 3

_PUNCT_MAP = str.maketrans(
    {
        "‘": "'", "’": "'", "“": '"', "”": '"',
        "–": "-", "—": "-", "−": "-", " ": " ",
        " ": " ", " ": " ",
    }
)
_WS_RE = re.compile(r"\s+")
_NUMBER_IN_TEXT_RE = re.compile(r"\d[\d,\s.]*\d|\d")
# Negation cues used for polarity checks inside a quote.
_NEGATION_RE = re.compile(
    r"\b(?:not|no|non|without|never|lacks?|lacking|isn'?t|doesn'?t|don'?t|cannot|can'?t|"
    r"won'?t|aren'?t|unsuitable|excluded?)\b|\bnon-",
    re.IGNORECASE,
)


def normalize_for_match(text: str) -> str:
    """Casefold, NFKC-normalize, unify quotes/dashes and collapse whitespace."""
    text = unicodedata.normalize("NFKC", text).translate(_PUNCT_MAP).casefold()
    return _WS_RE.sub(" ", text).strip()


@dataclass(frozen=True)
class SourceDocument:
    """Exactly the content the model saw, used to check its quotes."""

    title: str
    structured_data_text: str
    spec_table_text: str
    page_text: str

    @property
    def full_text(self) -> str:
        return "\n".join(
            part for part in (self.title, self.structured_data_text,
                              self.spec_table_text, self.page_text) if part
        )

    def normalized(self) -> "_NormalizedSource":
        return _NormalizedSource(
            all_text=normalize_for_match(self.full_text),
            structured=normalize_for_match(self.structured_data_text),
        )


@dataclass(frozen=True)
class _NormalizedSource:
    all_text: str
    structured: str


# --------------------------------------------------------------------------- #
# Primitive checks
# --------------------------------------------------------------------------- #


def _quote_ok(quote: Quote, source: _NormalizedSource) -> bool:
    text = normalize_for_match(quote.text)
    if len(text) < MIN_QUOTE_CHARS:
        return False
    if quote.location == "structured_data":
        return text in source.structured
    return text in source.all_text


def _numbers_in(text: str) -> list[float]:
    """All numbers in ``text``, tolerant of 1,299 / 1 299 / 1.299,00 styles."""
    values: list[float] = []
    for match in _NUMBER_IN_TEXT_RE.finditer(text):
        raw = match.group(0).replace(" ", "")
        candidates = {raw.replace(",", "")}
        if raw.count(",") == 1 and raw.count(".") == 0 and len(raw.split(",")[1]) <= 2:
            candidates.add(raw.replace(",", "."))  # 12,50 (decimal comma)
        if raw.count(".") >= 1 and raw.count(",") == 1 and raw.rfind(",") > raw.rfind("."):
            candidates.add(raw.replace(".", "").replace(",", "."))  # 1.299,00
        for candidate in candidates:
            try:
                values.append(float(candidate))
            except ValueError:
                continue
    return values


def _number_in_quotes(value: float, quotes: list[Quote], tolerance: float) -> bool:
    for quote in quotes:
        for number in _numbers_in(quote.text):
            if abs(number - value) <= max(tolerance * abs(value), 1e-9):
                return True
    return False


def _has_negation(text: str) -> bool:
    return _NEGATION_RE.search(text) is not None


_TERM_STOPWORDS = frozenset(
    {"the", "and", "for", "with", "that", "this", "has", "have", "are", "can",
     "good", "great", "best", "need", "want", "should", "must", "very"}
)


def _terms(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]+", normalize_for_match(text))
            if len(t) >= 3 and t not in _TERM_STOPWORDS]


def _affirms(quote_text: str, subject: str) -> bool:
    """
    The quote supports ``subject`` positively.

    If the subject's own words appear in the quote, at least one occurrence
    must be un-negated ("water resistant, not waterproof" affirms "water
    resistant"). If they don't appear (a synonym such as "IP68"), the quote
    must contain no negation cue at all.
    """
    text = normalize_for_match(quote_text)
    terms = [t for t in _terms(subject) if re.search(rf"\b{re.escape(t)}", text)]
    if terms:
        return any(contains_unnegated(rf"\b{re.escape(t)}", text) for t in terms)
    return not _has_negation(text)


def _denies(quote_text: str, subject: str) -> bool:
    """The quote explicitly negates ``subject`` (or, failing a term match, has a negation cue)."""
    text = normalize_for_match(quote_text)
    terms = [t for t in _terms(subject) if re.search(rf"\b{re.escape(t)}", text)]
    if terms:
        return any(not contains_unnegated(rf"\b{re.escape(t)}", text) for t in terms)
    return _has_negation(text)


_SENTENCE_RE = re.compile(r"[^.!?;]+")


def _page_denial(all_text: str, requirement: str) -> str | None:
    """
    A sentence anywhere in the content sent to the model that names every
    term of ``requirement`` and negates it, or None. Stops a 'met' verdict
    resting on one cherry-picked quote while the page says the opposite
    elsewhere ("Fully waterproof." ... "Not waterproof: avoid heavy rain.").
    """
    terms = _terms(requirement)
    if not terms:
        return None
    for sentence in _SENTENCE_RE.findall(all_text):
        if all(re.search(rf"\b{re.escape(t)}", sentence) for t in terms) and _denies(sentence, requirement):
            return sentence.strip()
    return None


@dataclass
class _Tally:
    quotes_total: int = 0
    quotes_valid: int = 0
    claims_total: int = 0
    claims_unsupported: int = 0


class _Checker:
    def __init__(self, source: SourceDocument) -> None:
        self.raw_text = source.full_text
        self.source = source.normalized()
        self.issues: list[ValidationIssue] = []
        self.tally = _Tally()

    def issue(self, path: str, code: str, message: str, severity: str = "error") -> None:
        self.issues.append(ValidationIssue(path=path, code=code, severity=severity, message=message))

    def valid_quotes(self, path: str, quotes: list[Quote]) -> list[Quote]:
        valid: list[Quote] = []
        for index, quote in enumerate(quotes):
            self.tally.quotes_total += 1
            if _quote_ok(quote, self.source):
                self.tally.quotes_valid += 1
                valid.append(quote)
            else:
                where = "the structured data" if quote.location == "structured_data" else "the page"
                self.issue(f"{path}.quotes[{index}]", "quote_not_found",
                           f"Quote does not appear verbatim in {where}.")
        return valid

    def claim(self, path: str, supported: bool, reason: str) -> None:
        self.tally.claims_total += 1
        if not supported:
            self.tally.claims_unsupported += 1
            self.issue(path, "unsupported_claim", reason)


# --------------------------------------------------------------------------- #
# Field checks
# --------------------------------------------------------------------------- #


def _check_status_shape(c: _Checker, path: str, status: str, has_value: bool) -> bool:
    if status in ("not_found",) and has_value:
        c.issue(path, "value_without_evidence", "A not_found claim must not carry a value.")
        return False
    if status == "stated" and not has_value:
        c.issue(path, "stated_without_value", "A stated claim must carry a value.")
        return False
    return True


def _check_text(c: _Checker, path: str, claim: TextClaim) -> None:
    if not _check_status_shape(c, path, claim.status, bool(claim.value)):
        return
    if claim.status != "stated" or not claim.value:
        return
    valid = c.valid_quotes(path, claim.quotes)
    value = normalize_for_match(claim.value)
    supported = any(value in normalize_for_match(q.text) for q in valid) or (
        bool(valid) and value in c.source.all_text
    )
    c.claim(path, supported, "Value is not supported by a verified quote.")


def _check_price(c: _Checker, path: str, claim: PriceClaim) -> None:
    if not _check_status_shape(c, path, claim.status, claim.amount is not None):
        return
    if claim.amount is None:
        return
    valid = c.valid_quotes(path, claim.quotes)
    ok = claim.amount > 0 and _number_in_quotes(claim.amount, valid, tolerance=0.005)
    c.claim(path, ok, "Price is not a positive number that appears in a verified quote.")
    if claim.currency is not None:
        code = claim.currency.upper()
        if code not in KNOWN_CURRENCY_SYMBOLS:
            c.issue(f"{path}.currency", "unknown_currency", f"Unsupported currency {code!r}.")
        else:
            stated = {currency_from_text(q.text) for q in valid} - {None}
            if stated and code not in stated:
                c.issue(f"{path}.currency", "currency_mismatch",
                        "Currency contradicts the currency shown in the quote.")


def _check_number(c: _Checker, path: str, claim: NumberClaim, *, maximum: float | None,
                  integer: bool) -> None:
    if not _check_status_shape(c, path, claim.status, claim.value is not None):
        return
    if claim.value is None:
        return
    valid = c.valid_quotes(path, claim.quotes)
    in_range = claim.value > 0 and (maximum is None or claim.value <= maximum)
    if integer and claim.value != int(claim.value):
        in_range = False
    ok = in_range and _number_in_quotes(claim.value, valid, tolerance=0.0 if integer else 0.001)
    c.claim(path, ok, "Value is out of range or does not appear in a verified quote.")


def validate_evidence(evidence: ProductEvidence, source: SourceDocument) -> ValidationReport:
    c = _Checker(source)
    _check_text(c, "title", evidence.title)
    _check_text(c, "brand", evidence.brand)
    _check_price(c, "price", evidence.price)
    _check_number(c, "rating", evidence.rating, maximum=5.0, integer=False)
    _check_number(c, "review_count", evidence.review_count, maximum=None, integer=True)

    for i, spec in enumerate(evidence.specifications):
        path = f"specifications[{i}]"
        valid = c.valid_quotes(path, spec.quotes)
        value = normalize_for_match(spec.value)
        c.claim(path, any(value in normalize_for_match(q.text) for q in valid),
                "Specification value does not appear in a verified quote.")

    for i, feature in enumerate(evidence.features):
        path = f"features[{i}]"
        valid = c.valid_quotes(path, feature.quotes)
        if feature.polarity == "present":
            ok = any(_affirms(q.text, feature.text) for q in valid)
            reason = "Feature is only supported by negated or unverified quotes."
        else:
            ok = any(_denies(q.text, feature.text) for q in valid)
            reason = "'absent' needs a verified quote that negates the feature."
        c.claim(path, ok, reason)

    for i, req in enumerate(evidence.requirements):
        path = f"requirements[{i}]"
        if req.status == "unknown":
            if req.quotes:
                c.issue(path, "unknown_with_quotes", "unknown must not cite quotes.",
                        severity="warning")
            continue
        valid = c.valid_quotes(path, req.quotes)
        numeric = evaluate_numeric_requirement(req.requirement, c.raw_text)
        if numeric is not None:
            # Numeric requirements are decided deterministically from the values in the
            # content sent to the model; the model's status must agree with that.
            needed = {"met": {"met"}, "not_met": {"not_met"}, "contradicted": {"unknown", "not_met"}}
            ok = numeric in needed[req.status] and len(valid) >= (2 if req.status == "contradicted" else 1)
            c.claim(path, ok, f"Numeric check of the listing values gives '{numeric}', "
                              f"which does not support '{req.status}'.")
            continue
        if req.status == "met":
            denial = _page_denial(c.source.all_text, req.requirement)
            ok = denial is None and any(_affirms(q.text, req.requirement) for q in valid)
            reason = ("'met' needs a verified, non-negated quote." if denial is None else
                      f"The page also denies this requirement ({denial[:120]!r}); "
                      "use 'contradicted' with both quotes, or 'not_met'.")
        elif req.status == "not_met":
            ok = any(_denies(q.text, req.requirement) for q in valid)
            reason = "'not_met' needs a verified quote that explicitly negates it."
        else:  # contradicted
            ok = len({normalize_for_match(q.text) for q in valid}) >= 2
            reason = "'contradicted' needs two distinct verified quotes."
        c.claim(path, ok, reason)

    for i, item in enumerate(evidence.contradictions):
        path = f"contradictions[{i}]"
        valid = c.valid_quotes(path, item.quotes)
        c.claim(path, len({normalize_for_match(q.text) for q in valid}) >= 2,
                "A contradiction needs two distinct verified quotes.")

    errors = [issue for issue in c.issues if issue.severity == "error"]
    return ValidationReport(
        passed=not errors,
        issues=c.issues,
        quotes_total=c.tally.quotes_total,
        quotes_valid=c.tally.quotes_valid,
        claims_total=c.tally.claims_total,
        claims_unsupported=c.tally.claims_unsupported,
    )


# --------------------------------------------------------------------------- #
# Sanitization
# --------------------------------------------------------------------------- #


def _failed_paths(report: ValidationReport) -> set[str]:
    """Top-level claim paths ('price', 'features[2]') with an error."""
    failed: set[str] = set()
    for issue in report.errors():
        head = issue.path.split(".", 1)[0]
        failed.add(head)
    return failed


def sanitize_evidence(
    evidence: ProductEvidence, source: SourceDocument
) -> tuple[ProductEvidence, ValidationReport, list[str]]:
    """
    Drop or neutralize every claim that failed validation.

    Failed scalar claims become ``value=None, status="uncertain"`` with no
    quotes; failed list items are removed; failed requirement assessments
    become ``unknown`` (unknown, not negative). Invalid quotes are removed from
    claims that are otherwise supported. Returns the clean evidence, a fresh
    report on it (which must pass) and the list of removed claim paths.
    """
    report = validate_evidence(evidence, source)
    failed = _failed_paths(report)
    normalized = source.normalized()
    data = evidence.model_copy(deep=True)

    def keep_valid(quotes: list[Quote]) -> list[Quote]:
        return [q for q in quotes if _quote_ok(q, normalized)]

    for name in ("title", "brand", "price", "rating", "review_count"):
        claim = getattr(data, name)
        if name in failed:
            update = {"status": "uncertain", "quotes": []}
            update.update({"amount": None, "currency": None} if name == "price" else {"value": None})
            setattr(data, name, claim.model_copy(update=update))
        else:
            setattr(data, name, claim.model_copy(update={"quotes": keep_valid(claim.quotes)}))

    def filter_list(prefix: str, items: list) -> list:
        kept = []
        for i, item in enumerate(items):
            if f"{prefix}[{i}]" in failed:
                continue
            kept.append(item.model_copy(update={"quotes": keep_valid(item.quotes)}))
        return kept

    data.specifications = filter_list("specifications", data.specifications)
    data.features = filter_list("features", data.features)
    data.contradictions = filter_list("contradictions", data.contradictions)
    data.requirements = [
        req.model_copy(update={"status": "unknown", "quotes": [],
                               "rationale": "Not supported by verified listing text."})
        if f"requirements[{i}]" in failed
        else req.model_copy(update={"quotes": keep_valid(req.quotes)})
        for i, req in enumerate(data.requirements)
    ]
    # Re-validate: a 'met' requirement may have lost quotes above.
    final = validate_evidence(data, source)
    if not final.passed:  # defensive: neutralize anything still failing
        for issue in final.errors():
            head = issue.path.split(".", 1)[0]
            if head.startswith("requirements["):
                idx = int(head[len("requirements["):-1])
                data.requirements[idx] = data.requirements[idx].model_copy(
                    update={"status": "unknown", "quotes": []})
        final = validate_evidence(data, source)
    removed = sorted(failed)
    return data, final, removed
