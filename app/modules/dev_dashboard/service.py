import os
import platform
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from flask import current_app
from flask_login import current_user
from sqlalchemy import and_, case, func, or_, select, text
from sqlalchemy.orm import joinedload, lazyload

from app.extensions import db
from app.models import AuditoriaUsuario, Usuario, UsuarioPresenca, WatchdogDeployEvent
from app.modules.dev_dashboard.presence_activity import recent_activity
from app.modules.dev_dashboard.presence_rooms import presence_appearance, presence_avatar, presence_room, screen_room
from app.modules.gestao_ti.permissions import profile_code
from app.shared.skybox import test_skybox_roundtrip


PRESENCE_ONLINE_WINDOW = timedelta(minutes=5)
PRESENCE_AWAY_WINDOW = timedelta(minutes=30)
PRESENCE_HISTORY_LIMIT = 40
UTC_TZ = ZoneInfo("UTC")
BRAZIL_TZ = ZoneInfo("America/Sao_Paulo")
MOBILE_SESSION_ENDPOINTS = ("main.mobile_me", "main.mobile_agente_painel")
STATIC_SOURCE_ROUTE = "/static/<path:filename>"


def _mobile_static_access():
    """A referrer is a clue only. Never use it to suppress a failure or authorize a request."""
    return and_(
        AuditoriaUsuario.endpoint.in_(MOBILE_SESSION_ENDPOINTS),
        AuditoriaUsuario.metodo == "GET",
        AuditoriaUsuario.usuario_id.is_(None),
        AuditoriaUsuario.status_code == 401,
        AuditoriaUsuario.detalhes["roteamento"]["origem"].as_string() == STATIC_SOURCE_ROUTE,
    )


def failure_counts(query):
    """Count the two subsets in the same time window as the reported total."""
    return query.with_entities(
        func.count(AuditoriaUsuario.id),
        func.count(case((AuditoriaUsuario.status_code >= 500, 1))),
        func.count(case((_mobile_static_access(), 1))),
    ).one()


def _expected_session_event():
    """Keep expired sessions auditable without treating them as application failures."""
    return or_(
        and_(AuditoriaUsuario.tipo_evento == "SESSAO_EXPIRADA", AuditoriaUsuario.status_code < 500),
        and_(AuditoriaUsuario.status_code == 401,
             func.coalesce(AuditoriaUsuario.endpoint, "").in_(("session_security.status", "session_security.activity"))),
    )


def _expected_edit_event():
    return and_(AuditoriaUsuario.status_code == 409,
                func.coalesce(AuditoriaUsuario.endpoint, "") == "edit_control.lease")


def photo_storage_timeout(endpoint, status, diagnostic):
    if endpoint not in ("main.os_imagem_principal", "main.os_imagem_complementar") or status not in (404, 503, 504):
        return False
    # Earlier releases captured the exception on the log and returned 404.
    logs = diagnostic.get("logs")
    records = [diagnostic] + (logs if isinstance(logs, list) else [])
    return any(isinstance(item, dict) and isinstance(item.get("excecao"), dict)
               and item["excecao"].get("tipo") in ("ConnectTimeout", "ReadTimeout", "Timeout")
               for item in records)


