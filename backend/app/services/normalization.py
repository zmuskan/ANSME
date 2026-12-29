"""
Shared value normalization helpers.

One implementation of numeric coercion and currency handling used by the
extractor, analysis, verdict and comparison layers, so the same input is
interpreted identically everywhere. Pure Python, no I/O.
"""

from __future__ import annotations

import math
import re
from typing import Any

__all__ = [
    "KNOWN_CURRENCY_SYMBOLS",
    "contains_affirmed_only",
    "contains_unnegated",
    "currencies_match",
    "currency_from_text",
    "normalize_currency",
    "reliability_adjusted_rating",
    "to_finite_float",
    "to_positive_float",
]

#: Display symbols for currencies the extractor recognises.
KNOWN_CURRENCY_SYMBOLS: dict[str, str] = {
    "INR": "₹",
    "USD": "$",
    "EUR": "€",
    "GBP": "£",
}

_CURRENCY_ALIASES: dict[str, str] = {
    "₹": "INR",
    "RS": "INR",
    "RS.": "INR",
    "RUPEE": "INR",
    "RUPEES": "INR",
    "$": "USD",
    "US$": "USD",
    "€": "EUR",
    "£": "GBP",
}

_ISO_CODE_RE = re.compile(r"[A-Z]{3}")


def to_finite_float(value: Any) -> float | None:
    """
    Coerce ``value`` to a finite float, or return ``None``.

    Accepts ints, floats and numeric strings. Rejects ``None``, booleans,
    NaN, infinities and anything that cannot be parsed.
    """
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, str):
        value = value.strip()
        if not value:
            return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def to_positive_float(value: Any) -> float | None:
    """Return ``value`` as a float if it is finite and > 0, else ``None``."""
    number = to_finite_float(value)
    if number is None or number <= 0.0:
        return None
    return number


#: A rating is pulled toward this mean by the weight of this many reviews, so
#: 5.0 from 2 reviews counts as 3.64 and 4.6 from 5,000 stays 4.6.
RATING_PRIOR_MEAN = 3.5
RATING_PRIOR_WEIGHT = 20.0
#: Ratings backed by fewer reviews than this are flagged as unreliable.
LOW_REVIEW_COUNT = 20


def reliability_adjusted_rating(rating: float, review_count: float) -> float:
    """Bayesian average of a rating and the prior, by review count."""
    return round((review_count * rating + RATING_PRIOR_WEIGHT * RATING_PRIOR_MEAN)
                 / (review_count + RATING_PRIOR_WEIGHT), 3)


def currency_from_text(raw: str | None) -> str | None:
    """
    Infer a currency only from an explicit, recognised symbol or code.

    Arbitrary three-letter words are never treated as currency codes.
    """
    if not isinstance(raw, str) or not raw:
        return None
    if re.search(r"\bINR\b|₹|\bRs\.?(?![a-z])|\bRUPEES?\b", raw, re.IGNORECASE):
        return "INR"
    if re.search(r"\bUSD\b|US\$|\$", raw, re.IGNORECASE):
        return "USD"
    if re.search(r"\bEUR\b|€", raw, re.IGNORECASE):
        return "EUR"
    if re.search(r"\bGBP\b|£", raw, re.IGNORECASE):
        return "GBP"
    return None


def normalize_currency(value: Any) -> str | None:
    """
    Normalize a currency field (ISO code, symbol or alias) to an ISO code.

    A bare three-letter alphabetic value is accepted as an ISO 4217 code,
    because it comes from a dedicated currency field. Free text is only
    interpreted through :func:`currency_from_text`.
    """
    if not isinstance(value, str):
        return None
    text = value.strip().upper()
    if not text:
        return None
    alias = _CURRENCY_ALIASES.get(text)
    if alias:
        return alias
    if _ISO_CODE_RE.fullmatch(text):
        return text
    return currency_from_text(text)


