"""Baseline schema (adopts databases built by create_all + migrations/001-006).

This revision is deliberately idempotent and additive:

* tables that do not exist are created;
* columns that a legacy database is missing are added (the same columns the
  hand-run SQL files ``migrations/001``-``006`` add);
* indexes that are missing are created;
* nothing is ever dropped, renamed or rewritten, so existing rows are kept.

It is therefore safe on (a) an empty database, (b) a database created by the
old ``Base.metadata.create_all`` startup hook, and (c) a database that was
upgraded by any prefix of the SQL files. Downgrade is intentionally a no-op:
removing the baseline would destroy user data.

Revision ID: 0001_baseline
Revises:
Create Date: 2026-12-10
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001_baseline"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _analyses_columns() -> list[sa.Column]:
    return [
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("url", sa.Text, nullable=False),
        sa.Column("title", sa.Text, nullable=True),
        sa.Column("brand", sa.Text, nullable=True),
        sa.Column("price", sa.Float, nullable=True),
        sa.Column("price_raw", sa.Text, nullable=True),
        sa.Column("price_currency", sa.String(16), nullable=True),
        sa.Column("rating", sa.Float, nullable=True),
        sa.Column("image_url", sa.Text, nullable=True),
        sa.Column("description", sa.Text, nullable=True),
        sa.Column("overall_score", sa.Float, nullable=False),
        sa.Column("verdict", sa.String(50), nullable=False),
        sa.Column("sentiment_score", sa.Float, nullable=True),
        sa.Column("requirement_match", sa.Float, nullable=True),
        sa.Column("pros", sa.JSON, nullable=True),
        sa.Column("cons", sa.JSON, nullable=True),
        sa.Column("risk_flags", sa.JSON, nullable=True),
        sa.Column("explanation", sa.Text, nullable=True),
        sa.Column("metrics", sa.JSON, nullable=True),
        sa.Column("score_breakdown", sa.JSON, nullable=True),
        sa.Column("processing_time_ms", sa.Integer, nullable=True),
        sa.Column("sources_analyzed", sa.Integer, nullable=False, server_default="1"),
        sa.Column("review_count", sa.Integer, nullable=True),
        sa.Column("category", sa.String(50), nullable=False, server_default="Other"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    ]


def _evidence_columns() -> list[sa.Column]:
    return [
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "analysis_id",
            sa.Integer,
            sa.ForeignKey("analyses.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("source_type", sa.String(50), nullable=False),
        sa.Column("evidence_text", sa.Text, nullable=False),
        sa.Column("quality_score", sa.Float, nullable=False, server_default="0"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now()
        ),
    ]


def _price_history_columns() -> list[sa.Column]:
    return [
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column(
            "analysis_id",
            sa.Integer,
            sa.ForeignKey("analyses.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("price", sa.Float, nullable=False),
        sa.Column("price_raw", sa.Text, nullable=True),
        sa.Column("price_currency", sa.String(16), nullable=True),
        sa.Column(
            "captured_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    ]


def _user_preferences_columns() -> list[sa.Column]:
    return [
        sa.Column("user_id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column(
            "share_to_leaderboard",
            sa.Boolean,
            nullable=False,
            server_default=sa.false(),
        ),
    ]


_TABLES = {
    "analyses": _analyses_columns,
    "evidence": _evidence_columns,
    "price_history": _price_history_columns,
    "user_preferences": _user_preferences_columns,
}

_INDEXES = {
    "analyses": [("ix_analyses_user_id", ["user_id"])],
    "evidence": [
        ("ix_evidence_id", ["id"]),
        ("ix_evidence_analysis_id", ["analysis_id"]),
    ],
    "price_history": [("ix_price_history_analysis_id", ["analysis_id"])],
}


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    for table_name, columns_factory in _TABLES.items():
        columns = columns_factory()
        if table_name not in existing_tables:
            op.create_table(table_name, *columns)
            continue

        present = {column["name"] for column in inspector.get_columns(table_name)}
        missing = [column for column in columns if column.name not in present]
        if missing:
            with op.batch_alter_table(table_name) as batch:
                for column in missing:
                    # Foreign keys/primary keys only exist on columns that are
                    # part of the original tables, so plain copies suffice.
                    batch.add_column(
                        sa.Column(
                            column.name,
                            column.type,
                            nullable=True if column.server_default is None else column.nullable,
                            server_default=column.server_default.arg
                            if column.server_default is not None
                            else None,
                        )
                    )

    inspector = sa.inspect(bind)
    for table_name, indexes in _INDEXES.items():
        present = {index["name"] for index in inspector.get_indexes(table_name)}
        for index_name, columns in indexes:
            if index_name not in present:
                op.create_index(index_name, table_name, columns)


def downgrade() -> None:
    # Intentionally irreversible: dropping the baseline would delete user data.
    pass