def _error_guidance(log):
    status = log.status_code or 0
    details = log.detalhes if isinstance(log.detalhes, dict) else {}
    routing = details.get('roteamento') if isinstance(details.get('roteamento'), dict) else {}
    diagnostic = details.get('diagnostico') if isinstance(details.get('diagnostico'), dict) else {}
    exception = diagnostic.get('excecao') if isinstance(diagnostic.get('excecao'), dict) else {}
    if status == 401 and log.endpoint in MOBILE_SESSION_ENDPOINTS:
        if (routing.get("origem") == STATIC_SOURCE_ROUTE and getattr(log, "metodo", None) == "GET"
                and getattr(log, "usuario_id", None) is None):
            return {"title": "Acesso móvel sem autenticação",
                    "guidance": "O último acesso indicou um arquivo estático como origem. Confira se várias rotas foram consultadas no mesmo segundo. Pode ser uma leitura automática de links. Confirme a sessão no aplicativo antes de atribuir a falha a um usuário."}
        return {"title": "Autenticação do aplicativo",
                "guidance": "Confira se a sessão móvel está válida e se o aplicativo parou de repetir chamadas após receber 401."}
    if status == 401 and log.endpoint == "main.mobile_agro_vincular":
        return {"title": "Vínculo do Agro recusado",
                "guidance": "Confira se o código informado no controle ainda é válido e se já foi usado. Gere um novo código se necessário."}
    if status == 409 and exception.get("tipo") == "EditConflict" and exception.get("motivo") == "expired":
        return {"title": "Reserva de edição expirada",
                "guidance": "Confira a versão mais recente antes de retomar a edição. A reserva venceu antes de salvar."}
    if status == 500 and log.endpoint == "main.atualizar" and exception.get("tipo") == "DataError":
        return {"title": "Dados recusados pelo banco",
                "guidance": "Confira os limites dos campos da solicitação na versão do registro e a migração da justificativa. O tipo de exceção sozinho não identifica o campo."}
    if photo_storage_timeout(log.endpoint, status, diagnostic):
        return {"title": "Tempo esgotado ao buscar a foto",
                "guidance": "O armazenamento não respondeu a tempo. Verifique a conexão antes de concluir que a foto está ausente."}
    if status == 404 and log.path == '/rota-nao-encontrada':
        return {"title": "Endereço desconhecido (registro antigo)", "guidance": "Este registro não preservou o endereço original. O grupo pode reunir URLs diferentes; não é possível reconstruí-las pela auditoria."}
    if status == 404 and routing.get('tipo') == 'rota_desconhecida':
        auxiliary = routing.get('destino') in {'image', 'script', 'style', 'font', 'manifest', 'worker', 'serviceworker'}
        return {"title": "Recurso auxiliar não encontrado" if auxiliary else "Endereço sem rota",
                "guidance": "Confira o recurso solicitado pela página. Esta ocorrência não comprova falha na navegação principal." if auxiliary else "Confira a URL e a página de origem. Parâmetros e trechos não reconhecidos como públicos são omitidos para proteger dados sensíveis."}
    if status == 409 and log.endpoint == "edit_control.lease":
        return {"title": "Conflito de reserva de edição", "guidance": "Reserva ocupada ou expirada. Reabra a edição; este evento não indica falha do servidor."}
    titles = {400: "Requisição inválida", 401: "Autenticação necessária", 403: "Acesso negado",
              404: "Recurso não encontrado", 405: "Método não permitido", 408: "Tempo esgotado",
              409: "Conflito na operação", 413: "Arquivo muito grande", 415: "Formato não aceito",
              422: "Dados não processados", 429: "Limite de requisições"}
    guidance = {
        401: "Verifique a autenticação e a validade da sessão.",
        403: "Confira o perfil do usuário e a permissão exigida pela rota.",
        404: "Confira o endereço e se o recurso ainda existe.",
        405: "Compare o método HTTP enviado com os métodos aceitos pela rota.",
        409: "Verifique o estado do registro e possíveis alterações simultâneas.",
        413: "Confira o tamanho do arquivo e os limites de upload.",
        429: "Verifique chamadas repetidas e os limites de requisições.",
    }
    return {
        "title": "Falha no servidor" if status >= 500 else titles.get(status, f"Resposta HTTP {status}"),
        "guidance": "Consulte os logs do servidor no horário e na rota desta ocorrência para identificar a causa." if status >= 500 else guidance.get(status, "Confira os dados enviados e a resposta da operação."),
    }


def _failure_filter():
    reset = AuditoriaUsuario.__table__.alias("dev_error_reset")
    cutoff = select(func.coalesce(func.max(reset.c.id), 0)).where(
        reset.c.tipo_evento == "DEV_ERROS_LIMPOS",
    ).scalar_subquery()
    return and_(AuditoriaUsuario.status_code >= 400,
                ~_expected_session_event(), ~_expected_edit_event(), AuditoriaUsuario.id > cutoff)


def clear_dev_errors():
    """Acknowledge existing failures without deleting or rewriting audit evidence."""
    from app.modules.auditoria.recorder import event_values

    count = AuditoriaUsuario.query.filter(_failure_filter()).count()
    marker = AuditoriaUsuario(**event_values(
        "DEV_ERROS_LIMPOS", "CONFIRMADO", detalhes={"falhas_reconhecidas": count},
    ))
    db.session.add(marker)
    db.session.commit()
    return count


