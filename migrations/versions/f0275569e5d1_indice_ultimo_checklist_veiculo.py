"""Índice para localizar o checklist mais recente de cada veículo."""

from alembic import op


revision = "f0275569e5d1"
down_revision = "bf724a1e36cd"
branch_labels = None
depends_on = None


def upgrade():
    op.create_index(
        "ix_checklist_veiculo_ultimo_registro", "checklists_semanais_veiculo",
        ["veiculo_id", "data_registro", "id"],
    )


def downgrade():
    op.drop_index("ix_checklist_veiculo_ultimo_registro", table_name="checklists_semanais_veiculo")
