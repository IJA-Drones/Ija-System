"""Allow maintenance orders for remote controls and store their location and notes."""
from alembic import op
import sqlalchemy as sa


revision = "5f2d31b806ae"
down_revision = "e27d35e89c04"
branch_labels = None
depends_on = None

TABLES = (
    ("manutencoes_equipamentos", "ck_manutencao_equipamento", "fk_manutencao_controle"),
    ("manutencao_pecas_usadas", "ck_manutencao_peca_equipamento", "fk_peca_usada_controle"),
)


def upgrade():
    op.add_column("controles_remotos", sa.Column("localizacao", sa.String(150)))
    op.add_column("controles_remotos", sa.Column("observacoes", sa.Text()))
    for table, check, foreign_key in TABLES:
        with op.batch_alter_table(table) as batch:
            batch.add_column(sa.Column("controle_id", sa.Integer()))
            batch.create_foreign_key(foreign_key, "controles_remotos", ["controle_id"], ["id"])
            batch.create_index(f"ix_{table}_controle_id", ["controle_id"])
            batch.drop_constraint(check, type_="check")
            batch.create_check_constraint(
                check,
                "(CASE WHEN drone_id IS NULL THEN 0 ELSE 1 END + "
                "CASE WHEN veiculo_id IS NULL THEN 0 ELSE 1 END + "
                "CASE WHEN controle_id IS NULL THEN 0 ELSE 1 END) = 1",
            )


def downgrade():
    connection = op.get_bind()
    for table, _, _ in TABLES:
        if connection.execute(sa.text(f"SELECT id FROM {table} WHERE controle_id IS NOT NULL LIMIT 1")).first():
            raise RuntimeError("Preserve as OS e os consumos de controles remotos antes de reverter.")
    if connection.execute(sa.text(
        "SELECT id FROM controles_remotos WHERE localizacao IS NOT NULL OR observacoes IS NOT NULL LIMIT 1"
    )).first():
        raise RuntimeError("Preserve as localizações e observações dos controles remotos antes de reverter.")
    for table, check, foreign_key in reversed(TABLES):
        with op.batch_alter_table(table) as batch:
            batch.drop_constraint(check, type_="check")
            batch.drop_index(f"ix_{table}_controle_id")
            batch.drop_constraint(foreign_key, type_="foreignkey")
            batch.drop_column("controle_id")
            batch.create_check_constraint(check, "(drone_id IS NOT NULL) <> (veiculo_id IS NOT NULL)")
    op.drop_column("controles_remotos", "observacoes")
    op.drop_column("controles_remotos", "localizacao")