def _check_item(name, status, detail, severity="success"):
    return {
        "name": name,
        "status": status,
        "detail": detail,
        "severity": severity,
    }


def _database_check():
    try:
        db.session.execute(text("SELECT 1"))
        return _check_item("Banco de dados", "Operacional", "Conexão respondendo normalmente.")
    except Exception as exc:
        db.session.rollback()
        current_app.logger.exception("Falha no diagnóstico do banco de dados.")
        return _check_item("Banco de dados", "Falha", str(exc)[:180], "danger")


def _writable_directory_check(name, path):
    exists = os.path.isdir(path)
    writable = exists and os.access(path, os.W_OK)
    if writable:
        return _check_item(name, "Gravável", path)
    detail = f"{path} não existe." if not exists else f"{path} sem permissão de escrita."
    return _check_item(name, "Atenção", detail, "warning")


def _display_name(user):
    return (
        getattr(user, "nome_uvis", None)
        or getattr(user, "login", None)
        or "dev"
    )


def _display_profile(user):
    if getattr(user, "tipo_perfil", None) == Usuario.PERFIL_ESTAGIARIO_DEV:
        return Usuario.ESTAGIARIO_DEV_LABEL
    return getattr(user, "tipo_usuario", None)


def _greeting_for(hour):
    if 5 <= hour < 12:
        return "Bom dia"
    if 12 <= hour < 18:
        return "Boa tarde"
    return "Boa noite"


def _current_user_activity(since_24h, since_7d):
    user_id = getattr(current_user, "id", None)
    if not user_id:
        return {
            "actions_24h": 0,
            "actions_7d": 0,
            "last_event": None,
        }

    base_query = AuditoriaUsuario.query.filter(AuditoriaUsuario.usuario_id == user_id)
    return {
        "actions_24h": base_query.filter(AuditoriaUsuario.criado_em >= since_24h).count(),
        "actions_7d": base_query.filter(AuditoriaUsuario.criado_em >= since_7d).count(),
        "last_event": base_query.order_by(AuditoriaUsuario.criado_em.desc()).first(),
    }


def _serialize_datetime(value):
    if not value:
        return None
    return (value.replace(tzinfo=UTC_TZ) if value.tzinfo is None else value).isoformat()


def _format_brazil_datetime(value):
    if not value:
        return "-"
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC_TZ)
    return value.astimezone(BRAZIL_TZ).strftime("%d/%m/%Y %H:%M")


def _serialize_error_log(log):
    from app.modules.chatbot.dev_audit import _row
    import re
    details = log.detalhes if isinstance(log.detalhes, dict) else {}
    diagnostic = details.get('diagnostico') if isinstance(details.get('diagnostico'), dict) else {}
    routing = details.get('roteamento') if isinstance(details.get('roteamento'), dict) else {}
    release = diagnostic.get('release_sha', '')
    guidance = _error_guidance(log)
    return {
        "guidance": guidance["guidance"],
        "occurrences": getattr(log, "occurrences", 1),
        "id": log.id,
        "created_at": _serialize_datetime(log.criado_em),
        "status_code": log.status_code,
        "user_name": log.usuario_nome,
        "user_login": log.usuario_login,
        "user_type": log.tipo_usuario,
        "method": log.metodo,
        "event_type": log.tipo_evento,
        "title": "Sessão expirada" if (
            (log.tipo_evento == "SESSAO_EXPIRADA" and log.status_code < 500)
            or (log.status_code == 401 and log.endpoint in {"session_security.status", "session_security.activity"})
        ) else guidance["title"],
        "endpoint": log.endpoint,
        "path": log.path,
        "query_string": log.query_string,
        "ip": log.ip,
        "user_agent": log.user_agent,
        "referrer": log.referrer,
        "request_id": log.requisicao_id,
        "release_sha": release if isinstance(release, str) and re.fullmatch(r'[0-9a-fA-F]{7,40}', release) else None,
        "destination": routing.get('destino'),
        "source_route": routing.get('origem'),
        "diagnostics": _row(log, include_diagnostics=True).get('diagnostico'),
    }


