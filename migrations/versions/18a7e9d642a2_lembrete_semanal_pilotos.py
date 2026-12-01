"""Identifica o lembrete pessoal de checklist pela segunda-feira da semana."""

from alembic import op
import sqlalchemy as sa


revision = "18a7e9d642a2"
down_revision = "f0275569e5d1"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("notificacoes", sa.Column("semana_lembrete_checklist", sa.Date(), nullable=True))
    op.create_index(
        "uq_notificacao_lembrete_checklist_semanal", "notificacoes",
        ["usuario_id", "semana_lembrete_checklist"], unique=True,
    )


def downgrade():
    op.drop_index("uq_notificacao_lembrete_checklist_semanal", table_name="notificacoes")
    with op.batch_alter_table("notificacoes") as batch:
        batch.drop_column("semana_lembrete_checklist")
