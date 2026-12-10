"""Central de suporte e melhorias da Oceano Azul."""

from alembic import op
import sqlalchemy as sa

revision = "7b35c841de20"
down_revision = "24c82e5930ab"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('chamados_internos',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('solicitante_id', sa.Integer(), nullable=True),
        sa.Column('solicitante_nome', sa.String(length=100), nullable=False),
        sa.Column('solicitante_tipo', sa.String(length=20), nullable=False),
        sa.Column('titulo', sa.String(length=160), nullable=False),
        sa.Column('descricao', sa.Text(), nullable=False),
        sa.Column('categoria', sa.String(length=12), nullable=False),
        sa.Column('tela', sa.String(length=160), nullable=False),
        sa.Column('impacto', sa.String(length=16), nullable=False),
        sa.Column('status', sa.String(length=24), nullable=False),
        sa.Column('prioridade', sa.String(length=8), nullable=False),
        sa.Column('responsavel_id', sa.Integer(), nullable=True),
        sa.Column('estimativa_dias', sa.Integer(), nullable=True),
        sa.Column('previsao', sa.Date(), nullable=True),
        sa.Column('duplicado_de_id', sa.Integer(), nullable=True),
        sa.Column('vaga', sa.SmallInteger(), nullable=True),
        sa.Column('novidade', sa.Boolean(), nullable=False),
        sa.Column('versao', sa.Integer(), nullable=False),
        sa.Column('criado_em', sa.DateTime(), nullable=False),
        sa.Column('atualizado_em', sa.DateTime(), nullable=False),
        sa.Column('concluido_em', sa.DateTime(), nullable=True),
        sa.CheckConstraint("(status IN ('em_analise','em_andamento','aguardando_solicitante') AND vaga IS NOT NULL AND vaga IN (1,2)) OR (status IN ('planejada','concluido','duplicado') AND vaga IS NULL)", name='ck_chamado_interno_vaga_status'),
        sa.CheckConstraint("categoria IN ('erro','ajuste','sugestao')", name='ck_chamado_interno_categoria'),
        sa.CheckConstraint("prioridade IN ('high','medium','low')", name='ck_chamado_interno_prioridade'),
        sa.ForeignKeyConstraint(['duplicado_de_id'], ['chamados_internos.id']),
        sa.ForeignKeyConstraint(['responsavel_id'], ['usuarios.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['solicitante_id'], ['usuarios.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('solicitante_id', 'vaga', name='uq_chamado_interno_vaga')
    )
    op.create_index('ix_chamados_internos_duplicado', 'chamados_internos', ['duplicado_de_id'], unique=False)
    op.create_index('ix_chamados_internos_fila', 'chamados_internos', ['status', 'categoria', 'prioridade', 'criado_em'], unique=False)
    op.create_table('chamados_internos_eventos',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('chamado_id', sa.Integer(), nullable=False),
        sa.Column('autor_id', sa.Integer(), nullable=True),
        sa.Column('autor_nome', sa.String(length=100), nullable=False),
        sa.Column('autor_tipo', sa.String(length=20), nullable=False),
        sa.Column('tipo', sa.String(length=12), nullable=False),
        sa.Column('texto', sa.Text(), nullable=False),
        sa.Column('interno', sa.Boolean(), nullable=False),
        sa.Column('criado_em', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['autor_id'], ['usuarios.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['chamado_id'], ['chamados_internos.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_chamados_internos_eventos_historico', 'chamados_internos_eventos', ['chamado_id', 'id'], unique=False)
    op.create_table('chamados_internos_imagens',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('chamado_id', sa.Integer(), nullable=False),
        sa.Column('posicao', sa.SmallInteger(), nullable=False),
        sa.Column('nome', sa.String(length=180), nullable=False),
        sa.Column('mimetype', sa.String(length=40), nullable=False),
        sa.Column('dados', sa.LargeBinary(), nullable=False),
        sa.CheckConstraint('posicao IN (1,2)', name='ck_chamado_interno_imagem_posicao'),
        sa.ForeignKeyConstraint(['chamado_id'], ['chamados_internos.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('chamado_id', 'posicao', name='uq_chamado_interno_imagem_posicao')
    )


def downgrade():
    op.drop_table('chamados_internos_imagens')
    op.drop_index('ix_chamados_internos_eventos_historico', table_name='chamados_internos_eventos')
    op.drop_table('chamados_internos_eventos')
    op.drop_index('ix_chamados_internos_fila', table_name='chamados_internos')
    op.drop_index('ix_chamados_internos_duplicado', table_name='chamados_internos')
    op.drop_table('chamados_internos')
