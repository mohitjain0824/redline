"""redlines, and per-step usage on reviews

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-15
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSONType = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.add_column("reviews", sa.Column("usage", JSONType, nullable=True))
    op.create_table(
        "redlines",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "finding_id",
            sa.Uuid(),
            sa.ForeignKey("findings.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column("rule_id", sa.String(20), nullable=True),
        sa.Column("original_text", sa.Text(), nullable=False),
        sa.Column("proposed_text", sa.Text(), nullable=True),
        sa.Column("change_summary", sa.Text(), nullable=True),
        sa.Column("diff", JSONType, nullable=False),
        sa.Column("rounds", sa.Integer(), nullable=False),
        sa.Column("verified", sa.Boolean(), nullable=False),
        sa.Column("verifier_risk_level", sa.String(20), nullable=True),
        sa.Column("verifier_notes", sa.Text(), nullable=True),
        sa.Column("attempts", JSONType, nullable=False),
        sa.Column("model", sa.String(120), nullable=True),
        sa.Column("prompt_version", sa.String(60), nullable=True),
        sa.Column("verifier_model", sa.String(120), nullable=True),
        sa.Column("verifier_prompt_version", sa.String(60), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column(
            "decision",
            sa.Enum("accepted", "edited", "rejected", name="redline_decision", native_enum=False, length=20),
            nullable=True,
        ),
        sa.Column("edited_text", sa.Text(), nullable=True),
        sa.Column("decided_by", sa.String(120), nullable=True),
        sa.Column("decided_at", TS, nullable=True),
        sa.Column("created_at", TS, nullable=False),
    )


def downgrade() -> None:
    op.drop_table("redlines")
    op.drop_column("reviews", "usage")
