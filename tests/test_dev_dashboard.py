"""Expected auth events must not contaminate operational failure metrics."""
from datetime import datetime, timedelta

import pytest
from flask import Flask

from app.extensions import db
from app.models import AuditoriaUsuario
from app.modules.dev_dashboard.service import (
    _base_dev_dashboard_context, _failure_timeline, _serialize_datetime, get_dev_error_detail,
)


@pytest.fixture
def dashboard():
    app = Flask(__name__)
    app.config.update(TESTING=True, SQLALCHEMY_DATABASE_URI='sqlite://', SECRET_KEY='test-key')
    db.init_app(app)
    with app.app_context():
        db.create_all()
        now = datetime.utcnow()
        cases = [
            ('SESSAO_EXPIRADA', 401, 'private.route'),
            ('ACESSO', 401, 'session_security.status'),
            ('ACESSO', 401, 'session_security.activity'),
            ('SESSAO_EXPIRADA', 303, 'private.route'),
            ('ACESSO', 401, 'private.route'),
            ('ACESSO', 403, 'session_security.activity'),
            ('SESSAO_EXPIRADA', 500, 'private.route'),
            ('ACESSO', 200, 'private.route'),
            ('ACESSO', 401, None),
        ]
        for kind, status, endpoint in cases:
            db.session.add(AuditoriaUsuario(usuario_nome='Teste', metodo='GET', path='/test',
                                            tipo_evento=kind, status_code=status, endpoint=endpoint,
                                            criado_em=now))
        db.session.commit()
        yield now
        db.session.remove()
        db.drop_all()


def test_expected_sessions_excluded_from_all_failure_views(dashboard):
    context = _base_dev_dashboard_context()
    assert context['metrics']['errors_24h'] == 4
    assert context['metrics']['expired_sessions_24h'] == 4
    assert context['metrics']['server_errors_7d'] == 1
    assert context['metrics']['error_rate'] == 44.4
    assert len(context['recent_errors']) == 4
    assert sum(row.total for row in context['top_error_routes']) == 4
    assert sum(point['total'] for point in context['failure_timeline']) == 4
    assert get_dev_error_detail(1)["title"] == "Sessão expirada"
    assert get_dev_error_detail(2)["title"] == "Sessão expirada"
    assert get_dev_error_detail(5)['status_code'] == 401
    assert get_dev_error_detail(7)['status_code'] == 500


def test_mobile_401s_are_audited_but_only_other_failures_reach_the_dashboard(dashboard, monkeypatch):
    from types import SimpleNamespace
    from app.modules.dev_dashboard import service
    from app.modules.auditoria.service import build_auditoria_query

    monkeypatch.setattr(service, "current_user", SimpleNamespace(id=17, tipo_usuario="dev", login="dev"))
    AuditoriaUsuario.query.delete()
    cases = [
        ("main.mobile_me", 401), ("main.mobile_agente_painel", 401),
        ("main.mobile_me", 403), ("main.mobile_agente_painel", 500),
        ("main.mobile_login", 401), (None, 401), ("static", 403),
    ]
    for i, (endpoint, status) in enumerate(cases):
        db.session.add(AuditoriaUsuario(usuario_nome="Teste", usuario_id=17, metodo="GET", path="/test",
                                        tipo_evento="ACESSO_NEGADO", status_code=status, endpoint=endpoint,
                                        criado_em=dashboard - timedelta(minutes=i)))
    db.session.commit()
    payload = service.build_dev_dashboard_payload()
    metrics = payload["metrics"]
    assert metrics["audited_24h"] == payload["dev_profile"]["actions_24h"] == 7
    assert payload["dev_profile"]["last_event"]["status_code"] == 403
    assert metrics["expired_sessions_24h"] == 0 and metrics["errors_24h"] == 5
    assert metrics["error_rate"] == 71.4 and metrics["server_errors_7d"] == 1
    assert {(row["endpoint"], row["status_code"]) for row in payload["recent_errors"]} == set(cases[2:])
    assert {(row["endpoint"], row["max_status"]) for row in payload["top_error_routes"]} == set(cases[2:])
    assert sum(point["total"] for point in payload["failure_timeline"]) == 5
    assert service.clear_dev_errors() == 5
    assert build_auditoria_query(q="main.mobile_", status="401").count() == 3


