"""Read one São Paulo day from existing municipal records, without live sync."""

import json
import math
import re
from bisect import bisect_right
from datetime import date, datetime, time, timedelta, timezone

from flask import g, has_request_context
from sqlalchemy import case, func, or_

from app.extensions import db
from app.models import (
    DjiFlightKmlRoute, DjiFlightRecord, OrdemServico, OrdemServicoEquipeUvis,
    RastreamentoHistorico, Solicitacao, Veiculos,
)
from app.modules.gestao_ti.permissions import has_permission
from app.shared.access import apply_prefeitura_scope, get_user_prefeitura_id, is_admin_global_user
from app.shared.timezone import BRAZIL_TZ, current_brazil_date


MAX_GPS_READINGS = 30000
MAX_VEHICLES = 60
MAX_FLIGHTS = 80
MAX_ORDERS = 1000
MAX_TRACK_POINTS = 600
MAX_KML_CHARS = 500000

_SOURCES = {
    "vehicles": "prefeitura.rastreamento_veiculos.consultar",
    "flights": "prefeitura.voos.consultar",
    "orders": "prefeitura.os.consultar",
}


def _allowed_sources(user):
    if not getattr(user, "is_authenticated", False) or not is_admin_global_user(user):
        return set()
    workspace = getattr(g, "financeiro_empresa", None) if has_request_context() else None
    if workspace is not None and workspace.get("prefeitura_id") is None and workspace.get("slug") != "ija":
        return set()
    if not has_permission(user, "prefeitura.mapas.consultar", legacy=True):
        return set()
    return {key for key, code in _SOURCES.items() if has_permission(user, code, legacy=True)}


def can_view_replay(user) -> bool:
    return bool(_allowed_sources(user))


def _scope(query, user, column):
    # The shared helper applies the active workspace. This combined view also
    # respects a municipality assigned directly to a global administrator.
    query = apply_prefeitura_scope(query, user, column)
    tenant = get_user_prefeitura_id(user)
    return query.filter(column == tenant) if tenant is not None else query


def _real_requests():
    # seed_os_for_existing_kml_routes creates fictitious OS for genuine flight files.
    protocol = func.upper(func.trim(func.coalesce(Solicitacao.protocolo, "")))
    return ~protocol.like("DEMO-%") & ~protocol.like("REAL-KML-%")


def _coordinates(lat, lng):
    if isinstance(lat, bool) or isinstance(lng, bool):
        return None
    try:
        # Older OS forms stored Brazilian decimal commas in text columns.
        lat, lng = (float(v.replace(",", ".") if isinstance(v, str) else v) for v in (lat, lng))
    except (TypeError, ValueError, OverflowError):
        return None
    if -90 <= lat <= 90 and -180 <= lng <= 180 and (lat or lng):
        return [lat, lng]
    return None


def _seconds(value):
    return value.hour * 3600 + value.minute * 60 + value.second


def _sample(points, notes):
    if len(points) <= MAX_TRACK_POINTS:
        return points
    notes.add("Trajetos extensos foram reduzidos a uma amostra que preserva o início e o fim.")
    return [points[round(i * (len(points) - 1) / (MAX_TRACK_POINTS - 1))] for i in range(MAX_TRACK_POINTS)]


def _vehicles(user, start, end, notes):
    # RedGPS real readings are UTC without tzinfo. Demo readings use a different clock.
    first, after = (value.replace(tzinfo=BRAZIL_TZ).astimezone(timezone.utc).replace(tzinfo=None)
                    for value in (start, end))
    gps = RastreamentoHistorico
    query = db.session.query(gps.veiculo_id, gps.latitude, gps.longitude, gps.reportado_em).join(
        Veiculos, Veiculos.id == gps.veiculo_id
    ).filter(
        gps.is_demo.is_(False), gps.reportado_em >= first, gps.reportado_em < after,
        func.lower(func.trim(func.coalesce(Veiculos.status, ""))) != "inativo",
        or_(gps.prefeitura_id.is_(None), Veiculos.prefeitura_id.is_(None),
            gps.prefeitura_id == Veiculos.prefeitura_id),
    )
    query = _scope(_scope(query, user, Veiculos.prefeitura_id), user, gps.prefeitura_id)
    rows = query.order_by(gps.reportado_em, gps.id).limit(MAX_GPS_READINGS + 1)
    tracks = {}
    for index, (vehicle_id, lat, lng, stamp) in enumerate(rows):
        if index == MAX_GPS_READINGS:
            notes.add("O histórico de veículos atingiu o limite diário de leituras do replay.")
            break
        point = _coordinates(lat, lng)
        if point is None:
            notes.add("Leituras de GPS com coordenadas inválidas foram descartadas.")
            continue
        second = _seconds(stamp.replace(tzinfo=timezone.utc).astimezone(BRAZIL_TZ))
        # A local second may repeat at the end of historical daylight saving.
        tracks.setdefault(vehicle_id, {})[second] = point
    vehicles = []
    for key, readings in tracks.items():
        if len(readings) < 2:
            notes.add("Veículos sem duas posições em horários distintos não formam um trajeto.")
            continue
        if len(vehicles) == MAX_VEHICLES:
            notes.add("A lista de veículos foi limitada para este replay.")
            break
        points = [[*readings[second], second] for second in sorted(readings)]
        vehicles.append({"id": str(key), "label": f"Veículo {len(vehicles) + 1:02d}",
                         "points": _sample(points, notes)})
    return vehicles


