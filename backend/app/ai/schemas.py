"""
Evidence schema for AI-assisted product extraction.

Every claim the model makes about a product must carry verbatim quotes from
the page so it can be checked mechanically (see ``app.ai.validation``).

Two layers:

* ``ProductEvidence`` is what the model must return. It is strict
  (``extra="forbid"``) and bounded, so oversized or malformed output fails
  validation instead of flowing downstream.
* ``EvidenceRecord`` wraps validated evidence with its ``ValidationReport``
  and ``Provenance`` (who produced it, from what content, at what cost).

Deliberately absent: customer-review sentiment. ANSME does not collect review
text, so the model is never asked for it and cannot claim it.
"""

from __future__ import annotations

import copy
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

SCHEMA_VERSION = "product_evidence.v1"

QuoteLocation = Literal["title", "structured_data", "specification_table", "page_text"]

#: stated = the listing says so; not_found = the listing does not say;
#: uncertain = the listing is ambiguous or inconsistent about it.
ClaimStatus = Literal["stated", "not_found", "uncertain"]

#: met = listing states the product satisfies it; not_met = listing explicitly
#: states it does NOT (e.g. "not waterproof"); contradicted = listing makes
#: conflicting statements; unknown = listing does not address it.
RequirementStatus = Literal["met", "not_met", "contradicted", "unknown"]

#: present = feature is claimed; absent = feature is explicitly denied.
FeaturePolarity = Literal["present", "absent"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Quote(_Strict):
    """A verbatim excerpt from the page supporting a claim."""

    text: str = Field(min_length=1, max_length=400)
    location: QuoteLocation


class TextClaim(_Strict):
    value: str | None = Field(max_length=500)
    status: ClaimStatus
    quotes: list[Quote] = Field(max_length=3)


class PriceClaim(_Strict):
    amount: float | None
    currency: str | None = Field(max_length=3, description="ISO 4217 code, e.g. INR")
    status: ClaimStatus
    quotes: list[Quote] = Field(max_length=3)


class NumberClaim(_Strict):
    value: float | None
    status: ClaimStatus
    quotes: list[Quote] = Field(max_length=3)


class Specification(_Strict):
    name: str = Field(min_length=1, max_length=80)
    value: str = Field(min_length=1, max_length=200)
    unit: str | None = Field(max_length=20)
    quotes: list[Quote] = Field(min_length=1, max_length=2)


class Feature(_Strict):
    text: str = Field(min_length=1, max_length=200)
    polarity: FeaturePolarity
    quotes: list[Quote] = Field(min_length=1, max_length=2)


class RequirementAssessment(_Strict):
    requirement: str = Field(min_length=1, max_length=200)
    status: RequirementStatus
    quotes: list[Quote] = Field(max_length=3)
    rationale: str = Field(max_length=300)


class Contradiction(_Strict):
    topic: str = Field(min_length=1, max_length=120)
    description: str = Field(max_length=300)
    quotes: list[Quote] = Field(min_length=2, max_length=3)


class ProductEvidence(_Strict):
    """The structured output the model must produce for one product page."""

    title: TextClaim
    brand: TextClaim
    price: PriceClaim
    rating: NumberClaim = Field(description="Average star rating on a 0-5 scale.")
    review_count: NumberClaim
    specifications: list[Specification] = Field(max_length=40)
    features: list[Feature] = Field(max_length=40)
    requirements: list[RequirementAssessment] = Field(max_length=10)
    contradictions: list[Contradiction] = Field(max_length=10)
    uncertainties: list[str] = Field(max_length=10)


# --------------------------------------------------------------------------- #
# Validation results and provenance
# --------------------------------------------------------------------------- #

IssueSeverity = Literal["error", "warning"]


class ValidationIssue(BaseModel):
    path: str
    code: str
    severity: IssueSeverity
    message: str


class ValidationReport(BaseModel):
    passed: bool
    issues: list[ValidationIssue]
    quotes_total: int
    quotes_valid: int
    claims_total: int
    claims_unsupported: int

    @property
    def quote_validity(self) -> float | None:
        return self.quotes_valid / self.quotes_total if self.quotes_total else None

    @property
    def unsupported_claim_rate(self) -> float | None:
        return self.claims_unsupported / self.claims_total if self.claims_total else None

    def errors(self) -> list[ValidationIssue]:
        return [issue for issue in self.issues if issue.severity == "error"]


class Provenance(BaseModel):
    extractor: Literal["llm"]
    provider: str
    model: str
    prompt_version: str
    schema_version: str = SCHEMA_VERSION
    content_sha256: str
    content_chars_sent: int
    content_truncated: bool
    attempts: int
    latency_ms: int
    input_tokens: int
    output_tokens: int
    estimated_cost_usd: float | None


class EvidenceRecord(BaseModel):
    """Validated, sanitized evidence ready for the deterministic engines."""

    evidence: ProductEvidence
    raw_validation: ValidationReport  # report on the model's last raw output
    final_validation: ValidationReport  # report after sanitization
    provenance: Provenance
    removed_claims: list[str]


# --------------------------------------------------------------------------- #
# Wire schema for structured outputs
# --------------------------------------------------------------------------- #

# Keywords that are enforced by Pydantic after the response arrives. They are
# removed from the schema sent to the model because structured-output
# implementations do not uniformly support them.
_STRIPPED_KEYWORDS = frozenset(
    {
        "title", "default", "minLength", "maxLength", "minItems", "maxItems",
        "minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "pattern",
        "format", "examples",
    }
)


def to_wire_schema(model: type[BaseModel]) -> dict[str, Any]:
    """
    JSON schema for ``model`` suitable for constrained decoding.

    ``$ref``s are inlined (the schema is not recursive), every object gets
    ``additionalProperties: false`` and lists all properties as required, and
    constraint keywords are stripped (Pydantic re-checks them).
    """
    schema = model.model_json_schema()
    definitions = schema.pop("$defs", {})

    def resolve(node: Any) -> Any:
        if isinstance(node, dict):
            if "$ref" in node:
                name = node["$ref"].rsplit("/", 1)[-1]
                return resolve(copy.deepcopy(definitions[name]))
            cleaned = {}
            for key, value in node.items():
                if key == "properties" and isinstance(value, dict):
                    # Property NAMES are data (a field may be called "title").
                    cleaned[key] = {name: resolve(sub) for name, sub in value.items()}
                elif key not in _STRIPPED_KEYWORDS:
                    cleaned[key] = resolve(value)
            if cleaned.get("type") == "object" and "properties" in cleaned:
                cleaned["additionalProperties"] = False
                cleaned["required"] = list(cleaned["properties"])
            return cleaned
        if isinstance(node, list):
            return [resolve(item) for item in node]
        return node

    return resolve(schema)


__all__ = [
    "SCHEMA_VERSION",
    "ClaimStatus",
    "Contradiction",
    "EvidenceRecord",
    "Feature",
    "NumberClaim",
    "PriceClaim",
    "ProductEvidence",
    "Provenance",
    "Quote",
    "RequirementAssessment",
    "RequirementStatus",
    "Specification",
    "TextClaim",
    "ValidationIssue",
    "ValidationReport",
    "to_wire_schema",
]