def currencies_match(currency_a: Any, currency_b: Any) -> bool:
    """Return whether two currency values normalize to the same known code."""
    a = normalize_currency(currency_a)
    b = normalize_currency(currency_b)
    return a is not None and a == b


# --------------------------------------------------------------------------- #
# Negation-aware text matching
# --------------------------------------------------------------------------- #

#: Words that negate a feature mentioned shortly after them, e.g. "not
#: waterproof", "no fast charging", "without a camera".
_NEGATORS: frozenset[str] = frozenset(
    {
        "not", "no", "non", "without", "never", "nor", "lacks", "lacking",
        "isnt", "isn't", "doesnt", "doesn't", "dont", "don't", "cannot",
        "cant", "can't", "wont", "won't", "arent", "aren't", "unsuitable",
    }
)
#: How many words before a match are checked for a negator.
_NEGATION_WINDOW = 3
#: Clause boundaries: a negator before one of these does not apply after it.
_CLAUSE_BOUNDARY_RE = re.compile(
    r"[.;:!?,()\n]|\b(?:but|however|although|though|while|whereas)\b"
)
_WORD_RE = re.compile(r"[a-z0-9']+")


def contains_unnegated(pattern: str | re.Pattern[str], text: str) -> bool:
    """
    Return True if ``pattern`` matches ``text`` at least once without negation.

    A match is negated when one of the ``_NEGATION_WINDOW`` words before it,
    within the same clause, is a negator ("not waterproof", "no gaming
    support", "not suitable for gaming"). "not only" is not a negation.
    ``text`` should already be lower-cased. This is a deliberately simple,
    deterministic heuristic, not language understanding: it removes the most
    common false positive of keyword matching without inventing new matches.
    """
    regex = re.compile(pattern) if isinstance(pattern, str) else pattern
    for match in regex.finditer(text):
        if not _is_negated(text, match.start()) and not _is_negated_after(text, match.end()):
            return True
    return False


def contains_affirmed_only(pattern: str | re.Pattern[str], text: str) -> bool:
    """
    Return True if ``pattern`` matches un-negated at least once and is never
    negated anywhere in ``text``. Conflicting text ("Fully waterproof." ...
    "Not waterproof.") is not evidence that a requirement is met.
    """
    regex = re.compile(pattern) if isinstance(pattern, str) else pattern
    affirmed = False
    for match in regex.finditer(text):
        if _is_negated(text, match.start()) or _is_negated_after(text, match.end()):
            return False
        affirmed = True
    return affirmed


#: Trailing negations that deny the thing named just before them:
#: "noise cancellation is not supported", "microphone not included".
_POST_NEGATION_RE = re.compile(
    r"\b(?:not|isn'?t|aren'?t|wasn'?t|weren'?t)\s+(?:supported|included|available|provided|offered)\b"
)
#: How many words after a match are checked for a trailing negation.
_POST_NEGATION_WINDOW = 6


def _is_negated_after(text: str, position: int) -> bool:
    suffix = text[position:]
    boundary = _CLAUSE_BOUNDARY_RE.search(suffix)
    if boundary:
        suffix = suffix[: boundary.start()]
    words = " ".join(_WORD_RE.findall(suffix)[:_POST_NEGATION_WINDOW])
    return _POST_NEGATION_RE.search(words) is not None


def _is_negated(text: str, position: int) -> bool:
    prefix = text[:position]
    boundaries = list(_CLAUSE_BOUNDARY_RE.finditer(prefix))
    if boundaries:
        prefix = prefix[boundaries[-1].end():]
    # "non-waterproof" style prefixes.
    if re.search(r"\bnon-?$", prefix):
        return True
    words = _WORD_RE.findall(prefix)[-_NEGATION_WINDOW:]
    for index, word in enumerate(words):
        if word in _NEGATORS:
            following = words[index + 1] if index + 1 < len(words) else ""
            if word == "not" and following == "only":
                continue
            return True
    return False
