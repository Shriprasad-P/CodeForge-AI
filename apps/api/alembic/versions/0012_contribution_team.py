"""Contribution team workflow and read-only monitoring.

Revision ID: 0012_contribution_team
Revises: 0011_contribution_context
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "0012_contribution_team"
down_revision = "0011_contribution_context"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("agent_runs", sa.Column("contribution_workflow", JSONB(), nullable=True))
    op.create_table(
        "contribution_watches",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("repository", sa.String(120), nullable=False),
        sa.Column("interval_hours", sa.Integer(), nullable=False),
        sa.Column("issues", JSONB(), nullable=True),
        sa.Column("last_checked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("next_check_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("claim_token", sa.String(32), nullable=True),
        sa.Column("last_error", sa.String(300), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("user_id", "repository"),
    )
    op.create_index("ix_contribution_watches_user_id", "contribution_watches", ["user_id"])
    op.create_index("ix_contribution_watches_next_check_at", "contribution_watches", ["next_check_at"])
    op.create_table(
        "contribution_tracks",
        sa.Column("id", UUID(as_uuid=True), sa.ForeignKey("agent_runs.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("repository", sa.String(120), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("github_pr_id", sa.BigInteger(), nullable=False, unique=True),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("head_sha", sa.String(64), nullable=False),
        sa.Column("last_checked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("next_check_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("claim_token", sa.String(32), nullable=True),
        sa.Column("last_error", sa.String(300), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_contribution_tracks_user_id", "contribution_tracks", ["user_id"])
    op.create_index("ix_contribution_tracks_next_check_at", "contribution_tracks", ["next_check_at"])


def downgrade() -> None:
    op.drop_table("contribution_tracks")
    op.drop_table("contribution_watches")
    op.drop_column("agent_runs", "contribution_workflow")
