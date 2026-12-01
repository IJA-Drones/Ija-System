from datetime import date, time
from hashlib import sha256
from time import time as now
from uuid import uuid4

import pytest

from app import create_app
from app.extensions import db
from app.models import Equipe, OrdemServico, OsAnaliseLarvascan, Prefeitura, Solicitacao, Usuario
from app.modules.larvascan.routes import MODEL_FILES, VERSIONS
from config import Config


@pytest.fixture()
def application(monkeypatch):
    monkeypatch.setattr(Config, "SQLALCHEMY_DATABASE_URI", "sqlite:///:memory:")
    monkeypatch.setattr(Config, "SECRET_KEY", "larvascan-isolated-validation-secret")
    monkeypatch.setattr(Config, "AUDIT_SKYBOX_ENABLED", False)
    monkeypatch.setenv("FLASK_DEBUG", "1")
    app = create_app()
    app.config.update(TESTING=True, CSRF_PROTECTION_ENABLED=True)
    with app.app_context():
        db.create_all()
        db.session.add_all([Prefeitura(id=10, nome="Cidade A", slug="cidade-a"),
                            Prefeitura(id=11, nome="Cidade B", slug="cidade-b")])
        db.session.flush()
        db.session.add_all([
            Usuario(id=101, login="uvis-a", nome_uvis="UVIS A", tipo_usuario="uvis", senha_hash="hash", prefeitura_id=10),
            Usuario(id=102, login="uvis-b", nome_uvis="UVIS B", tipo_usuario="uvis", senha_hash="hash", prefeitura_id=11),
            Equipe(id=103, nome_equipe="Equipe A", prefeitura_id=10, ativa=True),
            Usuario(id=106, login="dev-teste", nome_uvis="Dev Teste", tipo_usuario="dev", senha_hash="hash"),
            Usuario(id=107, login="admin-teste", nome_uvis="Admin Teste", tipo_usuario="admin", senha_hash="hash"),
        ])
        db.session.flush()
        db.session.add(Solicitacao(id=104, prefeitura_id=10, usuario_id=101, equipe_id=103,
                                   data_agendamento=date(2026, 11, 24), hora_agendamento=time(9, 0),
                                   foco="Piscina", status="CONCLUÍDO", cep="05335120", logradouro="Rua Teste",
                                   bairro="Bairro Teste", cidade="Cidade A", uf="SP"))
        db.session.flush()
        db.session.add(OrdemServico(id=105, solicitacao_id=104, equipe_id=103,
                                   video="webdav://os/104/trecho.mp4", imagem_principal="webdav://os/104/foto.jpg"))
        db.session.commit()
    yield app
    with app.app_context():
        db.session.remove()
        db.drop_all()


def _browser(app, user_id):
    client = app.test_client()
    with client.session_transaction() as session:
        session["_user_id"] = str(user_id)
        session["_fresh"] = True
        session["_ija_csrf"] = "larvascan-test-csrf"
        instant = now()
        session["_ija_security"] = {"created_at": instant, "last_activity": instant,
                                    "csrf": "session-test-csrf", "login_endpoint": "auth.login"}
    return client


def _data():
    return {"id": str(uuid4()), "fonte": "video", "referencia": sha256(b"webdav://os/104/trecho.mp4").hexdigest(),
            "tempo_ms": 1500, "modelos": VERSIONS, "busca_larvas": False,
            "marcacoes": [{"classe": "agua_visivel", "caixa": [.2, .3, .4, .3], "confianca": .85, "movimento": False}]}


BASE = "/relatorios-coleta-imagens"
CENTRAL = "/larvascan"
PAGE = BASE + "/os/104/larvascan"
SAVE = PAGE + "/marcacoes"
CSRF = {"X-CSRFToken": "larvascan-test-csrf"}


