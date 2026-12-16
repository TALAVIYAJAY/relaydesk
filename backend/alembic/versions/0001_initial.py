"""Initial schema

Revision ID: 0001_initial
Revises:
Create Date: 2026-12-16
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("role", sa.String(20), nullable=False, server_default="agent"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("all_inboxes", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("status", sa.String(20), nullable=False, server_default="offline"),
        sa.Column("max_open_chats", sa.Integer(), nullable=False, server_default="5"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)

    op.create_table(
        "inboxes",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("website_url", sa.String(500), nullable=False),
        sa.Column("allowed_origins", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("greeting_message", sa.String(500), nullable=False),
        sa.Column("theme_color", sa.String(20), nullable=False, server_default="#2563eb"),
        sa.Column("auto_assign", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("is_enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("prechat_enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("prechat_fields", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("widget_key", sa.String(64), nullable=False),
        sa.Column("rr_cursor", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_inboxes_widget_key", "inboxes", ["widget_key"], unique=True)

    op.create_table(
        "agent_inbox_access",
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("inbox_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("inboxes.id", ondelete="CASCADE"), primary_key=True),
    )

    op.create_table(
        "conversations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("inbox_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("inboxes.id", ondelete="CASCADE"), nullable=False),
        sa.Column("assigned_agent_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("visitor_session_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("visitor_name", sa.String(120), nullable=True),
        sa.Column("visitor_email", sa.String(255), nullable=True),
        sa.Column("prechat_answers", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("status", sa.String(20), nullable=False, server_default="open"),
        sa.Column("last_seq", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("unread_staff_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("transcript_sent", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("last_staff_replier_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_conv_visitor_session_id", "conversations", ["visitor_session_id"])
    op.create_index("ix_conv_inbox_status_created", "conversations", ["inbox_id", "status", "created_at"])
    op.create_index("ix_conv_agent_status", "conversations", ["assigned_agent_id", "status"])

    op.create_table(
        "messages",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("conversation_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("sender_type", sa.String(20), nullable=False),
        sa.Column("sender_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("sender_name", sa.String(120), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("client_msg_id", sa.String(64), nullable=True),
        sa.Column("event_type", sa.String(40), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("conversation_id", "seq", name="uq_msg_conv_seq"),
    )
    op.create_index(
        "uq_msg_conv_client_id",
        "messages",
        ["conversation_id", "client_msg_id"],
        unique=True,
        postgresql_where=sa.text("client_msg_id IS NOT NULL"),
    )
    op.create_index("ix_msg_conv_created", "messages", ["conversation_id", "created_at"])


def downgrade() -> None:
    op.drop_table("messages")
    op.drop_table("conversations")
    op.drop_table("agent_inbox_access")
    op.drop_table("inboxes")
    op.drop_table("users")
