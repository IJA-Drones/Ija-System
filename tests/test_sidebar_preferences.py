"""Integração do menu com sessão, perfis e banco SQLite descartável."""

from concurrent.futures import ThreadPoolExecutor
from io import StringIO
from pathlib import Path
from threading import Barrier

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory

from app import create_app
from app.core import sidebar
from app.extensions import db
from app.models import AuditoriaUsuario, CentralTiPerfilConfiguracao, PreferenciasMenu, Usuario, UsuarioPresenca
from config import Config


URL = "/api/sidebar/preferencias"
HEADERS = {"X-CSRFToken": "sidebar-test-token", "Accept": "application/json"}
PADRAO = {"agrupar": True, "mostrar_frequentes": False, "ordem": []}
VAZIO = {"favoritos": [], "frequentes": [], "limite_favoritos": 8, "organizacao": PADRAO}


@pytest.fixture
def app(monkeypatch, tmp_path):
    for name, value in {
        "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / 'menu.sqlite'}",
        "SECRET_KEY": "isolated-sidebar-tests-only-secret",
        "TESTING": True, "DEBUG": True, "CSS_BUNDLE_AUTO_BUILD": False,
        "CENTRAL_TI_ENABLED": True, "CENTRAL_TI_ENFORCE_PERMISSIONS": True,
        "CENTRAL_TI_USER_PERMISSIONS_ENABLED": False, "CSRF_PROTECTION_ENABLED": True,
        "SECURITY_CONTROLS_ENABLED": False, "AUDIT_SKYBOX_ENABLED": False, "AUDIT_SYSLOG_ENABLED": False,
    }.items():
        monkeypatch.setattr(Config, name, value, raising=False)
    monkeypatch.setattr("app.load_dotenv", lambda *_: None)
    monkeypatch.setattr("app.modules.backup.routes.start_daily_backup_scheduler", lambda *_: None)
    app = create_app()
    with app.app_context():
        db.create_all()
        for user_id, role in enumerate((
            "dev", "admin", "ortomosaico", "agente_endemias", "gestor_ti", "piloto_agro", "financeiro",
        ), start=1):
            db.session.add(Usuario(
                id=user_id, nome_uvis="Teste", login=f"usuario-{user_id}", tipo_usuario=role, senha_hash="unused",
            ))
        db.session.commit()
    yield app
    with app.app_context():
        db.engine.dispose()


def client(app, user_id=1):
    c = app.test_client()
    with c.session_transaction() as session:
        session.update(_user_id=str(user_id), _fresh=True, _ija_csrf=HEADERS["X-CSRFToken"])
    return c


def read(c, context="prefeitura"):
    response = c.get(URL, query_string={"contexto": context}, headers=HEADERS)
    assert response.status_code == 200
    assert response.cache_control.no_store
    return response.json


def update(c, contexto="prefeitura", **values):
    return c.post(URL, json={"contexto": contexto, **values}, headers=HEADERS)


def test_favorites_are_personal_ordered_and_scoped_to_central(app):
    c = client(app)
    assert read(c) == VAZIO
    with app.app_context():
        assert PreferenciasMenu.query.count() == 0
    for key in ("main.mapas", "main.agenda", "main.mapas"):
        assert update(c, favorito=key, ativo=True).status_code == 200
    assert read(client(app))["favoritos"] == ["main.mapas", "main.agenda"]
    assert read(client(app, 2)) == read(c, "agro") == read(c, "financeiro") == VAZIO
    assert update(c, "agro", favorito="agro.ordens", ativo=True).json["favoritos"] == ["agro.ordens"]
    assert update(c, favorito="main.mapas", ativo=False).json["favoritos"] == ["main.agenda"]
    assert read(c, "agro")["favoritos"] == ["agro.ordens"]
    with app.app_context():
        assert UsuarioPresenca.query.count() == 0
        assert AuditoriaUsuario.query.filter_by(endpoint="main.sidebar_preferences").count() == 0