def _serialize_top_error(item):
    return {
        "endpoint": item.endpoint,
        "path": item.path,
        "total": item.total,
        "max_status": item.max_status,
    }


def _parse_iso_datetime(value):
    if not value:
        return None
    normalized = str(value).strip()
    if normalized.endswith("Z"):
        normalized = f"{normalized[:-1]}+00:00"
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(UTC_TZ).replace(tzinfo=None)
    return parsed


def _serialize_watchdog_event(event):
    if not event:
        return None
    return {
        "id": event.id,
        "event_id": event.event_id,
        "status": event.status,
        "source": event.source,
        "health_url": event.health_url,
        "failures": event.failures,
        "attempts": event.attempts,
        "started_at": _serialize_datetime(event.started_at),
        "recovered_at": _serialize_datetime(event.recovered_at),
        "created_at": _serialize_datetime(event.criado_em),
    }


def _presence_status(last_seen, login, logout, now):
    logged_out = (
        last_seen and logout and (not login or logout >= login)
        and logout >= (last_seen - timedelta(seconds=1))
    )
    if not last_seen or logged_out:
        return {
            "key": "offline",
            "label": "Offline",
            "severity": "secondary",
        }

    if last_seen >= now - PRESENCE_ONLINE_WINDOW:
        return {
            "key": "online",
            "label": "Online",
            "severity": "success",
        }
    if last_seen >= now - PRESENCE_AWAY_WINDOW:
        return {
            "key": "away",
            "label": "Ausente",
            "severity": "warning",
        }
    return {
        "key": "offline",
        "label": "Offline",
        "severity": "secondary",
    }


def _serialize_presence(presence, now, activity=None):
    user = presence.usuario
    profile = profile_code(user)
    last_seen, login, logout = presence.ultimo_acesso_em, presence.login_em, presence.logout_em
    endpoint, path, method = presence.ultimo_endpoint, presence.ultimo_path, presence.ultimo_metodo
    # The sampled presence may be a heartbeat. Keep its timestamp, but use the
    # most recent actual page in this session for the room. Never edit the ORM row.
    if activity and (not login or activity.at >= login) and (not logout or activity.at > logout):
        if activity.departure:
            logout = activity.at
        elif (not last_seen or activity.at >= last_seen or method not in (None, "GET")
              or not screen_room(endpoint, path or "")):
            endpoint, path, method = activity.endpoint, activity.path, "GET"
            last_seen = max(last_seen, activity.at) if last_seen else activity.at
    status = _presence_status(last_seen, login, logout, now)
    return {
        "user_id": presence.usuario_id,
        "name": _display_name(user),
        "login": getattr(user, "login", None),
        "type": _display_profile(user),
        "region": getattr(user, "regiao", None),
        "prefeitura": getattr(getattr(user, "prefeitura", None), "nome", None),
        "status": status["key"],
        "status_label": status["label"],
        "status_severity": status["severity"],
        "first_seen_at": _serialize_datetime(presence.primeiro_acesso_em),
        "last_seen_at": _serialize_datetime(last_seen),
        "last_seen_label": _format_brazil_datetime(last_seen),
        "login_at": _serialize_datetime(presence.login_em),
        "login_label": _format_brazil_datetime(presence.login_em),
        "logout_at": _serialize_datetime(logout),
        "logout_label": _format_brazil_datetime(logout),
        "method": method,
        "room": presence_room(endpoint, path, presence.referrer, profile),
        "avatar": presence_avatar(profile),
        "appearance": presence_appearance(getattr(user, "login", None)),
        "endpoint": endpoint,
        "path": path,
        "query_string": presence.ultimo_query_string,
        "ip": presence.ip,
        "user_agent": presence.user_agent,
        "referrer": presence.referrer,
    }


def _user_presence_summary(now):
    # Never let historical entries displace people still present in the office.
    cutoff = now - PRESENCE_AWAY_WINDOW
    activity = recent_activity(db.session, cutoff)
    recency = (UsuarioPresenca.ultimo_acesso_em.desc(), UsuarioPresenca.id.desc())
    history = (
        select(UsuarioPresenca.id)
        .where(UsuarioPresenca.ultimo_acesso_em < cutoff)
        .order_by(*recency)
        .limit(PRESENCE_HISTORY_LIMIT)
    )
    presences = (
        UsuarioPresenca.query
        .options(lazyload("*"), joinedload(UsuarioPresenca.usuario).joinedload(Usuario.prefeitura))
        .filter(or_(UsuarioPresenca.ultimo_acesso_em >= cutoff, UsuarioPresenca.id.in_(history),
                    UsuarioPresenca.usuario_id.in_(activity.keys())))
        .order_by(*recency)
        .all()
    )
    return summarize_presences(presences, activity, now)


