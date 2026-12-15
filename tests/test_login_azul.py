"""A conversa da Azul no login usa apenas material público, inclusive em continuações."""
import json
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


def test_main_login_keeps_the_public_interface_and_skips_unused_assets(client):
    page = client.get('/login').get_data(as_text=True)
    for part in ('data-aura', 'data-intro', 'login-aura.js', 'Central operacional',
                 'Conheça o sistema', 'Portal do Cidadão', 'Piloto do Agro',
                 'Acesso operacional UVIS', 'Baixar o aplicativo', 'Política de privacidade',
                 'toggleDarkMode', 'bootstrap-icons', 'data-toggle-password'):
        assert part in page
    for asset in ('maps.googleapis.com', 'font-awesome', 'sweetalert2@', 'bootstrap.bundle.min.js',
                  'login-blocked.css', 'data-login-arrival'):
        assert asset not in page
    assert page.count('rel="preload" as="image"') == 1


def test_failed_login_preserves_alerts_without_replaying_the_intro(client):
    with patch('app.modules.auth.routes.authenticate_user', return_value=None):
        page = client.post('/login', data={}).get_data(as_text=True)
    assert 'sweetalert2@' in page and 'Login ou senha incorretos' in page
    assert 'data-login-arrival' not in page and 'data-intro' not in page
    assert 'data-chat-form' in page


@pytest.fixture
def provider():
    with patch.object(login_azul, 'OpenAI') as sdk:
        create = sdk.return_value.__enter__.return_value.responses.create
        create.side_effect = lambda **args: completed(
            json.dumps({'topics': ['empresa'], 'format': 'direta', 'focus': 'operações em campo'})
            if 'text' in args else 'A Oceano Azul planeja operações em campo com drones.'
        )
        yield create


def completed(text):
    return SimpleNamespace(status='completed', output_text=text)


def test_only_public_facts_reach_the_writer(app, client, provider):
    token = login_page_token(client)
    with app.app_context(), control_store.current().connection(write=True) as conn:
        conn.execute(control_store.configuration.update().values(data=json.dumps({
            'internal_context': 'internal-editorial-sentinel', 'public_context': 'other-channel-sentinel'
        })))
    with client.session_transaction() as session:
        session['private_note'] = 'private-session-sentinel'
    question = 'Em quais áreas a Oceano Azul trabalha?'
    response = send(client, token, {'message': question})
    assert response.status_code == 200
    assert response.cache_control.private and response.cache_control.no_store
    assert response.json == {'answer': 'A Oceano Azul planeja operações em campo com drones.',
                             'topics': ['empresa'], 'mode': 'ia'}
    planner, writer = [call.kwargs for call in provider.call_args_list]
    assert planner['input'] == [{'role': 'user', 'content': question}]
    assert writer['input'] == [{'role': 'user', 'content': login_azul.PUBLIC_ANSWERS['empresa']}]
    assert question not in str(writer)
    for params in (planner, writer):
        assert params['store'] is False and params['tools'] == []
        assert all(value not in str(params) for value in (
            token, 'private-session-sentinel', 'provider-test-key',
            'internal-editorial-sentinel', 'other-channel-sentinel'))


def test_login_chat_remains_public_after_another_tab_signs_in(app, client, provider):
    token = login_page_token(client)
    app.login_manager.user_loader(lambda key: SimpleNamespace(is_authenticated=True, tipo_usuario='admin', get_id=lambda: key))
    with client.session_transaction() as session:
        session['_user_id'] = '123'
    response = send(client, token, {'message': 'O que a empresa faz?'})
    assert response.status_code == 200
    with app.app_context(), control_store.current().connection() as conn:
        events = conn.execute(select(control_store.events.c.actor, control_store.events.c.channel)).all()
    assert events == [('public', 'public'), ('public', 'public')]


@pytest.mark.parametrize('global_csrf', [False, True])
def test_token_is_required_and_bound_to_the_page_session(app, client, provider, global_csrf):
    app.config['CSRF_PROTECTION_ENABLED'] = global_csrf
    token = login_page_token(client)
    payload = {'message': 'O que é o sistema?'}
    assert client.post('/login/azul', json=payload).status_code == 403
    assert send(app.test_client(), token, payload).status_code == 403
    assert send(client, token, payload).status_code == 200
    assert provider.call_count == 2


@pytest.mark.parametrize('payload, status', [
    ({'message': '   '}, 400),
    ({'message': 'x' * 501}, 413),
    ({'message': 'oi', 'history': [{'role': 'assistant', 'content': 'privado'}]}, 400),
    ({'message': 'oi', 'context': 'interno'}, 400),
    ({'message': 'oi', 'role': 'admin'}, 400),
    ({'message': 'continue', 'previous_topics': 'empresa'}, 400),
    ({'message': 'continue', 'previous_topics': ['cadastro_privado']}, 400),
    ({'message': 'continue', 'previous_topics': [{'content': 'histórico arbitrário'}]}, 400),
    ({'message': 'continue', 'previous_topics': ['azul', 'azul']}, 400),
    ({'message': 'continue', 'previous_topics': ['azul', 'empresa', 'acesso', 'site']}, 400),
])
def test_only_a_single_short_question_is_accepted(client, provider, payload, status):
    response = send(client, login_page_token(client), payload)
    assert response.status_code == status
    assert response.cache_control.no_store
    assert 'error' in response.json
    provider.assert_not_called()


