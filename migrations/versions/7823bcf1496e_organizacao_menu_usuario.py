"""Organização opcional do menu por usuário e central."""

from alembic import op
import sqlalchemy as sa


revision = "7823bcf1496e"
down_revision = "2eaa1368b70f"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("usuario_preferencias_menu", sa.Column("organizacao", sa.JSON(), nullable=True))


def downgrade():
    op.drop_column("usuario_preferencias_menu", "organizacao")
