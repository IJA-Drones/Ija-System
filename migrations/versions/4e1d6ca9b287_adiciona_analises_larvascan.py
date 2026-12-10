"""Armazena marcações do LarvaScan por ordem de serviço."""

from alembic import op
import sqlalchemy as sa


revision = "4e1d6ca9b287"
down_revision = "bf724a1e36cd"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "os_analises_larvascan",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("ordem_servico_id", sa.Integer(), sa.ForeignKey("ordens_servico.id", ondelete="CASCADE"), nullable=False),
        sa.Column("usuario_id", sa.Integer(), sa.ForeignKey("usuarios.id", ondelete="SET NULL")),
        sa.Column("fonte", sa.String(24), nullable=False),
        sa.Column("referencia", sa.String(64)),
        sa.Column("tempo_ms", sa.Integer()),
        sa.Column("modelos", sa.JSON(), nullable=False),
        sa.Column("busca_larvas", sa.Boolean(), nullable=False),
        sa.Column("marcacoes", sa.JSON(), nullable=False),
        sa.Column("criado_em", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("tempo_ms >= 0", name="ck_os_analises_larvascan_tempo"),
    )
    op.create_index("ix_os_analises_larvascan_ordem_data", "os_analises_larvascan", ["ordem_servico_id", "criado_em"])


def downgrade():
    op.drop_index("ix_os_analises_larvascan_ordem_data", table_name="os_analises_larvascan")
    op.drop_table("os_analises_larvascan")
