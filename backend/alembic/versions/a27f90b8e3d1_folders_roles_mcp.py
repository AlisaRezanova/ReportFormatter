"""Personal folders, roles, revocable MCP credentials and formatted artifacts."""

from alembic import op
import sqlalchemy as sa

revision = 'a27f90b8e3d1'
down_revision = 'd86a4211c091'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('users', sa.Column('role', sa.String(), nullable=False, server_default='user'))
    op.create_check_constraint('ck_users_role', 'users', "role IN ('user', 'admin')")
    op.create_table('folders',
                    sa.Column('id', sa.Integer(), primary_key=True),
                    sa.Column('owner_id', sa.Integer(), sa.ForeignKey('users.id'), nullable=False),
                    sa.Column('parent_id', sa.Integer(), sa.ForeignKey('folders.id'), nullable=True),
                    sa.Column('name', sa.String(), nullable=False))
    op.create_index('ix_folders_owner_id', 'folders', ['owner_id'])
    op.create_index('ix_folders_parent_id', 'folders', ['parent_id'])
    for table in ('reports', 'rules', 'rule_drafts'):
        op.add_column(table, sa.Column('folder_id', sa.Integer(), sa.ForeignKey('folders.id'), nullable=True))
        op.create_index(f'ix_{table}_folder_id', table, ['folder_id'])
    op.add_column('reports', sa.Column('formatted_version', sa.String(), nullable=True))
    op.create_table('mcp_tokens',
                    sa.Column('id', sa.Integer(), primary_key=True),
                    sa.Column('owner_id', sa.Integer(), sa.ForeignKey('users.id'), nullable=False),
                    sa.Column('name', sa.String(), nullable=False),
                    sa.Column('token_hash', sa.String(), nullable=False, unique=True),
                    sa.Column('prefix', sa.String(), nullable=False),
                    sa.Column('created_at', sa.DateTime(), server_default=sa.func.now(), nullable=False),
                    sa.Column('expires_at', sa.DateTime(), nullable=False))
    op.create_index('ix_mcp_tokens_owner_id', 'mcp_tokens', ['owner_id'])


def downgrade():
    op.drop_index('ix_mcp_tokens_owner_id', table_name='mcp_tokens')
    op.drop_table('mcp_tokens')
    op.drop_column('reports', 'formatted_version')
    for table in ('reports', 'rules', 'rule_drafts'):
        op.drop_index(f'ix_{table}_folder_id', table_name=table)
        op.drop_constraint(f'{table}_folder_id_fkey', table, type_='foreignkey')
        op.drop_column(table, 'folder_id')
    op.drop_index('ix_folders_parent_id', table_name='folders')
    op.drop_index('ix_folders_owner_id', table_name='folders')
    op.drop_table('folders')
    op.drop_constraint('ck_users_role', 'users', type_='check')
    op.drop_column('users', 'role')
