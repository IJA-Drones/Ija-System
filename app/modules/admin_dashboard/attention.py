"""Shared criteria for Azul counts and the paginated municipal panel."""
from datetime import date, timedelta
from typing import NamedTuple

from flask import abort
from sqlalchemy import case, func

from app.models import OrdemServico, Solicitacao
from app.modules.admin_dashboard import briefing
from app.modules.gestao_ti.permissions import can_access_endpoint
from app.shared.access import is_admin_global_user
from app.shared.os_history_filters import retorno_automatico_condition
from app.shared.timezone import now_brazil_naive

LABELS = {
    'hoje': 'Pendentes/em análise agendadas para hoje',
    'anteriores': 'Pendentes/em análise com agendamento anterior à referência',
    'sem_equipe': 'Aprovadas sem equipe, em qualquer data',
}


class Priority(NamedTuple):
    title: str
    detail: str
    icon: str
    message: str


PRIORITIES = {
    'equipe_hoje': Priority(
        'Sem equipe hoje', 'Solicitações aprovadas', 'people',
        'Eu começaria pela operação de hoje às {hora}. Ela ainda está sem equipe.',
    ),
    'decisao_hoje': Priority(
        'Agendadas para hoje', 'Pendentes ou em análise', 'calendar-check',
        'Encontrei uma solicitação para hoje às {hora} que ainda aguarda decisão.',
    ),
    'equipe_amanha': Priority(
        'Sem equipe amanhã', 'Solicitações aprovadas', 'people',
        'A operação de amanhã às {hora} já foi aprovada e ainda precisa de uma equipe.',
    ),
    'decisao_amanha': Priority(
        'Agendadas para amanhã', 'Pendentes ou em análise', 'calendar-event',
        'Já dá para revisar a solicitação de amanhã às {hora}. Ela ainda aguarda decisão.',
    ),
    'retornos_abertos': Priority(
        'Retornos sem fechamento', 'Data passada e OS em aberto', 'arrow-repeat',
        'Encontrei um retorno de {data} sem fechamento. Vale conferir o registro da OS.',
    ),
    'revisar_anteriores': Priority(
        'Últimos 7 dias', 'Pendentes ou em análise', 'clock-history',
        'A solicitação agendada para {data} ainda aguarda decisão. Confira se precisa de uma nova data.',
    ),
}
HISTORY = 'historico_pendencias'
RECENT_WINDOW = timedelta(days=7)


def criteria(day):
    pending = briefing.pending()
    return {
        'hoje': pending & (Solicitacao.data_agendamento == day),
        'anteriores': pending & (Solicitacao.data_agendamento < day),
        'sem_equipe': Solicitacao.status.in_(['APROVADO', 'APROVADO COM RECOMENDACOES', 'APROVADO COM RECOMENDAÇÕES']) & Solicitacao.equipe_id.is_(None),
    }


def can_view_priorities(user):
    from app.modules.admin_dashboard.service import can_access_admin_panel

    return (
        getattr(user, 'trabalha_oceano_azul', False)
        and is_admin_global_user(user)
        and can_access_endpoint(user, 'main.admin_dashboard', legacy=can_access_admin_panel(user))
        and can_access_endpoint(user, 'main.azul_help', 'POST')
    )


def _priority_query(query, day):
    """Use one classification for the counter, list and export, even for overlapping cases."""
    tomorrow = day + timedelta(days=1)
    scheduled = Solicitacao.data_agendamento
    today_filters = criteria(day)
    without_team = today_filters['sem_equipe']
    open_return = (
        (scheduled < day)
        & retorno_automatico_condition()
        & Solicitacao.ordem_servico.has(OrdemServico.respondido_em.is_(None))
    )
    query = briefing.scheduled_requests(query).filter(scheduled <= tomorrow, ~briefing.completed())
    priority = case(
        (without_team & (scheduled == day), 'equipe_hoje'),
        (today_filters['hoje'], 'decisao_hoje'),
        (without_team & (scheduled == tomorrow), 'equipe_amanha'),
        (criteria(tomorrow)['hoje'], 'decisao_amanha'),
        ((scheduled < day - RECENT_WINDOW) & (open_return | today_filters['anteriores']), HISTORY),
        (open_return, 'retornos_abertos'),
        (today_filters['anteriores'], 'revisar_anteriores'),
    )
    return query, priority


