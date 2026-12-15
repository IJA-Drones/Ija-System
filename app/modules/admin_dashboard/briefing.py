"""Daily management briefing and the matching dashboard selections."""
from datetime import timedelta

from sqlalchemy import case, func

from app.models import Solicitacao
from app.modules.agenda_notificacoes.service import AGENDA_CONCLUIDO_STATUSES
from app.shared.os_history_filters import retorno_automatico_condition


LABELS = {
    'agenda_dia': 'Solicitações agendadas',
    'concluidas_dia': 'Agendadas e concluídas',
    'abertas_dia': 'Agendadas em aberto',
    'retornos_semana': 'Retornos agendados',
    'decisoes_semana': 'Pendentes ou em análise',
}


def pending():
    return Solicitacao.status.in_(['PENDENTE', 'EM ANALISE', 'EM ANÁLISE'])


def scheduled_requests(query):
    return query.filter(
        ~Solicitacao.status.in_(['NEGADO', 'NEGADA', 'REPROVADO', 'INDEFERIDO']),
        ~Solicitacao.status.ilike('%CANCEL%'),
    )


def completed():
    # Saving a pilot's form or closing the UVIS part does not close the request.
    return Solicitacao.status.in_(AGENDA_CONCLUIDO_STATUSES)


def week_end(day):
    return day + timedelta(days=6)


def apply(query, group, day):
    query = scheduled_requests(query)
    if group in ('retornos_semana', 'decisoes_semana'):
        return query.filter(
            Solicitacao.data_agendamento.between(day, week_end(day)),
            retorno_automatico_condition() if group == 'retornos_semana' else pending(),
        )
    query = query.filter(Solicitacao.data_agendamento == day)
    if group == 'concluidas_dia':
        return query.filter(completed())
    if group == 'abertas_dia':
        return query.filter(~completed())
    return query


def _message(week, next_time, peak, next_day):
    today, tomorrow = week[:2]
    if next_day:
        return f'Os próximos 7 dias estão livres. O próximo agendamento em aberto é em {next_day:%d/%m/%Y}.'
    if not peak:
        return 'A agenda dos próximos 7 dias está livre.'
    if next_time:
        lead = f'A próxima operação aprovada é hoje às {next_time:%H:%M}.'
    elif tomorrow['total'] and tomorrow['total'] < peak and tomorrow['assigned'] == tomorrow['total']:
        teams = tomorrow['teams']
        bookings = tomorrow['total']
        team_text = '1 equipe tem' if teams == 1 else f'{teams} equipes têm'
        booking_text = '1 agendamento' if bookings == 1 else f'{bookings} agendamentos'
        lead = f'Amanhã, {team_text} {booking_text}.'
    elif not today['total']:
        lead = 'Hoje a agenda está livre.'
    elif today['closed'] == today['total']:
        lead = 'Toda a agenda de hoje foi concluída.'
    else:
        lead = 'A agenda de hoje ainda tem solicitações em aberto.'
    busiest = [item for item in week if item['total'] == peak]
    if len(busiest) > 1:
        return lead
    if peak == 1:
        return lead if today['total'] else f"{lead} Há um agendamento em {busiest[0]['day']:%d/%m}."
    return f"{lead} O dia mais cheio é {busiest[0]['day']:%d/%m}, com {peak} agendamentos."


def build(base, now):
    from app.modules.admin_dashboard.service import HISTORICO_OS_ANDAMENTO_STATUSES, _apply_data_criacao_range

    today = now.date()
    scheduled = Solicitacao.data_agendamento
    hour = Solicitacao.hora_agendamento
    closed = completed()
    upcoming = (
        (scheduled == today) & (hour > now.time()) & ~closed
        & Solicitacao.status.in_(HISTORICO_OS_ANDAMENTO_STATUSES)
    )
    agenda = scheduled_requests(base)
    grouped = agenda.filter(scheduled.between(today, week_end(today))).with_entities(
        scheduled.label('day'),
        func.count().label('total'),
        func.count(case((closed, 1))).label('closed'),
        func.count(case((retorno_automatico_condition(), 1))).label('returns'),
        func.count(case((pending(), 1))).label('pending'),
        func.count(Solicitacao.equipe_id).label('assigned'),
        func.count(func.distinct(Solicitacao.equipe_id)).label('teams'),
        func.min(case((upcoming, hour))).label('next_time'),
    ).group_by(scheduled)
    days = {row.day: row for row in grouped}
    pending_days = [row.day for row in days.values() if row.pending]
    week = []
    for offset in range(7):
        day = today + timedelta(days=offset)
        row = days.get(day)
        week.append({
            'day': day, 'total': row.total if row else 0, 'closed': row.closed if row else 0,
            'teams': row.teams if row else 0, 'assigned': row.assigned if row else 0,
        })
    peak = max(item['total'] for item in week)
    next_day = None
    if not days:
        next_day = agenda.filter(scheduled > week_end(today), ~closed).with_entities(func.min(scheduled)).scalar()
    next_time = days[today].next_time if today in days else None
    received = _apply_data_criacao_range(base, today.isoformat(), today.isoformat()).count()
    return {
        'week': week, 'peak': peak, 'next_day': next_day,
        'received': received, 'returns': sum(row.returns for row in days.values()),
        'pending': sum(row.pending for row in days.values()),
        'pending_day': pending_days[0] if len(pending_days) == 1 else None,
        'message': _message(week, next_time, peak, next_day),
    }