def test_timeline_keeps_dates_separate_and_uses_brazil_time(dashboard):
    start = datetime(2026, 10, 19, 17, 30)
    AuditoriaUsuario.query.delete()
    for created in (start + timedelta(minutes=5), start + timedelta(hours=24)):
        db.session.add(AuditoriaUsuario(usuario_nome='Teste', metodo='GET', path='/test',
                                        tipo_evento='ACESSO', status_code=500, criado_em=created))
    db.session.commit()
    points = _failure_timeline(start)
    assert len(points) == 25
    assert points[0] == {'hour': '14:00', 'total': 1}
    assert points[-1] == {'hour': '14:00', 'total': 1}


def test_datetime_serialization_declares_utc():
    assert _serialize_datetime(datetime(2026, 10, 20, 17, 18)).endswith('+00:00')


def test_unknown_route_detail_distinguishes_old_and_auxiliary_errors(dashboard):
    old = AuditoriaUsuario(usuario_nome='Teste', metodo='GET', path='/rota-nao-encontrada',
                           tipo_evento='CONSULTA', status_code=404)
    image = AuditoriaUsuario(usuario_nome='Teste', metodo='GET', path='/rota-desconhecida/123',
                             tipo_evento='CONSULTA', status_code=404, requisicao_id='request-123',
                             detalhes={'roteamento': {'tipo': 'rota_desconhecida', 'destino': 'image',
                                                      'origem': '/items/<int:item_id>'},
                                       'diagnostico': {'versao': 1, 'logs': [], 'release_sha': 'abcdef1234567'}})
    db.session.add_all([old, image])
    db.session.commit()
    assert get_dev_error_detail(old.id)['title'] == 'Endereço desconhecido (registro antigo)'
    detail = get_dev_error_detail(image.id)
    assert detail['title'] == 'Recurso auxiliar não encontrado'
    assert detail['request_id'] == 'request-123'
    assert detail['release_sha'] == 'abcdef1234567'
    assert detail['source_route'] == '/items/<int:item_id>'
    assert detail['diagnostics']['logs'] == []


def test_clear_errors_preserves_audit_and_new_failures(dashboard):
    from app.modules.dev_dashboard.service import clear_dev_errors

    original = AuditoriaUsuario.query.count()
    assert clear_dev_errors() == 4
    assert AuditoriaUsuario.query.count() == original + 1
    context = _base_dev_dashboard_context()
    assert context['metrics']['errors_24h'] == 0
    assert context['metrics']['server_errors_7d'] == 0
    assert context['recent_errors'] == []
    assert get_dev_error_detail(5)['status_code'] == 401
    assert get_dev_error_detail(7)['status_code'] == 500
    assert get_dev_error_detail(1)['title'] == 'Sessão expirada'
    assert get_dev_error_detail(99999) is None
    assert get_dev_error_detail(8) is None
    assert context['top_error_routes'] == []
    assert sum(point['total'] for point in context['failure_timeline']) == 0
    db.session.add(AuditoriaUsuario(usuario_nome='Teste', metodo='GET', path='/new',
                                    tipo_evento='ACESSO', status_code=500,
                                    criado_em=dashboard))
    db.session.commit()
    context = _base_dev_dashboard_context()
    assert context['metrics']['errors_24h'] == 1
    assert context['metrics']['server_errors_7d'] == 1
    assert len(context['recent_errors']) == 1
    assert clear_dev_errors() == 1
    assert _base_dev_dashboard_context()['metrics']['errors_24h'] == 0


