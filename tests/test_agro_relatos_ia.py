"""Controller upload and human review using synthetic JPEGs and ephemeral SQLite."""

import base64
import io
import json
import re
import struct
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
                        CentralTiUsuarioSelecao, Prefeitura, Usuario)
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


def send_live(client, session, action, body=b"", content_type="image/jpeg", *, version=None, seq=None):
    headers = {"X-Live-Action": action, "X-Live-Session": session}
    if version is not None:
        headers["X-Live-Version"] = str(version)
    if seq is not None:
        headers["X-Live-Seq"] = str(seq)
    return client.post(LIVE, headers=headers, data=body, content_type=content_type if body else "application/octet-stream")


def frame(size=(800, 450)):
    return base64.b64decode(jpeg(size)).removesuffix(b"metadata")


def test_shared_controls_keep_pairing_codes_reports_and_revocation_private(app):
    owner, android, device = linked(app)
    face, plate = payload(), payload(tipo="placa", placa="ABC1234")
    for event in (face, plate):
        assert android.post(UPLOAD, json=event).status_code == 201
    other = browser(app, 2)
    watch = f"{HOME}/controles/{device}/ao-vivo"
    revoke = f"{HOME}/controles/{device}/revogar"
    assert revoke in owner.get(HOME).text
    pending = form(owner, HOME + "/controles", nome="Vínculo pendente")
    code = re.search(r"<code>([A-Z0-9 ]{14})</code>", pending.text)[1]
    for headers in ({}, {"X-Requested-With": "RelatosIA"}):
        page = other.get(HOME, headers=headers)
        assert page.status_code == 200 and page.cache_control.no_store
        assert "Compartilhado pelo Agro" in page.text and watch in page.text
        assert "RC de teste" in page.text and revoke not in page.text
        assert "Vínculo pendente" not in page.text and code not in page.text
        assert android.environ_base["HTTP_AUTHORIZATION"].split()[1] not in page.text
        assert "0 relatos" in page.text and "0 pendentes" in page.text
        assert face["id"] not in page.text and plate["placa"] not in page.text
    for event in (face, plate):
        assert other.get(f"{HOME}/{event['id']}/imagem").status_code == 404
    assert form(other, revoke).status_code == 404
    assert other.get(watch).status_code == 204
    assert form(owner, revoke).status_code == 303
    assert other.get(watch).status_code == 404
    assert device not in other.get(HOME).text
    assert owner.get(f"{HOME}/{face['id']}/imagem").status_code == 200


def test_read_only_agro_viewer_and_loss_of_permission(app):
    _, android, device = linked(app)
    watch = f"{HOME}/controles/{device}/ao-vivo"
    with app.app_context():
        db.session.get(Usuario, 2).tipo_usuario = "visualizador"
        db.session.add(CentralTiUsuarioConfiguracao(usuario_id=2))
        for code in ("area:agro", "agro.relatos_ia.consultar"):
            db.session.add(CentralTiUsuarioSelecao(usuario_id=2, codigo=code))
        db.session.commit()
    reader = browser(app, 2)
    page = reader.get(HOME)
    assert watch in page.text and "Gerar código" not in page.text and "Revogar" not in page.text
    assert reader.get(watch).status_code == 204
    assert form(reader, HOME + "/controles", nome="Sem edição").status_code == 403
    assert form(reader, f"{HOME}/controles/{device}/revogar").status_code == 403
    session = str(uuid4())
    assert send_live(android, session, "open").json["assistindo"]
    assert send_live(android, session, "frame", frame()).status_code == 200
    assert reader.get(watch).data == frame()
    with app.app_context():
        CentralTiUsuarioSelecao.query.filter_by(usuario_id=2, codigo="agro.relatos_ia.consultar").delete()
        db.session.commit()
    assert reader.get(HOME).status_code == reader.get(watch).status_code == 403


