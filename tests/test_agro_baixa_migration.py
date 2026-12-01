from importlib import import_module
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
import sqlalchemy as sa


def test_migracao_sqlite_preserva_titulos_anteriores_e_aceita_novos_ajustes():
    migration = import_module("migrations.versions.bf724a1e36cd_retencoes_e_ajustes_de_baixa")
    graph = ScriptDirectory(str(Path(__file__).resolve().parents[1] / "migrations"))
    assert len(graph.get_heads()) == 1
    assert migration.revision in {revision.revision for revision in graph.walk_revisions()}
    engine = sa.create_engine("sqlite://")
    try:
        with engine.begin() as conn:
            for table in migration.TABELAS:
                conn.exec_driver_sql(f"CREATE TABLE {table} (id INTEGER PRIMARY KEY, original NUMERIC(12,2))")
                conn.exec_driver_sql(f"INSERT INTO {table} VALUES (1, 5000.00)")
            with Operations.context(MigrationContext.configure(conn)):
                migration.upgrade()
                for table in migration.TABELAS:
                    columns = {column["name"] for column in sa.inspect(conn).get_columns(table)}
                    assert {"impostos", "desconto", "juros", "multa"} <= columns
                    assert conn.exec_driver_sql(f"SELECT original, impostos, desconto, juros, multa FROM {table}").one() == (5000, "{}", 0, 0, 0)
                    conn.exec_driver_sql(f"UPDATE {table} SET desconto=10.12, juros=11.37, multa=2.13")
                    assert conn.exec_driver_sql(f"SELECT original, desconto, juros, multa FROM {table}").one() == (5000, 10.12, 11.37, 2.13)
                assert conn.exec_driver_sql("SELECT recebimentos_anteriores FROM financeiro_agro").scalar_one() == "{}"
                migration.downgrade()
            for table in migration.TABELAS:
                assert conn.exec_driver_sql(f"SELECT * FROM {table}").one() == (1, 5000)
    finally:
        engine.dispose()
