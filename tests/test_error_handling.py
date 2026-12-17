"""Routing privacy, HTTP semantics and evidence correlation."""
import json
from pathlib import Path

import pytest
from flask import Blueprint, Flask, abort, g
from flask_login import LoginManager
from jinja2 import DictLoader
from werkzeug.exceptions import TooManyRequests

from app.core.errors import register_error_handlers
from app.core.routes import register_core_routes
from app.modules.auditoria.routing import request_route_evidence


@pytest.fixture
def app():
    app = Flask(__name__, static_folder=str(Path(__file__).resolve().parents[1] / 'app/static'))
    app.config.update(TESTING=True, SECRET_KEY='test-routing-key')
    login_manager = LoginManager(app)
    login_manager.user_loader(lambda _: None)
    app.jinja_loader = DictLoader({'erro.html': '{{ codigo }} {{ request_id }}'})
    bp = Blueprint('main', __name__)
    register_core_routes(bp)
    register_error_handlers(bp)

    @app.before_request
    def identify():
        g.audit_request_id = 'test-request-id'

    @app.get('/items/<int:item_id>')
    def item(item_id):
        abort(404)

    @app.get('/limited')
    def limited():
        raise TooManyRequests(retry_after=30)

    @app.get('/failure')
    def failure():
        raise RuntimeError('PRIVATE_EXCEPTION')

    app.register_blueprint(bp)
    return app


def test_unknown_urls_are_distinct_stable_and_private(app):
    def evidence(path, **headers):
        with app.test_request_context(path, headers=headers):
            return request_route_evidence()

    first = evidence('/private-token-ABC?password=PRIVATE_QUERY', **{'Sec-Fetch-Dest': 'image'})
    repeated = evidence('/private-token-ABC?password=OTHER')
    other = evidence('/another-private-token')
    assert first['path'] == repeated['path']
    assert first['impressao_digital'] != other['impressao_digital']
    assert first['impressao_digital'] == repeated['impressao_digital']
    assert first['destino'] == 'image'
    assert first['tipo'] == 'rota_desconhecida'
    assert 'private' not in json.dumps(first)
    assert 'PRIVATE' not in json.dumps(first)
    assert evidence('/anything', **{'Sec-Fetch-Dest': 'PRIVATE_HEADER'})['destino'] == 'nao_informado'


@pytest.mark.parametrize('path,expected', [
    ('/favicon.ico?token=PRIVATE', '/favicon.ico'),
    ('/items/123/joao@example.com', '/items/[omitido]/[omitido]'),
    ('/items/12345678901', '/items/[omitido]'),
    ('/items/eyJhbGciOiJIUzI1NiJ9.PRIVATE.signature', '/items/[omitido]'),
    ('/items/%256a%256f%2561%256f%2540example.com', '/items/[omitido]'),
    ('/items/token/items', '/items/[omitido]/[omitido]'),
    ('/items/senha=PRIVATE', '/items/[omitido]'),
    ('/items/Maria-Silva', '/items/[omitido]'),
    ('/static/js/azul-runtime.js?password=PRIVATE', '/static/js/azul-runtime.js'),
    ('/static/js/PRIVATE_CUSTOMER.js', '/static/js/[omitido]'),
    ('/static/uploads/Maria-Silva.pdf', '/static/[omitido]/[omitido]'),
])
def test_displayed_url_preserves_public_parts_and_omits_sensitive_values(app, path, expected):
    from app.modules.auditoria.routing import safe_requested_path
    with app.test_request_context('/'):
        assert safe_requested_path(path) == expected


def test_static_errors_show_public_filename_instead_of_generic_template(app):
    with app.test_request_context('/static/js/azul-runtime.js?token=PRIVATE'):
        evidence = request_route_evidence()
        assert evidence['path'] == '/static/js/azul-runtime.js'
        assert 'PRIVATE' not in json.dumps(evidence)


def test_missing_asset_referenced_by_template_remains_identifiable(tmp_path):
    static = tmp_path / 'static'
    static.mkdir()
    templates = tmp_path / 'templates'
    templates.mkdir()
    (templates / 'page.html').write_text("{{ url_for('static', filename='js/missing-script.js') }}")
    app = Flask(__name__, static_folder=str(static))
    with app.test_request_context('/static/js/missing-script.js?token=PRIVATE'):
        assert request_route_evidence()['path'] == '/static/js/missing-script.js'


def test_existing_route_and_wrong_method_keep_template(app):
    with app.test_request_context('/items/123'):
        assert request_route_evidence()['path'] == '/items/<int:item_id>'
    with app.test_request_context('/items/456', method='POST'):
        assert request_route_evidence() == {
            'path': '/items/<int:item_id>', 'tipo': 'metodo_nao_permitido', 'destino': 'nao_informado', 'origem': None}


def test_source_keeps_only_same_site_route_template(app):
    for referrer, expected in [
        ('http://localhost/items/123?token=PRIVATE', '/items/<int:item_id>'),
        ('https://other.invalid/items/123', None),
        ('http://localhost/PRIVATE_UNKNOWN', None),
    ]:
        with app.test_request_context('/missing', headers={'Referer': referrer}):
            evidence = request_route_evidence()
            assert evidence['origem'] == expected
            assert 'PRIVATE' not in json.dumps(evidence)


@pytest.mark.parametrize('accept', [None, '*/*', 'text/html'])
def test_navigation_defaults_to_html_with_request_id(app, accept):
    response = app.test_client().get('/missing', headers={'Accept': accept} if accept else {})
    assert response.status_code == 404
    assert response.mimetype == 'text/html'
    assert 'test-request-id' in response.text


@pytest.mark.parametrize('path,headers', [('/api/missing', {}), ('/missing', {'Accept': 'application/json'})])
def test_api_errors_keep_json_and_request_id(app, path, headers):
    response = app.test_client().get(path, headers=headers)
    assert response.status_code == 404
    assert response.json['request_id'] == 'test-request-id'


def test_http_headers_survive_error_rendering(app):
    client = app.test_client()
    response = client.post('/items/1')
    assert response.status_code == 405
    assert 'GET' in response.headers['Allow']
    response = client.get('/limited')
    assert response.status_code == 429
    assert response.headers['Retry-After'] == '30'


@pytest.mark.parametrize('path', ['/favicon.ico', '/apple-touch-icon.png', '/apple-touch-icon-precomposed.png'])
def test_browser_icons_are_public_images(app, path):
    response = app.test_client().get(path)
    assert response.status_code == 200
    assert response.mimetype == 'image/png'


def test_unhandled_failure_returns_safe_message(app):
    response = app.test_client().get('/failure', headers={'Accept': 'application/json'})
    assert response.status_code == 500
    assert response.json['request_id'] == 'test-request-id'
    assert 'PRIVATE_EXCEPTION' not in response.text