@pytest.mark.parametrize("owner_city,viewer_city,visible", [
    (None, None, True), (1, 1, True), (1, 2, False), (1, None, False), (None, 1, False),
])
def test_live_scope_respects_municipal_and_corporate_boundaries(app, owner_city, viewer_city, visible):
    with app.app_context():
        for n in (1, 2):
            db.session.add(Prefeitura(id=n, nome=f"Cidade {n}", slug=f"cidade-{n}"))
        owner, reader = (db.session.get(Usuario, n) for n in (1, 2))
        owner.tipo_usuario = "operario"
        reader.tipo_usuario = "visualizador"
        owner.trabalha_agro = reader.trabalha_agro = True
        owner.prefeitura_id, reader.prefeitura_id = owner_city, viewer_city
        db.session.commit()
    owner, _, device = linked(app)
    reader = browser(app, 2)
    watch = f"{HOME}/controles/{device}/ao-vivo"
    assert watch in owner.get(HOME).text
    assert (watch in reader.get(HOME).text) is visible
    assert reader.get(watch).status_code == (204 if visible else 404)


def test_permission_alone_does_not_make_unassigned_municipal_viewer_corporate(app):
    _, _, device = linked(app)
    with app.app_context():
        db.session.add(CentralTiUsuarioConfiguracao(usuario_id=3))
        for code in ("area:agro", "agro.relatos_ia.consultar"):
            db.session.add(CentralTiUsuarioSelecao(usuario_id=3, codigo=code))
        db.session.commit()
    reader = browser(app, 3)
    page = reader.get(HOME)
    assert page.status_code == 200 and device not in page.text
    assert reader.get(f"{HOME}/controles/{device}/ao-vivo").status_code == 404


def test_live_demand_shared_no_writes_and_revoke(app):
    web, android, device = linked(app)
    session = str(uuid4())
    watch = f"{HOME}/controles/{device}/ao-vivo"
    assert android.get(watch).status_code == 401
    assert send_live(app.test_client(), session, "open").status_code == 401
    other = browser(app, 2)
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
    assert other.get(watch).data == jpeg_data
    assert form(web, f"{HOME}/controles/{device}/revogar").status_code == 303
    assert send_live(android, session, "ping").status_code == 401
    assert web.get(watch).status_code == 404
    assert other.get(watch).status_code == 404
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
        initial = store.watch(device)
        assert initial.status_code == 204
        assert store.publish(device, session, "open", b"")
    script = """
import sys
from flask import Flask
from app.modules.agro import ao_vivo
ao_vivo.monotonic = lambda: 100
worker = ao_vivo.LivePreview(sys.argv[1])
assert worker.publish(sys.argv[2], sys.argv[3], 'frame', sys.stdin.buffer.read(), 4)
with Flask('test').test_request_context():
    print(worker.watch(sys.argv[2]).headers['X-Live-Revision'])
"""
    child = subprocess.run([sys.executable, "-B", "-c", script, str(tmp_path), device, session],
                           input=frame(), stdout=subprocess.PIPE, check=True, timeout=15)
    assert store.publish(device, session, "frame", frame((320, 180)), 3)
    with app.test_request_context():
        latest = store.watch(device)
        assert latest.data == frame()
        revision = int(child.stdout.splitlines()[-1])
        assert int(initial.headers["X-Live-Revision"]) < revision < int(latest.headers["X-Live-Revision"])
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
            # Both deadlines advance. All metadata and JPEG bytes are unchanged.
            after = (tmp_path / device).read_bytes()
            header = ao_vivo._VIEWER.size
            assert before[:header] != after[:header] and before[header:] == after[header:]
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


