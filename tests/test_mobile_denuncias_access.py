"""Bearer authorization regressions with disposable municipal data only."""

import pytest
from flask import Blueprint, Flask
from flask_login import LoginManager

from app.extensions import db
from app.models import (CentralTiPerfilConfiguracao, CentralTiSelecao, Denuncia,
                        Prefeitura, Usuario)
from app.modules.denuncias.service import build_denuncias_uvis_query, can_access_denuncia
from app.modules.gestao_ti.permissions import register_permission_security
from app.modules.mobile.routes import issue_token, register_routes
# Register the models queried by the real dashboard before create_all.
from app.modules.vigilancia import agent_tracking, planning_models  # noqa: F401


@pytest.fixture(params=[False, True], ids=["legacy", "central-ti"])
def mobile(request):
    app = Flask(__name__)
    app.config.update(TESTING=True, SECRET_KEY="isolated-mobile-access-test-key-1234567890",
        SQLALCHEMY_DATABASE_URI="sqlite:///:memory:", SQLALCHEMY_TRACK_MODIFICATIONS=False,
        CENTRAL_TI_ENABLED=request.param, CENTRAL_TI_ENFORCE_PERMISSIONS=request.param,
        VIGILANCIA_IMPORT_ENABLED=True)
    db.init_app(app)
    manager = LoginManager(app)
    manager.user_loader(lambda uid: db.session.get(Usuario, int(uid)))
    bp = Blueprint("main", __name__)
    register_permission_security(bp)
    register_routes(bp)
    app.register_blueprint(bp)
    with app.app_context():
        db.create_all()
        db.session.add_all([Prefeitura(id=i, nome=f"Cidade {i}", slug=f"cidade-{i}") for i in (1, 2)])
        specs = {"a": ("uvis", 1), "b": ("uvis", 1), "other": ("uvis", 2),
                 "agent": ("agente_endemias", 1), "viewer": ("visualizador", 1),
                 "regional": ("regional", 1), "unlinked": ("uvis", None)}
        users = {}
        for key, (role, tenant) in specs.items():
            users[key] = Usuario(nome_uvis=key, login=key, senha_hash="unused",
                                 tipo_usuario=role, prefeitura_id=tenant, regiao="NORTE")
            db.session.add(users[key])
        db.session.flush()
        reports = [
            ("a", 1, users["a"].id, Denuncia.STATUS_ENCAMINHADA_UVIS, "NORTE"),
            ("b", 1, users["b"].id, Denuncia.STATUS_ENCAMINHADA_UVIS, "SUL"),
            ("unassigned", 1, None, Denuncia.STATUS_RECEBIDA, "NORTE"),
            ("other", 2, users["other"].id, Denuncia.STATUS_ENCAMINHADA_UVIS, "NORTE"),
            # Inconsistent legacy association must not bypass the municipality.
            ("wrong-tenant", 2, users["a"].id, Denuncia.STATUS_ENCAMINHADA_UVIS, "NORTE"),
            ("closed", 1, users["a"].id, Denuncia.STATUS_ARQUIVADA, "NORTE"),
            ("wrong-status", 1, users["a"].id, Denuncia.STATUS_RECEBIDA, "NORTE"),
        ]
        for key, tenant, owner, status, region in reports:
            db.session.add(Denuncia(protocolo=key, prefeitura_id=tenant, uvis_usuario_id=owner,
                status=status, coordenadoria=region, tipo_visita="Aedes", foco="Teste",
                logradouro=f"Rua exclusiva {key}", numero="1", bairro="Teste", cidade="Teste", uf="SP",
                cidadao_nome="Pessoa fictícia", cidadao_cpf="00000000000", cidadao_rg="",
                cidadao_telefone="00000000000"))
        if request.param:
            grants = {
                "uvis": ["area:prefeitura", "prefeitura.denuncias.consultar"],
                "regional": ["area:prefeitura", "prefeitura.denuncias.consultar"],
                "visualizador": [],
                # Even broad grants do not give agents web access to complaints.
                "agente_endemias": ["area:prefeitura", "prefeitura.denuncias.consultar",
                    "prefeitura.vigilancia.consultar", "prefeitura.vigilancia.editar"],
            }
            for role, codes in grants.items():
                db.session.add(CentralTiPerfilConfiguracao(perfil_codigo=role, versao=2))
                db.session.add_all([CentralTiSelecao(perfil_codigo=role, codigo=code) for code in codes])
        db.session.commit()
        ids = {key: user.id for key, user in users.items()}
        tokens = {key: issue_token(user) for key, user in users.items()}
    yield app, app.test_client(), ids, tokens
    with app.app_context():
        db.session.remove()
        db.drop_all()
        db.engine.dispose()


def panel(mobile, key, query=""):
    return mobile[1].get("/api/mobile/agente/painel" + query,
                         headers={"Authorization": "Bearer " + mobile[3][key]})


