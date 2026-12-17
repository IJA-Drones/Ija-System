from app.modules.gestao_ti.permissions import capability
from app.shared.access import is_admin_global_user
import json
import os
from datetime import date, datetime, timedelta
from io import BytesIO
from zoneinfo import ZoneInfo

from sqlalchemy import false, not_
from flask import current_app, url_for
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from sqlalchemy.orm import joinedload

from app.extensions import db
from app.models import Baterias, Drones, Equipe, EquipePiloto, Notificacao, Solicitacao, Usuario, Veiculos
from app.shared.access import (
    VEICULOS_SUPERVISOR_USER_TYPES,
    apply_prefeitura_scope,
    apply_regiao_scope,
    apply_solicitacao_prefeitura_scope,
    apply_solicitacao_regiao_scope,
    is_veiculos_supervisor,
    normalize_role,
)


AGENDA_VIEW_TYPES = {
    "dev",
    "diretor",
    "admin",
    "operario",
    "visualizar",
    "cioest",
    "regional",
    "prefeitura_admin",
    *VEICULOS_SUPERVISOR_USER_TYPES,
}
AGENDA_EXPORT_TYPES = {
    "dev",
    "diretor",
    "admin",
    "operario",
    "visualizar",
    "cioest",
    "regional",
    "prefeitura_admin",
    "uvis",
    "equipe_uvis",
    *VEICULOS_SUPERVISOR_USER_TYPES,
}
NOTIFICATION_GLOBAL_VIEW_TYPES = {"dev", "diretor", "admin", "operario", "visualizar", "prefeitura_admin"}
AGENDA_ROUTE_STATUSES = (
    "APROVADO",
    "APROVADO COM RECOMENDACOES",
    "APROVADO COM RECOMENDAÇÕES",
)
AGENDA_VISIBLE_STATUSES = (
    "APROVADO",
    "APROVADO COM RECOMENDACOES",
    "APROVADO COM RECOMENDAÇÕES",
    "CONCLUIDO",
    "CONCLUÍDO",
    "CONCLUIDA",
    "CONCLUÍDA",
)
AGENDA_CONCLUIDO_STATUSES = (
    "CONCLUIDO",
    "CONCLU\u00cdDO",
    "CONCLUIDA",
    "CONCLU\u00cdDA",
)
EQUIPE_OCEANO_USER_TYPE = "equipe_oceano"
AGENDA_TIPO_AUTO = "RETORNO_AUTOMATICO"
AGENDA_TIPO_AUTO_PENDENTE = "RETORNO_AUTOMATICO_PENDENTE"
AGENDA_TIPO_AUTO_CONCLUIDO = "RETORNO_AUTOMATICO_CONCLUIDO"
AGENDA_TIPO_AUTO_VENCIDO = "RETORNO_AUTOMATICO_VENCIDO"
AGENDA_TIPO_AUTO_FUTURO = "RETORNO_AUTOMATICO_FUTURO"
AGENDA_TIPO_NORMAL = "NORMAL"
AGENDA_TIPO_OPCOES = {
    AGENDA_TIPO_AUTO,
    AGENDA_TIPO_AUTO_PENDENTE,
    AGENDA_TIPO_AUTO_CONCLUIDO,
    AGENDA_TIPO_AUTO_VENCIDO,
    AGENDA_TIPO_AUTO_FUTURO,
    AGENDA_TIPO_NORMAL,
}
TZ_BR = ZoneInfo("America/Sao_Paulo")
AUTO_ALERT_PREVIEW_LIMIT = 4
AUTO_ALERT_BATTERY_WARNING_CYCLES = 200
AUTO_ALERT_BATTERY_CRITICAL_CYCLES = 250
AUTO_ALERT_VEHICLE_REVIEW_WARNING_KM = 500
AUTO_ALERT_DRONE_MAINTENANCE_STALE_DAYS = 90
MANUTENCAO_STATUS = "Em Manutenção"


def _parse_filter_date(value):
    raw_value = (value or "").strip()
    if not raw_value:
        return None
    try:
        return datetime.strptime(raw_value, "%Y-%m-%d").date()
    except ValueError:
        return None


def _apply_agenda_date_range(query, data_ini=None, data_fim=None):
    dt_ini = _parse_filter_date(data_ini)
    dt_fim = _parse_filter_date(data_fim)

    if dt_ini and dt_fim and dt_ini > dt_fim:
        dt_ini, dt_fim = dt_fim, dt_ini

    if dt_ini:
        query = query.filter(Solicitacao.data_agendamento >= dt_ini)

    if dt_fim:
        query = query.filter(Solicitacao.data_agendamento <= dt_fim)

    return query


def _has_agenda_date_range(data_ini=None, data_fim=None):
    return _parse_filter_date(data_ini) is not None or _parse_filter_date(data_fim) is not None


def agora_brasilia_naive():
    return datetime.now(TZ_BR).replace(tzinfo=None)


def can_view_all_agenda(user):
    return getattr(user, "tipo_usuario", None) in AGENDA_VIEW_TYPES or is_veiculos_supervisor(user)


@capability(['prefeitura.mapas.exportar'])
def can_export_agenda(user):
    return getattr(user, "tipo_usuario", None) in AGENDA_EXPORT_TYPES or is_veiculos_supervisor(user)


def can_view_all_notifications(user):
    return is_admin_global_user(user)


def is_piloto_agenda_user(user):
    return getattr(user, "tipo_usuario", None) == "piloto"


def is_equipe_oceano_agenda_user(user):
    return getattr(user, "tipo_usuario", None) == EQUIPE_OCEANO_USER_TYPE


