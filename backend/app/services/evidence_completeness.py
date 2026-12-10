"""
Evidence completeness.

Measures *how much* verifiable product data was extracted, independently of
whether that data is favourable. Completeness is used to qualify confidence
in a recommendation; it is never used as a merit score, so a missing field is
reported as unknown rather than counted against the product.

Pure Python, no I/O.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from app.services.normalization import normalize_currency, to_positive_float

__all__ = ["EVIDENCE_FIELD_WEIGHTS", "compute_evidence_completeness"]

#: Field -> weight. Weights sum to 1.0. Price and rating carry the most weight
#: because they feed the deterministic verdict directly.
EVIDENCE_FIELD_WEIGHTS: dict[str, float] = {
    "title": 0.10,
    "price": 0.20,
    "price_currency": 0.10,
    "rating": 0.20,
    "review_count": 0.15,
    "description": 0.10,
    "brand": 0.05,
    "image": 0.05,
    "specifications": 0.05,
}


def _has_text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _has_rating(value: Any) -> bool:
    number = to_positive_float(value)
    return number is not None and number <= 5.0


def _has_review_count(value: Any) -> bool:
    number = to_positive_float(value)
    return number is not None


def _has_specifications(product: Mapping[str, Any]) -> bool:
    for key in ("specifications", "attributes", "features"):
        value = product.get(key)
        if isinstance(value, Mapping) and value:
            return True
        if isinstance(value, (list, tuple)) and value:
            return True
    return False


def compute_evidence_completeness(product: Mapping[str, Any]) -> dict[str, Any]:
    """
    Return ``{"score": 0..1, "known": [...], "missing": [...]}`` for a product.

    ``product`` may be an extractor result, an analysis response, or a
    mapping built from a stored ``Analysis`` row.
    """
    checks = {
        "title": _has_text(product.get("title")),
        "price": to_positive_float(product.get("price")) is not None,
        "price_currency": normalize_currency(product.get("price_currency")) is not None,
        "rating": _has_rating(product.get("rating")),
        "review_count": _has_review_count(product.get("review_count")),
        "description": _has_text(product.get("description")),
        "brand": _has_text(product.get("brand")),
        "image": _has_text(product.get("image_url")),
        "specifications": _has_specifications(product),
    }
    score = sum(EVIDENCE_FIELD_WEIGHTS[name] for name, known in checks.items() if known)
    return {
        "score": round(score, 2),
        "known": [name for name, known in checks.items() if known],
        "missing": [name for name, known in checks.items() if not known],
    }
