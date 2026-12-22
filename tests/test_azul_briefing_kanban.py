"""Resumo voluntário e prioridades do Painel Dev com o escopo do Kanban."""
from datetime import timedelta
from unittest.mock import call, patch

from app.extensions import db
from app.models import Usuario
from app.modules.chatbot import dev_briefing
from app.modules.suporte_interno.models import SprintEquipe, TarefaEquipe
from app.shared.timezone import now_brazil_naive
from tests.test_azul_voice import wav
from tests.test_suporte_interno import TOKEN, app, logged_in


BOARD = '/suporte-interno/quadro'


def _seed(app):
    with app.app_context():
        now = now_brazil_naive()
        sprint = SprintEquipe(nome='Entrega semanal', inicio=now.date() - timedelta(days=4),
                              fim=now.date() + timedelta(days=2))
        db.session.get(Usuario, 5).estagiario_dev = True
        db.session.add_all([
            TarefaEquipe(sprint=sprint, titulo='Prioritária', descricao='Privado', prioridade='high',
                         atualizado_em=now - timedelta(days=4)),
            TarefaEquipe(sprint=sprint, titulo='Restrita', descricao='Privado', responsavel_id=3, status='em_revisao'),
            TarefaEquipe(sprint=sprint, titulo='Entregue', descricao='Privado', responsavel_id=5, status='concluido'),
            TarefaEquipe(sprint=sprint, titulo='Em execução', descricao='Privado', responsavel_id=5, status='em_andamento'),
            TarefaEquipe(titulo='Fora da sprint', descricao='Privado', prioridade='high'),
        ])
        db.session.commit()


def test_resumo_inclui_a_sprint_no_texto_e_na_oferta_de_voz(app):
    _seed(app)
    dev = logged_in(app, 3)
    with dev.session_transaction() as session:
        session['dev_briefing_pending'] = True
    with patch.object(dev_briefing.voice, 'offer', return_value={'token': 'teste'}) as offer:
        page = dev.get('/dev')
        assert 'data-invite="1"' in page.text and 'andamento do Kanban' in page.text
        assert 'Kanban · Tarefas pendentes' in page.text
        assert 'Entrega semanal · 1 de 4 concluídas' in page.text
        assert 'href="/suporte-interno/quadro?sprint=atual"' in page.text
        # A página também oferece áudio para os tutoriais públicos da Azul.
        assert not any('Entrega semanal' in call.args[0] for call in offer.call_args_list)
        offer.reset_mock()
        response = dev.get('/dev/briefing')
        assert response.status_code == 200 and 'no-store' in response.headers['Cache-Control']
        payload = response.json
        assert offer.call_count == 1 and offer.call_args.args[0] == payload['answer']
        assert len(payload['answer']) <= dev_briefing.voice.MAX_TEXT
        assert 'Privado' not in payload['answer'] and 'Fora da sprint' not in payload['answer']
        assert {'label': 'Abrir Kanban', 'url': BOARD + '?sprint=atual'} in payload['links']
        with app.test_request_context():
            board = dev_briefing._board_summary(db.session.get(Usuario, 3))
            assert board['texto'] in payload['answer']
            assert board['alta_sem_responsavel'] == board['revisao'] == 1


def test_resumo_falado_preserva_texto_acesso_e_cache_por_trecho(app):
    _seed(app)
    app.config.update(OPENAI_API_KEY='teste', AZUL_VOICE_PROFILE='jet', AZUL_VOICE_ENABLED=True,
                      AZUL_VOICE_PER_MINUTE=6, AZUL_VOICE_DAILY_LIMIT=100)
    dev, outra_sessao, sem_acesso = (logged_in(app, uid) for uid in (3, 3, 1))
    resumo = dev.get('/dev/briefing').json
    oferta = resumo['speech']
    partes = oferta['parts']
    assert 2 <= len(partes) <= 3
    with dev.session_transaction() as sessao:
        assert sessao['azul_meter_session']

    def ouvir(cliente, token):
        return cliente.post(oferta['url'], json={'token': token}, headers={'X-CSRFToken': TOKEN})

    with patch.object(dev_briefing.voice, 'synthesize', side_effect=lambda texto: wav()) as gerar, \
            patch('app.modules.chatbot.azul.consume_help_quota', return_value=True) as cota:
        for parte in partes:
            assert ouvir(dev, parte).headers['X-Azul-Audio-Source'] == 'generated'
            assert ouvir(dev, parte).headers['X-Azul-Audio-Source'] == 'memory'
            assert ouvir(outra_sessao, parte).status_code == 409
            assert ouvir(sem_acesso, parte).status_code == 403
        textos = [chamada.args[0] for chamada in gerar.call_args_list]
        assert ' '.join(textos).split() == resumo['answer'].split()
        assert gerar.call_count == len(partes)
        assert cota.call_args_list == [call(3, voice=True)] * len(partes)
        # Clientes antigos continuam a receber a leitura completa com um único token.
        assert ouvir(dev, oferta['token']).status_code == 200
        gerar.assert_called_with(resumo['answer'])


def test_prioridades_e_resumo_respeitam_visibilidade_do_estagiario(app):
    _seed(app)
    with app.test_request_context():
        intern = db.session.get(Usuario, 5)
        board = dev_briefing._board_summary(intern)
        assert (board['total'], board['concluidas'], board['revisao']) == (3, 1, 0)
        queue = dev_briefing.priorities(intern)
        assert queue['total'] == 2
        assert queue['rows'][0]['url'] == BOARD + '?sprint=atual'
        assert queue['rows'][0]['total'] == 2
    response = logged_in(app, 5).get('/dev/briefing')
    assert board['texto'] in response.json['answer']
    assert 'Restrita' not in response.text


def test_sem_sprint_o_resumo_aponta_para_o_quadro_e_omite_a_fila_vazia(app):
    dev = logged_in(app, 3)
    assert 'Kanban · Tarefas pendentes' not in dev.get('/dev').text
    assert {'label': 'Abrir Kanban', 'url': BOARD} in dev.get('/dev/briefing').json['links']


def test_sem_acesso_ao_quadro_ou_a_azul_nao_expoe_a_sprint(app):
    _seed(app)
    external = logged_in(app, 4)
    assert 'andamento do Kanban' not in external.get('/dev').text
    briefing = external.get('/dev/briefing')
    assert briefing.status_code == 200
    assert 'Entrega semanal' not in briefing.text and BOARD not in briefing.text
    dev = logged_in(app, 3)
    with patch.object(dev_briefing, 'can_access_endpoint', side_effect=lambda _, endpoint, *a, **kw: endpoint != 'main.azul_help'):
        assert dev.get('/dev/briefing').status_code == 403
