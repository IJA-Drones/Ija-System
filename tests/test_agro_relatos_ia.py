"""Controller upload and human review using synthetic JPEGs and ephemeral SQLite."""

import base64
import io
import json
import re
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from flask import Flask
from flask_login import LoginManager
from PIL import Image

from app.extensions import db
from app.models import (AgroControleIA, AgroRelatoIA, AuditoriaUsuario, CentralTiUsuarioConfiguracao,
                        CentralTiUsuarioSelecao, Usuario)
from app.modules.agro import ao_vivo, relatos_ia as reports
from app.modules.auditoria.recorder import register_audit
from app.modules.auth.routes import bp as auth_bp
from app.modules.gestao_ti.permissions import validate_route_policy
from app.modules.mobile import routes as mobile
from app.routes import bp as main_bp
from app.shared.csrf_security import CSRF_SESSION_KEY, register_csrf_security


HOME = "/agro/relatos-ia"
PAIR = "/api/mobile/agro/vincular"
UPLOAD = "/api/mobile/agro/relatos"


@pytest.fixture
def app(monkeypatch):
    instance = Flask("app", static_folder="static", template_folder="templates")
    instance.config.update(
        TESTING=True, SECRET_KEY="isolated-in-memory-test-secret-123456", SESSION_PROTECTION=None,
        SQLALCHEMY_DATABASE_URI="sqlite:///:memory:", PUBLIC_BASE_URL="https://test.invalid/",
        CENTRAL_TI_ENABLED=True, CENTRAL_TI_ENFORCE_PERMISSIONS=True, CENTRAL_TI_USER_PERMISSIONS_ENABLED=True,
    )
    monkeypatch.setattr(mobile, "_chat_rate", {})
    db.init_app(instance)
    manager = LoginManager(instance)
    manager.user_loader(lambda uid: db.session.get(Usuario, int(uid)))
    register_audit(instance)
    register_csrf_security(instance)
    instance.register_blueprint(auth_bp)
    instance.register_blueprint(main_bp)
    validate_route_policy(instance)
    with instance.app_context():
        db.create_all()
        for number, role in enumerate(["admin", "admin", "uvis"], 1):
            db.session.add(Usuario(id=number, tipo_usuario=role, nome_uvis=role, senha_hash="unused",
                                   login=f"user{number}"))
        db.session.commit()
    yield instance
    with instance.app_context():
        db.session.remove()
        db.drop_all()
        db.engine.dispose()


def browser(app, uid=1):
    web = app.test_client()
    with web.session_transaction() as session:
        session.update(_user_id=str(uid), _fresh=True)
    return web


def form(web, path, **data):
    with web.session_transaction() as session:
        csrf = session[CSRF_SESSION_KEY]
    return web.post(path, data={"_csrf_token": csrf, **data})


def get_code(web):
    page = web.get(HOME)
    assert page.status_code == 200 and page.cache_control.no_store
    response = form(web, HOME + "/controles", nome="RC de teste")
    assert response.status_code == 200 and response.cache_control.no_store
    assert "https://test.invalid" in response.text
    code = re.search(r"<code>([A-Z0-9 ]{14})</code>", response.text)[1]
    assert code not in web.get(HOME).text
    return code.replace(" ", "")


def linked(app):
    web, android = browser(app), app.test_client()
    code = get_code(web)
    response = android.post(PAIR, json={"codigo": code})
    assert response.status_code == 200 and response.cache_control.no_store
    token = response.json["token"]
    assert re.fullmatch(r"[a-zA-Z0-9_-]{43}", token)
    assert response.json["nome"] == "RC de teste"
    assert android.post(PAIR, json={"codigo": code}).status_code == 401
    android.environ_base["HTTP_AUTHORIZATION"] = "Bearer " + token
    with app.app_context():
        control = AgroControleIA.query.one()
        assert control.token_hash != token and control.codigo_hash is None
        audit = str([event.detalhes for event in AuditoriaUsuario.query.all()])
        assert token not in audit and code not in audit
        return web, android, control.id


def jpeg(size=(100, 64)):
    out = io.BytesIO()
    Image.new("RGB", size, "#428390").save(out, format="JPEG")
    return base64.b64encode(out.getvalue() + b"metadata").decode("ascii")


def payload(**updates):
    data = dict(id=str(uuid4()), tipo="rosto", origem="ao_vivo", imagem=jpeg(),
                capturado_em=reports._now().isoformat(timespec="milliseconds") + "Z")
    return {**data, **updates}