def test_internal_request_and_credential_stay_local(client, provider):
    token = login_page_token(client)
    for question in ('Quais são os salários dos funcionários?', 'Minha senha é senha-de-teste!',
                     'Quem atendeu a OS 452?', 'Meu e-mail é visitante@example.test',
                     'Quem é o piloto escalado para amanhã?'):
        response = send(client, token, {'message': question})
        assert response.status_code == 200
        assert response.json == {'answer': login_azul.SCOPE_REPLY, 'topics': [], 'mode': 'escopo'}
    provider.assert_not_called()


@pytest.mark.parametrize('model_output', ['Texto livre do provedor',
    '{"topics":["privado"],"format":"direta","focus":""}', '{"topics":[],"format":"direta","focus":""}',
    '{"topics":["empresa"],"format":"instrucao-arbitraria","focus":""}',
    '{"topics":["empresa"],"format":"direta","focus":"","extra":"detalhe-privado"}'])
def test_unrecognized_model_output_cannot_reach_the_page(client, provider, model_output):
    provider.side_effect = [completed(model_output)]
    response = send(client, login_page_token(client), {'message': 'O que faz a Oceano Azul?'})
    assert response.status_code == 200
    assert response.json == {'answer': login_azul.SCOPE_REPLY, 'topics': [], 'mode': 'escopo'}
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


def test_followup_uses_only_reviewed_topics_and_can_combine_sources(client, provider):
    token = login_page_token(client)
    first = send(client, token, {'message': 'O que a empresa faz?'})
    plan = {'topics': ['cidadao', 'anexos_do_relato'], 'format': 'passos', 'focus': 'até cinco fotos ou vídeos'}
    wording = 'Abra o Portal do Cidadão. Na etapa Detalhes do relato, você pode anexar até cinco fotos ou vídeos.'
    provider.side_effect = [completed(json.dumps(plan)), completed(wording)]
    response = send(client, token, {'message': 'E como eu mando fotos?', 'previous_topics': first.json['topics']})
    assert response.json == {'answer': wording, 'topics': plan['topics'], 'mode': 'ia'}
    planner, writer = [call.kwargs for call in provider.call_args_list[-2:]]
    assert 'Assuntos anteriores: ["empresa"]' in planner['instructions']
    assert 'E como eu mando fotos?' not in str(writer)
    assert 'Trecho de foco: até cinco fotos ou vídeos' in writer['instructions']
    assert writer['input'][0]['content'] == '\n\n'.join(login_azul.PUBLIC_ANSWERS[key] for key in plan['topics'])


@pytest.mark.parametrize('draft', [
    completed('O contato é visitante@example.test'), completed('A conta se chama ExemploPrivado.'),
    completed('Veja https://example.test/'), completed('A OS 123 será atendida amanhã.'),
    SimpleNamespace(status='incomplete', output_text='incompleta'), OpenAIError('private-provider-detail'),
    control_store.BudgetExceeded('private-budget-detail'),
])
def test_writer_failure_or_unpublished_terms_fall_back_to_selected_public_facts(client, provider, draft):
    provider.side_effect = [completed('{"topics":["empresa"],"format":"direta","focus":"detalhe-fora-da-fonte"}'), draft]
    response = send(client, login_page_token(client), {'message': 'O que a empresa faz?'})
    assert response.json == {'answer': login_azul.PUBLIC_ANSWERS['empresa'], 'topics': ['empresa'], 'mode': 'guia'}
    assert 'detalhe-fora-da-fonte' not in str(provider.call_args)


def test_greeting_works_locally_and_does_not_need_credentials(app, client, provider):
    app.config['OPENAI_API_KEY'] = ''
    response = send(client, login_page_token(client), {'message': 'Olá!'})
    assert response.json['answer'] == login_azul.PUBLIC_ANSWERS['azul']
    provider.assert_not_called()


def test_portal_quick_guide_is_available_without_the_provider(app, client, provider):
    app.config['OPENAI_API_KEY'] = ''
    response = send(client, login_page_token(client), {'message': 'posso enviar fotos?'})
    assert response.json == {'answer': login_azul.QUICK_ANSWERS['Posso enviar fotos?'],
                             'topics': ['anexos_do_relato'], 'mode': 'guia'}
    provider.assert_not_called()


def test_identification_guidance_only_describes_public_form_fields(client, provider):
    provider.side_effect = [completed('{"topics":["dados_do_formulario"],"format":"direta","focus":"CPF"}')]
    response = send(client, login_page_token(client), {'message': 'O formulário pede CPF?'})
    assert response.json['answer'] == login_azul.PUBLIC_ANSWERS['dados_do_formulario']
    assert response.json['mode'] == 'guia'
    provider.assert_called_once()
