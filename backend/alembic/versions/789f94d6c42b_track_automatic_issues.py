"""Track document-check issues and their locations.

Revision ID: 789f94d6c42b
Revises: f3ae71c83951
"""

import sqlalchemy as sa
from alembic import op


revision = "789f94d6c42b"
down_revision = "f3ae71c83951"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("issues", sa.Column("automatic", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("issues", sa.Column("location", sa.String(), nullable=True))


def downgrade() -> None:
    op.drop_column("issues", "location")
    op.drop_column("issues", "automatic")
