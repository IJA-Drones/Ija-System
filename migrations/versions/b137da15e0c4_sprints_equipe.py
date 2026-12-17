"""Cria sprints semanais e permite planejar cards do quadro."""

from alembic import op
import sqlalchemy as sa


revision = "b137da15e0c4"
down_revision = "84ea316577c1"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "sprints_equipe",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("nome", sa.String(100), nullable=False),
        sa.Column("objetivo", sa.String(280), nullable=False),
        sa.Column("inicio", sa.Date(), nullable=False),
        sa.UniqueConstraint("inicio", name="uq_sprints_equipe_inicio"),
    )
    with op.batch_alter_table("tarefas_equipe") as batch:
        batch.add_column(sa.Column("sprint_id", sa.Integer(), nullable=True))
        batch.create_foreign_key("fk_tarefas_equipe_sprint_id", "sprints_equipe", ["sprint_id"], ["id"], ondelete="SET NULL")
        batch.create_index("ix_tarefas_equipe_sprint_id", ["sprint_id"])


def downgrade():
    with op.batch_alter_table("tarefas_equipe") as batch:
        batch.drop_index("ix_tarefas_equipe_sprint_id")
        batch.drop_constraint("fk_tarefas_equipe_sprint_id", type_="foreignkey")
        batch.drop_column("sprint_id")
    op.drop_table("sprints_equipe")
