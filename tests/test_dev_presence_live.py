"""The live office reads the latest visible navigation within the current login."""
from datetime import datetime, timedelta, timezone

import pytest
from flask import Blueprint, Flask
from flask_login import LoginManager
from sqlalchemy.exc import SQLAlchemyError

from app.extensions import db
from app.models import AuditoriaUsuario, Usuario, UsuarioPresenca
from app.modules.dev_dashboard import routes


LIVE = "/dev/data?section=presence"
LIVE_3D = LIVE + "&view=3d"
PAGE_3D = "/dev?aba=presenca&casa=3d"


@pytest.fixture
def app():
    app = Flask(__name__, template_folder="../app/templates")
    app.config.update(TESTING=True, SECRET_KEY="isolated-presence-test", SQLALCHEMY_DATABASE_URI="sqlite://")
    db.init_app(app)
    login = LoginManager(app)
    login.login_view = "auth.login"
    login.user_loader(lambda uid: db.session.get(Usuario, int(uid)))
    app.add_url_rule("/login", "auth.login", lambda: "Login")
    bp = Blueprint("main", __name__)
    bp.add_url_rule("/agenda", "agenda", lambda: "Agenda")
    bp.add_url_rule("/piloto/os/<int:os_id>/formulario", "piloto_os_formulario_view", lambda os_id: "OS")
    routes.register_routes(bp)
    app.register_blueprint(bp)
    with app.app_context():
        db.create_all()
        for uid, role in enumerate(("dev", "piloto", "admin", "uvis"), 1):
            db.session.add(Usuario(id=uid, login=f"person-{uid}", nome_uvis=f"Pessoa {uid}",
                                   tipo_usuario=role, senha_hash="test"))
        db.session.commit()
    yield app
    with app.app_context():
        db.session.remove()
        db.drop_all()


def client_for(app, uid):
    client = app.test_client()
    with client.session_transaction() as session:
        session["_user_id"] = str(uid)
        session["_fresh"] = True
    return client


@pytest.fixture
def now(app):
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    with app.app_context():
        db.session.add(UsuarioPresenca(
            usuario_id=2, login_em=now - timedelta(minutes=4),
            ultimo_acesso_em=now - timedelta(seconds=90),
            ultimo_endpoint="main.piloto_os", ultimo_path="/piloto/os",
            ultimo_query_string="private-query", user_agent="private-browser",
            referrer="https://example.test/private-referrer",
        ))
        db.session.commit()
    return now


def visit(at, endpoint, path, *, method="GET", status=200, event="CONSULTA"):
    db.session.add(AuditoriaUsuario(
        usuario_id=2, usuario_nome="Pessoa 2", tipo_usuario="piloto",
        criado_em=at, tipo_evento=event, metodo=method, status_code=status,
        endpoint=endpoint, path=path, query_string="private-query",
        user_agent="private-browser", referrer="https://example.test/private-referrer",
    ))


@pytest.mark.parametrize("url", [LIVE, LIVE_3D, PAGE_3D])
def test_live_presence_requires_dev(app, url):
    anonymous = app.test_client().get(url)
    assert anonymous.status_code == 302 and "/login" in anonymous.location
    for uid in (2, 3, 4):
        assert client_for(app, uid).get(url).status_code == 403


def test_3d_page_is_private_and_does_not_build_the_full_dashboard(app):
    response = client_for(app, 1).get(PAGE_3D)
    assert response.status_code == 200
    assert response.cache_control.private and response.cache_control.no_store
    html = response.get_data(as_text=True)
    assert 'data-presence-url="/dev/data?section=presence&amp;view=3d"' in html
    assert 'href="/dev?aba=presenca"' in html


@pytest.mark.parametrize("url", [LIVE, LIVE_3D])
def test_presence_query_failure_is_private_and_does_not_report_an_empty_office(app, monkeypatch, url):
    def unavailable():
        raise SQLAlchemyError("private-database-details")

    monkeypatch.setattr(routes, "build_presence_payload", unavailable)
    response = client_for(app, 1).get(url)
    assert response.status_code == 503
    assert response.cache_control.private and response.cache_control.no_store
    assert response.json["error"] and "users" not in response.json
    assert b"private-database-details" not in response.data