def management_priorities(user):
    if not can_view_priorities(user):
        return None

    from app.modules.admin_dashboard.service import build_admin_dashboard_query

    now = now_brazil_naive()
    # The queue spans the user's panel, independently of the current search or page.
    base = build_admin_dashboard_query(user, '', '', '', '', '').enable_eagerloads(False)
    query, priority = _priority_query(base, now.date())
    groups = query.with_entities(
        priority.label('priority'),
        func.count().label('total'),
        func.min(Solicitacao.data_agendamento).label('first_day'),
        func.min(Solicitacao.hora_agendamento).label('first_time'),
    ).group_by('priority')
    results = {group.priority: group for group in groups if group.priority}
    history = results.pop(HISTORY, None)
    rows = [(key, item, results[key].total) for key, item in PRIORITIES.items() if key in results]
    overview = briefing.build(base, now)
    message = 'A fila está em dia!'
    if rows:
        key, item, _ = rows[0]
        first = results[key]
        message = item.message.format(
            hora=first.first_time.strftime('%H:%M'), data=first.first_day.strftime('%d/%m/%Y'),
        )
    elif history or overview['pending']:
        message = 'Sem decisões pendentes para hoje ou amanhã.'
    return {
        'now': now, 'rows': rows, 'message': message,
        'history': history.total if history else 0,
        'total': sum(group.total for group in results.values()),
        'briefing': overview,
    }


def parse(args, user=None):
    group = args.get('atencao', '')
    if not group:
        return None
    try:
        day = date.fromisoformat(args.get('referencia', ''))
    except (ValueError, TypeError):
        abort(400, description='Referência do resumo inválida. Peça um novo resumo à Azul.')
    if group in PRIORITIES or group in briefing.LABELS or group == HISTORY:
        if not can_view_priorities(user):
            abort(403)
    if group in briefing.LABELS:
        label = f'{briefing.LABELS[group]} em {day:%d/%m/%Y}'
        if group in ('retornos_semana', 'decisoes_semana'):
            try:
                end = briefing.week_end(day)
            except OverflowError:
                abort(400, description='Referência da semana inválida.')
            label = f'{briefing.LABELS[group]} de {day:%d/%m/%Y} a {end:%d/%m/%Y}'
        return {'group': group, 'day': day, 'label': label, 'chronological': True}
    if group in PRIORITIES or group == HISTORY:
        if day == date.max or day < date.min + RECENT_WINDOW:
            abort(400, description='Referência da fila inválida.')
        if group == HISTORY:
            label = f'Pendências anteriores a {day - RECENT_WINDOW:%d/%m/%Y}'
            return {'group': group, 'day': day, 'label': label, 'chronological': True}
        # A bookmarked selection keeps the original date, even after midnight.
        item = PRIORITIES[group]
        if group.endswith(('_hoje', '_amanha')):
            scheduled = day + timedelta(days=1) if group.endswith('_amanha') else day
            scope = 'Aprovadas sem equipe' if group.startswith('equipe_') else item.detail
            label = f'{scope} para {scheduled:%d/%m/%Y}'
        else:
            scope = item.title if group == 'retornos_abertos' else item.detail
            label = f'{scope} de {day - RECENT_WINDOW:%d/%m/%Y} a {day - timedelta(days=1):%d/%m/%Y}'
        return {'group': group, 'day': day, 'label': label, 'chronological': True}
    if group not in LABELS:
        abort(400, description='Grupo de atenção inválido.')
    return {'group': group, 'day': day, 'label': LABELS[group]}


def apply(query, selection):
    if not selection:
        return query
    if selection['group'] in briefing.LABELS:
        return briefing.apply(query, selection['group'], selection['day'])
    if selection['group'] in PRIORITIES or selection['group'] == HISTORY:
        query, priority = _priority_query(query, selection['day'])
        return query.filter(priority == selection['group'])
    return query.filter(criteria(selection['day'])[selection['group']])