@pytest.mark.parametrize("key", ["a", "b", "other"])
def test_uvis_receives_only_its_web_authorized_open_reports(mobile, key):
    response = panel(mobile, key)
    assert response.status_code == 200
    assert "no-store" in response.headers["Cache-Control"]
    rows = response.json["ocorrencias"]
    assert [row["protocolo"] for row in rows] == [key]
    with mobile[0].test_request_context():
        user = db.session.get(Usuario, mobile[2][key])
        web_ids = {row.id for row in build_denuncias_uvis_query(user, {}).all()}
        assert {row["id"] for row in rows} <= web_ids
        assert all(can_access_denuncia(user, db.session.get(Denuncia, row["id"])) for row in rows)


def test_request_parameters_cannot_select_another_uvis_or_municipality(mobile):
    response = panel(mobile, "a", f"?prefeitura_id=2&uvis_usuario_id={mobile[2]['b']}&demo=true")
    assert response.status_code == 200
    assert [row["protocolo"] for row in response.json["ocorrencias"]] == ["a"]
    assert "Rua exclusiva b" not in response.text
    assert "Rua exclusiva unassigned" not in response.text
    assert "Rua exclusiva wrong-tenant" not in response.text


def test_bearer_owner_takes_precedence_over_another_logged_in_uvis(mobile):
    with mobile[1].session_transaction() as session:
        session["_user_id"] = str(mobile[2]["b"])
        session["_fresh"] = True
    response = panel(mobile, "a")
    assert response.status_code == 200
    assert [row["protocolo"] for row in response.json["ocorrencias"]] == ["a"]


def test_missing_or_invalid_bearer_is_rejected(mobile):
    assert mobile[1].get("/api/mobile/agente/painel").status_code == 401
    assert mobile[1].get("/api/mobile/agente/painel", headers={"Authorization": "Bearer invalid"}).status_code == 401


def test_unprivileged_profile_cannot_open_dashboard(mobile):
    assert panel(mobile, "viewer").status_code == 403


def test_unlinked_uvis_does_not_inherit_municipal_reports(mobile):
    response = panel(mobile, "unlinked")
    assert response.status_code == 200
    assert response.json["ocorrencias"] == []


def test_regional_scope_is_preserved(mobile):
    response = panel(mobile, "regional")
    assert response.status_code == 200
    assert {row["protocolo"] for row in response.json["ocorrencias"]} == {"a", "unassigned", "wrong-status"}


def test_agent_panel_never_includes_complaints_even_with_broad_grants(mobile):
    response = panel(mobile, "agent")
    assert response.status_code == 200
    assert response.json["ocorrencias"] == []


@pytest.mark.parametrize("key", ["a", "viewer"])
@pytest.mark.parametrize("path", ["/api/mobile/agente/visitas", "/api/mobile/agente/visitas/ficticia/midias"])
def test_non_agents_cannot_use_agent_write_routes(mobile, key, path):
    response = mobile[1].post(path, json={}, headers={"Authorization": "Bearer " + mobile[3][key]})
    assert response.status_code == 403


def test_existing_bearer_respects_permission_revocation(mobile):
    app = mobile[0]
    if not app.config["CENTRAL_TI_ENABLED"]:
        pytest.skip("Individual grants require Central TI enforcement")
    assert panel(mobile, "a").status_code == 200
    with app.app_context():
        CentralTiSelecao.query.filter_by(perfil_codigo="uvis", codigo="prefeitura.denuncias.consultar").delete()
        db.session.commit()
    assert panel(mobile, "a").status_code == 403


def test_existing_bearer_uses_current_role_instead_of_token_role(mobile):
    with mobile[0].app_context():
        db.session.get(Usuario, mobile[2]["a"]).tipo_usuario = "visualizador"
        db.session.commit()
    assert panel(mobile, "a").status_code == 403


def test_agent_read_permission_does_not_authorize_writes(mobile):
    app = mobile[0]
    if not app.config["CENTRAL_TI_ENABLED"]:
        pytest.skip("Individual grants require Central TI enforcement")
    with app.app_context():
        CentralTiSelecao.query.filter_by(perfil_codigo="agente_endemias", codigo="prefeitura.vigilancia.editar").delete()
        db.session.commit()
    assert panel(mobile, "agent").status_code == 200
    for path in ("/api/mobile/agente/visitas", "/api/mobile/agente/visitas/ficticia/midias"):
        response = mobile[1].post(path, json={}, headers={"Authorization": "Bearer " + mobile[3]["agent"]})
        assert response.status_code == 403


def test_agent_respects_web_feature_and_municipality_guards(mobile):
    app = mobile[0]
    app.config["VIGILANCIA_IMPORT_ENABLED"] = False
    assert panel(mobile, "agent").status_code == 403
    app.config["VIGILANCIA_IMPORT_ENABLED"] = True
    with app.app_context():
        db.session.get(Prefeitura, 1).ativa = False
        db.session.commit()
    assert panel(mobile, "agent").status_code == 403
