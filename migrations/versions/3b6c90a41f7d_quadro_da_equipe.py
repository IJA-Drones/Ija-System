"""Quadro da equipe no suporte interno."""

from alembic import op
import sqlalchemy as sa


revision = '3b6c90a41f7d'
down_revision = '0ffcf0e7c7f4'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'tarefas_equipe',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('chamado_id', sa.Integer(), sa.ForeignKey('chamados_internos.id', ondelete='SET NULL')),
        sa.Column('criado_por_id', sa.Integer(), sa.ForeignKey('usuarios.id', ondelete='SET NULL')),
        sa.Column('responsavel_id', sa.Integer(), sa.ForeignKey('usuarios.id', ondelete='SET NULL')),
        sa.Column('revisado_por_id', sa.Integer(), sa.ForeignKey('usuarios.id', ondelete='SET NULL')),
        sa.Column('titulo', sa.String(160), nullable=False),
        sa.Column('descricao', sa.Text(), nullable=False),
        sa.Column('criterios', sa.Text(), nullable=False),
        sa.Column('entrega', sa.Text(), nullable=False),
        sa.Column('link_pr', sa.String(2048), nullable=False),
        sa.Column('status', sa.String(16), nullable=False),
        sa.Column('prioridade', sa.String(8), nullable=False),
        sa.Column('versao', sa.Integer(), nullable=False),
        sa.Column('criado_em', sa.DateTime(), nullable=False),
        sa.Column('atualizado_em', sa.DateTime(), nullable=False),
        sa.Column('revisado_em', sa.DateTime()),
        sa.UniqueConstraint('chamado_id', name='uq_tarefas_equipe_chamado'),
        sa.CheckConstraint("status IN ('a_fazer','em_andamento','em_revisao','concluido')", name='ck_tarefas_equipe_status'),
        sa.CheckConstraint("prioridade IN ('high','medium','low')", name='ck_tarefas_equipe_prioridade'),
    )
    op.create_index('ix_tarefas_equipe_responsavel', 'tarefas_equipe', ['responsavel_id'])


def downgrade():
    op.drop_table('tarefas_equipe')
