"""Read recent page visits without treating API polling as navigation."""
from dataclasses import dataclass
from datetime import datetime

from flask import current_app
from sqlalchemy import and_, case, func, or_, select

from app.models import AuditoriaUsuario
from app.modules.dev_dashboard.presence_rooms import screen_room


@dataclass(frozen=True)
class Activity:
    at: datetime
    endpoint: str | None
    path: str | None
    departure: bool


def route_scope(column):
    # A few endpoints serve both Agro and Finance. No URL parameters are needed.
    return case(
        (column.like("/agro/%"), "/agro/"),
        (column.like("/financeiro/%"), "/financeiro/"),
        (column.like("/api/%"), "/api/"),
        else_="",
    )


def screen_path(endpoint, scope):
    """Use only the public Flask route pattern, never the visited record's ID."""
    if not endpoint:
        return None
    try:
        rules = current_app.url_map.iter_rules(endpoint)
    except KeyError:
        return None
    return next((rule.rule for rule in rules if "GET" in rule.methods and rule.rule.startswith(scope)), None)


def recent_activity(connection, cutoff):
    """Return the last successful screen or session end per account in the window."""
    log = AuditoriaUsuario
    scope = route_scope(log.path).label("scope")
    ended = log.tipo_evento.in_(("SESSAO_EXPIRADA", "LOGOUT"))
    page = and_(log.metodo == "GET", log.status_code == 200, log.tipo_evento.in_(("CONSULTA", "ACESSO")))
    # Collapse repeated reads in SQL, then skip non-page endpoints before picking a winner.
    latest = func.max(log.criado_em).label("at")
    query = (
        select(log.usuario_id, log.endpoint, scope, log.tipo_evento, latest)
        .where(log.criado_em >= cutoff, log.usuario_id.isnot(None), or_(page, ended))
        .group_by(log.usuario_id, log.endpoint, scope, log.tipo_evento)
        .order_by(latest.desc(), func.max(log.id).desc())
    )
    result = {}
    for row in connection.execute(query):
        if row.usuario_id in result:
            continue
        departure = row.tipo_evento in ("SESSAO_EXPIRADA", "LOGOUT")
        if not departure and not screen_room(row.endpoint, row.scope):
            continue
        path = screen_path(row.endpoint, row.scope)
        result[row.usuario_id] = Activity(row.at, row.endpoint, path, departure)
    return result
