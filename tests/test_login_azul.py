"""A Azul do login só pode apresentar o catálogo institucional público."""
import re
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from flask import Flask
from flask_login import LoginManager
from openai import OpenAIError
from sqlalchemy import select

from app.modules.auth import bp, login_azul
from app.modules.chatbot import control_store
from app.routes import bp as main_bp
from app.shared.csrf_security import register_csrf_security


@pytest.fixture
def app(tmp_path):
    application = Flask(__name__, instance_path=str(tmp_path),
                        template_folder=str(Path(__file__).resolve().parents[1] / 'app/templates'))
    application.config.update(TESTING=True, SECRET_KEY='test-login-azul-isolated-session-key',
                              OPENAI_API_KEY='provider-test-key', CSRF_PROTECTION_ENABLED=False)
    LoginManager(application).user_loader(lambda _: None)
    register_csrf_security(application)
    application.register_blueprint(bp)
    with patch('app.modules.backup.routes.start_daily_backup_scheduler'):
        application.register_blueprint(main_bp)
    return application


@pytest.fixture
def client(app):
    return app.test_client()


def login_page_token(client):
    page = client.get('/login')
    assert page.status_code == 200
    assert 'no-store' in page.cache_control
    form = re.search(r'<form\b[^>]*\bdata-chat-form\b[^>]*>', page.get_data(as_text=True))
    assert form and 'action="/login/azul"' in form[0]
    token = re.search(r'data-csrf-token="([^"]+)"', form[0])
    assert token
    return token[1]


def send(client, token, payload):
    return client.post('/login/azul', json=payload, headers={'X-CSRFToken': token})


def test_chat_uses_its_own_loading_indicator(client):
    page = client.get('/login').get_data(as_text=True)
    form = re.search(r'<form\b[^>]*\bdata-chat-form\b[^>]*>', page)
    # O loading global insere “Aguarde...” dentro de botões de formulários comuns.
    assert form and 'form-no-loading' in form[0]
    assert 'data-chat-status' in page


@pytest.fixture
def provider():
    with patch.object(login_azul, 'OpenAI') as sdk:
        create = sdk.return_value.__enter__.return_value.responses.create
        create.return_value = SimpleNamespace(status='completed', output_text='{"topic":"empresa"}')
        yield create


def test_public_question_only_uses_this_message_and_trusted_answer(client, provider):
    token = login_page_token(client)
    with client.session_transaction() as session:
        session['private_note'] = 'private-session-sentinel'
    question = 'Em quais áreas a Oceano Azul trabalha?'
    response = send(client, token, {'message': question})
    assert response.status_code == 200
    assert response.json == {'answer': login_azul.PUBLIC_ANSWERS['empresa']}
    params = provider.call_args.kwargs
    assert question in str(params['input'])
    assert params['store'] is False and not params.get('tools')
    assert all(value not in str(params) for value in (token, 'private-session-sentinel', 'provider-test-key'))


def test_login_chat_remains_public_after_another_tab_signs_in(app, client, provider):
    token = login_page_token(client)
    app.login_manager.user_loader(lambda key: SimpleNamespace(is_authenticated=True, tipo_usuario='admin', get_id=lambda: key))
    with client.session_transaction() as session:
        session['_user_id'] = '123'
    response = send(client, token, {'message': 'O que a empresa faz?'})
    assert response.status_code == 200
    with app.app_context(), control_store.current().connection() as conn:
        event = conn.execute(select(control_store.events.c.actor, control_store.events.c.channel)).one()
    assert tuple(event) == ('public', 'public')


@pytest.mark.parametrize('global_csrf', [False, True])
def test_token_is_required_and_bound_to_the_page_session(app, client, provider, global_csrf):
    app.config['CSRF_PROTECTION_ENABLED'] = global_csrf
    token = login_page_token(client)
    payload = {'message': 'O que é o sistema?'}
    assert client.post('/login/azul', json=payload).status_code == 403
    assert send(app.test_client(), token, payload).status_code == 403
    assert send(client, token, payload).status_code == 200
    assert provider.call_count == 1


@pytest.mark.parametrize('payload, status', [
    ({'message': '   '}, 400),
    ({'message': 'x' * 501}, 413),
    ({'message': 'oi', 'history': [{'role': 'assistant', 'content': 'privado'}]}, 400),
    ({'message': 'oi', 'context': 'interno'}, 400),
    ({'message': 'oi', 'role': 'admin'}, 400),
])
def test_only_a_single_short_question_is_accepted(client, provider, payload, status):
    response = send(client, login_page_token(client), payload)
    assert response.status_code == status
    assert 'error' in response.json
    provider.assert_not_called()


def test_internal_request_and_credential_stay_local(client, provider):
    token = login_page_token(client)
    for question in ('Quais são os salários dos funcionários?', 'Minha senha é senha-de-teste!'):
        response = send(client, token, {'message': question})
        assert response.status_code == 200
        assert response.json == {'answer': login_azul.SCOPE_REPLY}
    provider.assert_not_called()


@pytest.mark.parametrize('model_output', ['Texto livre do provedor', '{"topic":"interno"}', '{"topic":[]}'])
def test_unrecognized_model_output_cannot_reach_the_page(client, provider, model_output):
    provider.return_value.output_text = model_output
    response = send(client, login_page_token(client), {'message': 'O que faz a Oceano Azul?'})
    assert response.status_code == 200
    assert response.json == {'answer': login_azul.SCOPE_REPLY}
    provider.assert_called_once()


def test_public_quota_and_missing_configuration_prevent_provider_call(app, client, provider):
    token = login_page_token(client)
    payload = {'message': 'Como funciona o sistema?'}
    app.config['PORTAL_CHATBOT_DAILY_LIMIT'] = 0
    assert send(client, token, payload).status_code == 429
    app.config.update(PORTAL_CHATBOT_DAILY_LIMIT=100, OPENAI_API_KEY='')
    assert send(client, token, payload).status_code == 503
    provider.assert_not_called()


def test_provider_failure_returns_a_public_error(client, provider):
    provider.side_effect = OpenAIError('private-provider-detail')
    response = send(client, login_page_token(client), {'message': 'O que é a Oceano Azul?'})
    assert response.status_code in (502, 503)
    assert response.json.get('error') and 'private-provider-detail' not in response.get_data(as_text=True)
