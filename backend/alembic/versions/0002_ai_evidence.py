"""Add analyses.ai_evidence (nullable JSON) for validated AI evidence.

Additive and idempotent: the column is added only if missing, is nullable,
and existing rows keep NULL, which means "no AI evidence" everywhere in the
code. Downgrade drops only this column and only if present; no other data is
touched.

Revision ID: 0002_ai_evidence
Revises: 0001_baseline
Create Date: 2026-12-10
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_ai_evidence"
down_revision: str | None = "0001_baseline"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _has_column(table: str, column: str) -> bool:
    inspector = sa.inspect(op.get_bind())
    return column in {c["name"] for c in inspector.get_columns(table)}


def upgrade() -> None:
    if not _has_column("analyses", "ai_evidence"):
        with op.batch_alter_table("analyses") as batch:
            batch.add_column(sa.Column("ai_evidence", sa.JSON, nullable=True))


def downgrade() -> None:
    if _has_column("analyses", "ai_evidence"):
        with op.batch_alter_table("analyses") as batch:
            batch.drop_column("ai_evidence")