def test_pair_review_filter_delete_and_replay(app):
    web, android, device = linked(app)
    face = payload()
    plate = payload(tipo="placa", placa="ABC1B23", origem="video")
    for event in [face, plate]:
        response = android.post(UPLOAD, json=event)
        assert response.status_code == 201 and response.json == {"id": event["id"]}
        assert android.post(UPLOAD, json=event).status_code == 200
    assert android.post(UPLOAD, json=dict(plate, placa="ABC1234")).status_code == 409
    partial = web.get(HOME + "?tipo=placa", headers={"X-Requested-With": "RelatosIA"})
    assert partial.status_code == 200 and "X-Requested-With" in partial.vary
    assert plate["placa"] in partial.text and face["id"] not in partial.text
    assert "RC de teste" in partial.text
    report = HOME + "/" + plate["id"]
    preview = web.get(report + "/imagem")
    assert preview.status_code == 200 and preview.mimetype == "image/jpeg"
    assert preview.cache_control.no_store and b"metadata" not in preview.data
    assert form(web, report + "/revisar").status_code == 303
    assert plate["placa"] in web.get(HOME + "?status=revisado").text
    assert plate["placa"] not in web.get(HOME + "?status=pendente").text
    assert form(web, report + "/apagar").status_code == 303
    assert android.post(UPLOAD, json=plate).status_code == 200
    assert web.get(report + "/imagem").status_code == 404
    with app.app_context():
        row = db.session.get(AgroRelatoIA, plate["id"])
        assert row.placa is None and row.imagem is None and row.apagado_em
        assert AgroRelatoIA.query.count() == 2
        audit = json.dumps([event.detalhes for event in AuditoriaUsuario.query.all()])
        assert plate["placa"] not in audit and plate["imagem"] not in audit
    assert form(web, HOME + "/controles/" + device + "/revogar").status_code == 303
    assert android.post(UPLOAD, json=payload()).status_code == 401
    assert web.get(HOME + "/" + face["id"] + "/imagem").status_code == 200


def test_account_scope_revocation_and_csrf_even_when_global_protection_is_off(app):
    web, android, device = linked(app)
    data = payload(tipo="placa", placa="ABC1234")
    assert android.post(UPLOAD, json=data).status_code == 201
    report = HOME + "/" + data["id"]
    other = browser(app, uid=2)
    assert data["placa"] not in other.get(HOME).text
    assert other.get(report + "/imagem").status_code == 404
    for action in (report + "/apagar", report + "/revisar", HOME + "/controles/" + device + "/revogar"):
        assert form(other, action).status_code == 404
        assert web.post(action).status_code == 403
    assert web.post(HOME + "/controles", data={"nome": "test"}).status_code == 403
    assert browser(app, uid=3).get(HOME).status_code == 403
    assert android.get(report + "/imagem").status_code == 401
    assert app.test_client().post(UPLOAD, json=data).status_code == 401
    with app.app_context():
        db.session.add(CentralTiUsuarioConfiguracao(usuario_id=1))
        for permission in ["area:agro", "agro.relatos_ia.consultar"]:
            db.session.add(CentralTiUsuarioSelecao(usuario_id=1, codigo=permission))
        db.session.commit()
    assert web.get(HOME).status_code == 200
    assert web.get(report + "/imagem").status_code == 200
    assert form(web, report + "/revisar").status_code == 403
    assert form(web, report + "/apagar").status_code == 403
    assert android.post(UPLOAD, json=payload()).status_code == 403


def test_expiration_uses_capture_time_even_if_uploaded_later(app, monkeypatch):
    web = browser(app)
    start = reports._now()
    code = get_code(web)
    monkeypatch.setattr(reports, "_now", lambda: start + timedelta(minutes=11))
    assert app.test_client().post(PAIR, json={"codigo": code}).status_code == 401
    reports._cleanup(app)
    web, android, _ = linked(app)
    data = payload(capturado_em=(start - timedelta(days=6)).isoformat(timespec="milliseconds") + "Z")
    assert android.post(UPLOAD, json=data).status_code == 201
    monkeypatch.setattr(reports, "_now", lambda: start + timedelta(days=1, minutes=1))
    assert web.get(HOME + "/" + data["id"] + "/imagem").status_code == 404
    assert data["id"] not in web.get(HOME).text
    assert android.post(UPLOAD, json=data).status_code == 410
    reports._cleanup(app)
    with app.app_context():
        assert not AgroRelatoIA.query.count()


