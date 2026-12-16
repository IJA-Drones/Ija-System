"""Autoriza as PLOAs de São Paulo a atender o Cioest."""
import sqlalchemy as sa
from alembic import op


revision = "c80c79f7d42a"
down_revision = "ab73e9c2105f"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "equipe_cioest_atendimento",
        sa.Column("equipe_id", sa.Integer, sa.ForeignKey("equipes.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("cioest_id", sa.Integer, sa.ForeignKey("usuarios.id", ondelete="CASCADE"), primary_key=True),
    )
    op.create_index("ix_equipe_cioest_atendimento_cioest_id", "equipe_cioest_atendimento", ["cioest_id"])
    op.execute("""
        INSERT INTO equipe_cioest_atendimento (equipe_id, cioest_id)
        SELECT e.id, u.id
        FROM equipes e
        JOIN prefeituras p ON p.id = e.prefeitura_id
        JOIN usuarios u ON u.login = 'cioest' AND u.tipo_usuario = 'cioest'
        WHERE p.slug IN ('sao-paulo', 'prefeitura-de-sao-paulo')
          AND e.ativa
          AND lower(trim(e.nome_equipe)) IN ('ploa 19', 'ploa 20', 'ploa 21', 'ploa 22', 'ploa 23', 'ploa 24')
    """)


def downgrade():
    op.drop_table("equipe_cioest_atendimento")
