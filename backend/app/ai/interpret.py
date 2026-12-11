"""
Apply validated AI evidence to a deterministically extracted product.

Precedence rules (the deterministic engines still make every decision):

* A field the deterministic extractor found is never overwritten. If the AI
  disagrees, the conflict is reported.
* The AI may fill a missing **price** from a verified quote anywhere on the
  page. A missing **rating** or **review count** is filled only from a quote
  verified in the page's structured data: free text such as "rated 5 stars by
  our customers" is seller copy and must not move a score.
* AI requirement assessments replace the lexical matcher only when at least
  one requirement was actually assessed (not all ``unknown``).
* Specifications: deterministic first; AI adds names not already present.
"""

from __future__ import annotations

from typing import Any

from app.ai.schemas import EvidenceRecord, Quote
from app.ai.validation import SourceDocument, normalize_for_match
from app.services.analysis_engine import summarize_requirement_statuses
from app.services.normalization import to_positive_float

__all__ = ["apply_evidence", "evidence_summary", "requirement_analysis"]

PRICE_CONFLICT_TOLERANCE = 0.01


def _structured_quote(quotes: list[Quote], source: SourceDocument) -> bool:
    structured = normalize_for_match(source.structured_data_text)
    return any(q.location == "structured_data" and normalize_for_match(q.text) in structured
               for q in quotes)


def requirement_analysis(record: EvidenceRecord) -> dict[str, Any] | None:
    """
    Requirement fields in the analysis-engine format, from AI assessments.

    ``requirement_match`` is scored like the deterministic matcher:
    ``met / (met + not_met) * 10``; unknown and contradicted requirements are
    excluded and listed separately. ``None`` when nothing was assessed.

    ``analyze_product`` does not take these totals as final: it merges
    ``ai_assessments`` with the deterministic statuses per requirement, so an AI
    ``unknown`` never erases deterministic evidence.
    """
    assessments = record.evidence.requirements
    if not assessments or all(a.status == "unknown" for a in assessments):
        return None
    met = [a.requirement for a in assessments if a.status == "met"]
    return {
        "requirement_match": summarize_requirement_statuses([a.status for a in assessments])["score"],
        "requirements_assessed": True,
        "requirement_method": "ai_validated",
        "matched_requirements": met,
        "unmatched_requirements": [a.requirement for a in assessments if a.status != "met"],
        "denied_requirements": [a.requirement for a in assessments if a.status == "not_met"],
        "contradicted_requirements": [a.requirement for a in assessments
                                      if a.status == "contradicted"],
        "unknown_requirements": [a.requirement for a in assessments if a.status == "unknown"],
        # Per-requirement validated statuses, merged with the deterministic ones
        # by ``analysis_engine.merge_requirement_assessments``.
        # The quotes have passed quote validation (they are in the cleaned
        # record); they are shown as the AI's evidence for that requirement.
        "ai_assessments": [
            {"requirement": a.requirement, "status": a.status,
             "quotes": [{"text": q.text, "location": q.location} for q in a.quotes]}
            for a in assessments
        ],
    }


def apply_evidence(product: dict[str, Any], record: EvidenceRecord,
                   source: SourceDocument) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """
    Return ``(enriched_product, field_decisions)`` without mutating ``product``.

    ``field_decisions`` records, per field, which source was used and why, so
    the API can show provenance and conflicts.
    """
    enriched = dict(product)
    ev = record.evidence
    decisions: list[dict[str, Any]] = []

    # Price
    det_price = to_positive_float(product.get("price"))
    ai_price = ev.price.amount if ev.price.status == "stated" else None
    if det_price is not None:
        decision = {"field": "price", "source": "deterministic"}
        if ai_price is not None and abs(ai_price - det_price) > PRICE_CONFLICT_TOLERANCE * det_price:
            decision["conflict"] = {"ai_value": ai_price, "deterministic_value": det_price}
        decisions.append(decision)
    elif ai_price is not None and ev.price.currency:
        enriched["price"] = ai_price
        enriched["price_currency"] = ev.price.currency.upper()
        enriched["price_raw"] = ev.price.quotes[0].text[:100] if ev.price.quotes else None
        decisions.append({"field": "price", "source": "ai_verified_quote"})

    # Rating and review count: structured-data quotes only.
    for name, claim, cast in (("rating", ev.rating, float), ("review_count", ev.review_count, int)):
        det_value = product.get(name)
        ai_value = claim.value if claim.status == "stated" else None
        if det_value is not None:
            decision = {"field": name, "source": "deterministic"}
            if ai_value is not None and abs(float(ai_value) - float(det_value)) > 1e-6:
                decision["conflict"] = {"ai_value": ai_value, "deterministic_value": det_value}
            decisions.append(decision)
        elif ai_value is not None:
            if _structured_quote(claim.quotes, source):
                enriched[name] = cast(ai_value)
                decisions.append({"field": name, "source": "ai_structured_data_quote"})
            else:
                decisions.append({"field": name, "source": "not_used",
                                  "reason": "Only stated in page text, not structured data."})

    # Brand: fill only.
    if not product.get("brand") and ev.brand.status == "stated" and ev.brand.value:
        enriched["brand"] = ev.brand.value[:200]
        decisions.append({"field": "brand", "source": "ai_verified_quote"})

    # Specifications
    specs: dict[str, str] = dict(product.get("specifications") or {})
    existing = {name.casefold() for name in specs}
    added = 0
    for spec in ev.specifications:
        if spec.name.casefold() in existing:
            continue
        value = f"{spec.value} {spec.unit}".strip() if spec.unit and spec.unit not in spec.value \
            else spec.value
        specs[spec.name] = value
        existing.add(spec.name.casefold())
        added += 1
    if specs:
        enriched["specifications"] = specs
    if added:
        decisions.append({"field": "specifications", "source": "ai_verified_quote",
                          "added": added})
    return enriched, decisions


def evidence_summary(record: EvidenceRecord, outcome: str,
                     decisions: list[dict[str, Any]]) -> dict[str, Any]:
    """JSON-safe summary for the API response and database (no page text)."""
    ev = record.evidence
    return {
        "outcome": outcome,
        "evidence": ev.model_dump(mode="json"),
        "validation": {
            "raw": {
                "passed": record.raw_validation.passed,
                "quote_validity": record.raw_validation.quote_validity,
                "unsupported_claim_rate": record.raw_validation.unsupported_claim_rate,
                "issues": [i.model_dump() for i in record.raw_validation.issues[:50]],
            },
            "final_passed": record.final_validation.passed,
            "removed_claims": record.removed_claims,
        },
        "field_decisions": decisions,
        "absent_features": [f.text for f in ev.features if f.polarity == "absent"],
        "contradictions": [c.model_dump(mode="json") for c in ev.contradictions],
        "provenance": record.provenance.model_dump(mode="json"),
    }
