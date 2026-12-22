from importlib import import_module

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations


migration = import_module("migrations.versions.db617f3c850e_agro_checklist_permissions")
BASE = {"area:agro", "agro.checklists.consultar", "area:prefeitura", "prefeitura.veiculos.consultar",
        "schema:vehicles-v1"}
GRANT = "agro.checklists.corrigir"


@pytest.fixture
def database():
    engine = sa.create_engine("sqlite://")
    with engine.begin() as conn, Operations.context(MigrationContext.configure(conn)):
        conn.exec_driver_sql("PRAGMA foreign_keys = ON")
        conn.exec_driver_sql("CREATE TABLE usuarios (id INTEGER PRIMARY KEY, tipo_usuario VARCHAR(20))")
        import_module("migrations.versions.c1a0f8b6d2e4_add_central_ti_configurations").upgrade()
        import_module("migrations.versions.d92e7a4b6c81_add_central_ti_user_permissions").upgrade()
        metadata = sa.MetaData()
        metadata.reflect(bind=conn)
        yield conn, metadata.tables
    engine.dispose()


@pytest.mark.parametrize("personal", [False, True], ids=["profile", "individual"])
def test_grant_only_existing_agro_readers_and_undo_only_untouched_grants(database, personal):
    conn, tables = database
    conn.execute(tables["usuarios"].insert(), [
        {"id": i, "tipo_usuario": role} for i, role in enumerate(
            ("diretor", "dev", "admin", "dev", "diretor", "diretor", "piloto_agro"), 1)
    ])
    if personal:
        config = tables["central_ti_usuarios_configuracoes"]
        selection, audit = tables["central_ti_usuarios_selecoes"], tables["central_ti_usuarios_auditoria"]
        key, target = "usuario_id", "usuario_alvo_id"
        initial = {1: BASE, 2: BASE, 3: BASE, 4: BASE - {"area:agro"},
                   5: BASE - {"agro.checklists.consultar"}, 6: BASE | {GRANT}, 7: BASE}
        metadata = {"nome_acesso": "Equipe técnica"}
        affected = (1, 2)
    else:
        config = tables["central_ti_perfis_configuracoes"]
        selection, audit = tables["central_ti_selecoes"], tables["central_ti_auditoria"]
        key = target = "perfil_codigo"
        initial = {"diretor": BASE, "dev": BASE, "admin": BASE, "piloto_agro": BASE}
        metadata = {}
        affected = ("diretor", "dev")

    def codes(owner):
        return set(conn.scalars(sa.select(selection.c.codigo).where(selection.c[key] == owner)))

    def record(owner):
        return dict(conn.execute(sa.select(config).where(config.c[key] == owner)).mappings().one())

    for owner, grants in initial.items():
        conn.execute(config.insert().values({key: owner, "versao": 5, "atualizado_por_id": 3, **metadata}))
        conn.execute(selection.insert(), [{key: owner, "codigo": code} for code in grants])
    original = {owner: record(owner) for owner in initial}

    migration.upgrade()
    migration.upgrade()
    for owner, grants in initial.items():
        changed = owner in affected
        assert codes(owner) == grants | ({GRANT} if changed else set())
        assert record(owner) == {**original[owner], "versao": 6 if changed else 5}

    logs = conn.execute(sa.select(audit)).mappings().all()
    assert len(logs) == 2 and {entry[target] for entry in logs} == set(affected)
    for entry in logs:
        assert entry["usuario_id"] is None and (entry["versao_anterior"], entry["versao_nova"]) == (5, 6)
        assert entry["antes"] == {**metadata, "areas": ["agro", "prefeitura"],
                                  "permissions": ["agro.checklists.consultar", "prefeitura.veiculos.consultar"]}
        assert entry["depois"] == {**entry["antes"], "permissions": sorted([*entry["antes"]["permissions"], GRANT])}

    untouched, edited = affected
    conn.execute(config.update().where(config.c[key] == edited).values(versao=7))
    migration.downgrade()
    migration.downgrade()
    assert codes(untouched) == BASE and record(untouched)["versao"] == 7
    assert codes(edited) == BASE | {GRANT} and record(edited)["versao"] == 7
    if personal:
        assert codes(6) == BASE | {GRANT}
    history = conn.execute(sa.select(audit).order_by(audit.c.id)).mappings().all()
    assert len(history) == 3 and history[-1][target] == untouched
    assert history[-1]["antes"] == logs[0]["depois"] and history[-1]["depois"] == logs[0]["antes"]
    assert (history[-1]["versao_anterior"], history[-1]["versao_nova"]) == (6, 7)