def test_organization_preserves_existing_favorites_and_usage_per_user_and_central(app):
    with app.app_context():
        db.session.add(PreferenciasMenu(
            usuario_id=1, contexto="prefeitura", favoritos=["agenda"], acessos={"mapas": [2, sidebar.time()]},
        ))
        db.session.commit()
    c = client(app)
    original = {**VAZIO, "favoritos": ["agenda"], "frequentes": ["mapas"]}
    assert read(c) == original
    with app.app_context():
        assert db.session.get(PreferenciasMenu, (1, "prefeitura")).organizacao is None

    chosen = {"agrupar": True, "mostrar_frequentes": True, "ordem": ["grupo.territorio", "grupo.operacao"]}
    assert update(c, organizacao=chosen).json == {**original, "organizacao": chosen}
    assert read(client(app))["organizacao"] == chosen
    assert read(client(app, 2)) == read(c, "agro") == read(c, "financeiro") == VAZIO
    assert update(c, acesso="mapas").json["organizacao"] == chosen
    assert update(c, favorito="historico-os", ativo=True).json["organizacao"] == chosen
    lista = {**PADRAO, "agrupar": False}
    assert update(c, "agro", organizacao=lista).status_code == 200
    assert read(c)["organizacao"] == chosen

    reset_order = {**chosen, "ordem": []}
    assert update(c, organizacao=reset_order).json["organizacao"] == reset_order
    assert read(c)["organizacao"] == reset_order
    assert update(c, organizacao=PADRAO).json == {**original, "favoritos": ["agenda", "historico-os"]}
    assert read(client(app), "agro")["organizacao"] == lista


def test_organization_accepts_full_order_and_rejects_invalid_updates(app):
    c = client(app)
    order = [f"item.{i:091}" for i in range(128)]
    chosen = {**PADRAO, "mostrar_frequentes": True, "ordem": order}
    assert update(c, organizacao=chosen).json == {**VAZIO, "organizacao": chosen}
    for invalid in (
        None, [], {}, {"agrupar": True, "ordem": []}, {**PADRAO, "usuario_id": 2},
        {**PADRAO, "agrupar": 0}, {**PADRAO, "mostrar_frequentes": "true"},
    ):
        assert update(c, organizacao=invalid).status_code == 400
    for invalid_order in (
        None, {}, "agenda", ["agenda", "agenda"], [".."], ["a/b"], ["a?q=x"], ["a" * 97],
        ["main..mapas"], [None], [False], [1], [{}], [[]], [*order, "extra"],
    ):
        assert update(c, organizacao={**PADRAO, "ordem": invalid_order}).status_code == 400
    assert update(c, organizacao=PADRAO, acesso="x").status_code == 400
    assert update(c, organizacao=PADRAO, favorito="x", ativo=True).status_code == 400
    assert update(c, organizacao={**PADRAO, "ordem": ["a" * 16384]}).status_code == 413
    assert c.post(URL, json={"contexto": "agro", "organizacao": chosen}).status_code == 403
    assert read(c) == {**VAZIO, "organizacao": chosen}


def test_frequency_decay_reload_and_favorite_exclusion(app, monkeypatch):
    c = client(app)
    now = 1700000000
    monkeypatch.setattr(sidebar, "time", lambda: now)
    assert update(c, acesso="agenda").json == VAZIO
    now += 59
    assert update(c, acesso="agenda").json == VAZIO
    now += 1
    assert update(c, acesso="agenda").json["frequentes"] == ["agenda"]
    now += 60
    update(c, acesso="agenda")
    for _ in range(2):
        now += 60
        update(c, acesso="mapas")
    assert read(c)["frequentes"] == ["agenda", "mapas"]
    now += 14 * 86400
    for _ in range(2):
        now += 60
        update(c, acesso="historico-os")
    assert read(c)["frequentes"] == ["historico-os", "agenda", "mapas"]
    assert read(client(app, 2)) == read(c, "agro") == VAZIO
    assert update(c, favorito="agenda", ativo=True).json["frequentes"] == ["historico-os", "mapas"]
    assert update(c, favorito="agenda", ativo=False).json["frequentes"] == ["historico-os", "agenda", "mapas"]


def test_login_csrf_and_validation_even_without_global_csrf(app):
    c = client(app)
    assert app.test_client().get(URL + "?contexto=agro").status_code in (302, 401)
    for enabled in (True, False):
        app.config["CSRF_PROTECTION_ENABLED"] = enabled
        for headers in ({}, {"X-CSRFToken": "invalid"}):
            assert c.post(URL, json={"contexto": "agro", "acesso": "x"}, headers=headers).status_code == 403
    assert c.post(URL, data="{}", headers=HEADERS).status_code == 415
    assert c.post(URL, data="{", content_type="application/json", headers=HEADERS).status_code == 400
    assert update(c, acesso="a" * 1025).status_code == 413
    for query in ("", "?contexto=xyz", "?contexto=agro&usuario_id=1", "?contexto=agro&contexto=financeiro"):
        assert c.get(URL + query, headers=HEADERS).status_code == 400
    for key in ("/api", "https://x", "a?q=s", "a#b", "..", "a" * 97, {}, None, 1):
        assert update(c, acesso=key).status_code == 400
    for values in (
        {"contexto": [], "acesso": "x"}, {"acesso": "x", "usuario_id": 2},
        {"favorito": "x", "ativo": 1}, {"favorito": "x", "ativo": False, "acesso": "y"},
    ):
        assert update(c, **values).status_code == 400
    with app.app_context():
        assert PreferenciasMenu.query.count() == 0
    assert update(c, acesso="main.agenda").status_code == 200


