"""Remember dismissed automatic fixes until the next check."""
import sqlalchemy as sa
from alembic import op

revision = 'b863cda248fc'
down_revision = 'a27f90b8e3d1'


def upgrade():
    op.add_column('reports', sa.Column('excluded_fixes', sa.JSON()))


def downgrade():
    op.drop_column('reports', 'excluded_fixes')