def summarize_presences(presences, activity, now):
    users = [_serialize_presence(row, now, activity.get(row.usuario_id)) for row in presences]
    users.sort(key=lambda item: item["last_seen_at"] or "", reverse=True)
    online_count = sum(1 for item in users if item["status"] == "online")
    away_count = sum(1 for item in users if item["status"] == "away")
    offline_count = sum(1 for item in users if item["status"] == "offline")
    return {
        "observed_at": _serialize_datetime(now),
        "users": users,
        "online_count": online_count,
        "away_count": away_count,
        "offline_count": offline_count,
        "tracked_count": len(users),
    }


def build_presence_payload():
    summary = _user_presence_summary(datetime.utcnow())
    fields = ("user_id", "name", "type", "region", "login", "status", "status_label",
              "status_severity", "last_seen_at", "last_seen_label", "room", "avatar", "appearance",
              "endpoint", "path", "ip")
    return {**summary, "users": [{key: user[key] for key in fields} for user in summary["users"]]}


def _watchdog_deploy_metrics(since_24h, since_7d):
    base_query = WatchdogDeployEvent.query
    last_event = base_query.order_by(WatchdogDeployEvent.criado_em.desc()).first()
    return {
        "total": base_query.count(),
        "last_24h": base_query.filter(WatchdogDeployEvent.criado_em >= since_24h).count(),
        "last_7d": base_query.filter(WatchdogDeployEvent.criado_em >= since_7d).count(),
        "last_event": last_event,
    }


def record_watchdog_deploy_event(payload):
    event_id = str(payload.get("event_id") or "").strip()
    if not event_id:
        return None, "event_id ausente."

    existing = WatchdogDeployEvent.query.filter_by(event_id=event_id).first()
    if existing:
        return existing, None

    event = WatchdogDeployEvent(
        event_id=event_id[:64],
        status=(str(payload.get("status") or "redeploy_triggered").strip() or "redeploy_triggered")[:30],
        source=(str(payload.get("source") or "github-actions").strip() or None),
        health_url=(str(payload.get("health_url") or "").strip() or None),
        failures=max(0, int(payload.get("failures") or 0)),
        attempts=max(0, int(payload.get("attempts") or 0)),
        started_at=_parse_iso_datetime(payload.get("started_at")),
        recovered_at=_parse_iso_datetime(payload.get("recovered_at")),
    )
    db.session.add(event)
    db.session.commit()
    return event, None


def _failure_timeline(since_24h):
    logs = (
        AuditoriaUsuario.query.with_entities(AuditoriaUsuario.criado_em)
        .filter(
            AuditoriaUsuario.criado_em >= since_24h,
            _failure_filter(),
        )
        .all()
    )
    totals_by_hour = {}
    for log in logs:
        bucket = log.criado_em.replace(minute=0, second=0, microsecond=0)
        totals_by_hour[bucket] = totals_by_hour.get(bucket, 0) + 1
    first_hour = since_24h.replace(minute=0, second=0, microsecond=0)
    return [
        {"hour": (bucket.replace(tzinfo=UTC_TZ).astimezone(BRAZIL_TZ)).strftime("%H:%M"),
         "total": totals_by_hour.get(bucket, 0)}
        for bucket in (first_hour + timedelta(hours=offset) for offset in range(25))
    ]


