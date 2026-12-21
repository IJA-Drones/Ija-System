"""Histórico de movimentações de drones e controles remotos."""
from alembic import op
import sqlalchemy as sa


revision = "0211e36edba4"
down_revision = "f7a8b9c0d1e2"
branch_labels = None
depends_on = None

TABELA = "equipamento_movimentacoes"


def upgrade():
    op.create_table(
        TABELA,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("equipamento_id", sa.Integer(), sa.ForeignKey("equipamentos.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("prefeitura_id", sa.Integer(), sa.ForeignKey("prefeituras.id"), nullable=False),
        sa.Column("tipo", sa.String(20), nullable=False),
        sa.Column("origem", sa.JSON(none_as_null=True), nullable=False),
        sa.Column("destino", sa.JSON(none_as_null=True), nullable=False),
        sa.Column("ocorrido_em", sa.DateTime(), nullable=False),
        sa.Column("previsto_em", sa.DateTime()),
        sa.Column("motivo", sa.String(120), nullable=False),
        sa.Column("observacoes", sa.Text()),
        sa.Column("usuario_id", sa.Integer(), sa.ForeignKey("usuarios.id", ondelete="SET NULL")),
        sa.Column("usuario_nome", sa.String(200), nullable=False),
        sa.Column("criado_em", sa.DateTime(), nullable=False),
        sa.Column("saida_id", sa.Integer(), sa.ForeignKey(f"{TABELA}.id", ondelete="RESTRICT")),
        sa.Column("movimento_drone_id", sa.Integer(), sa.ForeignKey(f"{TABELA}.id", ondelete="RESTRICT")),
        sa.CheckConstraint(
            "tipo IN ('inicial', 'temporaria', 'definitiva', 'devolucao')",
            name="ck_equipamento_movimentacoes_tipo",
        ),
        sa.CheckConstraint(
            "(tipo = 'temporaria' AND previsto_em IS NOT NULL AND previsto_em > ocorrido_em) OR "
            "(tipo <> 'temporaria' AND previsto_em IS NULL)",
            name="ck_equipamento_movimentacoes_previsao",
        ),
        sa.CheckConstraint(
            "(tipo = 'devolucao' AND saida_id IS NOT NULL) OR (tipo <> 'devolucao' AND saida_id IS NULL)",
            name="ck_equipamento_movimentacoes_devolucao",
        ),
        sa.UniqueConstraint("saida_id", name="uq_equipamento_movimentacoes_saida"),
    )
    op.create_index("ix_equipamento_movimentacoes_equipamento_id_id", TABELA, ["equipamento_id", "id"])
    op.create_index("ix_equipamento_movimentacoes_prefeitura_id_id", TABELA, ["prefeitura_id", "id"])
    op.create_index("ix_equipamento_movimentacoes_movimento_drone_id", TABELA, ["movimento_drone_id"])


def downgrade():
    conexao = op.get_bind()
    if conexao.dialect.name == "postgresql":
        conexao.exec_driver_sql(f"LOCK TABLE {TABELA} IN ACCESS EXCLUSIVE MODE")
    if conexao.exec_driver_sql(f"SELECT 1 FROM {TABELA} LIMIT 1").first():
        raise RuntimeError("Preserve o histórico de movimentações antes de reverter a migração.")
    op.drop_table(TABELA)
