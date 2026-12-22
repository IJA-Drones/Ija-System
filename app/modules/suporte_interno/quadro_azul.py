"""Consultas da Azul. Os números e os destinos vêm sempre do quadro autorizado."""
import re
import sqlite3
from datetime import timedelta

from flask import current_app, url_for
from openai import OpenAIError
from sqlalchemy import case, func

from app.extensions import db
from app.modules.chatbot import control_store, settings
from app.models import Usuario
from app.modules.chatbot.topics import normalize
from app.modules.gestao_ti.permissions import can_access_endpoint
from app.shared.timezone import now_brazil_naive

from . import service
from .models import SprintEquipe, TarefaEquipe as Card

QUADRO = 'suporte_interno.quadro'
DIAS_SEM_ATUALIZACAO = 3


def permitido(usuario):
    return (QUADRO in current_app.view_functions and service.is_dev(usuario)
            and can_access_endpoint(usuario, QUADRO)
            and can_access_endpoint(usuario, 'main.azul_help', 'POST'))


def _escopo(usuario, agora, periodo):
    query = service.visible_team_tasks(usuario)
    sprint = None
    if periodo in ('atual', 'proxima', 'diario'):
        hoje = agora.date()
        sprints = service.sprints_planejaveis(hoje)
        sprint = sprints.filter(SprintEquipe.inicio > hoje if periodo == 'proxima'
                                else SprintEquipe.inicio <= hoje).first()
        if sprint:
            query = query.filter(Card.sprint_id == sprint.id)
            periodo = sprint.id if periodo == 'proxima' else 'atual'
        elif periodo != 'diario':
            return None, None, {}
        else:
            periodo = None
    elif periodo == 'sem':
        query = query.filter(Card.sprint_id.is_(None))
    return query, sprint, {'sprint': periodo} if periodo else {}


def _indicadores(query, limite):
    def contar(condicao):
        return func.count(case((condicao, 1)))

    aberta = Card.status != 'concluido'
    totais = query.with_entities(
        func.count(Card.id).label('total'),
        contar(Card.status == 'concluido').label('concluidas'),
        contar(Card.status == 'em_revisao').label('revisao'),
        contar(Card.status == 'em_andamento').label('andamento'),
        contar(aberta & (Card.prioridade == 'high') & Card.responsavel_id.is_(None)).label('alta_sem_responsavel'),
        contar(aberta & (Card.atualizado_em < limite)).label('paradas'),
    ).one()
    return dict(totais._mapping)


def _progresso(dados):
    return (f"{dados['concluidas']} de {dados['total']} tarefas concluídas. "
            f"{dados['andamento']} em andamento e {dados['revisao']} em revisão.")


def resumo_diario(usuario):
    if not permitido(usuario):
        return None
    agora = now_brazil_naive()
    query, sprint, filtros = _escopo(usuario, agora, 'diario')
    dados = _indicadores(query, agora - timedelta(days=DIAS_SEM_ATUALIZACAO))
    titulo = sprint.nome if sprint else 'Quadro da equipe'
    texto = f'No Kanban, {titulo}. ' + (_progresso(dados) if dados['total'] else 'Nenhuma tarefa visível.')
    texto += _alertas(dados)
    return dict(dados, titulo=titulo, texto=texto, url=url_for(QUADRO, **filtros))


def _tarefas(n):
    return f"{n} tarefa" + ('' if n == 1 else 's')


def _alertas(dados, dias=DIAS_SEM_ATUALIZACAO):
    texto = ''
    if dados['alta_sem_responsavel']:
        texto += f" Há {_tarefas(dados['alta_sem_responsavel'])} de prioridade alta sem responsável."
    if dados['paradas']:
        texto += f" {_tarefas(dados['paradas'])} sem atualização há mais de {dias} dias."
    return texto


