"""Requirement provenance, review drafts and document relationships."""

from alembic import op
import sqlalchemy as sa

revision = "d86a4211c091"
down_revision = "084c98229b0e"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("rules", sa.Column("requirements", sa.JSON(), nullable=True))
    op.add_column("rules", sa.Column("checks", sa.JSON(), nullable=True))
    op.add_column("rules", sa.Column("source_name", sa.String(), nullable=True))
    op.add_column("issues", sa.Column("kind", sa.String(), nullable=False, server_default="error"))
    op.add_column("issues", sa.Column("related", sa.JSON(), nullable=True))
    op.create_table(
        "rule_drafts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("owner_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("source_name", sa.String(), nullable=False),
        sa.Column("source_kind", sa.String(), nullable=False),
        sa.Column("requirements", sa.JSON(), nullable=False),
        sa.Column("fragments", sa.JSON(), nullable=False),
        sa.Column("warnings", sa.JSON(), nullable=False),
        sa.Column("checks", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_rule_drafts_owner_id", "rule_drafts", ["owner_id"])


def downgrade():
    op.drop_index("ix_rule_drafts_owner_id", table_name="rule_drafts")
    op.drop_table("rule_drafts")
    op.drop_column("issues", "related")
    op.drop_column("issues", "kind")
    op.drop_column("rules", "source_name")
    op.drop_column("rules", "checks")
    op.drop_column("rules", "requirements")
