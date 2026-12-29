"""Request/response schemas for product analysis and comparison."""

from __future__ import annotations

import json
import math
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.config import get_settings

_MAX_BUDGET = 1e12
#: A full /analyze evidence summary is ~10-40 KB of JSON.
MAX_AI_PAYLOAD_CHARS = 200_000
_settings = get_settings()


class EvidenceResponse(BaseModel):
    title: str
    url: str
    source: str
    score: float
    snippet: str
    # Listing data completeness (0-100) of the product the snippet came from.
    quality_score: float


def _validate_budget(value: float | None) -> float | None:
    if value is None:
        return None
    if not math.isfinite(value) or value <= 0 or value > _MAX_BUDGET:
        raise ValueError("budget must be a positive, finite amount.")
    return value


class AnalyzeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    urls: list[str] = Field(min_length=1, max_length=_settings.max_urls_per_request)
    budget: Optional[float] = None
    budget_currency: Optional[str] = Field(
        default=None,
        min_length=3,
        max_length=3,
        pattern=r"^[A-Za-z]{3}$",
    )
    requirements: Optional[str] = Field(
        default=None, max_length=_settings.max_requirements_length
    )
    save_history: bool = True

    @field_validator("urls")
    @classmethod
    def _check_urls(cls, urls: list[str]) -> list[str]:
        limit = _settings.max_url_length
        for url in urls:
            if len(url) > limit:
                raise ValueError(f"Each URL must be at most {limit} characters.")
        return urls

    @field_validator("budget")
    @classmethod
    def _check_budget(cls, value: float | None) -> float | None:
        return _validate_budget(value)


class ComparisonAnalysisInput(BaseModel):
    """The subset of the analysis block the comparison engine reads."""

    model_config = ConfigDict(extra="ignore")

    requirement_match: Optional[float] = Field(default=None, ge=0, le=10)
    requirements_assessed: Optional[bool] = None
    matched_requirements: Optional[list[str]] = Field(default=None, max_length=50)
    unmatched_requirements: Optional[list[str]] = Field(default=None, max_length=50)
    review_sentiment: Optional[dict[str, Any]] = None
    requirement_summary: Optional[dict[str, Any]] = None
    requirement_assessments: Optional[list[dict[str, Any]]] = Field(default=None, max_length=100)


class ComparisonProductInput(BaseModel):
    """
    One analyzed product. Unknown fields are ignored so the frontend can send
    a full analysis result; every accepted field is bounded.
    """

    model_config = ConfigDict(extra="ignore")

    title: Optional[str] = Field(default=None, max_length=1000)
    url: Optional[str] = Field(default=None, max_length=_settings.max_url_length)
    brand: Optional[str] = Field(default=None, max_length=500)
    description: Optional[str] = Field(default=None, max_length=20_000)
    category: Optional[str] = Field(default=None, max_length=50)
    image_url: Optional[str] = Field(default=None, max_length=4096)
    price: Optional[float] = None
    price_raw: Optional[str] = Field(default=None, max_length=200)
    price_currency: Optional[str] = Field(default=None, max_length=16)
    rating: Optional[float] = None
    review_count: Optional[int] = Field(default=None, ge=0)
    overall_score: Optional[float] = None
    verdict: Optional[str] = Field(default=None, max_length=50)
    requirements: Optional[str | list[str]] = None
    specifications: Optional[dict[str, str | int | float]] = None
    positive_review_ratio: Optional[float] = Field(default=None, ge=0, le=1)
    analysis: Optional[ComparisonAnalysisInput] = None
    # The AI evidence summary /analyze returned for this product. It is
    # re-checked by app.ai.evidence_transport before being sent back, and is
    # never passed to the comparison engine.
    ai_evidence: Optional[dict[str, Any]] = None
    ai_explanation: Optional[dict[str, Any]] = None

    @field_validator("ai_evidence", "ai_explanation")
    @classmethod
    def _bound_ai_payload(cls, value: dict[str, Any] | None) -> dict[str, Any] | None:
        if value is not None and len(json.dumps(value, default=str)) > MAX_AI_PAYLOAD_CHARS:
            raise ValueError(f"AI evidence must be at most {MAX_AI_PAYLOAD_CHARS} characters of JSON.")
        return value

    @field_validator("specifications")
    @classmethod
    def _bound_specs(cls, value: dict[str, Any] | None) -> dict[str, Any] | None:
        if value is not None and len(value) > 200:
            raise ValueError("At most 200 specification entries are accepted.")
        return value

    @field_validator("requirements")
    @classmethod
    def _bound_requirements(cls, value: str | list[str] | None) -> str | list[str] | None:
        limit = _settings.max_requirements_length
        if isinstance(value, str) and len(value) > limit:
            raise ValueError(f"requirements must be at most {limit} characters.")
        if isinstance(value, list) and (len(value) > 50 or sum(map(len, value)) > limit):
            raise ValueError("Too many requirements.")
        return value


class ComparisonContext(BaseModel):
    model_config = ConfigDict(extra="forbid")

    budget: Optional[float] = None
    budget_currency: Optional[str] = Field(default=None, pattern=r"^[A-Za-z]{3}$")
    # What the buyer cares about most: doubles that dimension's weight.
    priority: Optional[Literal["balanced", "value", "quality", "requirements"]] = None

    @field_validator("budget")
    @classmethod
    def _check_budget(cls, value: float | None) -> float | None:
        return _validate_budget(value)


class CompareRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_a: ComparisonProductInput
    product_b: ComparisonProductInput
    context: Optional[ComparisonContext] = None
