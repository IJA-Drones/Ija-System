"""Favoritos e estatísticas agregadas dos atalhos de cada usuário por central."""

from alembic import op
import sqlalchemy as sa


revision = "2eaa1368b70f"
down_revision = "ab73e9c2105f"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "usuario_preferencias_menu",
        sa.Column("usuario_id", sa.Integer(), sa.ForeignKey("usuarios.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("contexto", sa.String(16), primary_key=True),
        sa.Column("favoritos", sa.JSON(), nullable=False),
        sa.Column("acessos", sa.JSON(), nullable=False),
    )


def downgrade():
    op.drop_table("usuario_preferencias_menu")
