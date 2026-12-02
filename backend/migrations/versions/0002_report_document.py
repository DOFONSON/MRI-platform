"""Structured reports and author details."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    for column in ("document", "author"):
        op.add_column("psychologist_reports", sa.Column(
            column, sa.JSON().with_variant(postgresql.JSONB(), "postgresql"), nullable=True,
        ))


def downgrade():
    with op.batch_alter_table("psychologist_reports") as batch:
        batch.drop_column("author")
        batch.drop_column("document")
