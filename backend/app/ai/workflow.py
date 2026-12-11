"""
Evidence extraction workflow (LangGraph).

    START -> route_start --(no provider / no content)--> skipped -> END
                  |
                  v
               extract -> check --(passed)--------------------> finalize -> END
                  ^          |--(failed, attempts left)--> repair --+
                  |          |--(invalid schema, none left)--> failed -> END
                  +----------+--(ungrounded claims, none left)--> finalize (sanitize)

The graph has real branches: whether AI runs at all, whether a repair round
is spent, and whether the result is used as-is, sanitized, or discarded.
Every path is bounded: at most ``1 + max_repairs`` model calls per product.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import weakref
from typing import Any, Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import ValidationError

from app.ai.prompts import (
    EXTRACTION_PROMPT_VERSION,
    EXTRACTION_SYSTEM,
    PreparedContent,
    extraction_user_prompt,
)
from app.ai.providers import LLMProvider, LLMResult, ProviderError
from app.ai.schemas import (
    EvidenceRecord,
    ProductEvidence,
    Provenance,
    RequirementAssessment,
    ValidationReport,
    to_wire_schema,
)
from app.ai.tracing import NoopTracer, Tracer
from app.ai.validation import normalize_for_match, sanitize_evidence, validate_evidence

logger = logging.getLogger(__name__)

__all__ = ["EvidenceOutcome", "run_evidence_workflow"]

EvidenceOutcome = Literal["validated", "repaired", "sanitized", "skipped", "failed"]
MAX_REPAIR_ISSUES = 25
_WIRE_SCHEMA = to_wire_schema(ProductEvidence)


class EvidenceState(TypedDict, total=False):
    # inputs
    content: PreparedContent
    requirements: list[str]
    provider: LLMProvider | None
    tracer: Tracer
    max_repairs: int
    # working state
    attempt: int
    results: list[LLMResult]
    evidence: ProductEvidence | None
    schema_errors: list[str]
    report: ValidationReport | None
    error_code: str | None
    # outputs
    record: EvidenceRecord | None
    outcome: EvidenceOutcome


# --------------------------------------------------------------------------- #
# Nodes
# --------------------------------------------------------------------------- #


def _route_start(state: EvidenceState) -> str:
    content = state["content"]
    if state.get("provider") is None:
        return "skipped"
    if not (content.source.page_text or content.source.structured_data_text
            or content.source.spec_table_text):
        return "skipped"
    return "extract"


def _repair_issues(state: EvidenceState) -> list[str]:
    issues = list(state.get("schema_errors") or [])
    report = state.get("report")
    if report is not None:
        issues += [f"{i.path}: {i.message}" for i in report.errors()]
    return issues[:MAX_REPAIR_ISSUES]


async def _extract(state: EvidenceState) -> dict[str, Any]:
    attempt = state.get("attempt", 0)
    provider = state["provider"]
    assert provider is not None
    repair = _repair_issues(state) if attempt > 0 else None
    user = extraction_user_prompt(state["content"], state["requirements"], repair)
    with state["tracer"].span("llm.extract", kind="generation",
                              metadata={"attempt": attempt, "model": provider.model,
                                        "prompt_version": EXTRACTION_PROMPT_VERSION}) as span:
        try:
            result = await provider.generate_json(
                system=EXTRACTION_SYSTEM, user=user, schema=_WIRE_SCHEMA,
                schema_name="product_evidence",
            )
        except ProviderError as error:
            span.update(level="ERROR", error_code=error.code)
            logger.warning("AI extraction call failed: %s", error.code)
            return {"error_code": error.code, "attempt": attempt + 1}
        span.update(
            latency_ms=result.latency_ms,
            usage_details={"input": result.input_tokens, "output": result.output_tokens},
            cost_details={"total": result.cost_usd} if result.cost_usd is not None else None,
        )
    results = [*state.get("results", []), result]
    with state["tracer"].span("validate.schema", kind="evaluator",
                              metadata={"attempt": attempt}) as schema_span:
        try:
            evidence = ProductEvidence.model_validate(result.data)
            schema_errors: list[str] = []
            error_count = 0
        except ValidationError as error:
            # Keep an earlier schema-valid answer: a malformed repair must not
            # discard evidence that can still be sanitized.
            evidence = state.get("evidence")
            error_count = error.error_count()
            schema_errors = [
                f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in error.errors()
            ][:MAX_REPAIR_ISSUES]
        # Field paths and Pydantic messages only (never page text), so a failed
        # model run can be diagnosed afterwards.
        schema_span.update(passed=not schema_errors, error_count=error_count,
                           schema_errors=schema_errors)
    return {"results": results, "evidence": evidence, "schema_errors": schema_errors,
            "report": None, "attempt": attempt + 1, "error_code": None}


def _check(state: EvidenceState) -> dict[str, Any]:
    evidence = state.get("evidence")
    if evidence is None:
        return {"report": None}
    with state["tracer"].span("validate.evidence", kind="evaluator") as span:
        report = validate_evidence(evidence, state["content"].source)
        span.update(passed=report.passed, quotes_total=report.quotes_total,
                    quotes_valid=report.quotes_valid, claims_total=report.claims_total,
                    claims_unsupported=report.claims_unsupported,
                    # Paths and issue codes only; messages may quote model output.
                    issue_codes=[f"{i.path}: {i.code}" for i in report.errors()][:MAX_REPAIR_ISSUES])
    return {"report": report}


def _route_after_check(state: EvidenceState) -> str:
    if state.get("error_code"):
        # A failed repair call keeps the earlier schema-valid answer (sanitized).
        return "finalize" if state.get("evidence") is not None else "failed"
    report = state.get("report")
    if report is not None and report.passed:
        return "finalize"
    attempts_left = state.get("attempt", 0) <= state.get("max_repairs", 0)
    if attempts_left:
        return "extract"  # repair round
    if state.get("evidence") is None:
        return "failed"  # never produced schema-valid output
    return "finalize"  # sanitize: keep only verified claims


def _align_requirements(evidence: ProductEvidence, requested: list[str]) -> ProductEvidence:
    """One assessment per requested requirement, in order; missing -> unknown."""
    by_text = {normalize_for_match(r.requirement): r for r in evidence.requirements}
    aligned: list[RequirementAssessment] = []
    for index, requirement in enumerate(requested):
        match = by_text.get(normalize_for_match(requirement))
        if match is None and index < len(evidence.requirements) and len(
            evidence.requirements
        ) == len(requested):
            match = evidence.requirements[index]  # same order, reworded label
        if match is None:
            match = RequirementAssessment(requirement=requirement, status="unknown",
                                          quotes=[], rationale="Not assessed by the model.")
        aligned.append(match.model_copy(update={"requirement": requirement}))
    return evidence.model_copy(update={"requirements": aligned})


def _finalize(state: EvidenceState) -> dict[str, Any]:
    evidence = state["evidence"]
    assert evidence is not None
    content = state["content"]
    raw_report = state.get("report") or validate_evidence(evidence, content.source)
    clean, final_report, removed = sanitize_evidence(evidence, content.source)
    clean = _align_requirements(clean, state["requirements"])
    results = state.get("results", [])
    costs = [r.cost_usd for r in results]
    last = results[-1]
    provenance = Provenance(
        extractor="llm",
        provider=last.provider,
        model=last.model,
        prompt_version=EXTRACTION_PROMPT_VERSION,
        content_sha256=hashlib.sha256(content.source.full_text.encode("utf-8")).hexdigest(),
        content_chars_sent=content.chars_sent,
        content_truncated=content.truncated,
        attempts=len(results),
        latency_ms=sum(r.latency_ms for r in results),
        input_tokens=sum(r.input_tokens for r in results),
        output_tokens=sum(r.output_tokens for r in results),
        estimated_cost_usd=None if any(c is None for c in costs) else round(sum(costs), 6),
    )
    if raw_report.passed:
        outcome: EvidenceOutcome = "validated" if len(results) == 1 else "repaired"
    else:
        outcome = "sanitized"
    record = EvidenceRecord(evidence=clean, raw_validation=raw_report,
                            final_validation=final_report, provenance=provenance,
                            removed_claims=removed)
    return {"record": record, "outcome": outcome}


def _skipped(state: EvidenceState) -> dict[str, Any]:
    return {"record": None, "outcome": "skipped"}


def _failed(state: EvidenceState) -> dict[str, Any]:
    return {"record": None, "outcome": "failed"}


def _build_graph():
    graph = StateGraph(EvidenceState)
    graph.add_node("extract", _extract)
    graph.add_node("check", _check)
    graph.add_node("finalize", _finalize)
    graph.add_node("skipped", _skipped)
    graph.add_node("failed", _failed)
    graph.add_conditional_edges(START, _route_start, {"extract": "extract", "skipped": "skipped"})
    graph.add_edge("extract", "check")
    graph.add_conditional_edges(
        "check", _route_after_check,
        {"finalize": "finalize", "extract": "extract", "failed": "failed"},
    )
    graph.add_edge("finalize", END)
    graph.add_edge("skipped", END)
    graph.add_edge("failed", END)
    return graph.compile()


EVIDENCE_GRAPH = _build_graph()

_semaphores: "weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Semaphore]" = (
    weakref.WeakKeyDictionary()
)


def _ai_semaphore(limit: int) -> asyncio.Semaphore:
    loop = asyncio.get_running_loop()
    semaphore = _semaphores.get(loop)
    if semaphore is None:
        semaphore = asyncio.Semaphore(limit)
        _semaphores[loop] = semaphore
    return semaphore


async def run_evidence_workflow(
    *,
    content: PreparedContent,
    requirements: list[str],
    provider: LLMProvider | None,
    max_repairs: int,
    tracer: Tracer | None = None,
    concurrency: int = 4,
    timeout_seconds: float | None = None,
) -> tuple[EvidenceRecord | None, EvidenceOutcome]:
    """Run the evidence graph. Never raises for provider or output problems."""
    tracer = tracer or NoopTracer()
    state: EvidenceState = {
        "content": content, "requirements": requirements, "provider": provider,
        "tracer": tracer, "max_repairs": max_repairs, "attempt": 0, "results": [],
    }
    with tracer.span("workflow.evidence", kind="chain",
                     metadata={"chars_sent": content.chars_sent,
                               "truncated": content.truncated,
                               "requirements": len(requirements)}) as span:
        try:
            async with _ai_semaphore(concurrency):
                coro = EVIDENCE_GRAPH.ainvoke(state)
                final = await (asyncio.wait_for(coro, timeout_seconds)
                               if timeout_seconds else coro)
        except TimeoutError:
            logger.warning("AI evidence workflow timed out")
            span.update(outcome="failed", error_code="timeout", level="ERROR")
            return None, "failed"
        span.update(outcome=final["outcome"])
    return final.get("record"), final["outcome"]