def _diagnostic_snapshot(context):
    metrics = context["metrics"]
    runtime = context["runtime"]
    maps_status = "configurado" if context["maps_enabled"] else "ausente"
    return "\n".join([
        f"Snapshot dev - {context['generated_at'].strftime('%d/%m/%Y %H:%M:%S')}",
        f"Dev: {context['dev_profile']['name']} ({context['dev_profile']['type'] or '-'})",
        f"Ações 24h: {metrics['audited_24h']} | Erros 24h: {metrics['errors_24h']} ({metrics['error_rate']}%)",
        f"Sessões expiradas/24h: {metrics['expired_sessions_24h']} (eventos esperados)",
        f"Erros 5xx/7d: {metrics['server_errors_7d']} | Usuários ativos/24h: {metrics['active_users_24h']}",
        f"Redeploys watchdog: {metrics['watchdog_deploys_7d']}/7d | {metrics['watchdog_deploys_24h']}/24h | {metrics['watchdog_deploys_total']} total",
        f"Checks OK: {metrics['healthy_checks']}/{metrics['total_checks']} | Google Maps: {maps_status}",
        f"Runtime: Python {runtime['python']} | Banco {runtime['database']} | Debug {'ativo' if runtime['debug'] else 'off'}",
        f"Plataforma: {runtime['platform']}",
    ])