_CARGA = re.compile(r'\b(?:carga|sobrecarr\w*|distribui\w*|por (?:pessoa|responsavel|dev)|quem .{0,30}mais (?:demandas|tarefas|cards|trabalho))\b')
_RISCO = re.compile(r'\b(?:riscos?|ameaca\w*|gargalos?|prioriz\w*|analise|analisar|por onde (?:comec\w*|inicio)|plano de acao|vai dar tempo|o que pode atrasar)\b')
_PARADAS = re.compile(r'\b(?:parad[ao]s?|travad[ao]s?|estagnad[ao]s?|sem (?:atualiz\w*|moviment\w*|mexer)|inativ[ao]s?)\b')
_MINHAS = re.compile(r'\b(?:minh[ao]s?|pra mim|para mim|eu tenho|tenho (?:pra|para|que)|meus?|comigo)\b')
_CONTINUACAO = re.compile(r'^(?:e |so |apenas |dess[ae]s |quais |mostr[ae] |liste |quem |por onde |o que )')
_NUMERO = re.compile(r'(?:#|(?:tarefa|card|cartao) +)(\d{1,10})\b')


def solicitada(mensagem, pagina, intencao, contexto, *, usuario, assunto):
    texto = normalize(mensagem).strip()
    if intencao == 'kanban' or re.search(r'\b(?:ka[nm]ban|sprints?|quadro da equipe)\b', texto):
        return True
    # "Tarefas" também aparece em outros módulos. Preserve o fluxo desses usuários.
    if assunto == 'health' or not service.is_dev(usuario):
        return False
    if re.search(r'\b(?:tarefas?|cards?)\b', texto):
        return True
    if _CARGA.search(texto) and re.search(r'\b(?:equipe|demandas|trabalho|devs?)\b', texto):
        return True
    if re.search(r'\b(?:erros?|chamados?|os|relatorios?|financeiro|agro|permissoes|sistema)\b', texto):
        return False
    no_quadro = pagina.startswith('/suporte-interno/quadro') or isinstance(contexto, dict)
    return bool(no_quadro and (
        _PARADAS.search(texto) or _RISCO.search(texto) or _NUMERO.search(texto)
        or re.search(r'\b(?:em revisao|em andamento|alta prioridade|prioridade alta|sem responsavel|tenho (?:pra|para|que) fazer|resumo de hoje|cartao)\b', texto)
        or (isinstance(contexto, dict) and _CONTINUACAO.search(texto)
            and re.search(r'\b(?:alta|baixa|media|minhas|meus|proxima|concluid\w*|abert\w*|equipe|falt\w*|urgentes?|quais sao)\b', texto))
    ))


def _analise(dados, dias, dias_parada):
    """Apenas totais. O modelo não recebe nomes, títulos, pergunta ou acesso ao banco."""
    from .azul import structured_analysis
    chave = current_app.config.get('OPENAI_API_KEY')
    if not chave:
        return None
    try:
        config = settings.current()
        if not config['enabled']:
            return None
        db.session.rollback()
        plano = structured_analysis(
            chave, config, dict(dados, dias_ate_fim_da_sprint=dias,
                                dias_sem_atualizacao=dias_parada),
            name='riscos_kanban', limits={'prioridade': 280, 'proximo_passo': 220},
            instructions="""Você é a Azul. Recomende um plano curto para a entrega, em português brasileiro.
Use exclusivamente estes indicadores calculados. Em prioridade, explique a decisão mais importante
e por que ela vem primeiro. Em proximo_passo, proponha uma segunda ação concreta e como conferir
se funcionou. Considere o tempo restante, a fila de revisão e tarefas prioritárias sem responsável.
As categorias podem se sobrepor. Paradas são tarefas abertas sem atualização, não bloqueios comprovados.
Não presuma capacidade, causas ou atraso. Não invente nomes, prazos ou dados. Os números e os cards
serão mostrados separadamente, não os repita. Não use links, listas, algarismos nem cabeçalhos.""")
        if plano and not re.search(r'\d|https?://|#', ' '.join(plano.values())):
            return f"{plano['prioridade']}\n\n{plano['proximo_passo']}"
    except (OpenAIError, control_store.StoreError, sqlite3.Error, ValueError, TypeError):
        current_app.logger.warning('Azul: análise da sprint indisponível. Usando indicadores locais.')
    return None


