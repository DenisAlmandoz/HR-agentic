import sqlalchemy as sa
from alembic import op

revision = "0002_conversation_memory"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "conversation_sessions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("owner_key_id", sa.String(120), nullable=False),
        sa.Column("tenant", sa.String(120), nullable=False, server_default="default"),
        sa.Column("title", sa.String(200), nullable=False, server_default="New chat"),
        sa.Column("context_summary", sa.Text(), nullable=False, server_default=""),
        sa.Column("archived", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_conversation_sessions_owner_tenant",
        "conversation_sessions",
        ["owner_key_id", "tenant"],
    )

    op.create_table(
        "conversation_messages",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "session_id",
            sa.Uuid(),
            sa.ForeignKey("conversation_sessions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column(
            "role",
            sa.Enum("user", "assistant", name="message_role", native_enum=False, length=16),
            nullable=False,
        ),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("resolved_question", sa.Text(), nullable=True),
        sa.Column("entities", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("route", sa.String(32), nullable=True),
        sa.Column("citations", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("steps", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("data", sa.JSON(), nullable=True),
        sa.Column("degraded", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint("session_id", "sequence", name="uq_conversation_message_sequence"),
    )
    op.create_index(
        "ix_conversation_messages_session_sequence",
        "conversation_messages",
        ["session_id", "sequence"],
    )


def downgrade() -> None:
    op.drop_index("ix_conversation_messages_session_sequence", table_name="conversation_messages")
    op.drop_table("conversation_messages")
    op.drop_index("ix_conversation_sessions_owner_tenant", table_name="conversation_sessions")
    op.drop_table("conversation_sessions")