@pytest.mark.parametrize("shared", [False, True])
def test_live_sequence_negotiation_late_frames_and_ttls(app, monkeypatch, tmp_path, shared):
    now = 100
    monkeypatch.setattr(ao_vivo, "monotonic", lambda: now)
    monkeypatch.setattr(mobile, "time", SimpleNamespace(time=lambda: now))
    web, android, device = linked(app)
    if shared:
        app.extensions["agro_live"] = ao_vivo.LivePreview(tmp_path)
    watch = f"{HOME}/controles/{device}/ao-vivo"
    session = str(uuid4())
    ready = {"assistindo": True, "sequencia": True}
    waiting = web.get(watch)
    assert waiting.status_code == 204 and "ETag" not in waiting.headers
    assert send_live(android, session, "open", version=2).json == ready
    assert send_live(android, session, "ping", version=2).json == ready
    assert send_live(android, session, "ping").json == {"assistindo": True}
    latest, old = frame((1280, 720)), frame((320, 180))
    assert send_live(android, session, "frame", latest, version=2, seq=7).json == ready
    shown = web.get(watch)
    assert shown.status_code == 200 and shown.data == latest
    now += 3
    for seq in (5, 7, None):
        assert send_live(android, session, "frame", old, version=2, seq=seq).json == ready
    assert send_live(android, session, "frame", old).json == {"assistindo": True}
    repeated = web.get(watch, headers={"If-None-Match": shown.headers["ETag"]})
    assert repeated.status_code == 204 and repeated.headers["ETag"] == shown.headers["ETag"]
    assert repeated.headers["X-Frame-Age-Ms"] == "3000"
    unchanged = web.get(watch)
    assert unchanged.data == latest and unchanged.headers["ETag"] == shown.headers["ETag"]
    now += 1
    expired = web.get(watch)
    assert expired.status_code == 204 and "ETag" not in expired.headers
    assert send_live(android, session, "frame", old, version=2, seq=6).json == ready
    assert web.get(watch).status_code == 204
    responses = (waiting, shown, repeated, unchanged, expired)
    revisions = [int(response.headers["X-Live-Revision"]) for response in responses]
    assert revisions == sorted(set(revisions))
    for response in responses:
        assert session not in str(response.headers)
        assert response.cache_control.no_store
    now += 7
    assert send_live(android, session, "frame", old, version=2, seq=6).json == {
        "assistindo": False, "sequencia": True,
    }
    now += 1
    assert send_live(android, session, "ping", version=2).status_code == 409
    new = str(uuid4())
    assert web.get(watch).status_code == 204
    assert send_live(android, new, "open", version=2).json == ready
    assert send_live(android, new, "frame", old, version=2, seq=1).json == ready
    assert send_live(android, session, "frame", latest, version=2, seq=8).status_code == 409
    assert web.get(watch).data == old
    assert send_live(android, new, "stop").status_code == 200
    stopped = web.get(watch)
    assert stopped.status_code == 204 and "ETag" not in stopped.headers
    assert int(stopped.headers["X-Live-Revision"]) > revisions[-1]


def test_live_sequence_input_bounds_burst_and_legacy_limits(app, monkeypatch):
    now = 100
    monkeypatch.setattr(ao_vivo, "monotonic", lambda: now)
    monkeypatch.setattr(mobile, "time", SimpleNamespace(time=lambda: now))
    web, android, device = linked(app)
    watch = f"{HOME}/controles/{device}/ao-vivo"
    session = str(uuid4())
    raw = frame((720, 1280))
    assert web.get(watch).status_code == 204
    assert send_live(android, session, "open", version=2).json["sequencia"] is True
    for seq in ("", -1, 0, "1.5", "2,1", 2147483648, "0x05", "9" * 1024):
        assert send_live(android, session, "frame", raw, version=2, seq=seq).status_code == 400
    assert send_live(android, session, "frame", raw, version=2).status_code == 413
    assert send_live(android, session, "frame", frame((1281, 360)), version=2, seq=1).status_code == 413
    assert send_live(android, session, "frame", b"x" * 131073, version=2, seq=1).status_code == 413
    assert send_live(android, session, "frame", b"bad", version=2, seq=1).status_code == 400
    now += 1
    for seq in range(1, 17):
        assert send_live(android, session, "frame", raw, version=2, seq=seq).status_code == 200
    assert send_live(android, session, "frame", raw, version=2, seq=17).status_code == 429
    assert send_live(android, session, "frame", raw, version=2, seq=16).status_code == 200
    now += 1
    assert send_live(android, session, "frame", raw, version=2, seq=2147483647).status_code == 200
    assert send_live(android, session, "stop", version=2).status_code == 200
    legacy = str(uuid4())
    assert send_live(android, legacy, "open").json == {"assistindo": True}
    assert send_live(android, legacy, "frame", frame()).json == {"assistindo": True}
    assert web.get(watch).data == frame()