def _orders(user, start, end, notes):
    orders = []
    for model, prefix in ((OrdemServico, "os"), (OrdemServicoEquipeUvis, "uvis")):
        query = db.session.query(model.id, model.respondido_em, Solicitacao.latitude, Solicitacao.longitude).join(
            Solicitacao, model.solicitacao_id == Solicitacao.id
        ).filter(model.respondido_em >= start, model.respondido_em < end, _real_requests())
        query = _scope(query, user, Solicitacao.prefeitura_id)
        count = 0
        for key, stamp, lat, lng in query.order_by(model.respondido_em, model.id).yield_per(128):
            point = _coordinates(lat, lng)
            if point is None:
                notes.add("Ordens de serviço sem coordenadas válidas foram omitidas.")
                continue
            orders.append({"id": f"{prefix}-{key}", "label": f"OS #{key}", "at": _seconds(stamp),
                           "lat": point[0], "lng": point[1]})
            count += 1
            if count > MAX_ORDERS:
                break
    if orders:
        notes.add("O horário da OS é o da resposta ao formulário, não necessariamente o da execução.")
    if len(orders) > MAX_ORDERS:
        notes.add("A lista de ordens de serviço foi limitada para este replay.")
    return sorted(orders, key=lambda order: order["at"])[:MAX_ORDERS]


def _scope_routes(query, user):
    # DJI routes have no municipality. In a scoped view require at least one
    # linked OS and reject the whole route if any other link is out of scope.
    if get_user_prefeitura_id(user) is None and not (has_request_context() and getattr(g, "financeiro_empresa", None)):
        return query
    visible = _scope(db.session.query(Solicitacao.id), user, Solicitacao.prefeitura_id).filter(_real_requests())
    links = db.session.query(OrdemServico.dji_kml_route_id).filter(OrdemServico.dji_kml_route_id.isnot(None))
    return query.filter(
        DjiFlightKmlRoute.id.in_(links.filter(OrdemServico.solicitacao_id.in_(visible))),
        DjiFlightKmlRoute.id.not_in(links.filter(OrdemServico.solicitacao_id.not_in(visible))),
    )


def _flight_window(row):
    if row.flight_start is not None:
        return row.flight_start, row.flight_end
    # Only explicit MM:SS or HH:MM:SS durations have unambiguous units.
    duration = re.fullmatch(r"(?:(\d{1,2}):)?([0-5]?\d):([0-5]\d)", (row.flight_time_raw or "").strip())
    if not duration or not row.route_timestamp:
        return None, None
    hours, minutes, seconds = map(int, duration.groups(default="0"))
    return row.route_timestamp, row.route_timestamp + timedelta(hours=hours, minutes=minutes, seconds=seconds)


def _flight_points(raw):
    try:
        rows = json.loads(raw or "[]")
    except (ValueError, RecursionError):
        return []
    if not isinstance(rows, list):
        return []
    points = []
    for item in rows:
        if not isinstance(item, dict):
            return []
        point = _coordinates(item.get("lat"), item.get("lng"))
        if point is None:
            return []
        if not points or point != points[-1]:
            points.append(point)
    return points


