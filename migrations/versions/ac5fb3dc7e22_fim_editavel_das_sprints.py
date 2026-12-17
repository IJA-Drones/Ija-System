"""Guarda o término das sprints e permite editar o período."""

from alembic import op
import sqlalchemy as sa


revision = "ac5fb3dc7e22"
down_revision = "b137da15e0c4"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("sprints_equipe", sa.Column("versao", sa.Integer(), nullable=False, server_default="1"))
    if op.get_bind().dialect.name == "sqlite":
        # Reconstruir a tabela pai no SQLite dispararia ON DELETE SET NULL nos cards.
        op.add_column("sprints_equipe", sa.Column("fim", sa.Date(), sa.CheckConstraint("fim >= inicio")))
        op.execute("UPDATE sprints_equipe SET fim = date(inicio, '+6 days')")
        return
    op.add_column("sprints_equipe", sa.Column("fim", sa.Date(), nullable=True))
    op.execute("UPDATE sprints_equipe SET fim = inicio + 6")
    with op.batch_alter_table("sprints_equipe") as batch:
        batch.alter_column("fim", existing_type=sa.Date(), nullable=False)
        batch.create_check_constraint("ck_sprints_equipe_periodo", "fim >= inicio")


def downgrade():
    if op.get_bind().dialect.name == "sqlite":
        op.execute("ALTER TABLE sprints_equipe DROP COLUMN fim")
        op.execute("ALTER TABLE sprints_equipe DROP COLUMN versao")
        return
    with op.batch_alter_table("sprints_equipe") as batch:
        batch.drop_constraint("ck_sprints_equipe_periodo", type_="check")
        batch.drop_column("versao")
        batch.drop_column("fim")
