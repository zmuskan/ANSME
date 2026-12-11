"""
Carry AI evidence through ``/analytics/compare``.

``/analyze`` validates AI evidence against the page text (quotes,
contradictions, numeric checks) and returns a summary. The compare endpoint
never reads stored data and has no page text, so it cannot validate quotes
again. What the client sends back is therefore rebuilt here, never echoed:

* the evidence must pass the same strict ``ProductEvidence`` schema the model
  output passed (bounded strings, quotes required on specs and features);
* only the summary fields the evidence panel shows are kept, each bounded;
* anything malformed drops the whole summary (the panel then shows nothing),
  so a partly valid blob is never shown as if it were validated.

A client can only alter what it is shown itself: nothing here is stored.
"""

from __future__ import annotations

from typing import Any

from pydantic import ValidationError

from app.ai.schemas import ProductEvidence

OUTCOMES = {"validated", "repaired", "sanitized", "skipped", "failed"}
_NO_EVIDENCE_OUTCOMES = {"skipped", "failed"}
MAX_REMOVED_CLAIMS = 50
MAX_FIELD_DECISIONS = 20
MAX_SENTENCES = 12
MAX_SENTENCE_EVIDENCE = 10


def _text(value: Any, limit: int) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    return value.strip()[:limit]


def _rate(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if 0 <= value <= 1 else None


def _scalar(value: Any) -> str | int | float | bool | None:
    if value is None or isinstance(value, (bool, int, float)):
        return value
    return _text(value, 200)


def _validation(raw: Any) -> dict[str, Any]:
    raw = raw if isinstance(raw, dict) else {}
    first = raw.get("raw") if isinstance(raw.get("raw"), dict) else {}
    removed = raw.get("removed_claims") if isinstance(raw.get("removed_claims"), list) else []
    return {
        "raw": {
            "passed": first.get("passed") is True,
            "quote_validity": _rate(first.get("quote_validity")),
            "unsupported_claim_rate": _rate(first.get("unsupported_claim_rate")),
        },
        "final_passed": raw.get("final_passed") is True,
        "removed_claims": [text for item in removed[:MAX_REMOVED_CLAIMS] if (text := _text(item, 200))],
    }


def _field_decisions(raw: Any) -> list[dict[str, Any]]:
    decisions = []
    for item in raw[:MAX_FIELD_DECISIONS] if isinstance(raw, list) else []:
        if not isinstance(item, dict) or not (field := _text(item.get("field"), 60)):
            continue
        decision: dict[str, Any] = {"field": field, "source": _text(item.get("source"), 60)}
        conflict = item.get("conflict")
        if isinstance(conflict, dict):
            decision["conflict"] = {
                "ai_value": _scalar(conflict.get("ai_value")),
                "deterministic_value": _scalar(conflict.get("deterministic_value")),
            }
        decisions.append(decision)
    return decisions


def _explanation(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    sentences = []
    for sentence in raw.get("sentences")[:MAX_SENTENCES] if isinstance(raw.get("sentences"), list) else []:
        if not isinstance(sentence, dict) or not (text := _text(sentence.get("text"), 600)):
            continue
        evidence = []
        items = sentence.get("evidence") if isinstance(sentence.get("evidence"), list) else []
        for item in items[:MAX_SENTENCE_EVIDENCE]:
            if isinstance(item, dict) and (fact := _text(item.get("fact"), 300)):
                evidence.append({"fact": fact, "quote": _text(item.get("quote"), 300)})
        sentences.append({"text": text, "evidence": evidence})
    if not sentences:
        return None
    return {"text": " ".join(s["text"] for s in sentences), "sentences": sentences}


def sanitize_ai_evidence(summary: Any, explanation: Any = None) -> dict[str, Any] | None:
    """A bounded, schema-checked copy of an ``/analyze`` AI evidence summary,
    or ``None`` when it is absent or malformed."""
    if not isinstance(summary, dict) or summary.get("outcome") not in OUTCOMES:
        return None
    outcome = summary["outcome"]
    if outcome in _NO_EVIDENCE_OUTCOMES:
        return {"outcome": outcome}
    try:
        evidence = ProductEvidence.model_validate(summary.get("evidence"))
    except ValidationError:
        return None

    provenance = summary.get("provenance") if isinstance(summary.get("provenance"), dict) else {}
    result: dict[str, Any] = {
        "outcome": outcome,
        "evidence": evidence.model_dump(mode="json"),
        "validation": _validation(summary.get("validation")),
        "field_decisions": _field_decisions(summary.get("field_decisions")),
        "absent_features": [f.text for f in evidence.features if f.polarity == "absent"],
        "contradictions": [c.model_dump(mode="json") for c in evidence.contradictions],
        "provenance": {"provider": _text(provenance.get("provider"), 60), "model": _text(provenance.get("model"), 120)},
    }
    # A live /analyze result carries the explanation beside the summary; a
    # history record nests it. Either way it is sent back nested.
    if (nested := _explanation(explanation if explanation is not None else summary.get("explanation"))):
        result["explanation"] = nested
    return result