def test_3d_presence_only_exposes_online_people_and_their_scene_fields(app, now):
    with app.app_context():
        db.session.get(Usuario, 2).login = "enzo.piloto"
        UsuarioPresenca.query.one().ip = "192.0.2.99"
        visit(now - timedelta(seconds=10), "main.relatorios_dji_logs", "/relatorios/dji-logs")
        for uid, age in [(3, 12), (4, 45)]:
            db.session.add(UsuarioPresenca(usuario_id=uid, ultimo_acesso_em=now - timedelta(minutes=age)))
        db.session.commit()

    client = client_for(app, 1)
    response = client.get(LIVE_3D)
    assert response.status_code == 200
    assert response.cache_control.private and response.cache_control.no_store
    data = response.get_json()
    assert set(data) == {"users", "observed_at", "tracked_count", "online_count", "away_count", "offline_count"}
    assert datetime.fromisoformat(data["observed_at"]).utcoffset() == timedelta(0)
    assert data["online_count"] == data["tracked_count"] == len(data["users"]) == 1
    assert data["away_count"] == data["offline_count"] == 0
    assert data["users"] == [{
        "user_id": 2, "name": "Pessoa 2", "type": "piloto", "room": "flights",
        "avatar": "pilot", "appearance": "country", "status": "online",
    }]
    roster = client.get(LIVE).get_json()
    assert roster["tracked_count"] == 3
    assert roster["users"][0]["login"] == "enzo.piloto"
    assert roster["users"][0]["ip"] == "192.0.2.99"


def test_3d_presence_never_exposes_a_login_as_a_fallback_name(app, now):
    with app.app_context():
        user = db.session.get(Usuario, 2)
        user.nome_uvis = ""
        user.login = "private-login"
        db.session.commit()
    response = client_for(app, 1).get(LIVE_3D)
    assert response.get_json()["users"][0]["name"] == "Conta 2"
    assert b"private-" not in response.data


def test_live_presence_is_private_and_only_returns_the_roster(app, now):
    with app.app_context():
        for uid, age in [(3, 12), (4, 45)]:
            db.session.add(UsuarioPresenca(usuario_id=uid, ultimo_acesso_em=now - timedelta(minutes=age)))
        db.session.commit()

    response = client_for(app, 1).get(LIVE)
    assert response.status_code == 200
    assert response.cache_control.private and response.cache_control.no_store
    data = response.get_json()
    assert set(data) == {"users", "observed_at", "tracked_count", "online_count", "away_count", "offline_count"}
    assert datetime.fromisoformat(data["observed_at"]).utcoffset() == timedelta(0)
    assert data["tracked_count"] == len(data["users"]) == 3
    assert data["online_count"] == data["away_count"] == data["offline_count"] == 1
    people = {person["user_id"]: person for person in data["users"]}
    assert {uid: person["status"] for uid, person in people.items()} == {2: "online", 3: "away", 4: "offline"}
    assert people[2]["avatar"] == "pilot"
    assert people[2]["room"] == "orders"
    for person in data["users"]:
        assert {"query_string", "referrer", "user_agent"}.isdisjoint(person)
    assert b"private-" not in response.data


def test_next_poll_uses_the_latest_successful_screen_without_overwriting_presence(app, now):
    client = client_for(app, 1)
    with app.app_context():
        visit(now - timedelta(seconds=40), "main.piloto_os_formulario_view", "/piloto/os/17/formulario")
        db.session.commit()
    first = client.get(LIVE).json["users"][0]
    assert first["room"] == "reports"
    assert first["path"] == "/piloto/os/<int:os_id>/formulario"

    with app.app_context():
        visit(now - timedelta(seconds=20), "main.agenda", "/agenda")
        visit(now - timedelta(seconds=16), "main.dev_dashboard_data", "/dev/data")
        visit(now - timedelta(seconds=12), "main.service_worker", "/service-worker.js")
        visit(now - timedelta(seconds=8), "main.piloto_os", "/piloto/os", method="POST")
        visit(now - timedelta(seconds=4), "main.relatorios_dji_logs", "/relatorios/dji-logs", status=403)
        db.session.commit()
    response = client.get(LIVE)
    person = response.json["users"][0]
    assert (person["room"], person["endpoint"], person["path"]) == ("agenda", "main.agenda", "/agenda")
    assert b"private-" not in response.data
    with app.app_context():
        assert UsuarioPresenca.query.one().ultimo_path == "/piloto/os"


