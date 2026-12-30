"""
Analyze API route.

Wires the first end-to-end ANSME pipeline:

    URL -> product_extractor -> verdict_engine -> repository -> structured response

All recommendations come from deterministic Python code. This module only
receives the request, orchestrates the services, delegates persistence to the
repository layer, and shapes the response. A failure on one URL never fails
the whole request, and a failure to persist one result is reported without
discarding the analysis result.
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from app.ai.pipeline import enrich_product, explain_decision, get_provider
from app.auth import get_current_user_id
from app.core.config import get_settings
from app.core.rate_limit import limiters
from app.db.database import get_db
from app.repositories.analysis_repository import AnalysisRepository
from app.repositories.evidence_repository import EvidenceRepository
from app.repositories.price_history_repository import PriceHistoryRepository
from app.schemas.analyze import AnalyzeRequest, EvidenceResponse
from app.services.analysis_engine import analyze_product
from app.services.category import classify_category as _classify_category
from app.services.decision_insights import (
    checks_before_buying,
    decision_confidence,
    specifications_with_conflicts,
    verdict_scenarios,
)
from app.services.evidence_completeness import compute_evidence_completeness
from app.services.normalization import currencies_match, to_positive_float
from app.services.passages import closest_passage, page_passages
from app.services.product_extractor import extract_product_data, safe_url_for_logs
from app.services.verdict_engine import (
    WEIGHT_CONFIDENCE,
    WEIGHT_RATING,
    WEIGHT_VALUE,
    compute_verdict,
)

logger = logging.getLogger(__name__)

router = APIRouter()

# Extractor fields that are not returned to API clients (large, internal).
# Raw page text is used for AI evidence extraction but is never returned to
# clients or stored: it is large and is third-party content.
_EXCLUDED_PRODUCT_FIELDS = frozenset(
    {"cleaned_content", "structured_data_text", "spec_table_text"}
)


@router.post("/analyze")
async def analyze(
    request: AnalyzeRequest,
    db: Session = Depends(get_db),
    user_id: UUID = Depends(get_current_user_id),
) -> dict[str, Any]:
    """
    Analyze one or more product URLs and return a deterministic verdict for each.

    For every URL the product is extracted, scored against the optional
    budget, and merged with its verdict. Results keep the same order as the
    submitted URLs. URLs that cannot be processed appear in ``products`` with
    ``"status": "error"`` and an ``"error"`` message; the rest are unaffected.

    Each successful result is persisted through ``AnalysisRepository``. A
    persistence failure for one result is logged and does not affect the
    other results or the response.

    Limits: the request schema bounds URL count/length and requirement
    length; per-user rate limits bound requests per minute, URLs per hour,
    and concurrent analyses; scraping concurrency is bounded per request
    and process-wide.

    Raises:
        HTTPException: 400 if no non-empty URL is provided; 429 when a rate
            limit is exceeded.
    """
    urls = _clean_urls(request.urls)
    if not urls:
        raise HTTPException(status_code=400, detail="At least one URL is required.")

    user_key = str(user_id)
    limiters.analyze_requests.hit(user_key)
    limiters.analyze_urls.hit(user_key, cost=len(urls))

    with limiters.analyze_in_flight.acquire(user_key):
        semaphore = asyncio.Semaphore(get_settings().scrape_per_request_concurrency)
        products = list(
            await asyncio.gather(
                *(
                    _process_url(
                        url,
                        request.budget,
                        semaphore,
                        request.requirements,
                        request.budget_currency,
                        "budget_currency" in request.model_fields_set,
                    )
                    for url in urls
                )
            )
        )

        if request.save_history:
            # The ORM is synchronous: keep database I/O off the event loop.
            await run_in_threadpool(_persist_successful_products, db, products, user_id)

    successful = sum(1 for p in products if p.get("status") == "success")
    failed = len(products) - successful

    return {
        "status": "success",
        "processed_count": len(products),
        "successful_count": successful,
        "failed_count": failed,
        "budget": request.budget,
        "products": products,
    }


def _clean_urls(urls: list[str] | None) -> list[str]:
    """Trim URLs and drop empty or non-string entries."""
    if not urls:
        return []
    return [url.strip() for url in urls if isinstance(url, str) and url.strip()]


def _persist_successful_products(
    db: Session,
    products: list[dict[str, Any]],
    user_id: UUID,
) -> None:
    """
    Persist every successful product result via ``AnalysisRepository``.

    Each product is saved in ONE transaction (analysis, price observation and
    evidence rows commit together or not at all). A failed save is rolled
    back, reported on that product, and does not affect other products.
    Runs in a worker thread; never call it directly from the event loop.
    """
    for product in products:
        if product.get("status") != "success":
            continue

        try:
            analysis = AnalysisRepository.create_analysis(
                db,
                _build_analysis_data(product, user_id),
                commit=False,
            )
            if product.get("price") is not None:
                PriceHistoryRepository.create(
                    db,
                    analysis_id=analysis.id,
                    price=float(product["price"]),
                    price_raw=product.get("price_raw"),
                    price_currency=product.get("price_currency"),
                    commit=False,
                )
            analysis_details = product.get("analysis") or {}
            quality = _evidence_quality(product)
            for source_type, key in (("pro", "pros"), ("con", "cons")):
                for text in analysis_details.get(key) or []:
                    EvidenceRepository.create(
                        db=db,
                        analysis_id=analysis.id,
                        source_type=source_type,
                        evidence_text=text,
                        quality_score=quality,
                        commit=False,
                    )
            db.commit()
        except Exception:
            logger.exception("Failed to save analysis result")
            try:
                db.rollback()
            except Exception:
                logger.exception("Failed to roll back analysis persistence")
            product["history_saved"] = False
            product["history_save_error"] = (
                "Analysis completed, but it could not be saved to your history."
            )
            continue

        try:
            product["price_history"] = PriceHistoryRepository.for_analysis(db, analysis)
            product["similar_products"] = [
                {
                    "id": item.id,
                    "title": item.title,
                    "url": item.url,
                    "price": item.price,
                    "overall_score": item.overall_score,
                    "verdict": item.verdict,
                }
                for item in AnalysisRepository.find_similar(db, analysis, user_id)
            ]
        except Exception:
            # The analysis is already saved; only the enrichment failed.
            logger.exception("Failed to load price history / similar products")
            db.rollback()
        product["history_saved"] = True


def _build_analysis_data(
    product: dict[str, Any],
    user_id: UUID,
) -> dict[str, Any]:
    """Map a successful product result to the column values for ``Analysis``."""
    analysis_details = product.get("analysis") or {}
    return {
        "user_id": user_id,
        "url": product["url"],
        "title": product.get("title"),
        "brand": product.get("brand"),
        "price": product.get("price"),
        "price_raw": product.get("price_raw"),
        "price_currency": product.get("price_currency"),
        "rating": product.get("rating"),
        "image_url": product.get("image_url"),
        "description": product.get("description"),
        "overall_score": product["overall_score"],
        "verdict": product["verdict"],
        # Legacy column: it held a rescaled star rating mislabelled as
        # sentiment. New rows never write it.
        "sentiment_score": None,
        "requirement_match": analysis_details.get("requirement_match"),
        "pros": analysis_details.get("pros"),
        "cons": analysis_details.get("cons"),
        "risk_flags": analysis_details.get("risk_flags"),
        "explanation": analysis_details.get("explanation"),
        "metrics": _metrics_for_storage(product),
        "score_breakdown": product.get("score_breakdown"),
        "processing_time_ms": product.get("processing_time_ms", 0),
        "sources_analyzed": product.get("sources_analyzed", 0),
        "review_count": product.get("review_count"),
        "category": product.get("category", "Other"),
        "ai_evidence": _ai_evidence_for_storage(product),
        "requirement_results": _requirement_results_for_storage(analysis_details),
    }


def _requirement_results_for_storage(analysis: dict[str, Any]) -> dict[str, Any] | None:
    """Per-requirement statuses, sources and evidence excerpts, or None when
    no requirements were given."""
    summary = analysis.get("requirement_summary")
    assessments = analysis.get("requirement_assessments")
    if not summary and not assessments:
        return None
    return {"summary": summary, "assessments": assessments or []}


def _ai_evidence_for_storage(product: dict[str, Any]) -> dict[str, Any] | None:
    """Validated AI evidence + explanation + specifications, or None (no page text)."""
    summary = product.get("ai_evidence")
    if not summary:
        return None
    stored = dict(summary)
    if product.get("ai_explanation"):
        stored["explanation"] = product["ai_explanation"]
    if product.get("specifications"):
        stored["specifications"] = product["specifications"]
    return stored


def _metrics_for_storage(product: dict[str, Any]) -> dict[str, Any] | None:
    """Verdict metrics plus the evidence-completeness score, when known."""
    metrics = dict(product.get("metrics") or {})
    completeness = (product.get("evidence_completeness") or {}).get("score")
    if completeness is not None:
        metrics["evidence_completeness"] = completeness
    return metrics or None


async def _process_url(
    url: str,
    budget: float | None,
    semaphore: asyncio.Semaphore,
    requirements: str | None = None,
    budget_currency: str | None = None,
    budget_currency_is_explicit: bool = False,
) -> dict[str, Any]:
    """
    Run the full pipeline for one URL without ever raising.

    Returns the merged product + verdict dictionary on success, or an error
    dictionary (``url``, ``status``, ``error``) on failure.
    """
    start_time = time.perf_counter()
    try:
        async with semaphore:
            product = await extract_product_data(url)

        if not isinstance(product, dict) or product.get("status") != "success":
            return _build_error(url, product)

        # Optional AI evidence step. It only fills gaps and supplies validated
        # requirement assessments; the engines below still decide.
        provider = get_provider()
        enrichment = None
        if provider is not None:
            enrichment = await enrich_product(product, requirements, provider=provider)
            product = enrichment.product

        analysis = analyze_product(
            title=product.get("title"),
            description=product.get("description"),
            price=product.get("price"),
            rating=product.get("rating"),
            requirements=requirements,
            price_currency=product.get("price_currency"),
            requirement_override=enrichment.requirements if enrichment else None,
            specifications=specifications_with_conflicts(product),
        )
        _add_closest_text(analysis, product)
        effective_budget = budget
        budget_status = (
            "not_provided"
            if budget is None
            else "applied"
            if budget_currency_is_explicit
            else "legacy_numeric"
        )
        if budget is not None and budget_currency_is_explicit:
            if (
                not currencies_match(budget_currency, product.get("price_currency"))
                or to_positive_float(product.get("price")) is None
            ):
                effective_budget = None
                budget_status = "unverified"
        verdict = compute_verdict(
            price=product.get("price"),
            rating=product.get("rating"),
            budget=effective_budget,
            review_count=product.get("review_count"),
            requirement_summary=analysis.get("requirement_summary"),
            availability=product.get("availability"),
        )
        if verdict["decision_gates"]:
            # Kept in the saved explanation, so history shows it too.
            analysis["explanation"] = " ".join(
                [analysis["explanation"], "The verdict is limited:",
                 *(gate["reason"] for gate in verdict["decision_gates"])]
            )

        result = _merge_product_and_verdict(product, verdict)
        result["budget_status"] = budget_status
        result["analysis"] = analysis
        result["sources_analyzed"] = 1
        result["category"] = _classify_category(product.get("title"), product.get("description"))
        result["score_breakdown"] = _build_score_breakdown(verdict)
        result["evidence_completeness"] = compute_evidence_completeness(product)
        result["decision_confidence"] = decision_confidence(product, analysis)
        result["checks_before_buying"] = checks_before_buying(product, analysis)
        result["scenarios"] = verdict_scenarios(product, analysis, verdict, effective_budget)
        result["evidence"] = _build_evidence_response(result)
        if enrichment is not None:
            result["ai_evidence"] = enrichment.summary
            if enrichment.record is not None and get_settings().ai_explanations_enabled:
                result["ai_explanation"] = await explain_decision(
                    record=enrichment.record, product=result, provider=provider
                )
        result["processing_time_ms"] = int((time.perf_counter() - start_time) * 1000)
        result["price_history"] = {
            "history": (
                [{
                    "price": product["price"],
                    "price_raw": product.get("price_raw"),
                    "price_currency": product.get("price_currency"),
                    "captured_at": None,
                }]
                if product.get("price") is not None
                else []
            ),
            "lowest_seen": product.get("price"),
            "highest_seen": product.get("price"),
            "common_currency": product.get("price_currency"),
        }
        return result
    except Exception:  # noqa: BLE001 - one bad URL must not fail the request
        logger.exception("Unexpected failure while analyzing %s", safe_url_for_logs(url))
        # Never return internal exception text to clients.
        return {
            "url": url,
            "status": "error",
            "error": "An unexpected error occurred while analyzing this product.",
        }


def _add_closest_text(analysis: dict[str, Any], product: dict[str, Any]) -> None:
    """Point unverified requirements at the nearest passage on the page.

    ``closest_text`` is for the buyer to judge. It is not evidence and is read
    by no engine.
    """
    unverified = [item for item in analysis.get("requirement_assessments") or [] if item.get("status") == "unknown"]
    if not unverified:
        return
    passages = page_passages(
        product.get("cleaned_content"), product.get("specifications"), product.get("description")
    )
    for item in unverified:
        passage = closest_passage(str(item.get("requirement") or ""), passages)
        if passage:
            item["closest_text"] = passage


def _build_error(url: str, product: Any) -> dict[str, Any]:
    """Build the error entry for a failed extraction."""
    message = "Product extraction failed."
    if isinstance(product, dict):
        message = str(product.get("error") or message)
    return {"url": url, "status": "error", "error": message}


_BREAKDOWN_LABELS = {
    "value": ("value_score", "Value contribution", WEIGHT_VALUE),
    "rating": ("rating_score", "Rating contribution", WEIGHT_RATING),
    "confidence": ("confidence_score", "Confidence contribution", WEIGHT_CONFIDENCE),
}


def _build_score_breakdown(verdict: dict[str, Any]) -> dict[str, float]:
    """
    Return each known metric's weighted contribution to the overall score.

    Uses the verdict engine's effective (renormalized) contributions. A metric
    whose input is unknown is omitted rather than reported as a zero or an
    invented score.
    """
    metrics = verdict.get("metrics") or {}
    contributions = verdict.get("contributions")
    breakdown: dict[str, float] = {}
    for key, (metric_key, label, weight) in _BREAKDOWN_LABELS.items():
        score = metrics.get(metric_key)
        if score is None:
            continue
        if isinstance(contributions, dict) and key in contributions:
            breakdown[label] = float(contributions[key])
        else:
            breakdown[label] = round(float(score) * weight, 2)
    return breakdown


def _build_evidence_response(product: dict[str, Any]) -> list[dict[str, Any]]:
    """Link generated pros and cons to the product page they were derived from."""
    analysis = product.get("analysis") or {}
    evidence = [
        EvidenceResponse(
            title=product.get("title") or product["url"],
            url=product["url"],
            source=source,
            score=float(product.get("overall_score", 0)),
            snippet=snippet,
            quality_score=_evidence_quality(product),
        ).model_dump()
        for source, key in (("Strength", "pros"), ("Concern", "cons"))
        for snippet in analysis.get(key, [])
    ]
    return evidence


def _evidence_quality(product: dict[str, Any]) -> float:
    """
    Listing data completeness (0-100) for the product a snippet came from.

    This measures how much product data was extracted; it is not a judgement
    of whether the snippet is true or favourable.
    """
    completeness = product.get("evidence_completeness") or compute_evidence_completeness(product)
    return round(float(completeness["score"]) * 100, 1)


def _merge_product_and_verdict(
    product: dict[str, Any],
    verdict: dict[str, Any],
) -> dict[str, Any]:
    """Combine extracted product fields with the verdict engine output."""
    merged = {
        key: value
        for key, value in product.items()
        if key not in _EXCLUDED_PRODUCT_FIELDS
    }
    # Compatible with overall_score or final_score key
    merged["overall_score"] = verdict.get("overall_score", verdict.get("final_score", 0.0))
    merged["verdict"] = verdict.get("verdict", "UNKNOWN")
    merged["metrics"] = verdict.get("metrics", {})
    merged["missing_inputs"] = list(verdict.get("missing_inputs") or [])
    merged["decision_gates"] = list(verdict.get("decision_gates") or [])
    merged["score_before_gates"] = verdict.get("score_before_gates")
    return merged