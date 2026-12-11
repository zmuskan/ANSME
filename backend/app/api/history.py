"""
History API routes.

Provides read access to previously saved analyses.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.auth import get_current_user_id
from app.db.database import get_db
from app.repositories.analysis_repository import AnalysisRepository
from app.repositories.evidence_repository import EvidenceRepository
from app.repositories.price_history_repository import PriceHistoryRepository
from app.services.analysis_engine import REVIEW_SENTIMENT_NOT_AVAILABLE
from app.services.evidence_completeness import compute_evidence_completeness

router = APIRouter(prefix="/history", tags=["History"])


def _completeness(analysis) -> dict:
    return compute_evidence_completeness(
        {
            "title": analysis.title,
            "price": analysis.price,
            "price_currency": analysis.price_currency,
            "rating": analysis.rating,
            "review_count": analysis.review_count,
            "description": analysis.description,
            "brand": analysis.brand,
            "image_url": analysis.image_url,
        }
    )


@router.get("")
def list_history(
    limit: int = Query(default=100, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    user_id: UUID = Depends(get_current_user_id),
):
    """
    Return recent analyses ordered newest first.
    """

    analyses = AnalysisRepository.list_analyses(
        db=db,
        user_id=user_id,
        limit=limit,
        offset=offset,
    )

    return [
        {
            "id": analysis.id,
            "url": analysis.url,
            "title": analysis.title,
            "brand": analysis.brand,
            "price": analysis.price,
            "price_raw": analysis.price_raw,
            "price_currency": analysis.price_currency,
            "rating": analysis.rating,
            "overall_score": analysis.overall_score,
            "verdict": analysis.verdict,
            "category": analysis.category,
            "review_count": analysis.review_count,
            "review_sentiment": dict(REVIEW_SENTIMENT_NOT_AVAILABLE),
            "requirement_match": analysis.requirement_match,
            "pros": analysis.pros,
            "cons": analysis.cons,
            "risk_flags": analysis.risk_flags,
            "explanation": analysis.explanation,
            "created_at": analysis.created_at,
        }
        for analysis in analyses
    ]


@router.get("/{analysis_id}")
def get_history_item(
    analysis_id: int,
    db: Session = Depends(get_db),
    user_id: UUID = Depends(get_current_user_id),
):
    """
    Return a single analysis by id.
    """

    analysis = AnalysisRepository.get_analysis(
        db=db,
        analysis_id=analysis_id,
        user_id=user_id,
    )

    if analysis is None:
        raise HTTPException(
            status_code=404,
            detail="Analysis not found",
        )

    evidence = EvidenceRepository.get_by_analysis(db, analysis_id)
    similar = AnalysisRepository.find_similar(db, analysis, user_id)
    price_history = PriceHistoryRepository.for_analysis(db, analysis)

    return {
        "id": analysis.id,
        "url": analysis.url,
        "title": analysis.title,
        "brand": analysis.brand,
        "price": analysis.price,
        "price_raw": analysis.price_raw,
        "price_currency": analysis.price_currency,
        "rating": analysis.rating,
        "image_url": analysis.image_url,
        "description": analysis.description,
        "overall_score": analysis.overall_score,
        "verdict": analysis.verdict,
        "review_sentiment": dict(REVIEW_SENTIMENT_NOT_AVAILABLE),
        "requirement_match": analysis.requirement_match,
        "pros": analysis.pros,
        "cons": analysis.cons,
        "risk_flags": analysis.risk_flags,
        "explanation": analysis.explanation,
        "metrics": analysis.metrics or {},
        "evidence_completeness": _completeness(analysis),
        # NULL for deterministic-only and all pre-AI analyses.
        "ai_evidence": analysis.ai_evidence,
        # NULL when no requirements were given and for analyses saved before
        # per-requirement results were stored (requirement_match still holds
        # the score those rows were given at the time).
        "requirement_results": analysis.requirement_results,
        "score_breakdown": analysis.score_breakdown or {},
        "processing_time_ms": analysis.processing_time_ms,
        "sources_analyzed": analysis.sources_analyzed,
        "evidence": [
            {
                "title": analysis.title or analysis.url,
                "url": analysis.url,
                "source": "Strength" if str(item.source_type) == "pro" else "Concern",
                "score": analysis.overall_score,
                "snippet": item.evidence_text,
                "quality_score": item.quality_score,
            }
            for item in evidence
        ],
        "review_count": analysis.review_count,
        "category": analysis.category,
        "price_history": price_history,
        "similar_products": [
            {
                "id": item.id,
                "title": item.title,
                "url": item.url,
                "price": item.price,
                "overall_score": item.overall_score,
                "verdict": item.verdict,
            }
            for item in similar
        ],
        "created_at": analysis.created_at,
    }


@router.delete("/{analysis_id}")
def delete_history_item(
    analysis_id: int,
    db: Session = Depends(get_db),
    user_id: UUID = Depends(get_current_user_id),
):
    """Delete a saved analysis by id."""
    deleted = AnalysisRepository.delete_analysis(
        db=db,
        analysis_id=analysis_id,
        user_id=user_id,
    )
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Analysis not found",
        )
    return {
        "status": "success",
        "message": f"Analysis {analysis_id} deleted successfully",
    }