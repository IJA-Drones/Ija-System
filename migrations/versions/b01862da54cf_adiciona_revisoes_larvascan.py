"""Armazena quadros revisados para treinamento do LarvaScan."""

from alembic import op
import sqlalchemy as sa


revision = "b01862da54cf"
down_revision = "4e1d6ca9b287"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "larvascan_exemplos_treino",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("ordem_servico_id", sa.Integer(), sa.ForeignKey("ordens_servico.id", ondelete="CASCADE")),
        sa.Column("usuario_id", sa.Integer(), sa.ForeignKey("usuarios.id", ondelete="SET NULL")),
        sa.Column("fonte", sa.String(24), nullable=False),
        sa.Column("referencia", sa.String(64)),
        sa.Column("tempo_ms", sa.Integer()),
        sa.Column("grupo", sa.String(80), nullable=False),
        sa.Column("larvas_avaliaveis", sa.Boolean(), nullable=False),
        sa.Column("largura", sa.Integer(), nullable=False),
        sa.Column("altura", sa.Integer(), nullable=False),
        sa.Column("caixas", sa.JSON(), nullable=False),
        sa.Column("jpeg", sa.LargeBinary(), nullable=False),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("tempo_ms >= 0", name="ck_larvascan_exemplos_treino_tempo"),
    )
    op.create_index("ix_larvascan_exemplos_treino_ordem", "larvascan_exemplos_treino", ["ordem_servico_id"])


def downgrade():
    op.drop_index("ix_larvascan_exemplos_treino_ordem", table_name="larvascan_exemplos_treino")
    op.drop_table("larvascan_exemplos_treino")