def _base_dev_dashboard_context():
    now = datetime.utcnow()
    generated_at = datetime.now(BRAZIL_TZ)
    since_24h = now - timedelta(hours=24)
    since_7d = now - timedelta(days=7)

    total_24h = AuditoriaUsuario.query.filter(AuditoriaUsuario.criado_em >= since_24h).count()
    errors_24h, _, mobile_static_401_24h = failure_counts(AuditoriaUsuario.query.filter(
        AuditoriaUsuario.criado_em >= since_24h,
        _failure_filter(),
    ))
    server_errors_7d = AuditoriaUsuario.query.filter(
        AuditoriaUsuario.criado_em >= since_7d,
        AuditoriaUsuario.status_code >= 500,
        _failure_filter(),
    ).count()

    top_error_routes = (
        db.session.query(
            AuditoriaUsuario.endpoint,
            AuditoriaUsuario.path,
            func.count(AuditoriaUsuario.id).label("total"),
            func.max(AuditoriaUsuario.status_code).label("max_status"),
        )
        .filter(
            AuditoriaUsuario.criado_em >= since_7d,
            _failure_filter(),
        )
        .group_by(AuditoriaUsuario.endpoint, AuditoriaUsuario.path, AuditoriaUsuario.status_code)
        .order_by(func.count(AuditoriaUsuario.id).desc())
        .limit(8)
        .all()
    )

    # Window functions keep the latest representative and count repetitions before limiting.
    grouping = (AuditoriaUsuario.endpoint, AuditoriaUsuario.path,
                AuditoriaUsuario.metodo, AuditoriaUsuario.status_code)
    ranked = db.session.query(
        AuditoriaUsuario.id.label("log_id"),
        func.count().over(partition_by=grouping).label("occurrences"),
        func.row_number().over(partition_by=grouping, order_by=(
            AuditoriaUsuario.criado_em.desc(), AuditoriaUsuario.id.desc(),
        )).label("position"),
    ).filter(_failure_filter(), AuditoriaUsuario.criado_em >= since_7d).subquery()
    incident_rows = db.session.query(AuditoriaUsuario, ranked.c.occurrences).join(
        ranked, ranked.c.log_id == AuditoriaUsuario.id,
    ).filter(ranked.c.position == 1).order_by(
        case((AuditoriaUsuario.status_code >= 500, 0), else_=1),
        AuditoriaUsuario.criado_em.desc(), AuditoriaUsuario.id.desc(),
    ).limit(30).all()
    recent_errors = []
    for log, occurrences in incident_rows:
        log.occurrences = occurrences
        log.error_title = _error_guidance(log)["title"]
        recent_errors.append(log)

    expired_sessions_24h = AuditoriaUsuario.query.filter(
        AuditoriaUsuario.criado_em >= since_24h, _expected_session_event(),
    ).count()

    secret_key = current_app.config.get("SECRET_KEY") or ""
    maps_key = (
        current_app.config.get("Maps_KEY_FRONT")
        or current_app.config.get("KEY_API_GOOGLE_MAPS")
    )
    dropbox_ready = all(
        current_app.config.get(key)
        for key in ("DROPBOX_APP_KEY", "DROPBOX_APP_SECRET", "DROPBOX_REFRESH_TOKEN")
    )

    checks = [
        _database_check(),
        _check_item(
            "Chave da sessão",
            "Configurada" if secret_key and not secret_key.startswith("dev-") else "Insegura",
            "SECRET_KEY persistente configurada."
            if secret_key and not secret_key.startswith("dev-")
            else "A aplicação está usando uma chave temporária ou de desenvolvimento.",
            "success" if secret_key and not secret_key.startswith("dev-") else "danger",
        ),
        _check_item(
            "Google Maps",
            "Configurado" if maps_key else "Ausente",
            "Chave disponível para mapas e geocodificação."
            if maps_key
            else "Recursos de mapa podem falhar sem KEY_API_GOOGLE_MAPS.",
            "success" if maps_key else "warning",
        ),
        _check_item(
            "Dropbox / backup",
            "Configurado" if dropbox_ready else "Incompleto",
            "Credenciais de backup presentes."
            if dropbox_ready
            else "Uma ou mais credenciais do Dropbox não estão configuradas.",
            "success" if dropbox_ready else "warning",
        ),
        _check_item(
            "Modo debug",
            "Ativo" if current_app.debug else "Desativado",
            "Não use o modo debug em produção." if current_app.debug else "Configuração adequada para produção.",
            "warning" if current_app.debug else "success",
        ),
        _writable_directory_check("Diretório de uploads", os.path.join(current_app.root_path, "static", "uploads")),
        _writable_directory_check("Diretório da instância", current_app.instance_path),
    ]

    error_rate = round((errors_24h / total_24h) * 100, 1) if total_24h else 0
    dev_count = Usuario.query.filter_by(tipo_usuario="dev").count()
    route_count = len(list(current_app.url_map.iter_rules()))
    active_users_24h = (
        db.session.query(func.count(func.distinct(AuditoriaUsuario.usuario_id)))
        .filter(
            AuditoriaUsuario.criado_em >= since_24h,
            AuditoriaUsuario.usuario_id.isnot(None),
        )
        .scalar()
        or 0
    )
    healthy_checks = sum(1 for item in checks if item["severity"] == "success")
    current_user_activity = _current_user_activity(since_24h, since_7d)
    watchdog_metrics = _watchdog_deploy_metrics(since_24h, since_7d)
    presence_summary = _user_presence_summary(now)

    alerts = []
    if server_errors_7d:
        alerts.append({
            "severity": "danger",
            "title": "Erros 5xx detectados",
            "detail": f"{server_errors_7d} resposta(s) 5xx registrada(s) nos últimos 7 dias.",
        })
    if error_rate >= 10:
        alerts.append({
            "severity": "warning",
            "title": "Taxa de falha elevada",
            "detail": f"{error_rate}% das ações auditadas nas últimas 24 horas retornaram erro.",
        })
    alerts.extend(
        {
            "severity": item["severity"],
            "title": item["name"],
            "detail": item["detail"],
        }
        for item in checks
        if item["severity"] in {"warning", "danger"}
    )

    return {
        "generated_at": generated_at,
        "checks": checks,
        "alerts": alerts,
        "recent_errors": recent_errors,
        "top_error_routes": top_error_routes,
        "maps_key": maps_key or "",
        "maps_enabled": bool(maps_key),
        "dev_profile": {
            "name": _display_name(current_user),
            "login": getattr(current_user, "login", None),
            "type": _display_profile(current_user),
            "region": getattr(current_user, "regiao", None),
            "city_hint": "São Paulo, SP",
            "greeting": _greeting_for(generated_at.hour),
            "actions_24h": current_user_activity["actions_24h"],
            "actions_7d": current_user_activity["actions_7d"],
            "last_event": current_user_activity["last_event"],
        },
        "local_context": {
            "default_location": {
                "lat": -23.55052,
                "lng": -46.63331,
                "label": "São Paulo, SP",
            },
            "weather_provider": "Open-Meteo",
        },
        "metrics": {
            "audited_24h": total_24h,
            "expired_sessions_24h": expired_sessions_24h,
            "mobile_static_401_24h": mobile_static_401_24h,
            "errors_24h": errors_24h,
            "error_rate": error_rate,
            "server_errors_7d": server_errors_7d,
            "route_count": route_count,
            "dev_count": dev_count,
            "active_users_24h": active_users_24h,
            "online_users": presence_summary["online_count"],
            "healthy_checks": healthy_checks,
            "total_checks": len(checks),
            "watchdog_deploys_total": watchdog_metrics["total"],
            "watchdog_deploys_24h": watchdog_metrics["last_24h"],
            "watchdog_deploys_7d": watchdog_metrics["last_7d"],
        },
        "watchdog": {
            "deploys_total": watchdog_metrics["total"],
            "deploys_24h": watchdog_metrics["last_24h"],
            "deploys_7d": watchdog_metrics["last_7d"],
            "last_event": watchdog_metrics["last_event"],
        },
        "presence": presence_summary,
        "runtime": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "database": db.engine.dialect.name,
            "debug": current_app.debug,
        },
        "failure_timeline": _failure_timeline(since_24h),
    }