def _clip_track(points, begin, finish, start, end):
    """Interpolate the midnight boundaries by cumulative distance, as in the player."""
    distances = [0.0]
    for (lat1, lon1), (lat2, lon2) in zip(points, points[1:]):
        a, b = math.radians(lat1), math.radians(lat2)
        h = (math.sin((b - a) / 2) ** 2
             + math.cos(a) * math.cos(b) * math.sin(math.radians(lon2 - lon1) / 2) ** 2)
        distances.append(distances[-1] + 2 * 6_371_000 * math.asin(min(1, math.sqrt(h))))

    def at(distance):
        if distance <= 0:
            return points[0]
        if distance >= distances[-1]:
            return points[-1]
        i = bisect_right(distances, distance) - 1
        t = (distance - distances[i]) / (distances[i + 1] - distances[i])
        (lat1, lon1), (lat2, lon2) = points[i:i + 2]
        delta = (lon2 - lon1 + 180) % 360 - 180
        return [lat1 + t * (lat2 - lat1), (lon1 + t * delta + 180) % 360 - 180]

    lo = distances[-1] * ((max(start, begin) - begin) / (finish - begin))
    hi = distances[-1] * ((min(end, finish) - begin) / (finish - begin))
    return [at(lo), *(point for point, d in zip(points, distances) if lo < d < hi), at(hi)]


def _flights(user, start, end, notes):
    route, record = DjiFlightKmlRoute, DjiFlightRecord
    yesterday = start - timedelta(days=1) if start > datetime.min else start
    # The importer stores DJI wall-clock times directly, like the OS forms.
    query = db.session.query(
        route.id, route.route_timestamp, route.flight_time_raw, record.flight_start, record.flight_end,
        func.coalesce(record.sprayed_area_ha, route.task_area).label("area"),
    ).outerjoin(record, record.id == route.flight_record_id).filter(
        ~func.upper(func.trim(route.route_code)).like("DEMO-%"),
        or_((record.flight_start < end) & (record.flight_end > start),
            record.id.is_(None) & (route.route_timestamp >= yesterday) & (route.route_timestamp < end)),
    )
    query = _scope_routes(query, user).order_by(func.coalesce(record.flight_start, route.route_timestamp), route.id)
    # Yesterday's KML files are candidates only if they span midnight. Check
    # metadata before applying the daily cap or loading any large polylines.
    windows = {}
    for row in query.yield_per(128):
        begin, finish = _flight_window(row)
        if begin is None or finish is None or not timedelta(0) < finish - begin <= timedelta(days=1):
            if row.route_timestamp is None or row.route_timestamp >= start:
                notes.add("Voos sem um intervalo de tempo válido foram omitidos.")
            continue
        if finish <= start or begin >= end:
            continue
        if len(windows) == MAX_FLIGHTS:
            notes.add("A lista de voos foi limitada para este replay.")
            break
        windows[row.id] = (begin, finish)
    if not windows:
        return []
    flights = []
    geometry = case((func.length(route.points_json) <= MAX_KML_CHARS, route.points_json)).label("points")
    for row in query.filter(route.id.in_(windows.keys())).add_columns(geometry).yield_per(4):
        begin, finish = windows[row.id]
        points = _flight_points(row.points)
        if len(points) < 2:
            notes.add("Trajetos DJI incompletos, inválidos ou grandes demais foram omitidos.")
            continue
        if row.flight_start is None:
            notes.add("Nos voos sem log vinculado, o início e a duração vieram do arquivo KML.")
        area = row.area
        if area is None or not math.isfinite(area) or area < 0:
            area = 0
            notes.add("Voos sem área válida aparecem com 0 ha.")
        if begin < start or finish > end:
            points = _clip_track(points, begin, finish, start, end)
            notes.add("Voos que cruzam a meia-noite exibem o trecho do dia e a área total do voo.")
        first = max(0, int((begin - start).total_seconds()))
        last = min(86400, int((finish - start).total_seconds()))
        if last <= first:
            notes.add("Voos sem um intervalo de tempo válido foram omitidos.")
            continue
        flights.append({"id": str(row.id), "label": f"Drone {len(flights) + 1:02d}",
                        "start": first, "end": last, "points": _sample(points, notes), "areaHa": area})
    if flights:
        notes.add("Os pontos DJI não têm horário individual. O movimento é interpolado ao longo de cada voo.")
    return flights


def build_replay(day: date, user) -> dict:
    """Read only explicitly allowed layers. Never sync providers or geocode addresses."""
    with db.session.no_autoflush:
        allowed = _allowed_sources(user)
        if not allowed:
            raise PermissionError("Sem acesso ao replay operacional.")
        if type(day) is not date or day > current_brazil_date():
            raise ValueError("Escolha uma data válida até hoje.")
        start = datetime.combine(day, time.min)
        end = start + timedelta(days=1)
        notes = set()
        if len(allowed) != len(_SOURCES):
            notes.add("O replay inclui apenas as camadas permitidas para sua conta.")
        payload = {"date": day.isoformat(), "source": "records"}
        for key, reader in (("vehicles", _vehicles), ("flights", _flights), ("orders", _orders)):
            payload[key] = reader(user, start, end, notes) if key in allowed else []
        payload["notes"] = sorted(notes)
        return payload
