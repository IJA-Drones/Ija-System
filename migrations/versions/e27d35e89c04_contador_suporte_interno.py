"""Conta atualizações não lidas de cada chamado."""

from alembic import op
import sqlalchemy as sa


revision = 'e27d35e89c04'
down_revision = '8c38b5f9a062'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        'chamados_internos',
        sa.Column('atualizacoes_nao_lidas', sa.Integer(), nullable=False, server_default='0'),
    )
    op.execute(sa.text('UPDATE chamados_internos SET atualizacoes_nao_lidas = 1 WHERE novidade'))


def downgrade():
    op.drop_column('chamados_internos', 'atualizacoes_nao_lidas')
