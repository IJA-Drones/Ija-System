"""Etapas e histórico de status das ordens de manutenção."""
from alembic import op
import sqlalchemy as sa


revision = "ab73e9c2105f"
down_revision = "bce84f661ac2"
branch_labels = None
depends_on = None

ORDENS = "manutencoes_equipamentos"
HISTORICO = "manutencao_status_historico"
ETAPAS = "status_equipamento IN ('aguardando_avaliacao', 'aguardando_orcamento', 'em_manutencao', 'concluida')"


def upgrade():
    op.add_column(ORDENS, sa.Column("status_equipamento", sa.String(32),
                                   sa.CheckConstraint(ETAPAS, name="ck_manutencao_status_equipamento")))
    op.add_column(ORDENS, sa.Column("status_equipamento_em", sa.DateTime()))
    op.create_index(f"ix_{ORDENS}_status_equipamento", ORDENS, ["status_equipamento"])
    op.create_table(
        HISTORICO,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("manutencao_id", sa.Integer(), sa.ForeignKey(f"{ORDENS}.id", ondelete="CASCADE"), nullable=False),
        sa.Column("status_equipamento", sa.String(32), nullable=False),
        sa.Column("alterado_em", sa.DateTime(), nullable=False),
        sa.Column("usuario_id", sa.Integer(), sa.ForeignKey("usuarios.id", ondelete="SET NULL")),
        sa.Column("usuario_nome", sa.String(200)),
        sa.CheckConstraint(ETAPAS, name="ck_manutencao_historico_status"),
    )
    op.create_index("ix_manutencao_status_cronologia", HISTORICO, ["manutencao_id", "alterado_em", "id"])
    # Only closure is evidenced in older orders. An open order's stage is unknown.
    op.execute("""
        UPDATE manutencoes_equipamentos
        SET status_equipamento = 'concluida', status_equipamento_em = encerrada_em
        WHERE status = 'encerrada'
    """)
    op.execute("""
        INSERT INTO manutencao_status_historico (manutencao_id, status_equipamento, alterado_em, usuario_id, usuario_nome)
        SELECT m.id, m.status_equipamento, m.encerrada_em, u.id, COALESCE(NULLIF(u.nome_uvis, ''), u.login)
        FROM manutencoes_equipamentos m LEFT JOIN usuarios u ON u.id = m.encerrada_por_id
        WHERE m.status = 'encerrada' AND m.encerrada_em IS NOT NULL
    """)


def downgrade():
    op.drop_table(HISTORICO)
    op.drop_index(f"ix_{ORDENS}_status_equipamento", table_name=ORDENS)
    op.drop_column(ORDENS, "status_equipamento_em")
    op.drop_column(ORDENS, "status_equipamento")
