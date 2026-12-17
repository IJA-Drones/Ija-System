"""Registra o encerramento das sprints do quadro da equipe."""

from alembic import op
import sqlalchemy as sa


revision = "e72f3a91c640"
down_revision = "ac5fb3dc7e22"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("sprints_equipe", sa.Column("encerrada_em", sa.DateTime(), nullable=True))


def downgrade():
    op.drop_column("sprints_equipe", "encerrada_em")
