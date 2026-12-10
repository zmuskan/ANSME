"""
Verdict engine.

The deterministic decision layer of ANSME.

    Product URL -> Product Extractor -> Feature Engineering -> Verdict Engine
        -> API Response -> Database -> LLM Explanation Layer

The data decides; an LLM may later explain the result but never influences
it. The same inputs always produce the same output, and every number can be
recomputed by hand from the rules below. This module is pure Python with no
I/O, no side effects and no third-party dependencies.

Scoring rules
-------------
All scores are on a 0-10 scale, clamped, and rounded to 1 decimal place.

Value score
    * Price unusable ............... unknown (``None``)
    * No (valid) budget ............ 7.0  (policy value, needs a known price)
    * price <= budget .............. 10.0
    * price > budget ............... 10.0 - (10.0 * over_budget_ratio)
      where over_budget_ratio = (price - budget) / budget.
      Example: 20% over budget -> 8.0; 100% or more over budget -> 0.0.

Rating score
    * rating (0-5 scale) * 2, e.g. 4.5 -> 9.0, 4.0 -> 8.0, 3.5 -> 7.0
    * Missing or invalid rating -> unknown (``None``)

Confidence score (confidence in the extracted data, not sentiment)
    * price and rating both usable .. 10.0
    * exactly one usable ............ 7.0
    * neither usable ................ 3.0

Overall score
    0.45 * value + 0.45 * rating + 0.10 * confidence, computed from the
    already-rounded metric values so the output can be verified by hand,
    then clamped to 0-10 and rounded to 1 decimal place.

    Missing evidence is unknown, not negative. An unknown metric is left out
    and the remaining weights are renormalized to sum to 1. For example, with
    no rating: (0.45 * value + 0.10 * confidence) / 0.55. A missing value is
    never replaced by an invented score, because an invented rating of 5.0
    would be indistinguishable from a real 2.5-star rating.

    Unknown is not positive either: when price or rating is unknown, the
    overall score is capped at 7.9 (``MAX_SCORE_INCOMPLETE_EVIDENCE``), so a
    "WORTH IT" verdict always needs both a verified price and a rating. When
    neither is known, only the confidence score (3.0) remains, so the verdict
    is "SKIP". ``missing_inputs`` lists what was unknown.

    ``contributions`` holds each metric's effective weighted contribution, so
    the contributions always add up to the overall score (before rounding).
    When the cap applies, the contributions are scaled down proportionally
    and ``evidence_cap_applied`` is true.

Verdict (based on the rounded overall score)
    >= 8.0 -> "WORTH IT"  |  >= 6.0 and < 8.0 -> "CONSIDER"  |  < 6.0 -> "SKIP"

Input handling
--------------
``None``, non-numeric, NaN, infinite, zero and negative values for price or
budget are treated as missing. A rating is treated as missing unless it is
in the range (0, 5]; a rating of 0 almost always means "unrated" on scraped
pages, and values above 5 indicate bad data.
"""

from __future__ import annotations

import math
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Final

__all__ = ["MAX_SCORE_INCOMPLETE_EVIDENCE", "compute_verdict"]

# --------------------------------------------------------------------------- #
# Constants
# --------------------------------------------------------------------------- #

MIN_SCORE: Final[float] = 0.0
MAX_SCORE: Final[float] = 10.0
SCORE_PRECISION: Final[Decimal] = Decimal("0.1")

# Value score
VALUE_SCORE_NO_BUDGET: Final[float] = 7.0
VALUE_SCORE_WITHIN_BUDGET: Final[float] = MAX_SCORE
OVER_BUDGET_PENALTY_PER_RATIO: Final[float] = 10.0  # points lost per 1.0 (100%) over

# Rating score
MAX_RATING: Final[float] = 5.0
RATING_SCALE_FACTOR: Final[float] = MAX_SCORE / MAX_RATING  # 0-5 -> 0-10

