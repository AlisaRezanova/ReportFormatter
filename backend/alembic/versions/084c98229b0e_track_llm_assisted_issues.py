"""Track when an issue depends on LLM classification.

Revision ID: 084c98229b0e
Revises: 2c71b6a5d3af
"""

import sqlalchemy as sa
from alembic import op


revision = "084c98229b0e"
down_revision = "2c71b6a5d3af"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("issues", sa.Column("llm_assisted", sa.Boolean(), nullable=True))


def downgrade() -> None:
    op.drop_column("issues", "llm_assisted")