def is_equipe_uvis_agenda_user(user):
    return getattr(user, "tipo_usuario", None) == "equipe_uvis"


def is_uvis_owner_agenda_user(user):
    return getattr(user, "tipo_usuario", None) == "uvis" or is_equipe_uvis_agenda_user(user)


def is_operational_agenda_user(user):
    return is_piloto_agenda_user(user) or is_equipe_oceano_agenda_user(user)


def can_view_agenda_retornos_automaticos(user):
    return can_view_all_agenda(user)


def _retorno_automatico_clause():
    return db.or_(
        Solicitacao.gerada_automaticamente.is_(True),
        Solicitacao.origem_retorno_id.isnot(None),
    )


def _agenda_owner_usuario_id(user):
    if is_equipe_uvis_agenda_user(user):
        return getattr(user, "equipe_uvis_uvis_usuario_id", None)
    return getattr(user, "id", None)


def current_week_range():
    hoje = datetime.now(TZ_BR).date()
    semana_inicio = hoje - timedelta(days=hoje.weekday())
    return semana_inicio, semana_inicio + timedelta(days=6)


def _parse_equipe_oceano_id(user):
    try:
        return int((getattr(user, "codigo_setor", None) or "").strip())
    except (TypeError, ValueError):
        return None


def _build_piloto_equipes_query(user):
    piloto_id = getattr(user, "piloto_id", None)
    if not piloto_id:
        return None

    return (
        db.session.query(EquipePiloto.equipe_id)
        .join(Equipe, Equipe.id == EquipePiloto.equipe_id)
        .filter(
            EquipePiloto.piloto_id == piloto_id,
            EquipePiloto.equipe_id.isnot(None),
            Equipe.ativa.is_(True),
        )
        .distinct()
    )


def apply_agenda_user_scope(query, user):
    query = apply_solicitacao_prefeitura_scope(query, user)
    if is_uvis_owner_agenda_user(user):
        owner_usuario_id = _agenda_owner_usuario_id(user)
        if not owner_usuario_id:
            return query.filter(false())
        return query.filter(Solicitacao.usuario_id == owner_usuario_id)

    if is_equipe_oceano_agenda_user(user):
        equipe_id = _parse_equipe_oceano_id(user)
        if not equipe_id:
            return query.filter(false())
        return query.filter(Solicitacao.equipe_id == equipe_id)

    # Supervisors of the PMSP vehicle operation coordinate all PLOAs in their
    # municipality. Their region field is an operational attribute, not an
    # agenda visibility boundary.
    if not is_veiculos_supervisor(user):
        query = apply_solicitacao_regiao_scope(query, user)

    if is_piloto_agenda_user(user):
        equipes_query = _build_piloto_equipes_query(user)
        if equipes_query is None:
            return query.filter(false())
        return query.filter(Solicitacao.equipe_id.in_(equipes_query))

    if not can_view_all_agenda(user):
        owner_usuario_id = _agenda_owner_usuario_id(user)
        if not owner_usuario_id:
            return query.filter(false())
        return query.filter(Solicitacao.usuario_id == owner_usuario_id)

    return query


def get_agenda_google_maps_key():
    return current_app.config.get("Maps_KEY_FRONT") or os.getenv("KEY_API_GOOGLE_MAPS") or ""


def build_agenda_query(
    user,
    *,
    filtro_status=None,
    filtro_uvis_id=None,
    filtro_equipe_id=None,
    filtro_tipo_visita=None,
    filtro_tipo_imovel=None,
    filtro_foco=None,
    filtro_tipo_agenda=None,
    data_ini=None,
    data_fim=None,
    mes=None,
    ano=None,
):
    retorno_automatico_clause = _retorno_automatico_clause()
    visible_clause = Solicitacao.status.in_(AGENDA_VISIBLE_STATUSES)
    hoje = datetime.now(TZ_BR).date()

    query = (
        Solicitacao.query
        .options(joinedload(Solicitacao.usuario))
    )
    if can_view_agenda_retornos_automaticos(user):
        query = query.filter(db.or_(visible_clause, retorno_automatico_clause))
    else:
        query = query.filter(visible_clause)

    query = apply_agenda_user_scope(query, user)

    if is_operational_agenda_user(user):
        filtro_uvis_id = None
    elif not can_view_all_agenda(user):
        filtro_uvis_id = None
    elif filtro_uvis_id:
        query = query.filter(Solicitacao.usuario_id == filtro_uvis_id)

    if can_view_all_agenda(user) and filtro_equipe_id:
        query = query.filter(Solicitacao.equipe_id == filtro_equipe_id)

    if filtro_status:
        query = query.filter(Solicitacao.status == filtro_status)

    if filtro_tipo_visita:
        query = query.filter(Solicitacao.tipo_visita == filtro_tipo_visita)

    if filtro_tipo_imovel:
        query = query.filter(Solicitacao.tipo_imovel == filtro_tipo_imovel)

    if filtro_foco:
        query = query.filter(Solicitacao.foco == filtro_foco)

    if filtro_tipo_agenda in {
        AGENDA_TIPO_AUTO,
        AGENDA_TIPO_AUTO_PENDENTE,
        AGENDA_TIPO_AUTO_CONCLUIDO,
        AGENDA_TIPO_AUTO_VENCIDO,
        AGENDA_TIPO_AUTO_FUTURO,
    }:
        if can_view_agenda_retornos_automaticos(user):
            query = query.filter(retorno_automatico_clause)
            if filtro_tipo_agenda == AGENDA_TIPO_AUTO_PENDENTE:
                query = query.filter(Solicitacao.status == "PENDENTE")
            elif filtro_tipo_agenda == AGENDA_TIPO_AUTO_CONCLUIDO:
                query = query.filter(Solicitacao.status.in_(AGENDA_CONCLUIDO_STATUSES))
            elif filtro_tipo_agenda == AGENDA_TIPO_AUTO_VENCIDO:
                query = query.filter(
                    Solicitacao.data_agendamento < hoje,
                    not_(Solicitacao.status.in_(AGENDA_CONCLUIDO_STATUSES)),
                )
            elif filtro_tipo_agenda == AGENDA_TIPO_AUTO_FUTURO:
                query = query.filter(
                    Solicitacao.data_agendamento >= hoje,
                    not_(Solicitacao.status.in_(AGENDA_CONCLUIDO_STATUSES)),
                )
        else:
            query = query.filter(false())
    elif filtro_tipo_agenda == AGENDA_TIPO_NORMAL:
        query = query.filter(not_(retorno_automatico_clause))

    query = _apply_agenda_date_range(query, data_ini, data_fim)

    if mes and ano and not _has_agenda_date_range(data_ini, data_fim):
        filtro_mesano = f"{ano}-{mes:02d}"
        if db.engine.name == "postgresql":
            month_clause = db.func.to_char(Solicitacao.data_agendamento, "YYYY-MM") == filtro_mesano
        else:
            month_clause = db.func.strftime("%Y-%m", Solicitacao.data_agendamento) == filtro_mesano

        incluir_retornos_futuros = filtro_tipo_agenda in {
            None,
            AGENDA_TIPO_AUTO,
            AGENDA_TIPO_AUTO_FUTURO,
        }
        if can_view_agenda_retornos_automaticos(user) and incluir_retornos_futuros:
            future_return_clause = db.and_(
                retorno_automatico_clause,
                Solicitacao.data_agendamento >= hoje,
            )
            query = query.filter(db.or_(month_clause, future_return_clause))
        else:
            query = query.filter(month_clause)

    return query


