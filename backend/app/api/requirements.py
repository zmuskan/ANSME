"""
Requirement preview route.

Shows how a request will be read before any page is fetched, so a buyer can
fix a misread item ("ideally" applying to too much, a vague word) first. It
uses the same parser as ``/analyze``, stores nothing and fetches nothing.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

from app.auth import get_current_user_id
from app.core.config import get_settings
from app.core.rate_limit import limiters
from app.services.requirement_language import parse_request

router = APIRouter(prefix="/requirements", tags=["Requirements"])

#: Kinds that a single listing can never settle.
_NOT_CHECKABLE = {"conditional", "comparative", "unspecified"}


class RequirementPreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    requirements: str = Field(max_length=get_settings().max_requirements_length)


@router.post("/preview")
def preview_requirements(
    request: RequirementPreviewRequest,
    user_id: UUID = Depends(get_current_user_id),
) -> dict[str, Any]:
    """The separate requirements the parser finds, in order."""
    limiters.preview_requests.hit(str(user_id))
    return {
        "requirements": [
            {
                "label": item.label,
                "kind": item.kind,
                "priority": "preferred" if item.preferred else "required",
                "avoid": item.avoid,
                "checkable": item.kind not in _NOT_CHECKABLE and item.note is None,
                "note": item.note,
            }
            for item in parse_request(request.requirements)
        ]
    }
