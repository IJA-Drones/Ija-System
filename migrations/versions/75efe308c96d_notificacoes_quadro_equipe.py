"""Vincula os avisos privados do quadro às tarefas da equipe."""
from alembic import op
import sqlalchemy as sa


revision = "75efe308c96d"
down_revision = "ea29c20b1f73"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("notificacoes") as batch:
        batch.add_column(sa.Column("tarefa_equipe_id", sa.Integer()))
        batch.add_column(sa.Column("evento_quadro", sa.String(12)))
        batch.create_foreign_key(
            "fk_notificacoes_tarefa_equipe", "tarefas_equipe", ["tarefa_equipe_id"], ["id"], ondelete="CASCADE",
        )
        batch.create_index("ix_notificacoes_tarefa_equipe_id", ["tarefa_equipe_id"])
        batch.create_check_constraint(
            "ck_notificacoes_evento_quadro",
            "(tarefa_equipe_id IS NULL AND evento_quadro IS NULL) OR "
            "(tarefa_equipe_id IS NOT NULL AND evento_quadro IS NOT NULL AND evento_quadro IN ('atribuicao', 'revisao'))",
        )


def downgrade():
    # Sem o vínculo, os avisos privados passariam a ser notificações gerais.
    if op.get_bind().execute(sa.text("SELECT 1 FROM notificacoes WHERE tarefa_equipe_id IS NOT NULL LIMIT 1")).first():
        raise RuntimeError("Preserve e remova os avisos privados do quadro antes de reverter a migração.")
    with op.batch_alter_table("notificacoes") as batch:
        batch.drop_constraint("ck_notificacoes_evento_quadro", type_="check")
        batch.drop_index("ix_notificacoes_tarefa_equipe_id")
        batch.drop_constraint("fk_notificacoes_tarefa_equipe", type_="foreignkey")
        batch.drop_column("evento_quadro")
        batch.drop_column("tarefa_equipe_id")
