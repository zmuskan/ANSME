"""
Single entry point for AI enrichment, shared by the API, MCP server and eval.

``enrich_product`` runs the evidence workflow and applies validated evidence
to the deterministic product. ``explain_decision`` runs the grounded
explanation workflow after the deterministic verdict is known. Both return
``None`` for the AI part when AI is disabled or fails; callers then keep the
deterministic result unchanged.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from app.ai.explanation import run_explanation_workflow
from app.ai.interpret import apply_evidence, evidence_summary, requirement_analysis
from app.ai.prompts import prepare_content, split_requirements
from app.ai.providers import LLMProvider, ProviderError, build_provider
from app.ai.schemas import EvidenceRecord
from app.ai.tracing import Tracer, get_tracer
from app.ai.workflow import EvidenceOutcome, run_evidence_workflow
from app.core.config import Settings, get_settings

logger = logging.getLogger(__name__)

__all__ = ["AIEnrichment", "enrich_product", "explain_decision", "get_provider"]

_provider_cache: dict[str, LLMProvider | None] = {}


def get_provider(settings: Settings | None = None) -> LLMProvider | None:
    """Configured provider (cached per process), or ``None`` if AI is off/misconfigured."""
    settings = settings or get_settings()
    key = f"{settings.ai_provider}:{settings.ai_model}:{settings.openai_compat_base_url}"
    if key not in _provider_cache:
        try:
            _provider_cache[key] = build_provider(settings)
        except (ProviderError, ImportError) as error:
            logger.warning("AI provider unavailable (%s); using deterministic extraction only.",
                           getattr(error, "code", type(error).__name__))
            _provider_cache[key] = None
    return _provider_cache[key]


@dataclass
class AIEnrichment:
    product: dict[str, Any]  # enriched (or unchanged) product
    record: EvidenceRecord | None
    outcome: EvidenceOutcome
    summary: dict[str, Any] | None  # JSON-safe block for API/DB
    requirements: dict[str, Any] | None  # AI requirement fields, if assessed


async def enrich_product(
    product: dict[str, Any],
    requirements: str | None,
    *,
    provider: LLMProvider | None = None,
    settings: Settings | None = None,
    tracer: Tracer | None = None,
) -> AIEnrichment:
    settings = settings or get_settings()
    tracer = tracer or get_tracer()
    content = prepare_content(
        title=product.get("title") or "",
        structured_data_text=product.get("structured_data_text") or "",
        spec_table_text=product.get("spec_table_text") or "",
        page_text=product.get("cleaned_content") or "",
        max_chars=settings.ai_max_content_chars,
    )
    record, outcome = await run_evidence_workflow(
        content=content,
        requirements=split_requirements(requirements),
        provider=provider,
        max_repairs=settings.ai_max_repair_attempts,
        tracer=tracer,
        concurrency=settings.ai_global_concurrency,
        timeout_seconds=settings.ai_timeout_seconds * (settings.ai_max_repair_attempts + 1) * 1.5,
    )
    if record is None:
        return AIEnrichment(product=product, record=None, outcome=outcome,
                            summary={"outcome": outcome} if outcome == "failed" else None,
                            requirements=None)
    enriched, decisions = apply_evidence(product, record, content.source)
    return AIEnrichment(
        product=enriched,
        record=record,
        outcome=outcome,
        summary=evidence_summary(record, outcome, decisions),
        requirements=requirement_analysis(record),
    )


async def explain_decision(
    *,
    record: EvidenceRecord | None,
    product: dict[str, Any],
    provider: LLMProvider | None,
    tracer: Tracer | None = None,
) -> dict[str, Any] | None:
    decision = {
        "verdict": product.get("verdict"),
        "overall_score": product.get("overall_score"),
        "missing_inputs": ", ".join(product.get("missing_inputs") or []) or "none",
        "requirement_match": (product.get("analysis") or {}).get("requirement_match"),
    }
    try:
        return await run_explanation_workflow(provider=provider, record=record, product=product,
                                              decision=decision, tracer=tracer or get_tracer())
    except Exception:  # an explanation must never fail the analysis
        logger.exception("AI explanation failed; keeping the deterministic explanation")
        return None