def build_dev_dashboard_context():
    context = _base_dev_dashboard_context()
    context["diagnostic_snapshot"] = _diagnostic_snapshot(context)
    context["recent_errors_serialized"] = [_serialize_error_log(log) for log in context["recent_errors"]]
    return context


def build_dev_dashboard_payload():
    context = build_dev_dashboard_context()
    return {
        "generated_at": _serialize_datetime(context["generated_at"]),
        "checks": context["checks"],
        "alerts": context["alerts"],
        "metrics": context["metrics"],
        "watchdog": {
            **context["watchdog"],
            "last_event": _serialize_watchdog_event(context["watchdog"]["last_event"]),
        },
        "presence": context["presence"],
        "runtime": context["runtime"],
        "dev_profile": {
            **context["dev_profile"],
            "last_event": _serialize_error_log(context["dev_profile"]["last_event"])
            if context["dev_profile"]["last_event"]
            else None,
        },
        "recent_errors": context["recent_errors_serialized"],
        "top_error_routes": [_serialize_top_error(item) for item in context["top_error_routes"]],
        "failure_timeline": context["failure_timeline"],
        "diagnostic_snapshot": context["diagnostic_snapshot"],
    }


def get_dev_error_detail(log_id):
    # Acknowledgement changes the dashboard, never access to retained evidence.
    log = AuditoriaUsuario.query.filter(
        AuditoriaUsuario.id == log_id, AuditoriaUsuario.status_code >= 400,
    ).first()
    if not log:
        return None
    return _serialize_error_log(log)


def run_manual_check(slug):
    checks_by_slug = {
        "database": _database_check,
        "uploads": lambda: _writable_directory_check(
            "Diretório de uploads",
            os.path.join(current_app.root_path, "static", "uploads"),
        ),
        "instance": lambda: _writable_directory_check("Diretório da instância", current_app.instance_path),
        "maps": lambda: _check_item(
            "Google Maps",
            "Configurado"
            if (current_app.config.get("Maps_KEY_FRONT") or current_app.config.get("KEY_API_GOOGLE_MAPS"))
            else "Ausente",
            "Chave disponível para mapas e geocodificação."
            if (current_app.config.get("Maps_KEY_FRONT") or current_app.config.get("KEY_API_GOOGLE_MAPS"))
            else "Recursos de mapa podem falhar sem KEY_API_GOOGLE_MAPS.",
            "success"
            if (current_app.config.get("Maps_KEY_FRONT") or current_app.config.get("KEY_API_GOOGLE_MAPS"))
            else "warning",
        ),
        "backup": lambda: _check_item(
            "Dropbox / backup",
            "Configurado"
            if all(
                current_app.config.get(key)
                for key in ("DROPBOX_APP_KEY", "DROPBOX_APP_SECRET", "DROPBOX_REFRESH_TOKEN")
            )
            else "Incompleto",
            "Credenciais de backup presentes."
            if all(
                current_app.config.get(key)
                for key in ("DROPBOX_APP_KEY", "DROPBOX_APP_SECRET", "DROPBOX_REFRESH_TOKEN")
            )
            else "Uma ou mais credenciais do Dropbox não estão configuradas.",
            "success"
            if all(
                current_app.config.get(key)
                for key in ("DROPBOX_APP_KEY", "DROPBOX_APP_SECRET", "DROPBOX_REFRESH_TOKEN")
            )
            else "warning",
        ),
        "skybox": test_skybox_roundtrip,
    }
    check = checks_by_slug.get(slug)
    if not check:
        return None
    return check()
