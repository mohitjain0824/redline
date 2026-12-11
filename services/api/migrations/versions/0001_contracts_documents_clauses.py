"""contracts, documents and clauses

Revision ID: 0001
Revises:
Create Date: 2026-12-13
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSONType = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "contracts",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("filename", sa.String(255), nullable=False),
        sa.Column("content_type", sa.String(120), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("storage_path", sa.String(500), nullable=False),
        sa.Column("doc_type", sa.String(20), nullable=True),
        sa.Column(
            "status",
            sa.Enum(
                "uploaded",
                "ingesting",
                "extracting",
                "ready",
                "failed",
                name="contract_status",
                native_enum=False,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("uploaded_by", sa.String(120), nullable=False),
        sa.Column("key_fields", JSONType, nullable=True),
        sa.Column("extraction_model", sa.String(120), nullable=True),
        sa.Column("extraction_prompt_versions", JSONType, nullable=True),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
    )
    op.create_index("ix_contracts_sha256", "contracts", ["sha256"])

    op.create_table(
        "documents",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "contract_id",
            sa.Uuid(),
            sa.ForeignKey("contracts.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column("page_count", sa.Integer(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("normalised", JSONType, nullable=False),
        sa.Column("hidden_text_flags", JSONType, nullable=False),
        sa.Column("parser", sa.String(120), nullable=False),
        sa.Column("seconds_per_page", sa.Float(), nullable=True),
        sa.Column("created_at", TS, nullable=False),
    )

    op.create_table(
        "clauses",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "contract_id",
            sa.Uuid(),
            sa.ForeignKey("contracts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("heading", sa.String(500), nullable=True),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("page", sa.Integer(), nullable=True),
        sa.Column("char_start", sa.Integer(), nullable=True),
        sa.Column("char_end", sa.Integer(), nullable=True),
        sa.Column("clause_type", sa.String(60), nullable=True),
        sa.Column("model", sa.String(120), nullable=True),
        sa.Column("prompt_version", sa.String(60), nullable=True),
        sa.Column("created_at", TS, nullable=False),
    )
    op.create_index("ix_clauses_contract_id", "clauses", ["contract_id"])


def downgrade() -> None:
    op.drop_index("ix_clauses_contract_id", table_name="clauses")
    op.drop_table("clauses")
    op.drop_table("documents")
    op.drop_index("ix_contracts_sha256", table_name="contracts")
    op.drop_table("contracts")
