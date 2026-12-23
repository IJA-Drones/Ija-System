"""Short, read-only DEV briefing for explicit playback after login."""
from datetime import datetime, timedelta, timezone

from flask import current_app, url_for
from sqlalchemy import case, func

from app.models import AuditoriaUsuario
from app.modules.chatbot import dev_health, voice
from app.modules.dev_dashboard.service import _failure_filter
from app.modules.gestao_ti.permissions import can_access_endpoint
from app.shared.timezone import BRAZIL_TZ

INVITATION = 'Gostaria de ouvir suas pendências de hoje?'


def allowed(user):
    return (dev_health.allowed(user)
            and can_access_endpoint(user, 'main.dev_dashboard_briefing', 'GET', legacy=True)
            and can_access_endpoint(user, 'main.azul_help', 'POST', legacy=True))


def _recent_failures(now):
    return AuditoriaUsuario.query.filter(
        _failure_filter(), AuditoriaUsuario.criado_em.between(now - timedelta(hours=24), now),
    )


def _board_summary(user):
    if ('suporte_interno.quadro' not in current_app.view_functions
            or not can_access_endpoint(user, 'suporte_interno.quadro')):
        return None
    from app.modules.suporte_interno.quadro_azul import resumo_diario

    return resumo_diario(user)


def priorities(user):
    if not getattr(user, 'trabalha_oceano_azul', False) or not allowed(user):
        return None

    now = datetime.now(timezone.utc)
    failures = _recent_failures(now.replace(tzinfo=None)).with_entities(
        (AuditoriaUsuario.status_code >= 500).label('server'),
        func.count().label('total'),
        func.max(AuditoriaUsuario.id).label('example'),
    ).group_by('server')
    by_server = {row.server: row for row in failures}
    rows = []

    def add_failures(server, title, message):
        group = by_server.get(server)
        if group:
            rows.append(dict(
                title=title, detail=f'Últimas 24 h · Abrir #{group.example}', icon='bug',
                total=group.total, url=url_for('main.dev_dashboard', erro=group.example), message=message,
            ))

    add_failures(True, 'Falhas de servidor · 5xx', 'Eu começaria pelas falhas de servidor. Abra a ocorrência para investigar comigo.')
    if 'suporte_interno.fila' in current_app.view_functions and can_access_endpoint(user, 'suporte_interno.fila'):
        from app.modules.suporte_interno.models import ChamadoInterno

        mine = (ChamadoInterno.status == 'em_andamento') & (ChamadoInterno.responsavel_id == user.id)
        triage, in_progress = ChamadoInterno.query.with_entities(
            func.count(case((ChamadoInterno.aguarda_triagem, 1))),
            func.count(case((mine, 1))),
        ).one()
        if triage:
            rows.append(dict(
                title='Chamados para triagem', detail='Em análise e sem responsável', icon='inbox',
                total=triage, url=url_for('suporte_interno.fila', status='em_analise', responsavel_id='sem_responsavel'),
                message='Há chamados aguardando triagem. Confira o impacto e defina quem vai atender.',
            ))
        if in_progress:
            rows.append(dict(
                title='Meus chamados', detail='Em andamento', icon='tools',
                total=in_progress, url=url_for('suporte_interno.fila', status='em_andamento', responsavel_id=user.id),
                message='Confira o andamento dos chamados que estão com você.',
            ))
    board = _board_summary(user)
    if board and board['total'] > board['concluidas']:
        # A mesma tarefa pode ter mais de um alerta. Conte uma vez por card.
        if board['alta_sem_responsavel']:
            message = 'Confira as tarefas de prioridade alta que estão sem responsável.'
        elif board['paradas']:
            message = 'Confira as tarefas sem atualização e veja se alguém precisa de ajuda.'
        elif board['revisao']:
            message = 'Há tarefas aguardando revisão no Kanban.'
        else:
            message = 'Veja o que falta concluir no Kanban.'
        rows.append(dict(
            title='Kanban · Tarefas pendentes', icon='kanban', url=board['url'],
            detail=f"{board['titulo']} · {board['concluidas']} de {board['total']} concluídas",
            total=board['total'] - board['concluidas'], message=message,
        ))
    add_failures(False, 'Respostas HTTP · 4xx', 'Confira se a resposta HTTP era esperada antes de abrir uma correção.')
    return {
        'now': now.astimezone(BRAZIL_TZ), 'rows': rows, 'total': sum(row['total'] for row in rows),
        'has_board': board is not None,
        'message': rows[0]['message'] if rows else 'A fila de desenvolvimento está em dia!',
    }


