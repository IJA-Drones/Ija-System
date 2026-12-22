"""Prévia da Azul e confirmação no formulário real, sem acesso ao provedor."""
from contextlib import nullcontext
from datetime import timedelta
import json
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from flask import session
import pytest

from app.extensions import db
from app.models import Usuario
from app.modules.chatbot import azul as chat
from app.modules.suporte_interno import rascunho_azul as draft
from app.modules.suporte_interno.models import SprintEquipe, TarefaEquipe
from app.shared.timezone import current_brazil_date, now_brazil_naive
from test_suporte_interno import app, board_members, logged_in, TOKEN  # noqa: F401


@pytest.fixture
def preparar(app):
    app.config['OPENAI_API_KEY'] = ''
    with app.app_context():
        hoje = current_brazil_date()
        for i in (0, 1):
            inicio = hoje + timedelta(days=i * 7)
            db.session.add(SprintEquipe(id=i + 1, nome=f'Sprint {23 + i}', inicio=inicio, fim=inicio + timedelta(days=6)))
        db.session.commit()

    def pedir(client, texto):
        with client.session_transaction() as dados, app.test_request_context('/api/azul/ajuda', method='POST'):
            session.update(dados)
            resposta = draft.responder_criacao(texto, db.session.get(Usuario, int(session['_user_id'])))
            dados.update(session)
            return resposta
    return pedir


def formulario(link, **campos):
    return {'_csrf_token': TOKEN, 'rascunho': parse_qs(urlsplit(link).query)['rascunho'][0],
            'titulo': 'Revisar contas a receber', 'descricao': 'Conferir valores', 'criterios': 'Checar totais',
            'responsavel_id': '5', 'prioridade': 'high', 'sprint_id': '2', **campos}


def test_criacao_pelo_chat_abre_formulario_sem_chamar_provedor(app, preparar):
    dev = logged_in(app, 3)
    with patch.object(chat, 'consume_help_quota', return_value=True) as quota, \
            patch.object(draft.azul, 'structured_analysis') as gerar:
        resposta = dev.post('/api/azul/ajuda', json={'message': 'Crie uma tarefa para revisar o financeiro'},
                            headers={'X-CSRFToken': TOKEN})
    assert resposta.status_code == 200 and resposta.json['mode'] == 'kanban'
    quota.assert_called_once_with(3)
    gerar.assert_not_called()
    link, = resposta.json['links']
    assert link['label'] == 'Revisar rascunho' and 'financeiro' not in link['url']
    assert 'value="Revisar o financeiro"' in dev.get(link['url']).text
    with app.app_context():
        assert not TarefaEquipe.query.count()


def test_rascunho_exige_confirmacao_e_permite_revisao(app, preparar):
    dev = logged_in(app, 3)
    resposta = preparar(dev, 'Azul, cria uma tarefa para a Ester revisar o financeiro, prioridade alta, para a próxima sprint.')
    link = resposta['links'][0]['url']
    assert 'financeiro' not in link and 'Ester' not in link
    previa = dev.get(link)
    assert previa.status_code == 200 and 'value="Revisar o financeiro"' in previa.text
    assert 'value="high" selected' in previa.text and 'value="2" selected>Sprint 24' in previa.text
    assert 'selected>Ester Santos' in previa.text and 'Confirmar e criar tarefa' in previa.text
    assert 'Validar o pedido' in previa.text
    assert dev.post(link, data=formulario(link)).status_code == 422
    assert dev.post(link, data=formulario(link, confirmar='sim', _csrf_token='')).status_code == 403
    with app.app_context():
        assert not TarefaEquipe.query.count()
    dados = formulario(link, confirmar='sim', prioridade='low', responsavel_id='3', sprint_id='1')
    criada = dev.post(link, data=dados)
    assert criada.status_code == 303
    assert dev.post(link, data=dados).status_code == 409
    with app.app_context():
        unica = TarefaEquipe.query.one()
        assert (unica.titulo, unica.descricao, unica.criterios) == (dados['titulo'], dados['descricao'], dados['criterios'])
        assert (unica.sprint_id, unica.prioridade, unica.responsavel_id, unica.status) == (1, 'low', 3, 'a_fazer')