def build_agenda_eventos(solicitacoes):
    agenda_eventos = []

    for solicitacao in solicitacoes:
        if not solicitacao.data_agendamento:
            continue

        data = solicitacao.data_agendamento.strftime("%Y-%m-%d")
        hora = solicitacao.hora_agendamento.strftime("%H:%M") if solicitacao.hora_agendamento else "00:00"
        uvis_nome = (solicitacao.usuario.nome_uvis if solicitacao.usuario else "UVIS") or "UVIS"

        lat = None
        lng = None
        try:
            if solicitacao.latitude is not None and str(solicitacao.latitude).strip() != "":
                lat = float(str(solicitacao.latitude).replace(",", "."))
            if solicitacao.longitude is not None and str(solicitacao.longitude).strip() != "":
                lng = float(str(solicitacao.longitude).replace(",", "."))
        except Exception:
            lat = None
            lng = None

        logradouro = (solicitacao.logradouro or "").strip()
        numero = solicitacao.numero or "S/N"
        bairro = (solicitacao.bairro or "").strip()
        cidade = (getattr(solicitacao, "cidade", "") or "").strip()
        uf = (getattr(solicitacao, "uf", "") or "").strip()
        cep = (solicitacao.cep or "").strip()

        partes = []
        if logradouro:
            partes.append(f"{logradouro}, {numero}")
        elif numero:
            partes.append(str(numero))

        if bairro:
            partes.append(bairro)

        if cidade or uf:
            partes.append(f"{cidade}/{uf}".strip("/"))

        endereco_txt = " - ".join([parte for parte in partes if parte and parte != "S/N"])
        if cep:
            endereco_txt = (endereco_txt + f" (CEP {cep})").strip()

        is_retorno_automatico = bool(solicitacao.gerada_automaticamente or solicitacao.origem_retorno_id)
        titulo_base = endereco_txt or solicitacao.foco or "Local nao informado"
        title = f"{titulo_base} - {uvis_nome}"

        agenda_eventos.append(
            {
                "id": str(solicitacao.id),
                "title": title,
                "start": f"{data}T{hora}",
                "classNames": ["agenda-event-retorno"] if is_retorno_automatico else [],
                "extendedProps": {
                    "is_retorno_automatico": is_retorno_automatico,
                    "origem_retorno_id": solicitacao.origem_retorno_id,
                    "tipo_agenda_label": "Retorno automatico" if is_retorno_automatico else "Agendamento",
                    "foco": solicitacao.foco,
                    "tipo_visita": solicitacao.tipo_visita,
                    "tipo_imovel": solicitacao.tipo_imovel,
                    "tipo_operacao": solicitacao.tipo_operacao,
                    "altura_voo": solicitacao.altura_voo,
                    "apoio_cet": "Sim" if solicitacao.apoio_cet else "Não",
                    "observacao": (solicitacao.observacao or "").strip(),
                    "protocolo": solicitacao.protocolo,
                    "uvis": uvis_nome,
                    "hora": hora,
                    "status": solicitacao.status,
                    "lat": lat,
                    "lng": lng,
                    "endereco": endereco_txt,
                },
            }
        )

    return agenda_eventos


def build_agenda_uvis_disponiveis(user):
    if not can_view_all_agenda(user):
        return []

    return (
        apply_regiao_scope(
            apply_prefeitura_scope(
                db.session.query(Usuario.id, Usuario.nome_uvis).filter(Usuario.tipo_usuario == "uvis"),
                user,
                Usuario.prefeitura_id,
            ),
            user,
            Usuario.regiao,
        )
        .order_by(Usuario.nome_uvis)
        .all()
    )