def test_personal_endpoint_for_restricted_roles_does_not_grant_screen_access(app):
    with app.app_context():
        db.session.add(CentralTiPerfilConfiguracao(perfil_codigo="admin", versao=2))
        db.session.commit()
    for user_id, context in (
        (2, "prefeitura"), (3, "prefeitura"), (4, "prefeitura"),
        (5, "prefeitura"), (6, "agro"), (7, "financeiro"),
    ):
        c = client(app, user_id)
        assert read(c, context) == VAZIO
        assert update(c, context, favorito="main.admin", ativo=True).status_code == 200
        if user_id in (2, 3, 4, 5):
            assert c.get("/admin").status_code == 403


def test_login_rotates_personal_token_even_without_global_csrf(app):
    app.config["CSRF_PROTECTION_ENABLED"] = False
    with app.app_context():
        db.session.get(Usuario, 1).set_senha("senha-do-teste")
        db.session.commit()
    c = app.test_client()
    assert c.get("/login").status_code == 200
    with c.session_transaction() as session:
        old = session["_ija_csrf"]
    response = c.post("/login", data={"login": "usuario-1", "senha": "senha-do-teste"})
    assert response.status_code == 302
    with c.session_transaction() as session:
        new = session["_ija_csrf"]
    assert old != new
    payload = {"contexto": "prefeitura", "acesso": "main.agenda"}
    assert c.post(URL, json=payload, headers={"X-CSRFToken": old}).status_code == 403
    assert c.post(URL, json=payload, headers={"X-CSRFToken": new}).status_code == 200


def test_concurrent_favorites_and_limit(app):
    barrier = Barrier(4)

    def add(i):
        c = client(app)
        barrier.wait(timeout=10)
        return update(c, favorito=f"key{i}", ativo=True).status_code

    with ThreadPoolExecutor(max_workers=4) as pool:
        assert list(pool.map(add, range(8))) == [200] * 8
    c = client(app)
    assert set(read(c)["favoritos"]) == {f"key{i}" for i in range(8)}
    assert update(c, favorito="key1", ativo=True).status_code == 200
    response = update(c, favorito="extra", ativo=True)
    assert response.status_code == 409 and "8" in response.json["error"]
    update(c, favorito="key1", ativo=False)
    assert update(c, favorito="extra", ativo=True).json["favoritos"][-1] == "extra"


def test_unmigrated_table_does_not_break_navigation(app):
    c = client(app)
    with app.app_context():
        PreferenciasMenu.__table__.drop(db.engine)
    for response in (c.get(URL + "?contexto=agro"), update(c, acesso="x")):
        assert response.status_code == 503 and response.json["error"]
        assert "usuario_preferencias_menu" not in response.text
    assert c.get("/healthz").status_code == 200


def test_menu_migration_round_trip_and_postgres_sql():
    scripts = ScriptDirectory(str(Path(__file__).resolve().parents[1] / "migrations"))
    assert len(scripts.get_heads()) == 1
    revision = scripts.get_revision("2eaa1368b70f")
    assert revision in scripts.walk_revisions()
    migration = revision.module
    with sa.create_engine("sqlite://").begin() as conn:
        conn.exec_driver_sql("PRAGMA foreign_keys=ON")
        conn.exec_driver_sql("CREATE TABLE usuarios (id INTEGER PRIMARY KEY)")
        conn.exec_driver_sql("INSERT INTO usuarios VALUES (1)")
        with Operations.context(MigrationContext.configure(conn)):
            migration.upgrade()
            table = PreferenciasMenu.__table__
            conn.execute(table.insert().values(usuario_id=1, contexto="agro"))
            assert conn.scalar(sa.select(table.c.favoritos)) == []
            conn.exec_driver_sql("DELETE FROM usuarios")
            assert conn.scalar(sa.select(sa.func.count()).select_from(table)) == 0
            migration.downgrade()
            assert not sa.inspect(conn).has_table(table.name)
    sql = StringIO()
    with Operations.context(MigrationContext.configure(
        dialect_name="postgresql", opts={"as_sql": True, "output_buffer": sql},
    )):
        migration.upgrade()
    assert "PRIMARY KEY (usuario_id, contexto)" in sql.getvalue()
    assert "ON DELETE CASCADE" in sql.getvalue()