def test_rascunho_vinculado_a_sessao_escopo_e_prazo(app, preparar, monkeypatch):
    dev = logged_in(app, 3)
    assert preparar(dev, 'Como criar uma tarefa?') is None
    assert preparar(dev, 'Não crie uma tarefa para revisar o caixa.') is None
    assert preparar(dev, 'Crie uma tarefa para mim')['links'] == []
    link = preparar(dev, 'Crie um card para revisar o financeiro')['links'][0]['url']
    for outro in [logged_in(app, 5), logged_in(app, 3)]:
        assert outro.get(link).status_code == 409
        assert outro.post(link, data=formulario(link, confirmar='sim')).status_code == 409
    with app.app_context():
        usuario = db.session.get(Usuario, 3)
        usuario.estagiario_dev = True
        db.session.commit()
        assert dev.get(link).status_code == 409
        usuario.estagiario_dev = False
        db.session.commit()
    assert dev.get(link).status_code == 200
    monkeypatch.setattr(draft, 'time', SimpleNamespace(time=lambda: float('inf')))
    assert dev.get(link).status_code == 409


def test_sprint_revalidada_antes_de_gravar(app, preparar):
    dev = logged_in(app, 3)
    link = preparar(dev, 'Criar card de revisão do estoque na sprint 24.')['links'][0]['url']
    assert 'value="2" selected>Sprint 24' in dev.get(link).text
    with app.app_context():
        db.session.get(SprintEquipe, 2).encerrada_em = now_brazil_naive()
        db.session.commit()
    assert 'A sprint não está mais disponível' in dev.get(link).text
    recusa = dev.post(link, data=formulario(link, confirmar='sim'))
    assert recusa.status_code == 422 and 'Escolha uma sprint' in recusa.text
    with app.app_context():
        assert not TarefaEquipe.query.count()
    assert dev.post(link, data=formulario(link, confirmar='sim', sprint_id='')).status_code == 303
    with app.app_context():
        assert TarefaEquipe.query.one().sprint_id is None


def test_responsavel_perdeu_acesso_antes_da_confirmacao(app, preparar):
    dev = logged_in(app, 3)
    link = preparar(dev, 'Crie um card para Ester revisar o mapa')['links'][0]['url']
    with app.app_context():
        db.session.get(Usuario, 5).trabalha_oceano_azul = False
        db.session.commit()
    assert 'O responsável perdeu acesso' in dev.get(link).text
    recusada = dev.post(link, data=formulario(link, confirmar='sim'))
    assert recusada.status_code == 422 and 'Escolha um responsável com acesso' in recusada.text
    with app.app_context():
        assert not TarefaEquipe.query.count()


def test_campos_explicitos_e_sprint_por_nome(app, preparar):
    dev = logged_in(app, 3)
    with app.app_context():
        db.session.get(SprintEquipe, 1).nome = 'Implantação'
        db.session.commit()
    resposta = preparar(dev, 'Abra um cartão: ajustar o mapa, atribua à Ester, prioridade baixa e sprint: Implantação.')
    previa = dev.get(resposta['links'][0]['url']).text
    assert 'value="Ajustar o mapa"' in previa and 'selected>Ester Santos' in previa
    assert 'value="low" selected' in previa and 'value="1" selected>Implantação' in previa
    resposta = preparar(dev, 'Crie um card para revisar o caixa. Critérios: saldos devem coincidir')
    previa = dev.get(resposta['links'][0]['url']).text
    assert 'value="Revisar o caixa"' in previa and '>saldos devem coincidir</textarea>' in previa


@pytest.mark.parametrize('campos, prioridade, sprint', [
    ('. Prioridade baixa, sem responsável e sem sprint', 'low', ''),
    (', prioridade baixa, sem responsável e sem sprint', 'low', ''),
    ('. Prioridade alta. Sem responsável. Na sprint atual', 'high', 1),
])
def test_campos_antes_do_criterio_nao_deixam_fragmentos_no_pedido(app, preparar, campos, prioridade, sprint):
    dev = logged_in(app, 3)
    tarefa = 'revisar o contraste dos filtros do Kanban'
    criterio = 'os filtros devem ficar legíveis no celular e no computador'
    with patch.object(draft, '_conteudo_ia', return_value=None) as gerar:
        preparar(dev, f'Crie uma tarefa para {tarefa}{campos}. Critério de aceite: {criterio}.')
    gerar.assert_called_once_with(f'{tarefa}. Critério de aceite: {criterio}')
    with dev.session_transaction() as dados:
        assert dados[draft.CHAVE]['form'] == dict(
            titulo='Revisar o contraste dos filtros do Kanban',
            descricao='Revisar o contraste dos filtros do Kanban',
            criterios=criterio, prioridade=prioridade, responsavel_id='', sprint_id=sprint,
        )


