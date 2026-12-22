"""Vincula fotos privadas do Skybox a cada inspeção semanal do Agro."""

from alembic import op
import sqlalchemy as sa


revision = "c62ab57d74e8"
down_revision = "37b26cfa091d"
branch_labels = None
depends_on = None

TABLE = "checklists_semanais_agro_imagens"


def upgrade():
    op.create_table(
        TABLE,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("checklist_id", sa.Integer(), sa.ForeignKey("checklists_semanais_agro.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("arquivo_path", sa.String(255), nullable=False, unique=True),
    )
    op.create_index(f"ix_{TABLE}_checklist_id", TABLE, ["checklist_id"])


def downgrade():
    op.drop_table(TABLE)