def test_invalid_crop_metadata_and_oversized_payloads(app):
    _, android, _ = linked(app)
    for updates in (dict(tipo="outro"), dict(origem="tela"), dict(placa="ABC1234"),
                    dict(foto_referencia=jpeg()), dict(tipo="placa", placa="AAA1B2!"),
                    dict(imagem="invalid"), dict(imagem="cG5n"), dict(imagem=""),
                    dict(capturado_em="sem data"), dict(id="invalid"), dict(id=None)):
        assert android.post(UPLOAD, json=payload(**updates)).status_code == 400
    assert android.post(UPLOAD, json=payload(imagem=jpeg((641, 40)))).status_code == 413
    assert android.post(UPLOAD, json=payload(imagem="A" * 200000)).status_code == 413
    future = (reports._now() + timedelta(minutes=15)).isoformat(timespec="milliseconds") + "Z"
    assert android.post(UPLOAD, json=payload(capturado_em=future)).status_code == 422
    with app.app_context():
        assert not AgroRelatoIA.query.count()


def test_migration_round_trip_on_disposable_database():
    script = ScriptDirectory(str(Path(__file__).resolve().parents[1] / "migrations"))
    assert len(script.get_heads()) == 1
    migration = script.get_revision("9b24f7d6a10c").module
    with sa.create_engine("sqlite://").begin() as conn:
        conn.exec_driver_sql("CREATE TABLE usuarios (id INTEGER PRIMARY KEY)")
        with Operations.context(MigrationContext.configure(conn)):
            migration.upgrade()
            for model in (AgroControleIA, AgroRelatoIA):
                columns = sa.inspect(conn).get_columns(model.__tablename__)
                assert {col["name"] for col in columns} == set(model.__table__.c.keys())
            migration.downgrade()
            assert sa.inspect(conn).get_table_names() == ["usuarios"]


LIVE = "/api/mobile/agro/ao-vivo"


def send_live(client, session, action, body=b"", content_type="image/jpeg"):
    headers = {"X-Live-Action": action, "X-Live-Session": session}
    return client.post(LIVE, headers=headers, data=body, content_type=content_type if body else "application/octet-stream")


def frame(size=(800, 450)):
    return base64.b64decode(jpeg(size)).removesuffix(b"metadata")