def test_conectivo_entre_campos_nao_entra_no_nome_nem_altera_a_descricao(app, preparar):
    dev = logged_in(app, 3)
    preparar(dev, 'Crie um card para somar R$ 1,50 e R$ 2,50. Prioridade alta, responsável: Ester e sem sprint. '
                  'Critérios de aceitação: exibir R$ 4,00 e permitir exportar.')
    with dev.session_transaction() as dados:
        form = dados[draft.CHAVE]['form']
        assert form['responsavel_id'] == 5
        assert form['descricao'] == 'Somar R$ 1,50 e R$ 2,50'
        assert form['criterios'] == 'exibir R$ 4,00 e permitir exportar'


def test_ambiguidade_e_estagio_sem_acesso_a_planejamento(app, preparar, board_members):
    estagiario, colega, dev = board_members
    with app.app_context():
        db.session.get(Usuario, 2).nome_uvis = 'Ana Melo'
        db.session.commit()
    resposta = preparar(dev, 'Crie um card para Ana ajustar o portal na sprint 999.')
    assert 'um único responsável' in resposta['answer'] and 'uma única sprint' in resposta['answer']
    previa = dev.get(resposta['links'][0]['url']).text
    assert 'selected>Ana' not in previa and 'value="Ajustar o portal"' in previa
    resposta = preparar(estagiario, 'Cadastrar tarefa para mim testar o mapa, prioridade alta, na sprint atual.')
    link = resposta['links'][0]['url']
    assert 'prioridade será média' in resposta['answer']
    previa = estagiario.get(link).text
    assert 'name="sprint_id"' not in previa and 'name="prioridade"' not in previa
    dados = formulario(link, confirmar='sim', responsavel_id='1')
    assert estagiario.post(link, data=dados).status_code == 422
    assert estagiario.post(link, data={**dados, 'sprint_id': ''}).status_code == 303
    with app.app_context():
        tarefa = TarefaEquipe.query.one()
        assert (tarefa.sprint_id, tarefa.prioridade, tarefa.responsavel_id) == (None, 'medium', 1)


def test_ia_estrutura_texto_sem_mudar_campos_autorizados(app, preparar, monkeypatch):
    app.config['OPENAI_API_KEY'] = 'teste'
    dev = logged_in(app, 3)
    monkeypatch.setattr(draft.azul, 'OpenAI', lambda **kwargs: nullcontext(object()))
    gerado = dict(titulo='Revisar conciliação', descricao='Conferir lançamentos', criterios='Saldos devem coincidir')
    chamadas = []

    def responder(client, **params):
        chamadas.append(params)
        return SimpleNamespace(status='completed', output_text=json.dumps(gerado))

    monkeypatch.setattr(draft.azul.metering, 'respond', responder)
    pedido = 'Crie uma tarefa para Ester revisar o caixa, token=privado, prioridade alta, na sprint atual'
    link = preparar(dev, pedido)['links'][0]['url']
    pagina = dev.get(link).text
    assert 'Revisar conciliação' in pagina and 'Saldos devem coincidir' in pagina
    assert 'selected>Ester Santos' in pagina and 'value="1" selected>Sprint 23' in pagina
    assert 'value="high" selected' in pagina
    chamada = chamadas[0]
    assert not chamada['store'] and 'tools' not in chamada
    assert chamada['model'] == 'gpt-6.1-sol'
    assert 'privado' not in str(chamada['input']) and 'Ester' not in str(chamada['input'])
    gerado['prioridade'] = 'low'
    pagina = dev.get(preparar(dev, pedido)['links'][0]['url']).text
    assert 'Revisar conciliação' not in pagina and 'value="high" selected' in pagina
    with patch.object(draft.azul.metering, 'respond', side_effect=draft.control_store.BudgetExceeded()):
        pagina = dev.get(preparar(dev, pedido)['links'][0]['url']).text
    assert 'Validar o pedido' in pagina and 'privado' not in pagina
    with app.app_context():
        assert not TarefaEquipe.query.count()