def test_detail_route_keeps_old_rows_available_after_clear(dashboard, monkeypatch):
    from flask import Blueprint, current_app
    from flask_login import LoginManager
    from app.modules.dev_dashboard import routes
    from app.modules.dev_dashboard.service import clear_dev_errors

    app = current_app._get_current_object()
    LoginManager(app)
    app.config['LOGIN_DISABLED'] = True
    monkeypatch.setattr(routes, 'is_admin_global_user', lambda user: True)
    monkeypatch.setattr(routes, 'is_dev_user', lambda user: True)
    monkeypatch.setattr(routes, 'route_access', lambda *args: True)
    bp = Blueprint('main', __name__)
    routes.register_routes(bp)
    app.register_blueprint(bp)
    clear_dev_errors()
    client = app.test_client()
    response = client.get('/dev/errors/5')
    assert response.status_code == 200
    assert response.json['id'] == 5
    assert client.get('/dev/errors/1').json['title'] == 'Sessão expirada'
    assert client.get('/dev/errors/99999').status_code == 404


def test_edit_reservations_are_auditable_but_not_failures(dashboard):
    from app.modules.dev_dashboard.service import _failure_filter

    for status, endpoint in [(409, 'edit_control.lease'), (500, 'edit_control.lease'),
                             (403, 'edit_control.lease'), (409, 'upload.finish')]:
        log = AuditoriaUsuario(usuario_nome='Teste', metodo='POST', path='/edit',
                               tipo_evento='ACESSO', status_code=status,
                               endpoint=endpoint, criado_em=dashboard)
        db.session.add(log)
        db.session.flush()
        included = AuditoriaUsuario.query.filter(_failure_filter(), AuditoriaUsuario.id == log.id).count()
        assert included == (0 if status == 409 and endpoint == 'edit_control.lease' else 1)
        assert get_dev_error_detail(log.id)['status_code'] == status
    db.session.commit()


def test_incidents_group_repeats_keep_status_method_and_prioritize_server(dashboard):
    from app.modules.dev_dashboard.service import _serialize_error_log

    AuditoriaUsuario.query.delete()
    cases = [(403, 'GET', dashboard), (403, 'GET', dashboard - timedelta(hours=1)),
             (403, 'POST', dashboard), (404, 'GET', dashboard),
             (500, 'GET', dashboard - timedelta(days=1)),
             (500, 'GET', dashboard - timedelta(days=8))]
    for status, method, created in cases:
        db.session.add(AuditoriaUsuario(usuario_nome='Teste', metodo=method, path='/test',
                                        tipo_evento='ACESSO', status_code=status,
                                        endpoint='test.route', criado_em=created))
    db.session.commit()
    context = _base_dev_dashboard_context()
    incidents = [_serialize_error_log(log) for log in context['recent_errors']]
    assert len(incidents) == 4
    assert incidents[0]['status_code'] == 500
    assert incidents[0]['occurrences'] == 1
    repeated = next(item for item in incidents if item['status_code'] == 403 and item['method'] == 'GET')
    assert repeated['occurrences'] == 2
    assert repeated['created_at'] == _serialize_datetime(dashboard)
    assert repeated['title'] == 'Acesso negado'
    assert repeated['guidance']
    assert context['metrics']['errors_24h'] == 4
    assert sum(row.total for row in context['top_error_routes']) == 5
    assert len(context['top_error_routes']) == 3


def test_initial_incidents_match_refresh_payload_and_preserve_utc(dashboard):
    from app.modules.dev_dashboard.service import build_dev_dashboard_context, build_dev_dashboard_payload

    initial = build_dev_dashboard_context()["recent_errors_serialized"]
    refreshed = build_dev_dashboard_payload()["recent_errors"]
    assert initial == refreshed
    assert len(initial) == 4
    assert initial[0]["status_code"] == 500
    assert all(item["created_at"].endswith("+00:00") for item in initial)
    assert all(item["occurrences"] >= 1 for item in initial)