def _prioridades(dados, dias, dias_parada):
    if dados['total'] == dados['concluidas']:
        return 'Não há tarefas pendentes neste recorte.', 'local'
    sugestao = _analise(dados, dias, dias_parada)
    if sugestao:
        return sugestao, 'ia'
    acoes = []
    if dados['alta_sem_responsavel']:
        acoes.append('Comece definindo responsáveis para as tarefas de prioridade alta.')
    if dados['revisao']:
        acoes.append('Confira os critérios de aceite dos itens em revisão para liberar as entregas.')
    if dados['paradas']:
        acoes.append('Pergunte se há impedimentos nas tarefas sem atualização antes de replanejar.')
    if dias is not None and dias <= 2:
        acoes.append('Com o fim da sprint próximo, confirme o que ainda cabe na entrega.')
    if not acoes:
        acoes.append('Confirme o próximo passo da primeira tarefa e conclua o que está em andamento antes de abrir outra frente.')
    return ' '.join(acoes), 'local'


def _carga(query):
    total = func.count(Card.id)
    linhas = (query.join(Usuario, Card.responsavel_id == Usuario.id)
              .with_entities(Usuario.nome_uvis, total).group_by(Usuario.id, Usuario.nome_uvis)
              .order_by(total.desc(), Usuario.nome_uvis, Usuario.id).limit(10).all())
    return [{'nome': nome, 'total': n} for nome, n in linhas]


def _cards(query, agora):
    ordenar = case(((Card.prioridade == 'high') & Card.responsavel_id.is_(None), 0),
                   (Card.prioridade == 'high', 1), (Card.status == 'em_revisao', 2),
                   (Card.prioridade == 'medium', 3), else_=4)
    linhas = (query.outerjoin(Usuario, Card.responsavel_id == Usuario.id)
              .with_entities(Card.id, Card.titulo, Card.status, Card.prioridade, Card.atualizado_em,
                             Usuario.nome_uvis.label('pessoa'))
              .order_by(ordenar, Card.atualizado_em, Card.id).limit(5).all())
    return [dict(id=c.id, titulo=c.titulo, etapa=service.ETAPAS_QUADRO[c.status],
                 prioridade=service.PRIORIDADES_QUADRO[c.prioridade], responsavel=c.pessoa or 'Sem responsável',
                 dias=max(0, (agora - c.atualizado_em).days),
                 url=url_for('suporte_interno.tarefa', tarefa_id=c.id)) for c in linhas]


def _periodo(texto, anterior):
    if 'sem sprint' in texto:
        return 'sem'
    if 'proxima' in texto and ('sprint' in texto or anterior):
        return 'proxima'
    if 'sprint' in texto and 'todas as sprints' not in texto:
        return 'atual'
    if 'quadro todo' in texto or 'todas as sprints' in texto:
        return None
    if anterior.get('periodo') in ('atual', 'proxima', 'sem', 'diario'):
        return anterior['periodo']
    if 'resumo' in texto and 'hoje' in texto:
        return 'diario'
    return None


def _nome_solicitado(texto):
    nome = re.search(
        r'\b(?:com (?:a |o )?|(?:tarefas?|cards?|demandas?|as|os) d[ao] |atribuid[ao]s? (?:a|ao|para) (?:a |o )?)'
        r'([a-z][a-z-]*(?: [a-z][a-z-]*){0,4}?)'
        r'(?= (?:nest[ae]|n[ao]|d[ao]|em|hoje|sem|parad\w*|pendentes?|com|para|que)\b|[?.!,]|$)', texto)
    if not nome or nome[1].split()[0] in {
        'a', 'o', 'minha', 'meu', 'prioridade', 'responsavel', 'mais', 'menos', 'risco', 'status',
        'alta', 'media', 'baixa', 'atraso', 'prazo', 'pendencias', 'problemas', 'entrega',
        'sprint', 'proxima', 'equipe', 'time', 'quadro', 'kanban', 'kamban', 'hoje',
    }:
        return None
    return nome[1]


