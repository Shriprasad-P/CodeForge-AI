"""Store verified upstream contribution context on agent runs.

Revision ID: 0011_contribution_context
Revises: 0010_normalize_unique_indexes
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0011_contribution_context"
down_revision = "0010_normalize_unique_indexes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("agent_runs", sa.Column("contribution", JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("agent_runs", "contribution")
