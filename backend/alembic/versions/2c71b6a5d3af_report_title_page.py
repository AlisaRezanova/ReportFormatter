"""Allow a manual cover-page choice for each report.

Revision ID: 2c71b6a5d3af
Revises: 789f94d6c42b
"""

import sqlalchemy as sa
from alembic import op


revision = "2c71b6a5d3af"
down_revision = "789f94d6c42b"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("reports", sa.Column("has_title_page", sa.Boolean(), nullable=True))


def downgrade() -> None:
    op.drop_column("reports", "has_title_page")