def build_agenda_equipes_disponiveis(user):
    if not can_view_all_agenda(user):
        return []

    query = apply_prefeitura_scope(db.session.query(Equipe), user, Equipe.prefeitura_id)
    if not is_veiculos_supervisor(user):
        query = apply_regiao_scope(query, user, Equipe.regiao)
    return query.order_by(Equipe.nome_equipe, Equipe.id).all()


def build_agenda_anos_disponiveis(user):
    if db.engine.name == "postgresql":
        func_ano = db.func.to_char(Solicitacao.data_agendamento, "YYYY")
    else:
        func_ano = db.func.strftime("%Y", Solicitacao.data_agendamento)

    anos_raw = (
        apply_solicitacao_prefeitura_scope(
            db.session.query(func_ano),
            user,
        )
        .filter(Solicitacao.data_agendamento.isnot(None))
        .distinct()
        .order_by(func_ano.desc())
        .all()
    )
    return [int(item[0]) for item in anos_raw if item and item[0]] or [datetime.now().year]


def build_agenda_context(user, args):
    filtro_status = (args.get("status") or "").strip() or None
    filtro_uvis_id = args.get("uvis_id", type=int)
    filtro_equipe_id = args.get("equipe_id", type=int)
    filtro_tipo_visita = (args.get("tipo_visita") or "").strip() or None
    filtro_tipo_imovel = (args.get("tipo_imovel") or "").strip() or None
    filtro_foco = (args.get("foco") or "").strip() or None
    filtro_tipo_agenda = (args.get("tipo_agenda") or "").strip() or None
    if filtro_tipo_agenda not in AGENDA_TIPO_OPCOES:
        filtro_tipo_agenda = None
    filtro_data_ini = (args.get("data_ini") or "").strip() or None
    filtro_data_fim = (args.get("data_fim") or "").strip() or None
    mes = args.get("mes", datetime.now().month, type=int)
    ano = args.get("ano", datetime.now().year, type=int)
    d = (args.get("d") or "").strip()
    periodo_semanal_fixo = is_operational_agenda_user(user)
    semana_inicio = None
    semana_fim = None

    if periodo_semanal_fixo:
        semana_inicio, semana_fim = current_week_range()
        filtro_data_ini = semana_inicio.isoformat()
        filtro_data_fim = semana_fim.isoformat()
        mes = None
        ano = None

    initial_date = d or filtro_data_ini or datetime.now(TZ_BR).strftime("%Y-%m-%d")

    solicitacoes = build_agenda_query(
        user,
        filtro_status=filtro_status,
        filtro_uvis_id=filtro_uvis_id,
        filtro_equipe_id=filtro_equipe_id,
        filtro_tipo_visita=filtro_tipo_visita,
        filtro_tipo_imovel=filtro_tipo_imovel,
        filtro_foco=filtro_foco,
        filtro_tipo_agenda=filtro_tipo_agenda,
        data_ini=filtro_data_ini,
        data_fim=filtro_data_fim,
        mes=mes,
        ano=ano,
    ).all()

    return {
        "eventos_json": json.dumps(build_agenda_eventos(solicitacoes), ensure_ascii=False),
        "filtros": {
            "uvis_id": filtro_uvis_id if can_view_all_agenda(user) else None,
            "equipe_id": filtro_equipe_id if can_view_all_agenda(user) else None,
            "status": filtro_status,
            "tipo_visita": filtro_tipo_visita,
            "tipo_imovel": filtro_tipo_imovel,
            "foco": filtro_foco,
            "tipo_agenda": filtro_tipo_agenda,
            "data_ini": filtro_data_ini,
            "data_fim": filtro_data_fim,
            "mes": mes,
            "ano": ano,
        },
        "status_opcoes": [
            "PENDENTE",
            "APROVADO",
            "APROVADO COM RECOMENDAÇÕES",
            "CONCLUÍDO",
        ],
        "uvis_disponiveis": build_agenda_uvis_disponiveis(user),
        "equipes_disponiveis": build_agenda_equipes_disponiveis(user),
        "anos_disponiveis": build_agenda_anos_disponiveis(user),
        "initial_date": initial_date,
        "pode_filtrar_uvis": can_view_all_agenda(user),
        "pode_ver_retornos_automaticos": can_view_agenda_retornos_automaticos(user),
        "agenda_tipo_auto": AGENDA_TIPO_AUTO,
        "agenda_tipo_auto_pendente": AGENDA_TIPO_AUTO_PENDENTE,
        "agenda_tipo_auto_concluido": AGENDA_TIPO_AUTO_CONCLUIDO,
        "agenda_tipo_auto_vencido": AGENDA_TIPO_AUTO_VENCIDO,
        "agenda_tipo_auto_futuro": AGENDA_TIPO_AUTO_FUTURO,
        "agenda_tipo_normal": AGENDA_TIPO_NORMAL,
        "google_maps_key": get_agenda_google_maps_key(),
        "periodo_semanal_fixo": periodo_semanal_fixo,
        "semana_inicio": semana_inicio,
        "semana_fim": semana_fim,
    }


