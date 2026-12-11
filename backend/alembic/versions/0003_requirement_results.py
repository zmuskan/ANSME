"""Add analyses.requirement_results (nullable JSON): per-requirement results.

Holds ``{"summary": ..., "assessments": [...]}`` as ``/analyze`` returned
them: each requirement's status (met / not_met / unknown / contradicted),
method, sources and short evidence excerpts. Additive and idempotent: added
only if missing, nullable, and existing rows keep NULL, which the history API
and the frontend read as "no per-requirement detail stored" (they fall back
to ``requirement_match``). Downgrade drops only this column, only if present.

Revision ID: 0003_requirement_results
Revises: 0002_ai_evidence
Create Date: 2026-12-11
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_requirement_results"
down_revision: str | None = "0002_ai_evidence"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _has_column(table: str, column: str) -> bool:
    inspector = sa.inspect(op.get_bind())
    return column in {c["name"] for c in inspector.get_columns(table)}


def upgrade() -> None:
    if not _has_column("analyses", "requirement_results"):
        with op.batch_alter_table("analyses") as batch:
            batch.add_column(sa.Column("requirement_results", sa.JSON, nullable=True))


def downgrade() -> None:
    if _has_column("analyses", "requirement_results"):
        with op.batch_alter_table("analyses") as batch:
            batch.drop_column("requirement_results")