def build(user):
    if not allowed(user):
        raise PermissionError('O resumo de desenvolvimento exige acesso DEV ao painel, aos erros e à Azul.')
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    failures = _recent_failures(now)
    total, server = failures.with_entities(
        func.count(AuditoriaUsuario.id),
        func.count(case((AuditoriaUsuario.status_code >= 500, 1))),
    ).one()
    groups = failures.with_entities(
        AuditoriaUsuario.endpoint, AuditoriaUsuario.path, AuditoriaUsuario.metodo, AuditoriaUsuario.status_code,
        func.count(AuditoriaUsuario.id).label('total'), func.max(AuditoriaUsuario.id).label('example_id'),
    ).group_by(AuditoriaUsuario.endpoint, AuditoriaUsuario.path, AuditoriaUsuario.metodo, AuditoriaUsuario.status_code).order_by(
        case((AuditoriaUsuario.status_code >= 500, 1), else_=0).desc(),
        func.count(AuditoriaUsuario.id).desc(), func.max(AuditoriaUsuario.id).desc(),
    ).limit(3).all()
    board = _board_summary(user)
    lines, links = [], []
    if board:
        lines.append(board['texto'])
        links.append({'label': 'Abrir Kanban', 'url': board['url']})
    if total:
        lines.append(f'Nas últimas 24 horas, houve {total} falha'
                     + (' HTTP' if total == 1 else 's HTTP') + f', sendo {server} de servidor.')
    labels = {'main.admin_dashboard': 'painel administrativo', 'main.financeiro_central': 'central financeira',
              'main.mobile_me': 'sessão do aplicativo', 'main.mobile_agente_painel': 'painel móvel do agente',
              'main.mobile_agro_vincular': 'vinculação do controle do Agro',
              'main.atualizar': 'edição de solicitações', 'main.api_cep_by_address': 'consulta de CEP',
              'main.os_imagem_principal': 'foto principal da ordem de serviço',
              'main.os_imagem_complementar': 'fotos complementares da ordem de serviço',
              'main.admin_logs_usuarios': 'auditoria de usuários', 'main.admin_historico_os': 'histórico de ordens de serviço',
              'main.ortomosaico_arquivo': 'arquivo de ortomosaico', 'main.azul_help': 'ajuda da Azul',
              'main.os_upload_complementary_stream': 'upload complementar da ordem de serviço',
              'main.video_upload_session_chunk': 'envio de partes de vídeo'}
    for row in groups:
        known = row.endpoint in current_app.view_functions
        label = labels.get(row.endpoint) or (row.endpoint.split('.')[-1].replace('_', ' ') if known else 'endereço sem rota registrada')
        lines.append(f'HTTP {row.status_code}, em {label}: {row.total} ocorrência' + ('.' if row.total == 1 else 's.'))
        links.append({'label': f'Investigar #{row.example_id} · HTTP {row.status_code}', 'url': f'/dev?erro={row.example_id}'})
    if server:
        lines.append('Comece pelas falhas de servidor. Abra os registros indicados para conferir os logs e a causa antes de corrigir.')
    elif total:
        lines.append('Comece pelo grupo mais recorrente e confira se a resposta foi esperada antes de tratar como defeito.')
    else:
        lines.append('O painel não registrou falhas HTTP nas últimas 24 horas. Confira também as verificações de infraestrutura.')
    if total > 1:
        lines.append('Um mesmo problema pode gerar mais de uma ocorrência HTTP.')
    text = '\n\n'.join(lines)
    return {'answer': text, 'speech': voice.offer(text, user, progressive=True), 'links': links,
            'metrics': {'errors_24h': total, 'server_errors_24h': server},
            'generated_at': now.replace(tzinfo=timezone.utc).isoformat()}
