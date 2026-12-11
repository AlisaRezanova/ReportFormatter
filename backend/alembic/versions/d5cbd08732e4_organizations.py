"""Organizations and immutable published rule versions."""
import sqlalchemy as sa
from alembic import op

revision = 'd5cbd08732e4'
down_revision = 'b863cda248fc'


def upgrade():
    op.create_table('organizations', sa.Column('id', sa.Integer, primary_key=True),
                    sa.Column('name', sa.String, nullable=False, unique=True))
    for table in ('users', 'rules'):
        op.add_column(table, sa.Column('organization_id', sa.Integer, sa.ForeignKey('organizations.id')))
        op.create_index(f'ix_{table}_organization_id', table, ['organization_id'])
    op.add_column('users', sa.Column('organization_admin', sa.Boolean, nullable=False, server_default='false'))
    op.create_check_constraint('ck_membership', 'users', 'NOT organization_admin OR organization_id IS NOT NULL')
    op.add_column('rules', sa.Column('source_rule_id', sa.Integer, sa.ForeignKey('rules.id', ondelete='SET NULL')))
    op.add_column('rules', sa.Column('archived', sa.Boolean, nullable=False, server_default='false'))
    op.create_index('uq_publication', 'rules', ['organization_id', 'source_rule_id'],
                    unique=True, postgresql_where=sa.text('NOT archived'))


def downgrade():
    if op.get_bind().scalar(sa.text('SELECT EXISTS(SELECT 1 FROM organizations)')):
        raise RuntimeError('Cannot discard organizations or expose their private rules')
    op.drop_index('uq_publication', table_name='rules')
    op.drop_column('rules', 'archived')
    op.drop_column('rules', 'source_rule_id')
    op.drop_constraint('ck_membership', 'users')
    op.drop_column('users', 'organization_admin')
    for table in ('users', 'rules'):
        op.drop_column(table, 'organization_id')
    op.drop_table('organizations')
