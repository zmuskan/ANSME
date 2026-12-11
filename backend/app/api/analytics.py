"""
Analytics API routes.

Every route requires authentication. The summary is scoped to the caller's
own analyses; the comparison only uses the two products in the request body
and never reads stored data.

Removed in ANSME 2.0 foundation (unused by the frontend, unauthenticated):
``/analytics/review-analysis`` (substring "sentiment"), ``/analytics/explain``
and ``/analytics/retrieve`` (keyword-overlap retrieval). Review retrieval and
explanation will be reintroduced on top of structured evidence.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.ai.evidence_transport import sanitize_ai_evidence
from app.auth import get_current_user_id
from app.core.rate_limit import limiters
from app.db.database import get_db
from app.repositories.analysis_repository import AnalysisRepository
from app.schemas.analyze import CompareRequest
from app.services.comparison_engine import compare_products

router = APIRouter(prefix="/analytics", tags=["Analytics"])


@router.get("")
def analytics_summary(
    days: int | None = Query(default=None, ge=1, le=3650),
    db: Session = Depends(get_db),
    user_id: UUID = Depends(get_current_user_id),
) -> dict[str, Any]:
    """Return the caller's aggregated analytics, optionally for recent days.

    A sync route: FastAPI runs it in the threadpool, so the synchronous
    database queries do not block the event loop.
    """
    return AnalysisRepository.get_analytics(db, user_id=user_id, days=days)


@router.post("/compare")
def compare(
    request: CompareRequest,
    user_id: UUID = Depends(get_current_user_id),
) -> dict[str, Any]:
    """Compare two analyzed products with the multi-factor comparison engine.

    The response also carries ``ai_evidence`` for ``product_a`` and
    ``product_b`` (see ``app.ai.evidence_transport``).
    """
    limiters.compare_requests.hit(str(user_id))
    context = request.context.model_dump(exclude_none=True) if request.context else None
    ai_fields = {"ai_evidence", "ai_explanation"}
    result = compare_products(
        request.product_a.model_dump(exclude_none=True, exclude=ai_fields),
        request.product_b.model_dump(exclude_none=True, exclude=ai_fields),
        context,
    )
    # Additive: each product's AI evidence from /analyze, schema-checked and
    # bounded (never echoed as sent); None when absent or malformed.
    result["ai_evidence"] = {
        key: sanitize_ai_evidence(product.ai_evidence, product.ai_explanation)
        for key, product in (("product_a", request.product_a), ("product_b", request.product_b))
    }
    return result
