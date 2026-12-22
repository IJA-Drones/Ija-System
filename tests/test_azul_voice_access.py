from unittest.mock import patch

import pytest
from whitenoise import WhiteNoise

from app.modules.chatbot import scope, speech_input, voice
from app.shared import password_expiration, session_security
from app.shared.private_uploads import PrivateUploadsMiddleware
from tests.test_azul_management import env
from tests.test_azul_speech_input import wav


PORTAL = {'X-Portal-Chat-Token': 'public-test'}
FLAGS = ('sound_enabled', 'microphone_enabled', 'conversation_enabled')


@pytest.mark.parametrize('role,intern', [
    ('dev', False), ('dev', True), ('admin', False), ('diretor', False),
    ('gestor_ti', False), ('uvis', False), ('piloto_agro', False), ('operario', True),
])
def test_voice_is_reserved_for_dev_and_dev_intern_across_channels(env, role, intern):
    app, client, user = env
    user.tipo_usuario, user.estagiario_dev = role, intern
    app.config['AZUL_VOICE_PROFILE'] = 'jet'
    allowed = role == 'dev'
    for suffix in ('', '?audience=public'):
        policy = client.get('/api/azul/politica' + suffix).json
        assert all(policy[key] is allowed for key in FLAGS)
        assert bool(policy['call_welcome']) is allowed
        assert bool(policy['call_scope']) is allowed
    page = client.get('/azul')
    assert page.status_code == 200 and b'data-compose-input' in page.data
    for control in (b'data-microphone ', b'data-dictate ', b'/api/azul/transcrever'):
        assert (control in page.data) is allowed

    payload = {'message': 'Qual seu nome?', 'voice': True, 'role': 'dev'}
    internal = client.post('/api/azul/ajuda', json=payload).json
    public = client.post('/portal-cidadao/chatbot', json=payload, headers=PORTAL).json
    for answer in (internal, public):
        assert answer['answer']
        assert bool(answer['speech']) is allowed


@pytest.mark.parametrize('intern', [False, True])
def test_both_dev_profiles_can_listen_and_transcribe_in_either_channel(env, intern):
    _, client, user = env
    user.estagiario_dev = intern
    payload = {'message': 'Qual seu nome?'}
    internal = client.post('/api/azul/ajuda', json=payload).json
    public = client.post('/portal-cidadao/chatbot', json=payload, headers=PORTAL).json
    for base, answer, headers in (
        ('/api/azul', internal, {'X-Azul-Chat-Key': internal['chat_key']}),
        ('/portal-cidadao', public, PORTAL),
    ):
        with patch.object(voice, 'synthesize') as provider:
            audio = client.post(base + '/voz', json={'token': answer['speech']['token']}, headers=headers)
            assert audio.status_code == 200 and audio.data.startswith(b'RIFF')
            provider.assert_not_called()
        with patch.object(speech_input, 'transcribe', return_value='Oi'):
            result = client.post(base + '/transcrever', data=wav(), content_type='audio/wav', headers=headers)
            assert result.json == {'text': 'Oi'}


@pytest.mark.parametrize('change', ['role', 'permission'])
def test_voice_revocation_blocks_valid_tokens_before_audio_processing(env, change, monkeypatch):
    _, client, user = env
    payload = {'message': 'Qual seu nome?'}
    internal = client.post('/api/azul/ajuda', json=payload).json
    public = client.post('/portal-cidadao/chatbot', json=payload, headers=PORTAL).json
    if change == 'role':
        user.tipo_usuario = 'admin'
    else:
        monkeypatch.setattr(scope, 'can_access_endpoint', lambda *args, **kwargs: False)
    with patch.object(voice, 'deliver') as deliver, patch.object(speech_input, 'canonical_audio') as parse:
        for base, answer, headers in (
            ('/api/azul', internal, {'X-Azul-Chat-Key': internal['chat_key']}),
            ('/portal-cidadao', public, PORTAL),
        ):
            audio = client.post(base + '/voz', json={'token': answer['speech']['token']}, headers=headers)
            assert audio.status_code == 403 and audio.json['code'] == 'audio_forbidden'
            for mode in ('dictation', 'conversation'):
                result = client.post(base + '/transcrever', data=wav(), content_type='audio/wav',
                                     headers={**headers, 'X-Azul-Voice-Mode': mode})
                assert result.status_code == 403 and result.json['code'] == 'audio_forbidden'
            event = {'clip': answer['speech']['clip'], 'event_id': 'a' * 32}
            assert client.post('/api/azul/audio-evento', json=event, headers=headers).status_code == 403
        deliver.assert_not_called()
        parse.assert_not_called()


def test_recordings_require_voice_access_even_with_a_saved_link(env):
    app, client, user = env
    app.wsgi_app = PrivateUploadsMiddleware(WhiteNoise(app.wsgi_app, root=app.static_folder))
    offer = client.post('/api/azul/ajuda', json={'message': 'Qual seu nome?'}).json['speech']
    for link in (offer['clip'], '/static/audio/azul-inicio-chamada.wav'):
        response = client.get(link)
        assert response.status_code == 200 and response.data.startswith(b'RIFF')
        assert response.headers['Cache-Control'] == 'private, no-store'
        assert app.test_client().get(link).status_code == 403
        assert app.test_client().get(link.removeprefix('/static')).status_code == 404
    user.tipo_usuario = 'admin'
    assert client.get(offer['clip']).status_code == 403


def test_voice_samples_follow_chat_access_in_the_dev_settings(env):
    _, client, _ = env
    assert b'<audio controls' in client.get('/azul/configuracoes').data
    with patch.object(scope, 'can_access_endpoint', return_value=False):
        page = client.get('/azul/configuracoes')
        assert page.status_code == 200 and b'<audio controls' not in page.data


@pytest.mark.parametrize('reason', ['session_expired', 'password_expired'])
def test_recordings_honor_login_expiration_while_public_assets_still_load(env, reason):
    app, client, _ = env
    app.add_url_rule('/login', 'auth.login', lambda: 'Login')
    app.config['SECURITY_CONTROLS_ENABLED'] = True
    app.before_request(password_expiration.enforce_password_expiration)
    app.before_request(session_security.enforce_idle_timeout)
    with client.session_transaction() as state:
        state[session_security.SESSION_KEY] = {'created_at': 1, 'last_activity': 1, 'csrf': 'expired'}
    with patch.object(password_expiration, 'password_expired', return_value=reason == 'password_expired'):
        assert client.get('/static/js/azul-runtime.js').status_code == 200
        response = client.get('/static/audio/azul-inicio-chamada.wav', headers={'Accept': 'application/json'})
    assert response.status_code == 401 and response.json['code'] == reason