def test_live_concurrent_publishers_keep_highest_sequence(app, tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    stores = [ao_vivo.LivePreview(tmp_path) for _ in range(2)]
    session, device = str(uuid4()), str(uuid4())
    with app.test_request_context():
        assert stores[0].watch(device).status_code == 204
    assert stores[0].publish(device, session, "open", b"")
    frames = [frame((800 + n, 450)) for n in range(8)]
    barrier = Barrier(len(frames), timeout=5)

    def publish(n):
        barrier.wait()
        return stores[n % 2].publish(device, session, "frame", frames[n], n + 1)

    with ThreadPoolExecutor(max_workers=len(frames)) as pool:
        assert all(pool.map(publish, range(len(frames))))
    with app.test_request_context():
        assert stores[0].watch(device).data == frames[-1]


AVC = {"X-Live-Video": "avc"}
AVC_READY = {"assistindo": True, "sequencia": True, "avc": True}


def avc_record(pts, flag=0, data=None):
    if data is None:
        data = b"\x00\x00\x00\x01\x65\x88" if flag else b"\x00\x00\x01\x41\x80"
    return struct.pack("!BQI", flag, pts, len(data)) + data


def video(client, session, seq, body, version=2):
    return send_live(client, session, "video", body, "application/octet-stream", version=version, seq=seq)


def packets(response):
    assert response.status_code == 200 and response.mimetype == "application/octet-stream"
    assert "X-Live-Stream" in response.headers and "X-Frame-Age-Ms" in response.headers
    assert response.cache_control.no_store and "ETag" not in response.headers
    result = []
    offset = 0
    while offset < len(response.data):
        seq, size = struct.unpack_from("!II", response.data, offset)
        offset += 8
        result.append((seq, response.data[offset:offset + size]))
        offset += size
    assert offset == len(response.data)
    return result


@pytest.mark.parametrize("shared", [False, True])
def test_avc_bidirectional_negotiation_reorder_and_jpeg_fallback(app, monkeypatch, tmp_path, shared):
    now = 100
    monkeypatch.setattr(ao_vivo, "monotonic", lambda: now)
    monkeypatch.setattr(mobile, "time", SimpleNamespace(time=lambda: now))
    web, android, device = linked(app)
    if shared:
        app.extensions["agro_live"] = ao_vivo.LivePreview(tmp_path)
    watch = f"{HOME}/controles/{device}/ao-vivo"
    session = str(uuid4())
    assert send_live(android, session, "open", version=2).json == {"assistindo": False, "sequencia": True}
    assert web.get(watch, headers=AVC).status_code == 204
    assert send_live(android, session, "open", version=2).json == AVC_READY
    assert send_live(android, session, "ping", version=2).json == AVC_READY
    assert send_live(android, session, "ping").json == {"assistindo": True}
    assert send_live(android, session, "frame", frame(), seq=1, version=2).json == AVC_READY
    assert web.get(watch, headers=AVC).data == frame()

    # The first delta batch beats the keyframe to a different worker.
    delta = avc_record(40000) + avc_record(73333)
    key = avc_record(0, 1)
    assert video(android, session, 3, delta).json == AVC_READY
    waiting = web.get(watch, headers=AVC)
    assert waiting.status_code == 204 and "ETag" not in waiting.headers
    stream = waiting.headers["X-Live-Stream"]
    assert stream != session and session not in str(waiting.headers)
    if shared:
        app.extensions["agro_live"] = ao_vivo.LivePreview(tmp_path)
    now += 0.25
    assert video(android, session, 2, key).json == AVC_READY
    initial = web.get(watch, headers=AVC)
    assert packets(initial) == [(2, key), (3, delta)]
    assert initial.headers["X-Live-Stream"] == stream
    assert initial.headers["X-Frame-Age-Ms"] == "250"
    cursor = {**AVC, "X-Live-Stream": stream, "X-Live-After": "3"}
    same = web.get(watch, headers=cursor)
    assert same.status_code == 204 and same.headers["X-Live-Stream"] == stream
    assert same.headers["X-Frame-Age-Ms"] == "250"
    assert int(same.headers["X-Live-Revision"]) > int(initial.headers["X-Live-Revision"])

    fourth, fifth, sixth = avc_record(110000), avc_record(143333), avc_record(180000, 1)
    assert video(android, session, 5, fifth).json == AVC_READY
    assert packets(web.get(watch, headers=cursor)) == [(5, fifth)]
    assert video(android, session, 4, fourth).json == AVC_READY
    assert video(android, session, 4, key).json == AVC_READY  # duplicate cannot replace data
    assert packets(web.get(watch, headers=cursor)) == [(4, fourth), (5, fifth)]
    assert video(android, session, 6, sixth).json == AVC_READY
    assert packets(web.get(watch, headers={**cursor, "X-Live-Stream": "obsolete"})) == [(6, sixth)]
    assert send_live(android, session, "frame", frame(), version=2, seq=5).json == AVC_READY
    assert packets(web.get(watch, headers=AVC)) == [(6, sixth)]

    now += 0.9
    assert send_live(android, session, "frame", frame(), version=2, seq=7).json == AVC_READY
    assert video(android, session, 6, sixth).json == AVC_READY
    jpeg = web.get(watch, headers=AVC)
    assert jpeg.data == frame() and "X-Live-Stream" not in jpeg.headers
    assert video(android, session, 8, key).json == AVC_READY
    resumed = web.get(watch, headers=cursor)
    assert packets(resumed) == [(8, key)] and resumed.headers["X-Live-Stream"] != stream
    plain = web.get(watch)
    assert plain.status_code == 204 and "X-Live-Stream" not in plain.headers
    jpeg_only = {"assistindo": True, "sequencia": True}
    assert video(android, session, 9, delta).json == jpeg_only
    assert send_live(android, session, "frame", frame(), version=2, seq=10).json == jpeg_only
    assert web.get(watch).data == frame()
    now += ao_vivo.FRAME_TTL / 2
    assert web.get(watch, headers=AVC).data == frame()
    assert send_live(android, session, "ping", version=2).json == jpeg_only
    now += ao_vivo.FRAME_TTL / 2
    assert video(android, session, 11, key).json == AVC_READY
    assert send_live(android, session, "stop", version=2).status_code == 200
    stopped = web.get(watch, headers=AVC)
    assert stopped.status_code == 204 and "X-Live-Stream" not in stopped.headers


@pytest.mark.parametrize("shared", [False, True])
def test_live_mixed_viewers_share_one_format_until_last_jpeg_poll_expires(app, monkeypatch, tmp_path, shared):
    now = 100
    monkeypatch.setattr(ao_vivo, "monotonic", lambda: now)
    monkeypatch.setattr(mobile, "time", SimpleNamespace(time=lambda: now))
    viewer, android, device = linked(app)
    legacy = browser(app, 2)
    if shared:
        app.extensions["agro_live"] = ao_vivo.LivePreview(tmp_path)
    watch = f"{HOME}/controles/{device}/ao-vivo"
    session = str(uuid4())
    jpeg_only = {"assistindo": True, "sequencia": True}
    key = avc_record(0, 1)
    assert viewer.get(watch, headers=AVC).status_code == 204
    assert send_live(android, session, "open", version=2).json == AVC_READY
    assert video(android, session, 1, key).json == AVC_READY
    first = viewer.get(watch, headers=AVC)
    assert packets(first) == [(1, key)]

    # A JPEG-only viewer joins. Alternating polls must not keep switching the encoder.
    assert legacy.get(watch).status_code == 204
    if shared:
        app.extensions["agro_live"] = ao_vivo.LivePreview(tmp_path)
    assert viewer.get(watch, headers=AVC).status_code == 204
    raw = frame()
    assert send_live(android, session, "frame", raw, version=2, seq=2).json == jpeg_only
    jpeg = legacy.get(watch)
    assert jpeg.data == viewer.get(watch, headers=AVC).data == raw
    cached = {"If-None-Match": jpeg.headers["ETag"]}
    now += 3
    assert legacy.get(watch, headers=cached).status_code == 204
    if shared:
        before = (tmp_path / device).read_bytes()
        app.extensions["agro_live"] = ao_vivo.LivePreview(tmp_path)
    now += 0.5
    assert viewer.get(watch, headers={**AVC, **cached}).status_code == 204
    if shared:
        after = (tmp_path / device).read_bytes()
        assert ao_vivo._VIEWER.unpack_from(after) == (now + ao_vivo.FRAME_TTL, now - 0.5 + ao_vivo.FRAME_TTL)
        assert after[ao_vivo._VIEWER.size:] == before[ao_vivo._VIEWER.size:]

    # Only AVC polls remain. The last conditional JPEG read extended its lease.
    now += 1
    assert send_live(android, session, "frame", raw, version=2, seq=3).json == jpeg_only
    assert viewer.get(watch, headers=AVC).data == raw
    now += 2.5
    assert send_live(android, session, "ping", version=2).json == AVC_READY
    assert viewer.get(watch, headers=AVC).data == raw
    assert video(android, session, 4, key).json == AVC_READY
    resumed = viewer.get(watch, headers=AVC)
    assert packets(resumed) == [(4, key)]
    assert resumed.headers["X-Live-Stream"] != first.headers["X-Live-Stream"]
    now += ao_vivo.FRAME_TTL
    assert send_live(android, session, "ping", version=2).json == {"assistindo": False, "sequencia": True}


def test_avc_window_size_ttl_demand_revocation_and_access(app, tmp_path, monkeypatch):
    now = 100
    monkeypatch.setattr(ao_vivo, "monotonic", lambda: now)
    monkeypatch.setattr(mobile, "time", SimpleNamespace(time=lambda: now))
    web, android, device = linked(app)
    app.extensions["agro_live"] = store = ao_vivo.LivePreview(tmp_path)
    watch = f"{HOME}/controles/{device}/ao-vivo"
    session = str(uuid4())
    assert web.get(watch, headers=AVC).status_code == 204
    assert send_live(android, session, "open", version=2).json == AVC_READY
    payload = b"\x00\x00\x00\x01\x65" + b"x" * (192 * 1024 - 18)
    for seq in range(1, 11):
        assert video(android, session, seq, avc_record(seq, int(seq <= 3), payload)).json == AVC_READY
    received = web.get(watch, headers=AVC)
    assert [seq for seq, data in packets(received)] == list(range(3, 11))
    assert len(received.data) == 8 * (192 * 1024 + 8)
    assert (tmp_path / device).read_bytes().count(payload) == 8
    assert browser(app, uid=2).get(watch, headers=AVC).data == received.data
    assert browser(app, uid=3).get(watch, headers=AVC).status_code == 403
    assert app.test_client().get(watch, headers=AVC).status_code == 401
    now += 1.5
    store.sweep()
    assert payload not in (tmp_path / device).read_bytes()
    assert video(android, session, 9, avc_record(9, 1)).json == AVC_READY
    expired = web.get(watch, headers=AVC)
    assert expired.status_code == 204 and "X-Live-Stream" not in expired.headers
    now += 4
    assert video(android, session, 11, avc_record(11, 1)).json == {"assistindo": False, "sequencia": True}
    assert web.get(watch, headers=AVC).status_code == 204
    assert video(android, session, 12, avc_record(12, 1)).json == AVC_READY
    assert form(web, f"{HOME}/controles/{device}/revogar").status_code == 303
    assert not (tmp_path / device).exists()
    assert web.get(watch, headers=AVC).status_code == 404
    assert video(android, session, 13, avc_record(13, 1)).status_code == 401
    with app.app_context():
        assert not AgroRelatoIA.query.count()


def test_avc_record_and_envelope_validation(app):
    web, android, device = linked(app)
    session = str(uuid4())
    watch = f"{HOME}/controles/{device}/ao-vivo"
    assert web.get(watch, headers=AVC).status_code == 204
    assert send_live(android, session, "open", version=2).json == AVC_READY
    valid = avc_record(0, 1)
    assert video(android, session, 1, valid, version=None).status_code == 400
    assert video(android, session, None, valid).status_code == 400
    assert video(android, session, 0, valid).status_code == 400
    assert send_live(android, session, "video", valid, version=2, seq=1).status_code == 415
    assert video(android, session, 1, b"x" * 196609).status_code == 413
    invalid = [
        b"", b"bad", valid[:-1], valid + b"x", avc_record(0, 2), avc_record(2**53),
        avc_record(1) + avc_record(1), avc_record(2) + avc_record(1), avc_record(0, 1, b""),
        avc_record(0, 1, b"bad-prefix"), avc_record(0, 1, b"\x00\x00\x01"),
        avc_record(0, 1, b"\x00\x00\x01\xff"), b"".join(avc_record(i) for i in range(11)),
    ]
    for data in invalid:
        assert video(android, session, 1, data).status_code == 400
    assert web.get(watch, headers=AVC).status_code == 204
    batch = valid + b"".join(avc_record(i * 33333) for i in range(1, 10))
    assert video(android, session, 1, batch).json == AVC_READY
    assert packets(web.get(watch, headers=AVC)) == [(1, batch)]
    assert web.get(watch, headers={**AVC, "X-Live-After": "-1"}).status_code == 400