def build_agenda_rotas_payload(user, args):
    dia = (args.get("dia") or "").strip()
    if not dia:
        raise ValueError("Par\u00e2metro 'dia' \u00e9 obrigat\u00f3rio (YYYY-MM-DD).")

    try:
        dia_date = datetime.strptime(dia, "%Y-%m-%d").date()
    except ValueError as exc:
        raise ValueError("Formato inv\u00e1lido para 'dia'. Use YYYY-MM-DD.") from exc

    filtro_uvis_id = args.get("uvis_id", type=int)
    filtro_equipe_id = args.get("equipe_id", type=int)

    query = apply_agenda_user_scope(
        Solicitacao.query.options(joinedload(Solicitacao.usuario)),
        user,
    )
    if can_view_all_agenda(user) and filtro_uvis_id:
        query = query.filter(Solicitacao.usuario_id == filtro_uvis_id)
    if can_view_all_agenda(user) and filtro_equipe_id:
        query = query.filter(Solicitacao.equipe_id == filtro_equipe_id)

    query = query.filter(Solicitacao.status.in_(AGENDA_ROUTE_STATUSES))
    query = query.filter(Solicitacao.data_agendamento == dia_date)

    eventos = query.order_by(Solicitacao.hora_agendamento.asc()).all()

    pontos = []
    total_com_coords = 0
    for evento in eventos:
        lat = evento.latitude
        lng = evento.longitude

        try:
            if isinstance(lat, str):
                lat = float(lat.replace(",", "."))
            else:
                lat = float(lat) if lat is not None else None

            if isinstance(lng, str):
                lng = float(lng.replace(",", "."))
            else:
                lng = float(lng) if lng is not None else None
        except Exception:
            lat = None
            lng = None

        if lat is None or lng is None:
            continue

        total_com_coords += 1
        pontos.append(
            {
                "id": evento.id,
                "lat": lat,
                "lng": lng,
                "hora": evento.hora_agendamento.strftime("%H:%M") if evento.hora_agendamento else "00:00",
                "uvis": evento.usuario.nome_uvis if evento.usuario else "",
                "foco": evento.foco or "",
                "status": evento.status,
                "endereco": f"{evento.logradouro or ''}, {evento.numero or 'S/N'} - {evento.bairro or ''}".strip(),
            }
        )

    return {
        "ok": True,
        "dia": dia,
        "total_eventos": len(eventos),
        "total_com_coordenadas": total_com_coords,
        "pontos": pontos,
    }


def build_agenda_export(user, args):
    export_all = args.get("all") == "1"

    filtro_status = None if export_all else (args.get("status") or None)
    filtro_uvis_id = None if export_all else args.get("uvis_id", type=int)
    filtro_equipe_id = None if export_all else args.get("equipe_id", type=int)
    filtro_tipo_visita = None if export_all else (args.get("tipo_visita") or None)
    filtro_tipo_imovel = None if export_all else (args.get("tipo_imovel") or None)
    filtro_foco = None if export_all else (args.get("foco") or None)
    filtro_tipo_agenda = None if export_all else (args.get("tipo_agenda") or None)
    if filtro_tipo_agenda not in AGENDA_TIPO_OPCOES:
        filtro_tipo_agenda = None
    filtro_data_ini = None if export_all else (args.get("data_ini") or None)
    filtro_data_fim = None if export_all else (args.get("data_fim") or None)
    mes = None if export_all else args.get("mes", type=int)
    ano = None if export_all else args.get("ano", type=int)

    query = build_agenda_query(
        user,
        filtro_status=filtro_status,
        filtro_uvis_id=filtro_uvis_id,
        filtro_equipe_id=filtro_equipe_id,
        filtro_tipo_visita=filtro_tipo_visita,
        filtro_tipo_imovel=filtro_tipo_imovel,
        filtro_foco=filtro_foco,
        filtro_tipo_agenda=filtro_tipo_agenda,
        data_ini=filtro_data_ini,
        data_fim=filtro_data_fim,
        mes=mes,
        ano=ano,
    )

    eventos = query.order_by(
        Solicitacao.data_agendamento.desc(),
        Solicitacao.hora_agendamento.desc(),
    ).all()

    wb = Workbook()
    ws = wb.active
    ws.title = "Agenda"

    headers = [
        "DATA",
        "HORÁRIO",
        "REGIÃO",
        "UVIS",
        "CET",
        "ENDEREÇO DA AÇÃO",
        "CEP",
        "TIPO DE VISITA",
        "TIPO DE IMOVEL",
        "FOCO DA AÇÃO",
        "COORDENADA GEOGRÁFICA",
        "Altura dos Voos",
        "Protocolo DECA",
        "Tipo na Agenda",
        "Status",
    ]
    ws.append(headers)

    for evento in eventos:
        endereco_completo = (
            f"{evento.logradouro or ''}, {getattr(evento, 'numero', '')} - "
            f"{evento.bairro or ''} - "
            f"{(evento.cidade or '')}/{(evento.uf or '')} - "
            f"{evento.cep or ''}"
        )
        if getattr(evento, "complemento", None):
            endereco_completo += f" - {evento.complemento}"

        cet_txt = "SIM" if getattr(evento, "apoio_cet", None) else "NÃO"
        data_str = evento.data_agendamento.strftime("%d/%m/%Y") if evento.data_agendamento else ""
        hora_str = evento.hora_agendamento.strftime("%H:%M") if evento.hora_agendamento else ""
        uvis_nome = evento.usuario.nome_uvis if getattr(evento, "usuario", None) else ""
        regiao = evento.usuario.regiao if getattr(evento, "usuario", None) else ""
        lat = getattr(evento, "latitude", "") or ""
        lon = getattr(evento, "longitude", "") or ""
        coordenada = f"{lat},{lon}" if (lat or lon) else ""
        protocolo_deca = getattr(evento, "protocolo_deca", None) or getattr(evento, "protocolo", "") or ""
        tipo_agenda = "Retorno automatico" if (evento.gerada_automaticamente or evento.origem_retorno_id) else "Agendamento"

        ws.append(
            [
                data_str,
                hora_str,
                regiao,
                uvis_nome,
                cet_txt,
                endereco_completo,
                getattr(evento, "cep", "") or "",
                getattr(evento, "tipo_visita", "") or "",
                getattr(evento, "tipo_imovel", "") or "",
                getattr(evento, "foco", "") or "",
                coordenada,
                getattr(evento, "altura_voo", "") or "",
                protocolo_deca,
                tipo_agenda,
                getattr(evento, "status", "") or "",
            ]
        )

    header_fill = PatternFill("solid", fgColor="0D6EFD")
    header_font = Font(bold=True, color="FFFFFF")
    center = Alignment(horizontal="center", vertical="center", wrap_text=True)
    wrap = Alignment(vertical="top", wrap_text=True)

    for col in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = center

    thin = Side(style="thin", color="D0D7DE")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    for row in ws.iter_rows(min_row=1, max_row=ws.max_row, min_col=1, max_col=ws.max_column):
        for cell in row:
            cell.border = border
            cell.alignment = wrap if cell.row > 1 else center

    for col in range(1, ws.max_column + 1):
        max_len = max(len(str(cell.value)) if cell.value else 0 for cell in ws[get_column_letter(col)])
        ws.column_dimensions[get_column_letter(col)].width = min(max(12, max_len + 2), 60)

    bio = BytesIO()
    wb.save(bio)
    bio.seek(0)

    return bio, ("agenda_tudo.xlsx" if export_all else "agenda_exportada.xlsx")


