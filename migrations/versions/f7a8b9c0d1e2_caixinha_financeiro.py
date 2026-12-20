"""Identifica lançamentos de CAIXINHA pela justificativa obrigatória."""

from alembic import op
import sqlalchemy as sa


revision = "f7a8b9c0d1e2"
down_revision = "e72f3a91c640"
branch_labels = None
depends_on = None

TABELAS = ("financeiro_agro_entradas", "financeiro_agro_saidas")


def upgrade():
    for tabela in TABELAS:
        with op.batch_alter_table(tabela) as batch:
            batch.add_column(sa.Column("motivo_caixinha", sa.String(1000), nullable=True))
            batch.create_check_constraint(
                f"ck_{tabela}_caixinha",
                "motivo_caixinha IS NULL OR (banco_agro_id IS NULL AND length(trim(motivo_caixinha)) BETWEEN 1 AND 1000)",
            )


def downgrade():
    # A versão anterior não tem onde armazenar a classificação e o motivo.
    conexao = op.get_bind()
    if conexao.dialect.name == "postgresql":
        conexao.exec_driver_sql(f"LOCK TABLE {', '.join(TABELAS)} IN ACCESS EXCLUSIVE MODE")
    for tabela in TABELAS:
        if conexao.exec_driver_sql(f"SELECT 1 FROM {tabela} WHERE motivo_caixinha IS NOT NULL LIMIT 1").first():
            raise RuntimeError("Há lançamentos CAIXINHA. Preserve esses registros antes de reverter a migração.")

    for tabela in reversed(TABELAS):
        with op.batch_alter_table(tabela) as batch:
            batch.drop_constraint(f"ck_{tabela}_caixinha", type_="check")
            batch.drop_column("motivo_caixinha")