# Confidence score
CONFIDENCE_SCORE_FULL: Final[float] = 10.0  # price and rating present
CONFIDENCE_SCORE_PARTIAL: Final[float] = 7.0  # exactly one present
CONFIDENCE_SCORE_NONE: Final[float] = 3.0  # neither present

# Overall score weights (sum to 1.0)
WEIGHT_VALUE: Final[float] = 0.45
WEIGHT_RATING: Final[float] = 0.45
WEIGHT_CONFIDENCE: Final[float] = 0.10

# A verdict cannot reach "WORTH IT" unless both price and rating are known.
MAX_SCORE_INCOMPLETE_EVIDENCE: Final[float] = 7.9

# Verdict thresholds and labels
THRESHOLD_WORTH_IT: Final[float] = 8.0
THRESHOLD_CONSIDER: Final[float] = 6.0

VERDICT_WORTH_IT: Final[str] = "WORTH IT"
VERDICT_CONSIDER: Final[str] = "CONSIDER"
VERDICT_SKIP: Final[str] = "SKIP"


# --------------------------------------------------------------------------- #
# Public API
# --------------------------------------------------------------------------- #


def compute_verdict(
    *,
    price: float | None,
    rating: float | None,
    budget: float | None = None,
) -> dict[str, Any]:
    """
    Convert product features into a deterministic recommendation.

    Args:
        price: Product price. Invalid or non-positive values count as missing.
        rating: Product rating on a 0-5 scale. Values outside (0, 5] count as
            missing.
        budget: Optional maximum the user wants to spend. Invalid or
            non-positive values count as "no budget".

    Returns:
        ``{"overall_score": float, "verdict": str, "metrics": {"value_score":
        float | None, "rating_score": float | None, "confidence_score":
        float}, "contributions": {...}, "missing_inputs": [...]}``. A metric
        is ``None`` when its input is unknown.

    Example:
        >>> result = compute_verdict(price=90000, rating=4.8, budget=100000)
        >>> result["overall_score"], result["verdict"], result["metrics"]
        (9.8, 'WORTH IT', {'value_score': 10.0, 'rating_score': 9.6, 'confidence_score': 10.0})
    """
    clean_price = _sanitize_positive(price)
    clean_budget = _sanitize_positive(budget)
    clean_rating = _sanitize_rating(rating)

    value_score = _round_optional(_compute_value_score(clean_price, clean_budget))
    rating_score = _round_optional(_compute_rating_score(clean_rating))
    confidence_score = _round_score(
        _compute_confidence_score(clean_price, clean_rating)
    )

    missing_inputs = [
        name
        for name, value in (("price", clean_price), ("rating", clean_rating))
        if value is None
    ]
    contributions = _compute_contributions(value_score, rating_score, confidence_score)
    uncapped_total = sum(contributions.values())
    overall_score = _round_score(uncapped_total)
    cap_applied = bool(missing_inputs) and overall_score > MAX_SCORE_INCOMPLETE_EVIDENCE
    if cap_applied:
        overall_score = MAX_SCORE_INCOMPLETE_EVIDENCE
        # Scale contributions so they still add up to the reported score.
        factor = MAX_SCORE_INCOMPLETE_EVIDENCE / uncapped_total
        contributions = {key: value * factor for key, value in contributions.items()}

    return {
        "overall_score": overall_score,
        "verdict": _determine_verdict(overall_score),
        "metrics": {
            "value_score": value_score,
            "rating_score": rating_score,
            "confidence_score": confidence_score,
        },
        "contributions": {
            key: round(value, 2) for key, value in contributions.items()
        },
        "missing_inputs": missing_inputs,
        "evidence_cap_applied": cap_applied,
    }


# --------------------------------------------------------------------------- #
# Score computation
# --------------------------------------------------------------------------- #


