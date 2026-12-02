"""Adiciona a cobrança opcional de deslocamento aos orçamentos Agro."""

from alembic import op
import sqlalchemy as sa


revision = "24c82e5930ab"
down_revision = "18a7e9d642a2"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("orcamentos_agro", sa.Column("deslocamento_habilitado", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("orcamentos_agro", sa.Column("deslocamento_valor_km", sa.Numeric(12, 2), nullable=False, server_default="0"))
    op.add_column("orcamentos_agro", sa.Column("deslocamento_km", sa.Numeric(12, 2), nullable=False, server_default="0"))


def downgrade():
    op.drop_column("orcamentos_agro", "deslocamento_km")
    op.drop_column("orcamentos_agro", "deslocamento_valor_km")
    op.drop_column("orcamentos_agro", "deslocamento_habilitado")