def criar_notificacao(usuario_id, titulo, mensagem="", link=None, commit=True):
    notificacao = Notificacao(
        usuario_id=usuario_id,
        titulo=titulo,
        mensagem=mensagem or "",
        link=link,
        criada_em=agora_brasilia_naive(),
    )
    db.session.add(notificacao)
    if commit:
        db.session.commit()
    return notificacao


def garantir_notificacoes_do_dia(usuario_id):
    hoje = date.today()

    agendamentos = (
        Solicitacao.query
        .options(joinedload(Solicitacao.usuario))
        .filter_by(usuario_id=usuario_id)
        .filter(Solicitacao.data_agendamento == hoje)
        .all()
    )

    for solicitacao in agendamentos:
        hora_fmt = solicitacao.hora_agendamento.strftime("%H:%M") if solicitacao.hora_agendamento else "00:00"
        link = url_for("main.agenda", sid=solicitacao.id, d=hoje.isoformat())

        ja_existe = (
            Notificacao.query
            .filter_by(usuario_id=usuario_id, link=link)
            .first()
        )
        if ja_existe:
            continue

        criar_notificacao(
            usuario_id=usuario_id,
            titulo="Agendamento para hoje",
            mensagem=f"Você tem um agendamento hoje às {hora_fmt} (Foco: {solicitacao.foco}).",
            link=link,
        )


def sincronizar_notificacoes_automaticas(user):
    if not getattr(user, "is_authenticated", False):
        return []

    from app.modules.equipamentos.preventivas_notificacoes import sync_preventive_notifications, visible_preventive_plans
    from app.modules.equipamentos.checklist_recuperacao import recover_vehicle_checklist_alerts
    from app.modules.piloto_checklists.lembretes import sincronizar_lembretes_checklist

    planos = visible_preventive_plans(user)
    plano_ids = [plano.id for plano in planos]
    recover_vehicle_checklist_alerts(user)
    if normalize_role(user.tipo_usuario) == Usuario.TIPO_PILOTO:
        sincronizar_lembretes_checklist(usuario_id=user.id)
    sync_preventive_notifications(user, planos)

    if can_view_all_notifications(user):
        _sincronizar_alertas_operacionais(user)
    else:
        garantir_notificacoes_do_dia(user.id)
    return plano_ids


def _sincronizar_alertas_operacionais(user):
    usuario_id = getattr(user, "id", None)
    if not usuario_id:
        return

    try:
        _sincronizar_alerta_baterias_ciclos(user, usuario_id)
        _sincronizar_alerta_revisoes_veiculos(user, usuario_id)
        _sincronizar_alerta_drones_manutencao(user, usuario_id)
        _sincronizar_alerta_manutencao_desatualizada_drones(user, usuario_id)
        db.session.commit()
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Erro ao sincronizar alertas automaticos operacionais.")


def _sincronizar_alerta_baterias_ciclos(user, usuario_id):
    baterias = (
        apply_prefeitura_scope(Baterias.query, user, Baterias.prefeitura_id)
        .filter(Baterias.ciclo >= AUTO_ALERT_BATTERY_WARNING_CYCLES)
        .filter(db.func.lower(db.func.coalesce(Baterias.status, "")) != "inativo")
        .order_by(Baterias.ciclo.desc(), Baterias.renomacao.asc(), Baterias.id.asc())
        .all()
    )

    link = url_for("main.listar_baterias", alert="ciclos")
    if not baterias:
        _sincronizar_notificacao_por_link(
            usuario_id,
            link=link,
            titulo="Alerta automático: baterias com ciclo alto",
            mensagem=None,
        )
        return

    qtd_criticas = sum(
        1
        for bateria in baterias
        if int(bateria.ciclo or 0) >= AUTO_ALERT_BATTERY_CRITICAL_CYCLES
    )
    preview = _build_preview_text(
        [
            f"{_bateria_label(bateria)} ({int(bateria.ciclo or 0)}c)"
            for bateria in baterias
        ]
    )
    mensagem = (
        f"{len(baterias)} bateria(s) acima do limite de atenção "
        f"(>= {AUTO_ALERT_BATTERY_WARNING_CYCLES} ciclos)"
    )
    if qtd_criticas:
        mensagem += f"; {qtd_criticas} em nível crítico (>= {AUTO_ALERT_BATTERY_CRITICAL_CYCLES})"
    mensagem += f": {preview}."

    _sincronizar_notificacao_por_link(
        usuario_id,
        link=link,
        titulo="Alerta automático: baterias com ciclo alto",
        mensagem=mensagem,
    )