def test_newer_poll_updates_last_seen_without_replacing_the_current_screen(app, now):
    sampled_at = now - timedelta(seconds=3)
    with app.app_context():
        visit(now - timedelta(seconds=25), "main.agenda", "/agenda")
        presence = UsuarioPresenca.query.one()
        presence.ultimo_acesso_em = sampled_at
        presence.ultimo_endpoint = "main.dev_dashboard_data"
        presence.ultimo_path = "/dev/data"
        db.session.commit()
    person = client_for(app, 1).get(LIVE).json["users"][0]
    assert (person["room"], person["endpoint"]) == ("agenda", "main.agenda")
    assert datetime.fromisoformat(person["last_seen_at"]) == sampled_at.replace(tzinfo=timezone.utc)


@pytest.mark.parametrize("event", ["SESSAO_EXPIRADA", "LOGOUT"])
def test_audited_departure_supersedes_the_last_screen_and_sampled_presence(app, now, event):
    with app.app_context():
        visit(now - timedelta(seconds=40), "main.agenda", "/agenda")
        visit(now - timedelta(seconds=10), "auth.logout", "/logout", status=302, event=event)
        db.session.commit()
    data = client_for(app, 1).get(LIVE).json
    assert data["offline_count"] == 1 and data["online_count"] == 0
    assert data["users"][0]["status"] == "offline"
    scene = client_for(app, 1).get(LIVE_3D).get_json()
    assert scene["users"] == []
    assert scene["online_count"] == scene["tracked_count"] == scene["away_count"] == scene["offline_count"] == 0


def test_logout_and_new_login_do_not_reuse_the_previous_screen(app, now):
    client = client_for(app, 1)
    with app.app_context():
        visit(now - timedelta(seconds=40), "main.agenda", "/agenda")
        presence = UsuarioPresenca.query.one()
        presence.logout_em = presence.ultimo_acesso_em = now - timedelta(seconds=30)
        presence.ultimo_endpoint = "auth.logout"
        presence.ultimo_path = "/logout"
        db.session.commit()
    after_logout = client.get(LIVE).json
    assert after_logout["offline_count"] == 1
    assert after_logout["users"][0]["status"] == "offline"

    with app.app_context():
        presence = UsuarioPresenca.query.one()
        presence.logout_em = None
        presence.login_em = presence.ultimo_acesso_em = now - timedelta(seconds=15)
        presence.ultimo_endpoint = "auth.login"
        presence.ultimo_path = "/login"
        db.session.commit()
    current = client.get(LIVE).json["users"][0]
    assert (current["status"], current["room"]) == ("online", "hall")
    with app.app_context():
        visit(now - timedelta(seconds=5), "main.relatorios_dji_logs", "/relatorios/dji-logs")
        db.session.commit()
    assert client.get(LIVE).json["users"][0]["room"] == "flights"


@pytest.mark.parametrize(("login", "role", "appearance", "avatar"), [
    ("enzo.piloto", "piloto_agro", "country", "pilot"),
    ("enzo.carvalho", "diretor", "country", "default"),
    ("admin.pedro", "diretor", "woman", "default"),
    (" DEV.PEDRO ", "dev", "hacker", "default"),
    ("dev.ph", "dev", "hacker", "default"),
    ("dev.joao", "dev", "hacker_violet", "default"),
    ("deimar.faria", "diretor", "airforce", "default"),
    ("ronaldo.souza", "diretor", "army", "default"),
    ("outro.ronaldo", "diretor", "", "default"),
    ("outro.pedro", "dev", "", "default"),
    ("enzo.piloto.extra", "piloto_agro", "", "pilot"),
])
def test_costume_follows_the_account_and_keeps_the_role_and_room(app, now, login, role, appearance, avatar):
    with app.app_context():
        user = db.session.get(Usuario, 2)
        user.login = login
        user.nome_uvis = "Pedro"
        user.tipo_usuario = role
        visit(now - timedelta(seconds=20), "main.relatorios_dji_logs", "/relatorios/dji-logs")
        db.session.commit()
    client = client_for(app, 1)
    first = client.get(LIVE).get_json()["users"][0]
    assert (first["appearance"], first["avatar"], first["room"]) == (appearance, avatar, "flights")
    with app.app_context():
        visit(now - timedelta(seconds=3), "main.agenda", "/agenda")
        db.session.commit()
    moved = client.get(LIVE).get_json()["users"][0]
    assert (moved["appearance"], moved["avatar"], moved["room"]) == (appearance, avatar, "agenda")
    assert (moved["name"], moved["type"]) == ("Pedro", role)