def test_only_dev_can_open_larvascan_and_its_models(application):
    anon = application.test_client()
    model = BASE + "/larvascan/recursos/" + sorted(MODEL_FILES)[0]
    status = BASE + "/larvascan/modelos"
    assert anon.get(PAGE).status_code == 302
    assert anon.get(CENTRAL).status_code == 302
    assert anon.get(model).status_code == 302
    for user_id in (101, 102, 107):
        other = _browser(application, user_id)
        report = other.get(BASE)
        assert report.status_code == 200 and b"Analisar com IA" not in report.data
        assert b"Central LarvaScan" not in report.data
        assert other.get(CENTRAL).status_code == 403
        assert other.get(PAGE).status_code == 403
        assert other.get(status).status_code == 403
        assert other.head(model).status_code == 403
        assert other.post(SAVE, json=_data(), headers=CSRF).status_code == 403

    dev = _browser(application, 106)
    page = dev.get(PAGE)
    assert page.status_code == 200
    assert b"/os/104/video" in page.data and b"webdav://" not in page.data
    assert b"Ordem de servi" in page.data and b"#104" in page.data and b"workspace.js" in page.data
    report = dev.get(BASE)
    assert b"Analisar com IA" in report.data and b'href="/larvascan"' in report.data
    assert dev.get(status).json["versao"] == VERSIONS["versao"]
    assert dev.head(model).content_length > 1_000_000
    assert dev.get(BASE + "/larvascan/recursos/models/current.json").status_code == 404


def test_central_lists_recent_media_and_opens_the_existing_workspace(application):
    with application.app_context():
        db.session.add_all([
            Solicitacao(id=os_id, prefeitura_id=10, usuario_id=101, equipe_id=103,
                        data_agendamento=date(2026, 11, 25), hora_agendamento=time(9, 0),
                        foco="Piscina", status="CONCLUÍDO", cep="05335120", logradouro="Rua Teste",
                        bairro="Bairro Teste", cidade="Cidade A", uf="SP")
            for os_id in (108, 109)
        ])
        db.session.flush()
        db.session.add_all([
            OrdemServico(solicitacao_id=108, equipe_id=103, video="skybox://os/108/video.mp4"),
            OrdemServico(solicitacao_id=109, equipe_id=103, outras_imagens="[]"),
        ])
        db.session.commit()

    dev = _browser(application, 106)
    central = dev.get(CENTRAL)
    assert central.status_code == 200 and b"Central LarvaScan" in central.data
    assert b"Analisar OS 108" in central.data and b"Analisar OS 104" in central.data
    assert b"Analisar OS 109" not in central.data and b"skybox://" not in central.data
    lookup = dev.get(CENTRAL, query_string={"os_id": "OS #104"})
    assert lookup.status_code == 302 and lookup.location == PAGE
    assert b"Voltar" in dev.get(lookup.location).data
    assert dev.get(CENTRAL, query_string={"os_id": "109"}).status_code == 302
    assert b"indispon" in dev.get(CENTRAL, query_string={"os_id": "999"}).data
    assert b"Informe um n" in dev.get(CENTRAL, query_string={"os_id": "2147483648"}).data


def test_save_is_scoped_idempotent_and_keeps_field_verdict(application):
    dev = _browser(application, 106)
    payload = _data()
    assert dev.get(PAGE.replace("/104/", "/999/")).status_code == 404
    assert dev.post(SAVE.replace("/104/", "/999/"), json=payload, headers=CSRF).status_code == 404
    assert dev.post(SAVE, json=payload).status_code == 403
    assert dev.post(SAVE, json={**payload, "referencia": "mudou"}, headers=CSRF).status_code == 409
    assert dev.post(SAVE, json=payload, headers=CSRF).status_code == 201
    assert dev.post(SAVE, json=payload, headers=CSRF).status_code == 200
    assert dev.post(SAVE, json={**payload, "tempo_ms": 2000}, headers=CSRF).status_code == 409
    assert b"1500" in dev.get(PAGE).data
    with application.app_context():
        record = OsAnaliseLarvascan.query.one()
        assert record.ordem_servico_id == 105 and record.usuario_id == 106
        assert record.marcacoes == payload["marcacoes"]
        assert db.session.get(OrdemServico, 105).larva_visualizada is None