def test_live_demand_private_no_writes_and_revoke(app):
    web, android, device = linked(app)
    session = str(uuid4())
    watch = f"{HOME}/controles/{device}/ao-vivo"
    assert android.get(watch).status_code == 401
    assert send_live(app.test_client(), session, "open").status_code == 401
    assert browser(app, 2).get(watch).status_code == 404
    assert browser(app, 3).get(watch).status_code == 403
    assert web.get(watch, headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    with app.app_context():
        count = AuditoriaUsuario.query.count()
    fresh = web.get(watch)
    assert fresh.status_code == 204 and fresh.cache_control.no_store
    assert send_live(android, session, "open").json == {"assistindo": True}
    assert send_live(android, session, "ping").json == {"assistindo": True}
    jpeg_data = frame()
    assert send_live(android, session, "frame", jpeg_data).json == {"assistindo": True}
    shown = web.get(watch)
    assert shown.status_code == 200 and shown.data == jpeg_data
    assert shown.cache_control.no_store and shown.mimetype == "image/jpeg"
    assert 0 <= int(shown.headers["X-Frame-Age-Ms"]) < 4000
    repeat = web.get(watch, headers={"If-None-Match": shown.headers["ETag"]})
    assert repeat.status_code == 204 and repeat.cache_control.no_store
    assert repeat.headers["ETag"] == shown.headers["ETag"]
    with app.app_context():
        assert AuditoriaUsuario.query.count() == count
        assert not AgroRelatoIA.query.count()
    assert browser(app, 2).get(watch).status_code == 404
    assert form(web, f"{HOME}/controles/{device}/revogar").status_code == 303
    assert send_live(android, session, "ping").status_code == 401
    assert web.get(watch).status_code == 404
    assert device not in app.extensions["agro_live"].memory


def test_live_session_exclusive_stop_and_expiry(app, monkeypatch):
    now = 100
    monkeypatch.setattr(ao_vivo, "monotonic", lambda: now)
    monkeypatch.setattr(mobile, "time", SimpleNamespace(time=lambda: now))
    web, android, device = linked(app)
    watch = f"{HOME}/controles/{device}/ao-vivo"
    first, other = str(uuid4()), str(uuid4())
    raw = frame()
    assert send_live(android, first, "open").json == {"assistindo": False}
    assert send_live(android, first, "frame", frame((20, 801))).status_code == 413
    assert send_live(android, first, "frame", raw).json == {"assistindo": False}
    now += 1
    assert web.get(watch).status_code == 204
    assert send_live(android, other, "open").status_code == 409
    for _ in range(12):
        assert send_live(android, first, "frame", raw).status_code == 200
    assert send_live(android, first, "frame", raw).status_code == 429
    assert send_live(android, other, "stop").status_code == 409
    assert web.get(watch).data == raw
    now += 3.9
    assert int(web.get(watch).headers["X-Frame-Age-Ms"]) == 3900
    now += 0.1
    app.extensions["agro_live"].sweep()
    assert "jpeg" not in app.extensions["agro_live"].memory[device]
    assert web.get(watch).status_code == 204
    now += 4
    assert send_live(android, first, "ping").json == {"assistindo": False}
    assert web.get(watch).status_code == 204
    assert send_live(android, first, "frame", raw).status_code == 200
    assert send_live(android, first, "stop").status_code == 200
    assert web.get(watch).status_code == 204
    assert send_live(android, first, "open").status_code == 409
    assert send_live(android, other, "open").json == {"assistindo": True}
    assert send_live(android, first, "frame", raw).status_code == 409
    now += 12
    assert send_live(android, other, "ping").status_code == 409
    assert send_live(android, str(uuid4()), "open").json == {"assistindo": False}


def test_live_limits_and_permissions(app):
    web, android, device = linked(app)
    watch = f"{HOME}/controles/{device}/ao-vivo"
    session = str(uuid4())
    assert web.get(watch).status_code == 204
    assert send_live(android, "bad", "open").status_code == 409
    assert send_live(android, session, "other").status_code == 400
    assert send_live(android, session, "open", b"data").status_code == 413
    assert send_live(android, session, "frame", frame()).status_code == 409
    assert send_live(android, session, "open").status_code == 200
    assert send_live(android, session, "frame", b"bad").status_code == 400
    assert send_live(android, session, "frame", b"x" * 131073).status_code == 413
    assert send_live(android, session, "frame", frame(), "text/html").status_code == 415
    assert send_live(android, session, "frame", frame((801, 10))).status_code == 413
    assert web.get(watch).status_code == 204
    with app.app_context():
        db.session.add(CentralTiUsuarioConfiguracao(usuario_id=1))
        db.session.add(CentralTiUsuarioSelecao(usuario_id=1, codigo="area:agro"))
        db.session.commit()
    assert send_live(android, session, "frame", frame()).status_code == 403
    assert web.get(watch).status_code == 403


def test_live_shared_between_processes_and_cleanup(app, tmp_path, monkeypatch):
    import subprocess
    import sys

    session, device = str(uuid4()), str(uuid4())
    now = 100
    monkeypatch.setattr(ao_vivo, "monotonic", lambda: now)
    store = ao_vivo.LivePreview(tmp_path)
    with app.test_request_context():
        assert store.watch(device).status_code == 204
        assert store.publish(device, session, "open", b"")
    script = """
import sys
from app.modules.agro import ao_vivo
ao_vivo.monotonic = lambda: 100
worker = ao_vivo.LivePreview(sys.argv[1])
assert worker.publish(sys.argv[2], sys.argv[3], 'frame', sys.stdin.buffer.read())
"""
    subprocess.run([sys.executable, "-B", "-c", script, str(tmp_path), device, session],
                   input=frame(), check=True, timeout=15)
    with app.test_request_context():
        assert store.watch(device).data == frame()
    now += 5
    store.sweep()
    assert frame() not in (tmp_path / device).read_bytes()
    now += 15
    store.sweep()
    now += 61
    store.sweep()
    assert not list(tmp_path.iterdir())


def test_preview_gunicorn_namespace_is_private_and_isolated(tmp_path, monkeypatch):
    import os
    import runpy

    config = runpy.run_path(str(Path(__file__).resolve().parents[1] / "gunicorn.conf.py"))
    monkeypatch.setitem(config["on_starting"].__globals__, "SHARED_MEMORY_DIR", tmp_path)
    identity = SimpleNamespace(uid=os.getuid(), gid=os.getgid())
    one, two = SimpleNamespace(cfg=identity), SimpleNamespace(cfg=identity)
    for master in (one, two):
        config["on_starting"](master)
    assert one.agro_preview_dir != two.agro_preview_dir
    assert Path(one.agro_preview_dir).stat().st_mode & 0o777 == 0o700
    for worker in (SimpleNamespace(), SimpleNamespace()):
        config["pre_fork"](one, worker)
        assert worker.agro_preview_dir == one.agro_preview_dir
    config["on_exit"](one)
    assert not Path(one.agro_preview_dir).exists() and Path(two.agro_preview_dir).is_dir()
    config["on_exit"](two)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("shared", [False, True])
def test_live_ten_fps_etag_interval_and_expiry(app, monkeypatch, tmp_path, shared):
    now = 100
    monkeypatch.setattr(ao_vivo, "monotonic", lambda: now)
    monkeypatch.setattr(mobile, "time", SimpleNamespace(time=lambda: now))
    web, android, device = linked(app)
    if shared:
        app.extensions["agro_live"] = ao_vivo.LivePreview(tmp_path)
    watch = f"{HOME}/controles/{device}/ao-vivo"
    session = str(uuid4())
    assert web.get(watch).status_code == 204
    assert send_live(android, session, "open").status_code == 200
    frames = [frame((800, 450)), frame((640, 360))]
    etag = None
    for i in range(30):
        now = 100 + i / 10
        raw = frames[i % 2]
        assert send_live(android, session, "frame", raw).json == {"assistindo": True}
        shown = web.get(watch, headers={"If-None-Match": etag} if etag else {})
        assert shown.status_code == 200 and shown.data == raw
        assert shown.headers["ETag"] != etag
        etag = shown.headers["ETag"]
        interval = "100" if i else None
        assert shown.headers.get("X-Frame-Interval-Ms") == interval
        if shared:
            before = (tmp_path / device).read_bytes()
            assert frames[(i + 1) % 2] not in before
        now += 0.04
        same = web.get(watch, headers={"If-None-Match": etag})
        assert same.status_code == 204 and same.data == b""
        assert same.headers.get("X-Frame-Interval-Ms") == interval
        if shared:
            # The deadline advances; all metadata and JPEG bytes are unchanged.
            after = (tmp_path / device).read_bytes()
            assert before[:8] != after[:8] and before[8:] == after[8:]
    now += 1.1
    app.extensions["agro_live"].sweep()
    assert web.get(watch).data == frames[1]
    assert send_live(android, session, "frame", frames[0]).status_code == 200
    fresh = web.get(watch)
    assert fresh.data == frames[0] and "X-Frame-Interval-Ms" not in fresh.headers
    now += 4
    expired = web.get(watch, headers={"If-None-Match": fresh.headers["ETag"]})
    assert expired.status_code == 204
    assert not {"X-Frame-Interval-Ms", "ETag", "X-Frame-Age-Ms"}.intersection(expired.headers.keys())
    if shared:
        assert frames[0] not in (tmp_path / device).read_bytes()


def test_live_request_limits_per_controller_and_per_account(app, monkeypatch):
    now = 100
    monkeypatch.setattr(ao_vivo, "monotonic", lambda: now)
    monkeypatch.setattr(mobile, "time", SimpleNamespace(time=lambda: now))
    web, android, first = linked(app)
    second = app.test_client()
    token = second.post(PAIR, json={"codigo": get_code(web)}).json["token"]
    second.environ_base["HTTP_AUTHORIZATION"] = "Bearer " + token
    with app.app_context():
        other = AgroControleIA.query.filter(AgroControleIA.id != first).one().id
    for device in (first, other):
        for _ in range(15):
            assert web.get(f"{HOME}/controles/{device}/ao-vivo").status_code == 204
    watch = f"{HOME}/controles/{first}/ao-vivo"
    assert web.get(watch).status_code == 429
    session = str(uuid4())
    assert send_live(android, session, "open").status_code == 200
    for _ in range(15):
        assert send_live(android, session, "ping").status_code == 200
    assert send_live(android, session, "ping").status_code == 429
    assert send_live(second, str(uuid4()), "open").status_code == 200
    now += 1
    assert web.get(watch).status_code == 204
    assert send_live(android, session, "ping").status_code == 200
