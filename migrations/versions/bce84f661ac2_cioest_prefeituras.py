"""Link Cioest accounts to their municipalities."""
from alembic import op
import sqlalchemy as sa


revision = "bce84f661ac2"
down_revision = "5f2d31b806ae"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "cioest_prefeituras",
        sa.Column("usuario_id", sa.Integer(), sa.ForeignKey("usuarios.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("prefeitura_id", sa.Integer(), sa.ForeignKey("prefeituras.id"), primary_key=True),
    )
    op.create_index("ix_cioest_prefeituras_prefeitura_id", "cioest_prefeituras", ["prefeitura_id"])


def downgrade():
    if op.get_bind().execute(sa.text("SELECT 1 FROM usuarios WHERE tipo_usuario = 'cioest' LIMIT 1")).first():
        raise RuntimeError("Remova ou converta as contas Cioest antes de reverter a migração.")
    op.drop_table("cioest_prefeituras")
