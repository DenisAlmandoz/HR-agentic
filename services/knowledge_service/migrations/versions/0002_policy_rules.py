"""add policy rules

Revision ID: 0002_policy_rules
Revises: 3d71238e73bb
Create Date: 2026-11-26 00:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_policy_rules"
down_revision: str | None = "3d71238e73bb"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "policy_rules",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("policy_id", sa.Uuid(), nullable=False),
        sa.Column("source_chunk_id", sa.Uuid(), nullable=True),
        sa.Column("rule_type", sa.String(length=80), nullable=False),
        sa.Column("subject", sa.String(length=120), nullable=False),
        sa.Column("value", sa.Float(), nullable=False),
        sa.Column("unit", sa.String(length=40), nullable=False),
        sa.Column("comparison", sa.String(length=40), nullable=False),
        sa.Column("period", sa.String(length=40), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("source_excerpt", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("(CURRENT_TIMESTAMP)"), nullable=False),
        sa.ForeignKeyConstraint(["policy_id"], ["hr_policies.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["source_chunk_id"], ["policy_chunks.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_policy_rules_policy_id"), "policy_rules", ["policy_id"], unique=False)
    op.create_index(op.f("ix_policy_rules_rule_type"), "policy_rules", ["rule_type"], unique=False)
    op.create_index(op.f("ix_policy_rules_subject"), "policy_rules", ["subject"], unique=False)
    op.create_index(op.f("ix_policy_rules_source_chunk_id"), "policy_rules", ["source_chunk_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_policy_rules_source_chunk_id"), table_name="policy_rules")
    op.drop_index(op.f("ix_policy_rules_subject"), table_name="policy_rules")
    op.drop_index(op.f("ix_policy_rules_rule_type"), table_name="policy_rules")
    op.drop_index(op.f("ix_policy_rules_policy_id"), table_name="policy_rules")
    op.drop_table("policy_rules")