def responder(mensagem, usuario, contexto=None):
    from .rascunho_azul import responder_criacao
    texto = normalize(mensagem).strip()
    if not re.search(r'\babr[ae] (?:[oa] )?(?:tarefa|card|cartao) #?\d+', texto):
        rascunho = responder_criacao(mensagem, usuario)
        if rascunho:
            return rascunho
    anterior = contexto if isinstance(contexto, dict) and _CONTINUACAO.search(texto) else {}
    if re.search(r'\b(?:como|onde) (?:eu |posso )?(?:criar|crio|cadastrar|adicionar|abrir) (?:uma? )?(?:tarefa|card)\b', texto):
        return dict(answer='Descreva o que precisa. Por exemplo, “Crie uma tarefa para revisar a busca de clientes”. '
                           'Vou preparar um rascunho para você conferir antes de criar o card.',
                    links=[dict(label='Nova tarefa', url=url_for('suporte_interno.nova_tarefa'))])
    carga = bool(_CARGA.search(texto))
    if carga and not service.can_manage_team_board(usuario):
        return dict(answer='Seu perfil permite consultar suas tarefas e as disponíveis para assumir.', links=[])
    agora = now_brazil_naive()
    periodo = _periodo(texto, anterior)
    query, sprint, filtros = _escopo(usuario, agora, periodo)
    if query is None:
        return dict(answer='Não há uma próxima sprint planejada.' if periodo == 'proxima' else 'Não há sprint em andamento.',
                    links=[dict(label='Ver quadro completo', url=url_for(QUADRO))])
    titulo = sprint.nome if sprint else 'Sem sprint' if periodo == 'sem' else 'Kanban'
    dias = (sprint.fim - agora.date()).days if sprint else None
    numero = _NUMERO.search(texto)
    if ('#' in texto and not numero) or (numero and not 0 < int(numero[1]) <= 2_147_483_647):
        return dict(answer='Informe o número do card, por exemplo “Tarefa #123”.', links=[])
    if numero:
        query = query.filter(Card.id == int(numero[1]))
    elif 'hoje' in texto and _MINHAS.search(texto) and not periodo:
        # Não há vencimento por card. Exclua apenas as sprints que ainda não começaram.
        futuras = SprintEquipe.query.with_entities(SprintEquipe.id).filter(SprintEquipe.inicio > agora.date())
        query = query.filter(Card.sprint_id.is_(None) | ~Card.sprint_id.in_(futuras.statement))
    nome = _nome_solicitado(texto) if not (numero or carga) else None
    if nome:
        pessoas = (query.join(Usuario, Card.responsavel_id == Usuario.id)
                   .with_entities(Usuario.id, Usuario.nome_uvis).distinct().all())
        encontrados = [p for p in pessoas if nome == normalize(p.nome_uvis)
                       or normalize(p.nome_uvis).startswith(nome + ' ')]
        if len(encontrados) != 1:
            aviso = ('Há mais de uma pessoa com esse nome. Informe o nome completo.' if encontrados
                     else 'Nenhuma tarefa visível para esse nome. Confira o responsável e a sprint.')
            return dict(answer=aviso, links=[])
        query = query.filter(Card.responsavel_id == encontrados[0].id)
        titulo += ' · ' + encontrados[0].nome_uvis
    elif re.search(r'\b(?:sem (?:responsavel|dono|atribuicao)|disponiveis)\b', texto):
        filtros['minhas'] = 'sem'
    elif _MINHAS.search(texto) and not carga:
        filtros['minhas'] = '1'
    elif anterior.get('minhas') in ('1', 'sem') and not numero and not carga and 'equipe' not in texto:
        filtros['minhas'] = anterior['minhas']
    if 'minhas' in filtros:
        minhas = filtros['minhas'] == '1'
        query = query.filter(Card.responsavel_id == (usuario.id if minhas else None))
        titulo += ' · ' + ('Minhas tarefas' if minhas else 'Sem responsável')
    prioridade = next((p for p, nome in service.PRIORIDADES_QUADRO.items()
                       if re.search(r'\b' + normalize(nome) + r's?\b', texto)), None)
    if 'urgente' in texto or 'prioritari' in texto:
        prioridade = 'high'
    if prioridade:
        query = query.filter(Card.prioridade == prioridade)
        titulo += ' · Prioridade ' + service.PRIORIDADES_QUADRO[prioridade].lower()
    paradas = bool(_PARADAS.search(texto))
    duracao = re.search(r'\b(\d{1,4}|um|dois|tres|quatro|cinco|seis|sete|oito|nove|dez) dias?\b', texto)
    dias_parada = DIAS_SEM_ATUALIZACAO
    if duracao and paradas:
        valor = duracao[1]
        dias_parada = int(valor) if valor.isdigit() else dict(um=1, dois=2, tres=3, quatro=4, cinco=5, seis=6, sete=7, oito=8, nove=9, dez=10)[valor]
    limite = agora - timedelta(days=dias_parada)
    if paradas:
        query = query.filter(Card.atualizado_em < limite, Card.status != 'concluido')
    etapa = next((chave for chave, expressao in (
        ('em_revisao', r'\brevisao\b'), ('em_andamento', r'\bem andamento\b'),
        ('a_fazer', r'\ba fazer\b'), ('concluido', r'\b(?:concluid[ao]s?|finalizad[ao]s?|entregues)\b')
    ) if re.search(expressao, texto)), None)
    if etapa and not carga:
        query = query.filter(Card.status == etapa)
        titulo += ' · ' + service.ETAPAS_QUADRO[etapa]
    risco = bool(_RISCO.search(texto) and not numero)
    lista = bool(nome or carga or paradas or etapa or numero or prioridade or 'minhas' in filtros
                 or re.search(r'\b(?:falt\w*|abert\w*|pendentes?|listar?|quais|restam|mostr\w*)\b', texto))
    if carga or (lista and not etapa and not numero and not risco and 'resumo' not in texto):
        query = query.filter(Card.status != 'concluido')
    dados = _indicadores(query, limite)
    links = [dict(label='Abrir quadro', url=url_for(QUADRO, **filtros))]
    visual = dict(titulo=titulo, horario=agora.strftime('%H:%M'), total=dados['total'])
    if not dados['total']:
        resposta = 'Nenhuma tarefa visível com esses filtros.'
    elif carga:
        pessoas = _carga(query)
        visual['pessoas'] = pessoas
        resposta = 'Não há tarefas atribuídas neste recorte.'
        if pessoas:
            maior = pessoas[0]['total']
            nomes = ', '.join(p['nome'] for p in pessoas if p['total'] == maior)
            resposta = f"Maior volume em aberto com {nomes} ({_tarefas(maior)}). A contagem não mede esforço ou produtividade."
    else:
        if risco or not lista:
            visual['progresso'] = dados
            resposta = _progresso(dados) + _alertas(dados, dias_parada)
            if dias is not None:
                resposta += f" A sprint termina em {sprint.fim:%d/%m}."
            if risco:
                plano, visual['analise'] = _prioridades(dados, dias, dias_parada)
                resposta += '\n\n' + plano
        else:
            resposta = f"Encontrei {_tarefas(dados['total'])}"
            if paradas:
                resposta += f" sem atualização há mais de {dias_parada} dias"
            resposta += '.'
        itens = query if etapa or numero else query.filter(Card.status != 'concluido')
        visual['cards'] = _cards(itens, agora)
        if lista and not risco and len(visual['cards']) == 5 and dados['total'] > 5:
            resposta += f" Mostro as {len(visual['cards'])} primeiras abaixo."
        if numero and visual['cards']:
            card = visual['cards'][0]
            resposta = (f"#{card['id']} · {card['etapa']}. Prioridade {card['prioridade'].lower()}. "
                        f"{card['responsavel']}. Abra o card e escolha “Analisar com a Azul” para ver o roteiro.")
    return dict(answer=resposta, links=links, kanban=visual,
                kanban_context=dict(periodo=periodo, minhas=filtros.get('minhas')))