def _sincronizar_alerta_revisoes_veiculos(user, usuario_id):
    veiculos_base = (
        apply_prefeitura_scope(Veiculos.query, user, Veiculos.prefeitura_id)
        .filter(db.func.lower(db.func.coalesce(Veiculos.status, "")) == "ativo")
        .filter(Veiculos.km_prox_revisao.isnot(None))
        .order_by(Veiculos.km_prox_revisao.asc(), Veiculos.placa.asc(), Veiculos.id.asc())
        .all()
    )
    veiculos = [
        item
        for item in veiculos_base
        if item.km_restante_revisao is not None and item.km_restante_revisao <= AUTO_ALERT_VEHICLE_REVIEW_WARNING_KM
    ]

    link = url_for("main.listar_veiculos", alert="revisao")
    if not veiculos:
        _sincronizar_notificacao_por_link(
            usuario_id,
            link=link,
            titulo="Alerta automático: revisões de veículo",
            mensagem=None,
        )
        return

    qtd_vencidos = sum(1 for item in veiculos if (item.km_restante_revisao or 0) < 0)
    preview = _build_preview_text([_build_veiculo_review_label(item) for item in veiculos])
    mensagem = (
        f"{len(veiculos)} veículo(s) com revisão vencida ou próxima "
        f"(até {AUTO_ALERT_VEHICLE_REVIEW_WARNING_KM:.0f} km)"
    )
    if qtd_vencidos:
        mensagem += f"; {qtd_vencidos} já vencido(s)"
    mensagem += f": {preview}."

    _sincronizar_notificacao_por_link(
        usuario_id,
        link=link,
        titulo="Alerta automático: revisões de veículo",
        mensagem=mensagem,
    )


def _sincronizar_alerta_drones_manutencao(user, usuario_id):
    drones = (
        apply_prefeitura_scope(Drones.query, user, Drones.prefeitura_id)
        .filter(Drones.status == MANUTENCAO_STATUS)
        .order_by(Drones.renomacao.asc(), Drones.id.asc())
        .all()
    )

    base_link = url_for("main.equipamentos_manutencao", alert="drones")
    active_links = set()

    for drone in drones:
        label = _drone_label(drone)
        link = url_for("main.equipamentos_manutencao", alert="drones", item=drone.id)
        active_links.add(link)
        _sincronizar_notificacao_por_link(
            usuario_id,
            link=link,
            titulo=f"Alerta automático: drone em manutenção - {label}",
            mensagem=f"{label} indisponível para operação por manutenção.",
        )

    _apagar_notificacoes_por_prefixo_link(
        usuario_id,
        link_prefix=base_link,
        keep_links=active_links,
        allowed_title_prefixes=(
            "Alerta automático: drones em manutenção",
            "Alerta automático: drone em manutenção",
            "Alerta automatico: drones em manutencao",
            "Alerta automatico: drone em manutencao",
        ),
    )


def _sincronizar_alerta_manutencao_desatualizada_drones(user, usuario_id):
    data_limite = date.today() - timedelta(days=AUTO_ALERT_DRONE_MAINTENANCE_STALE_DAYS)
    drones = (
        apply_prefeitura_scope(Drones.query, user, Drones.prefeitura_id)
        .filter(db.func.lower(db.func.coalesce(Drones.status, "")) == "ativo")
        .filter(Drones.ultima_manutencao.isnot(None))
        .filter(Drones.ultima_manutencao < data_limite)
        .order_by(Drones.ultima_manutencao.asc(), Drones.renomacao.asc(), Drones.id.asc())
        .all()
    )

    link = url_for("main.listar_drones", alert="manutencao")
    if not drones:
        _sincronizar_notificacao_por_link(
            usuario_id,
            link=link,
            titulo="Alerta automático: manutenção de drones desatualizada",
            mensagem=None,
        )
        return

    preview = _build_preview_text(
        [
            f"{_drone_label(drone)} ({_days_since(drone.ultima_manutencao)} dias)"
            for drone in drones
        ]
    )
    mensagem = (
        f"{len(drones)} drone(s) com última manutenção acima de "
        f"{AUTO_ALERT_DRONE_MAINTENANCE_STALE_DAYS} dias: {preview}."
    )

    _sincronizar_notificacao_por_link(
        usuario_id,
        link=link,
        titulo="Alerta automático: manutenção de drones desatualizada",
        mensagem=mensagem,
    )


def _sincronizar_notificacao_por_link(usuario_id, *, link, titulo, mensagem):
    if not usuario_id or not link:
        return

    existentes = (
        Notificacao.query
        .filter(
            Notificacao.usuario_id == usuario_id,
            Notificacao.link == link,
        )
        .order_by(Notificacao.id.desc())
        .all()
    )

    agora = agora_brasilia_naive()
    principal = existentes[0] if existentes else None

    if mensagem:
        if principal:
            principal.titulo = (titulo or "")[:140]
            principal.mensagem = mensagem
            principal.criada_em = agora
            principal.lida_em = None
            principal.apagada_em = None
        else:
            criar_notificacao(
                usuario_id=usuario_id,
                titulo=titulo,
                mensagem=mensagem,
                link=link,
                commit=False,
            )
        for extra in existentes[1:]:
            if extra.apagada_em is None:
                extra.apagada_em = agora
        return

    for notificacao in existentes:
        if notificacao.apagada_em is None:
            notificacao.apagada_em = agora