def _compute_value_score(price: float | None, budget: float | None) -> float | None:
    """
    Score how well the price fits the budget (0-10), or ``None`` if unknown.

    Inputs must already be sanitized (positive and finite, or ``None``).
    Overspending is deducted proportionally to the over-budget ratio, and the
    result never goes below 0.
    """
    if price is None:
        return None
    if budget is None:
        return VALUE_SCORE_NO_BUDGET
    if price <= budget:
        return VALUE_SCORE_WITHIN_BUDGET

    over_budget_ratio = (price - budget) / budget  # budget > 0 is guaranteed
    return _clamp(
        VALUE_SCORE_WITHIN_BUDGET - over_budget_ratio * OVER_BUDGET_PENALTY_PER_RATIO
    )


def _compute_rating_score(rating: float | None) -> float | None:
    """Convert a sanitized 0-5 rating to a 0-10 score; missing -> ``None``."""
    if rating is None:
        return None
    return _clamp(rating * RATING_SCALE_FACTOR)


def _compute_confidence_score(price: float | None, rating: float | None) -> float:
    """
    Score confidence in the extracted data (0-10), not sentiment.

    Both fields present -> 10.0, exactly one present -> 7.0, neither -> 3.0.
    """
    present_count = sum(value is not None for value in (price, rating))
    if present_count == 2:
        return CONFIDENCE_SCORE_FULL
    if present_count == 1:
        return CONFIDENCE_SCORE_PARTIAL
    return CONFIDENCE_SCORE_NONE


def _compute_contributions(
    value_score: float | None,
    rating_score: float | None,
    confidence_score: float,
) -> dict[str, float]:
    """
    Effective weighted contribution of each known metric.

    Unknown metrics contribute nothing and their weight is redistributed
    proportionally over the known metrics, so the contributions sum to the
    (unrounded) overall score. With every metric known this is exactly
    ``0.45 * value + 0.45 * rating + 0.10 * confidence``.
    """
    weighted = {
        "value": (WEIGHT_VALUE, value_score),
        "rating": (WEIGHT_RATING, rating_score),
        "confidence": (WEIGHT_CONFIDENCE, confidence_score),
    }
    known_weight = sum(weight for weight, score in weighted.values() if score is not None)
    return {
        key: (weight / known_weight) * score if score is not None else 0.0
        for key, (weight, score) in weighted.items()
    }


def _determine_verdict(overall_score: float) -> str:
    """Map the (rounded) overall score to a verdict label."""
    if overall_score >= THRESHOLD_WORTH_IT:
        return VERDICT_WORTH_IT
    if overall_score >= THRESHOLD_CONSIDER:
        return VERDICT_CONSIDER
    return VERDICT_SKIP


# --------------------------------------------------------------------------- #
# Input sanitization
# --------------------------------------------------------------------------- #


def _to_float(value: Any) -> float | None:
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


def _sanitize_positive(value: Any) -> float | None:
    """Return ``value`` as a float if it is finite and > 0, else ``None``."""
    number = _to_float(value)
    if number is None or number <= 0.0:
        return None
    return number


def _sanitize_rating(value: Any) -> float | None:
    """Return a rating in the range (0, 5], else ``None``."""
    number = _sanitize_positive(value)
    if number is None or number > MAX_RATING:
        return None
    return number


# --------------------------------------------------------------------------- #
# Numeric helpers
# --------------------------------------------------------------------------- #


def _clamp(value: float, lower: float = MIN_SCORE, upper: float = MAX_SCORE) -> float:
    """Clamp ``value`` into ``[lower, upper]``; NaN collapses to ``lower``."""
    if math.isnan(value):
        return lower
    return max(lower, min(upper, value))


def _round_optional(value: float | None) -> float | None:
    """Round a score, keeping ``None`` (unknown) as ``None``."""
    return None if value is None else _round_score(value)


def _round_score(value: float) -> float:
    """
    Clamp to 0-10 and round half-up to 1 decimal place.

    Uses ``Decimal`` on the float's shortest repr so values such as 8.25
    round to 8.3 instead of following binary floating-point or banker's
    rounding.
    """
    clamped = _clamp(value)
    return float(Decimal(repr(clamped)).quantize(SCORE_PRECISION, rounding=ROUND_HALF_UP))