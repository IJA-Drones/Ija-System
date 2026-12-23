"""Only a permitted conversation can carry the reviewed page identity."""
import re
from unittest.mock import patch

import pytest

from app.modules.chatbot import speech_input, voice_actions
from tests.test_azul_management import env
from tests.test_azul_navigation import API, pilot
from tests.test_azul_speech_input import wav

VOICE = '/api/azul/transcrever'


@pytest.fixture
def actions(pilot):
    app, client, user, _ = pilot
    from flask import render_template
    def stock():
        return render_template('_chatbot_widget.html', chatbot_id_prefix='azulInternal',
                               chatbot_api_url=API)
    app.view_functions['main.estoque_listar'] = stock
    app.add_url_rule('/estoque/novo','main.estoque_novo',stock, methods=['GET','POST'])
    app.add_url_rule('/suporte-interno/quadro/tarefas/nova','suporte_interno.nova_tarefa',stock, methods=['GET','POST'])
    with patch.object(speech_input, 'transcribe', return_value='Preencha o modelo com hélice') as transcribe:
        yield app, client, user, transcribe


def key(client):
    return re.search('data-chat-key="([^"]+)"',client.get('/azul').text)[1]


def call(client, page='/estoque', mode='conversation', chat_key=None):
    return client.post(VOICE, data=wav(), content_type='audio/wav', headers={
        'X-Azul-Action-Page':page, 'X-Azul-Voice-Mode':mode,'X-Azul-Chat-Key':chat_key or key(client)})


def confirmation(client, **overrides):
    payload = dict(message='Comando de voz', intent='voice_action', feedback='filled', page='/estoque/novo',
                   voice=True, chat_key=key(client))
    return client.post(API, json={**payload, **overrides})


@pytest.mark.parametrize('intern',[False,True])
def test_voice_turn_checks_the_real_screen_and_only_offers_local_controls(actions,intern):
    _, client, user, provider = actions
    user.estagiario_dev = intern
    for page, name in [('/estoque','estoque_listar'),('/estoque/novo','estoque_novo'),
                       ('/suporte-interno/quadro/tarefas/nova','nova_tarefa')]:
        html = client.get(page).text
        assert f'data-action-page="{name}"' in html and 'data-action-example=' in html
        assert html.index('js/azul-actions.js') < html.index('js/azul-commands.js') < html.index('js/azul-help.js')
        result = call(client,page)
        assert result.status_code == 200 and result.cache_control.no_store
        assert result.json == {'text':provider.return_value, 'action_page':name}
    assert 'azul-commands.js' not in client.get('/azul').text
    assert 'azul-actions.js' not in client.get('/azul?area=agro').text
    assert call(client,mode='dictation').json == {'text':provider.return_value}
    assert client.post(API,json={'message':'Abre nova tarefa'}).json['open_screen'] == 'nova_tarefa'
    assert client.post(API,json={'message':'Abre o cadastro de peça'}).json['open_screen'] == 'estoque_novo'


@pytest.mark.parametrize('role',['admin','uvis','gestor_ti','diretor'])
def test_no_controls_for_non_dev_accounts_even_with_spoofed_intern_flag(actions,role):
    _, client, user, provider = actions
    user.tipo_usuario = role
    user.estagiario_dev = True
    assert 'data-action-page' not in client.get('/estoque').text
    assert call(client).status_code == 403
    assert confirmation(client).status_code == 403
    provider.assert_not_called()


def test_rechecks_permissions_voice_and_session_before_allowing_a_turn(actions):
    app, client, user, provider = actions
    old = key(client)
    user.estagiario_dev = True
    assert call(client,chat_key=old).status_code == 409
    assert confirmation(client,chat_key=old).status_code == 409
    with patch.object(voice_actions,'can_access_endpoint',return_value=False):
        assert call(client,'/estoque/novo').status_code == 403
        assert 'data-action-page' not in client.get('/estoque/novo').text
    app.config['AZUL_CONVERSATION_ENABLED'] = False
    assert 'azul-commands.js' not in client.get('/estoque').text
    assert call(client).status_code == 503
    assert confirmation(client).status_code == 403
    provider.assert_not_called()


@pytest.mark.parametrize('page',['/azul','/azul/configuracoes','/central-ti','/agro/clientes',
                                  '/estoque?q=texto','https://example.org/estoque','/estoque/1/editar'])
def test_no_arbitrary_pages_or_query_data(actions,page):
    _, client, _, provider = actions
    assert call(client,page).status_code == 403
    assert confirmation(client,page=page).status_code == 403
    provider.assert_not_called()


def test_change_during_transcription_disallows_a_late_command(actions):
    _, client, user, provider = actions
    def change(*args,**kwargs):
        user.estagiario_dev = True
        return 'Clique em Filtrar'
    provider.side_effect = change
    response = call(client)
    assert response.status_code == 409 and 'action_page' not in response.json


def test_feedback_is_fixed_and_cannot_become_an_action_or_echo_data(actions):
    _, client, _, _ = actions
    response = confirmation(client, message='Abra o Kanban', value='CAMPO PRIVADO', selector='button', url='/dev')
    assert response.status_code == 200 and response.cache_control.no_store
    assert response.json['mode'] == 'action' and response.json['speech']
    assert response.json['answer'] == 'Preenchi o campo. Confira o valor na tela.'
    assert not response.json['links'] and 'open_screen' not in response.json and 'PRIVADO' not in response.text
    for payload in [{'feedback':'arbitrary'}, {'feedback':[]}, {'screen':{'lines':[]}},
                    {'history':[{'role':'user','content':'privado'}]}]:
        assert confirmation(client,**payload).status_code == 400
    assert confirmation(client,voice=False).status_code == 403
    assert confirmation(client,chat_key=None).status_code == 403
