import io
import wave
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from app.modules.chatbot import speech_input, azul
from tests.test_portal_azul_companion import dev_env, env
from tests.test_azul_help import env as private_env


def wav(seconds=.5,rate=16000,channels=1,silence=False):
    output=io.BytesIO()
    with wave.open(output,'wb') as audio:
        audio.setnchannels(channels); audio.setsampwidth(2); audio.setframerate(rate)
        audio.writeframes((b'\0\0' if silence else b'\x01\0') * int(seconds*rate*channels))
    return output.getvalue()


def post(client,body,mode='conversation'):
    return client.post('/portal-cidadao/transcrever',data=body,content_type='audio/wav',
                       headers={'X-Portal-Chat-Token':'public-session-a', 'X-Azul-Voice-Mode':mode})


def test_transcription_is_bounded_canonical_and_does_not_generate_a_chat_answer(dev_env):
    _, client = dev_env
    raw=wav()
    with patch.object(speech_input,'transcribe',return_value='Como usar o portal?') as provider, patch.object(azul,'OpenAI') as answer:
        response=post(client,raw+b'PRIVATE-TRAILING-BYTES')
    assert response.status_code == 200
    assert response.json == {'text':'Como usar o portal?'}
    assert provider.call_args.args[0] == raw
    assert response.headers['Cache-Control'] == 'private, no-store'
    answer.assert_not_called()


@pytest.mark.parametrize('raw,status',[
    (b'not audio',422),(wav(31),422),(wav(rate=8000),422),
    (wav(channels=2),422),(wav(silence=True),422),(wav()[:-10],422),
    (b'x'*(speech_input.MAX_BODY+1),413),
])
def test_bad_or_oversized_audio_never_reaches_provider(dev_env,raw,status):
    _, client=dev_env
    with patch.object(speech_input,'transcribe') as provider:
        assert post(client,raw).status_code == status
    provider.assert_not_called()


@pytest.mark.parametrize('mode', ['conversation', 'dictation'])
def test_portal_microphone_denies_visitors_even_with_a_valid_public_session(env, mode):
    _, visitor = env
    with patch.object(speech_input, 'transcribe') as provider, \
            patch('app.modules.portal_cidadao.chatbot.consume_quota') as quota:
        denied = post(visitor, wav(), mode)
        assert denied.status_code == 403 and denied.json['code'] == 'audio_forbidden'
        quota.assert_not_called()
        provider.assert_not_called()


def test_microphone_requires_matching_public_session_or_authenticated_private_chat(dev_env):
    app,client=dev_env
    with patch.object(speech_input,'transcribe') as provider:
        assert client.post('/portal-cidadao/transcrever',data=wav(),content_type='audio/wav').status_code == 403
        assert app.test_client().post('/api/azul/transcrever',data=wav(),content_type='audio/wav').status_code == 401
        assert client.post('/portal-cidadao/transcrever',json={},headers={'X-Portal-Chat-Token':'public-session-a'}).status_code == 415
    provider.assert_not_called()


def test_transcription_has_an_independent_quota_and_safe_failures(dev_env):
    app,client=dev_env
    app.config['PORTAL_AZUL_TRANSCRIBE_DAILY_LIMIT']=1
    with patch.object(speech_input,'transcribe',side_effect=RuntimeError('PRIVATE-ERROR')) as provider:
        response=post(client,wav())
        assert response.status_code == 503
        assert 'PRIVATE-ERROR' not in response.get_data(as_text=True)
        assert post(client,wav()).status_code == 429
        assert provider.call_count == 1
    app.config['AZUL_CONVERSATION_ENABLED']=False
    assert post(client,wav()).status_code == 503


def test_private_transcription_rechecks_permission_and_chat_scope(private_env):
    _, client, user=private_env
    first=client.post('/api/azul/ajuda',json={'message':'Qual seu nome?'})
    headers={'X-Azul-Chat-Key':first.json['chat_key']}
    with patch.object(speech_input,'transcribe',return_value='Como usar o sistema?') as provider:
        response=client.post('/api/azul/transcrever',data=wav(),content_type='audio/wav',headers=headers)
        assert response.status_code == 200
        assert response.json['text']=='Como usar o sistema?'
        user.trabalha_agro=False
        assert client.post('/api/azul/transcrever',data=wav(),content_type='audio/wav',headers=headers).status_code==409
        with patch('app.modules.chatbot.scope.can_access_endpoint',return_value=False):
            assert client.post('/api/azul/transcrever',data=wav(),content_type='audio/wav',headers=headers).status_code==403
    assert provider.call_count==1


@pytest.mark.parametrize('model', ['gpt-transcribe', 'gpt-4o-mini-transcribe'])
@pytest.mark.parametrize('public,mode,navigation', [
    (True, 'conversation', False), (False, 'conversation', False),
    (False, 'conversation', True), (False, 'dictation', True),
])
def test_transcription_sdk_uses_only_the_validated_audio_and_scoped_language_hints(dev_env, model, public, mode, navigation):
    app, client = dev_env
    app.config['AZUL_TRANSCRIBE_MODEL'] = model
    raw = wav()
    with patch.object(speech_input, 'OpenAI') as sdk:
        create = sdk.return_value.__enter__.return_value.audio.transcriptions.create
        create.return_value = SimpleNamespace(text='  Qual seu nome?  ')
        if public:
            response = post(client, raw)
        else:
            key = client.post('/api/azul/ajuda', json={'message': 'Qual seu nome?'}).json['chat_key']
            headers = {'X-Azul-Chat-Key': key, 'X-Azul-Voice-Mode': mode}
            if navigation:
                headers['X-Azul-Navigation'] = '1'
            response = client.post('/api/azul/transcrever', data=raw, content_type='audio/wav', headers=headers)
    assert response.status_code == 200
    assert response.json == {'text': 'Qual seu nome?'}
    args = create.call_args.kwargs
    assert args['model'] == model and args['file'] == ('fala.wav', raw, 'audio/wav')
    if model == 'gpt-transcribe':
        assert args['extra_body']['languages'] == ['pt']
        keywords = args['extra_body']['keywords']
    else:
        assert args['language'] == 'pt'
        keywords = args['prompt'].removesuffix('.').split(', ')
    common = ['AZUL', 'Oceano Azul', 'dengue', 'LIRAa', 'SINAN', 'UVIS']
    if public:
        assert keywords == common
    else:
        assert set(common + ['Kanban', 'painel DEV', 'Central de TI', 'OS', 'Agro', 'Financeiro']) <= set(keywords)
        if navigation and mode == 'conversation':
            assert {'abra', 'me leva', 'Agenda', 'quadro da equipe'} <= set(keywords)
        else:
            assert set(keywords).isdisjoint(speech_input.NAVIGATION_KEYWORDS)
