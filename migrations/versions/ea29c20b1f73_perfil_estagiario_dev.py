"""Distingue o estágio de desenvolvimento das demais contas dev."""

from alembic import op
import sqlalchemy as sa


revision = "ea29c20b1f73"
down_revision = "8e13d9a02c65"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("usuarios", sa.Column("estagiario_dev", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade():
    # Remover a distinção daria aprovação no quadro às contas de estágio existentes.
    if op.get_bind().execute(sa.text("SELECT 1 FROM usuarios WHERE estagiario_dev LIMIT 1")).first():
        raise RuntimeError("Reclassifique as contas de estágio antes de remover esse perfil.")
    op.drop_column("usuarios", "estagiario_dev")