def _apagar_notificacoes_por_prefixo_link(
    usuario_id,
    *,
    link_prefix,
    keep_links=None,
    allowed_title_prefixes=None,
):
    if not usuario_id or not link_prefix:
        return

    keep_links = {link for link in (keep_links or set()) if link}
    title_prefixes = tuple(
        (prefix or "").strip().lower()
        for prefix in (allowed_title_prefixes or ())
        if (prefix or "").strip()
    )
    existentes = (
        Notificacao.query
        .filter(
            Notificacao.usuario_id == usuario_id,
            Notificacao.link.isnot(None),
            Notificacao.link.like(f"{link_prefix}%"),
        )
        .all()
    )

    agora = agora_brasilia_naive()
    for notificacao in existentes:
        if notificacao.link in keep_links:
            continue
        titulo = (notificacao.titulo or "").strip().lower()
        if title_prefixes and not any(titulo.startswith(prefix) for prefix in title_prefixes):
            continue
        if notificacao.apagada_em is None:
            notificacao.apagada_em = agora


def _build_preview_text(values):
    cleaned = [str(value).strip() for value in values if str(value or "").strip()]
    if not cleaned:
        return "Sem detalhes"
    if len(cleaned) <= AUTO_ALERT_PREVIEW_LIMIT:
        return ", ".join(cleaned)
    extras = len(cleaned) - AUTO_ALERT_PREVIEW_LIMIT
    return f"{', '.join(cleaned[:AUTO_ALERT_PREVIEW_LIMIT])} e +{extras}"


def _bateria_label(bateria):
    nome = (bateria.renomacao or bateria.modelo or "").strip()
    if nome:
        return nome
    return f"Bateria {bateria.id}"


def _drone_label(drone):
    nome = (drone.renomacao or drone.modelo or "").strip()
    if nome:
        return nome
    return f"Drone {drone.id}"


def _days_since(value):
    if value is None:
        return 0
    return max((date.today() - value).days, 0)


def _build_veiculo_review_label(veiculo):
    placa = (veiculo.placa or veiculo.renomacao or veiculo.modelo or "").strip() or f"Veículo {veiculo.id}"
    faltante = veiculo.km_restante_revisao
    if faltante is None:
        return placa
    if faltante < 0:
        return f"{placa} (vencido há {abs(int(faltante))} km)"
    return f"{placa} (faltam {int(faltante)} km)"


def visible_board_notifications(user):
    """Os avisos do quadro são pessoais, inclusive para administradores globais."""
    from app.modules.suporte_interno.models import TarefaEquipe
    from app.modules.suporte_interno.service import can_manage_team_board, is_dev

    if not is_dev(user):
        return false()
    own = db.and_(
        Notificacao.usuario_id == user.id,
        Notificacao.tarefa_equipe_id.isnot(None),
        Notificacao.apagada_em.is_(None),
    )
    if can_manage_team_board(user):
        return own & (Notificacao.evento_quadro == "revisao")
    assigned = db.select(TarefaEquipe.id).where(TarefaEquipe.responsavel_id == user.id)
    return own & Notificacao.evento_quadro.in_(Notificacao.EVENTOS_RESPONSAVEL_QUADRO) & Notificacao.tarefa_equipe_id.in_(assigned)


def _visible_notification_query(user, plano_ids):
    from app.modules.equipamentos.checklist_notificacoes import visible_checklist_notifications

    own = Notificacao.usuario_id == user.id
    regular = Notificacao.preventiva_plano_id.is_(None) & Notificacao.checklist_veiculo_id.is_(None)
    preventive = own & Notificacao.preventiva_plano_id.in_(plano_ids)
    visible = (regular if can_view_all_notifications(user) else own & regular) | preventive
    query = Notificacao.query.filter(
        visible | visible_checklist_notifications(user),
        Notificacao.tarefa_equipe_id.is_(None) | visible_board_notifications(user),
    )
    if normalize_role(user.tipo_usuario) != Usuario.TIPO_PILOTO:
        query = query.filter(Notificacao.semana_lembrete_checklist.is_(None))
    return query


def get_notificacao_or_404(user, notif_id):
    from app.modules.equipamentos.preventivas_notificacoes import visible_preventive_plans

    plano_ids = [plano.id for plano in visible_preventive_plans(user)]
    return _visible_notification_query(user, plano_ids).filter_by(id=notif_id).first_or_404()


def list_notificacoes(user):
    plano_ids = sincronizar_notificacoes_automaticas(user)
    urgencia_nao_lida = Notificacao.urgencia_checklist & Notificacao.lida_em.is_(None)
    return (
        _visible_notification_query(user, plano_ids)
        .filter(Notificacao.apagada_em.is_(None))
        .order_by(urgencia_nao_lida.desc(), Notificacao.criada_em.desc(), Notificacao.id.desc())
        .all()
    )


def mark_notificacao_as_read(notificacao):
    if notificacao.lida_em is None:
        notificacao.lida_em = agora_brasilia_naive()
        db.session.commit()


def soft_delete_notificacao(notificacao):
    notificacao.apagada_em = agora_brasilia_naive()
    db.session.commit()


def clear_notificacoes(user):
    from app.modules.equipamentos.preventivas_notificacoes import visible_preventive_plans

    agora = agora_brasilia_naive()
    plano_ids = [plano.id for plano in visible_preventive_plans(user)]
    query = _visible_notification_query(user, plano_ids).filter(Notificacao.apagada_em.is_(None))
    query.update({"apagada_em": agora}, synchronize_session=False)
    db.session.commit()
