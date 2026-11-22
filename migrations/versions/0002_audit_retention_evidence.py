"""Add audit_events, retention_items, review_evidence tables.

Revision ID: 0002_audit_retention
Revises: f689916bccbf
Create Date: 2026-11-22 20:15:00
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "0002_audit_retention"
down_revision: Union[str, Sequence[str], None] = "f689916bccbf"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    existing = set(sa.inspect(bind).get_table_names())
    if "verification_sessions" not in existing:
        op.create_table(
            "verification_sessions",
            sa.Column("verification_session_id", sa.String(36), primary_key=True),
            sa.Column("idempotency_key", sa.String(255), nullable=False, unique=True),
            sa.Column("reference_image_ref", sa.String(512), nullable=False),
            sa.Column("consent_or_legal_basis_ref", sa.String(512), nullable=False),
            sa.Column("correlation_ref", sa.String(512), nullable=True),
            sa.Column("client_context", sa.Text(), nullable=True),
            sa.Column("status", sa.String(50), nullable=False),
            sa.Column("result", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
            sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("trace_id", sa.String(36), nullable=False),
            sa.Column("review_id", sa.String(36), nullable=True),
        )
        op.create_index("ix_verification_sessions_idempotency_key", "verification_sessions", ["idempotency_key"], unique=True)
    if "audit_events" not in existing:
        op.create_table(
            "audit_events",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("actor", sa.String(128), nullable=False),
            sa.Column("action", sa.String(128), nullable=False),
            sa.Column("resource", sa.String(256), nullable=False),
            sa.Column("result", sa.String(64), nullable=False),
            sa.Column("timestamp", sa.String(64), nullable=False),
            sa.Column("trace_id", sa.String(64), nullable=False),
            sa.Column("detail_json", sa.Text(), nullable=False),
            sa.Column("prev_hash", sa.String(64), nullable=False),
            sa.Column("event_hash", sa.String(64), nullable=False),
        )
        op.create_index("ix_audit_events_action", "audit_events", ["action"])
    if "retention_items" not in existing:
        op.create_table(
            "retention_items",
            sa.Column("item_id", sa.String(36), primary_key=True),
            sa.Column("retention_class", sa.String(32), nullable=False),
            sa.Column("session_id", sa.String(36), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.create_index("ix_retention_items_retention_class", "retention_items", ["retention_class"])
        op.create_index("ix_retention_items_session_id", "retention_items", ["session_id"])
    if "review_evidence" not in existing:
        op.create_table(
            "review_evidence",
            sa.Column("session_id", sa.String(36), primary_key=True),
            sa.Column("reference_preview_b64", sa.Text(), nullable=True),
            sa.Column("video_preview_b64", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.create_index("ix_review_evidence_expires_at", "review_evidence", ["expires_at"])


def downgrade() -> None:
    op.drop_table("review_evidence")
    op.drop_table("retention_items")
    op.drop_table("audit_events")
