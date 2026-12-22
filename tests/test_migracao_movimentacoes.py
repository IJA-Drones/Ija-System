"""Valida a migração de movimentações apenas com SQLite em memória."""
from datetime import datetime
from importlib import import_module
from pathlib import Path

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
import pytest
import sqlalchemy as sa

from app.models import EquipamentoMovimentacao


migracao = import_module("migrations.versions.0211e36edba4_equipamento_movimentacoes")
movimentos = EquipamentoMovimentacao.__table__
SAIDA = datetime(2026, 12, 21, 8)
PREVISAO = datetime(2026, 12, 21, 17)


@pytest.fixture
def conexao():
    engine = sa.create_engine("sqlite://")
    try:
        with engine.begin() as conn:
            conn.exec_driver_sql("PRAGMA foreign_keys=ON")
            metadata = sa.MetaData()
            for nome in ("prefeituras", "usuarios", "equipamentos"):
                tabela = sa.Table(nome, metadata, sa.Column("id", sa.Integer, primary_key=True))
                tabela.create(conn)
                conn.execute(tabela.insert(), {"id": 1})
            conn.exec_driver_sql("INSERT INTO equipamentos VALUES (2)")
            contexto = MigrationContext.configure(conn)
            with Operations.context(contexto):
                migracao.upgrade()
                yield conn, contexto, metadata
    finally:
        engine.dispose()


def test_upgrade_sem_recriar_historico_e_downgrade_sem_perda(conexao):
    scripts = ScriptDirectory(str(Path(__file__).resolve().parents[1] / "migrations"))
    assert len(scripts.get_heads()) == 1
    assert migracao.revision in {rev.revision for rev in scripts.walk_revisions()}
    conn, contexto, metadata = conexao
    movimentos.to_metadata(metadata)
    assert compare_metadata(contexto, metadata) == []
    assert conn.execute(sa.select(movimentos)).all() == []
    migracao.downgrade()
    assert set(sa.inspect(conn).get_table_names()) == {"equipamentos", "usuarios", "prefeituras"}
    assert conn.exec_driver_sql("SELECT * FROM equipamentos ORDER BY id").all() == [(1,), (2,)]


def inserir(conn, **campos):
    dados = dict(
        equipamento_id=1, prefeitura_id=1, tipo="temporaria",
        origem={"local": "Base"}, destino={"equipe_id": 5},
        ocorrido_em=SAIDA, previsto_em=PREVISAO, motivo="Substituição",
        usuario_id=1, usuario_nome="Oficina", criado_em=SAIDA,
    )
    dados.update(campos)
    return conn.execute(movimentos.insert().values(**dados)).inserted_primary_key[0]


def test_uma_devolucao_por_saida_e_preservacao_do_historico(conexao):
    conn, _, _ = conexao
    saida = inserir(conn)
    inserir(conn, equipamento_id=2, movimento_drone_id=saida)
    with pytest.raises(sa.exc.IntegrityError), conn.begin_nested():
        conn.execute(movimentos.delete().where(movimentos.c.id == saida))
    devolucao = dict(
        tipo="devolucao", saida_id=saida, ocorrido_em=PREVISAO, previsto_em=None,
        origem={"equipe_id": 5}, destino={"local": "Base"},
    )
    inserir(conn, **devolucao)
    with pytest.raises(sa.exc.IntegrityError), conn.begin_nested():
        inserir(conn, **devolucao)
    with pytest.raises(sa.exc.IntegrityError), conn.begin_nested():
        conn.exec_driver_sql("DELETE FROM equipamentos WHERE id=1")
    conn.exec_driver_sql("DELETE FROM usuarios WHERE id=1")
    with pytest.raises(RuntimeError, match="Preserve o histórico"):
        migracao.downgrade()
    registros = conn.execute(sa.select(movimentos).order_by(movimentos.c.id)).all()
    assert len(registros) == 3
    assert registros[0].origem == registros[2].destino == {"local": "Base"}
    assert registros[1].movimento_drone_id == registros[2].saida_id == saida
    assert all(r.usuario_id is None and r.usuario_nome == "Oficina" for r in registros)
    assert conn.exec_driver_sql("PRAGMA foreign_key_check").all() == []


def test_restricoes_de_tipo_previsao_e_vinculos(conexao):
    conn, _, _ = conexao
    inserir(conn, tipo="inicial", previsto_em=None)
    inserir(conn, tipo="definitiva", previsto_em=None)
    saida = inserir(conn)
    for invalido in (
        {"tipo": "outro", "previsto_em": None},
        {"previsto_em": None},
        {"previsto_em": SAIDA},
        {"ocorrido_em": PREVISAO, "previsto_em": SAIDA},
        {"tipo": "definitiva"},
        {"tipo": "devolucao", "previsto_em": None},
        {"tipo": "devolucao", "previsto_em": None, "saida_id": 999},
        {"saida_id": saida},
        {"movimento_drone_id": 999},
        {"prefeitura_id": None},
        {"origem": None},
        {"destino": None},
    ):
        with pytest.raises(sa.exc.IntegrityError), conn.begin_nested():
            inserir(conn, **invalido)
