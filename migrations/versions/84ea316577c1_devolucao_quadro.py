"""Registra o motivo da devolução e permite avisos sobre o resultado da revisão."""

from alembic import op
import sqlalchemy as sa


revision = "84ea316577c1"
down_revision = "f860ab236ea1"
branch_labels = None
depends_on = None

CONSTRAINT = "ck_notificacoes_evento_quadro"


def _eventos_permitidos(eventos):
    with op.batch_alter_table("notificacoes") as batch:
        batch.drop_constraint(CONSTRAINT, type_="check")
        batch.create_check_constraint(
            CONSTRAINT,
            "(tarefa_equipe_id IS NULL AND evento_quadro IS NULL) OR "
            "(tarefa_equipe_id IS NOT NULL AND evento_quadro IS NOT NULL "
            f"AND evento_quadro IN ({eventos}))",
        )


def upgrade():
    op.add_column("tarefas_equipe", sa.Column("motivo_devolucao", sa.Text()))
    _eventos_permitidos("'atribuicao', 'revisao', 'devolucao', 'aprovacao'")


def downgrade():
    op.execute("DELETE FROM notificacoes WHERE evento_quadro IN ('devolucao', 'aprovacao')")
    _eventos_permitidos("'atribuicao', 'revisao'")
    with op.batch_alter_table("tarefas_equipe") as batch:
        batch.drop_column("motivo_devolucao")
