"""Adiciona PDFs de conclusão ao suporte interno."""

from alembic import op
import sqlalchemy as sa

revision = '851d6edfac4a'
down_revision = 'd9a2ef71c863'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'chamados_internos_relatorios',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('chamado_id', sa.Integer(), sa.ForeignKey('chamados_internos.id', ondelete='CASCADE'), nullable=False),
        sa.Column('nome', sa.String(180), nullable=False),
        sa.Column('arquivo_path', sa.String(300)),
        sa.Column('dados', sa.LargeBinary()),
        sa.CheckConstraint('(arquivo_path IS NULL) <> (dados IS NULL)', name='ck_chamado_relatorio_armazenamento'),
    )
    op.create_index('ix_chamados_internos_relatorios_chamado', 'chamados_internos_relatorios', ['chamado_id', 'id'])


def downgrade():
    op.drop_table('chamados_internos_relatorios')