def test_organization_migration_keeps_preexisting_rows_and_only_adds_nullable_json():
    scripts = ScriptDirectory(str(Path(__file__).resolve().parents[1] / "migrations"))
    revision = scripts.get_revision("7823bcf1496e")
    assert revision.down_revision == "2eaa1368b70f"
    assert revision in scripts.walk_revisions()
    migration = revision.module
    with sa.create_engine("sqlite://").begin() as conn:
        conn.exec_driver_sql("CREATE TABLE usuarios (id INTEGER PRIMARY KEY)")
        conn.exec_driver_sql("INSERT INTO usuarios VALUES (1)")
        with Operations.context(MigrationContext.configure(conn)):
            scripts.get_revision(revision.down_revision).module.upgrade()
            table = PreferenciasMenu.__table__
            legacy = sa.Table(table.name, sa.MetaData(), autoload_with=conn)
            conn.execute(legacy.insert().values(
                usuario_id=1, contexto="agro", favoritos=["agenda"], acessos={"x": [2, 123]},
            ))
            old_row = conn.execute(sa.select(legacy)).one()
            migration.upgrade()
            assert conn.execute(sa.select(legacy)).one() == old_row
            assert conn.scalar(sa.select(table.c.organizacao.is_(None)))
            conn.execute(table.update().values(organizacao={**PADRAO, "agrupar": True}))
            migration.downgrade()
            assert "organizacao" not in {col["name"] for col in sa.inspect(conn).get_columns(table.name)}
            assert conn.execute(sa.select(legacy)).one() == old_row
    sql = StringIO()
    with Operations.context(MigrationContext.configure(
        dialect_name="postgresql", opts={"as_sql": True, "output_buffer": sql},
    )):
        migration.upgrade()
    assert sql.getvalue().strip() == "ALTER TABLE usuario_preferencias_menu ADD COLUMN organizacao JSON;"


@pytest.mark.parametrize("origin", ["c80c79f7d42a", "7823bcf1496e"])
def test_menu_cioest_merge_upgrades_from_either_branch_without_recreating_tables(origin):
    scripts = ScriptDirectory(str(Path(__file__).resolve().parents[1] / "migrations"))
    merge = "0ffcf0e7c7f4"
    with sa.create_engine("sqlite://").begin() as conn:
        def upgrade(target):
            context = MigrationContext.configure(
                conn, opts={"fn": lambda heads, _: scripts._upgrade_revs(target, heads)},
            )
            with Operations.context(context):
                context.run_migrations()
            assert context.get_current_heads() == (target,)

        conn.exec_driver_sql("PRAGMA foreign_keys=ON")
        conn.exec_driver_sql("CREATE TABLE usuarios (id INTEGER PRIMARY KEY, login TEXT, tipo_usuario TEXT)")
        conn.exec_driver_sql("CREATE TABLE prefeituras (id INTEGER PRIMARY KEY, slug TEXT)")
        conn.exec_driver_sql(
            "CREATE TABLE equipes (id INTEGER PRIMARY KEY, prefeitura_id INTEGER, nome_equipe TEXT, ativa BOOLEAN)"
        )
        conn.exec_driver_sql("INSERT INTO usuarios VALUES (1, 'cioest', 'cioest')")
        conn.exec_driver_sql("INSERT INTO prefeituras VALUES (2, 'sao-paulo')")
        conn.exec_driver_sql("INSERT INTO equipes VALUES (3, 2, 'PLOA 19', true)")
        conn.exec_driver_sql("CREATE TABLE alembic_version (version_num VARCHAR(32) PRIMARY KEY)")
        conn.exec_driver_sql("INSERT INTO alembic_version VALUES ('ab73e9c2105f')")
        upgrade(origin)
        menu = PreferenciasMenu.__table__
        if origin == "7823bcf1496e":
            conn.execute(menu.insert().values(usuario_id=1, contexto="prefeitura", favoritos=["agenda"]))

        upgrade(merge)
        upgrade(merge)
        assert conn.exec_driver_sql("SELECT equipe_id, cioest_id FROM equipe_cioest_atendimento").all() == [(3, 1)]
        assert "organizacao" in {col["name"] for col in sa.inspect(conn).get_columns(menu.name)}
        expected = [["agenda"]] if origin == "7823bcf1496e" else []
        assert conn.execute(sa.select(menu.c.favoritos)).scalars().all() == expected
