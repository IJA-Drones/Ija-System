"""Impostos por título e ajustes de baixa no financeiro."""

from alembic import op
import sqlalchemy as sa


revision = "bf724a1e36cd"
down_revision = "e93d7c4a210b"
branch_labels = None
depends_on = None

TABELAS = ("financeiro_agro", "financeiro_agro_entradas", "financeiro_agro_saidas")


def upgrade():
    op.add_column("financeiro_agro", sa.Column("recebimentos_anteriores", sa.JSON(), nullable=False, server_default="{}"))
    for tabela in TABELAS:
        op.add_column(tabela, sa.Column("impostos", sa.JSON(), nullable=False, server_default="{}"))
        for campo in ("desconto", "juros", "multa"):
            op.add_column(tabela, sa.Column(campo, sa.Numeric(12, 2), nullable=False, server_default="0"))


def downgrade():
    op.drop_column("financeiro_agro", "recebimentos_anteriores")
    for tabela in reversed(TABELAS):
        for campo in ("multa", "juros", "desconto", "impostos"):
            op.drop_column(tabela, campo)
