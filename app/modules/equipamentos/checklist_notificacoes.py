"""Alertas da frota operacional, vinculados ao checklist que originou o defeito."""
from datetime import timedelta

from flask import url_for

from app.extensions import db
from app.models import ChecklistSemanalVeiculo, Equipe, Notificacao, Usuario, Veiculos
from app.modules.agenda_notificacoes import agora_brasilia_naive, criar_notificacao
from app.modules.equipamentos.service import (
    can_open_maintenance_os, maintenance_prefeitura_id, maintenance_vehicles_query,
)
from app.modules.gestao_ti.permissions import can_access_endpoint
from app.shared.access import apply_prefeitura_scope, get_user_prefeitura_id, is_dev_user, normalize_role
from app.shared.checklist_veiculo import CAMPOS_URGENTES_VEICULO


OS_ENDPOINT = "main.equipamento_manutencao_nova"
CHECKLIST_ENDPOINT = "main.admin_checklist_semanal_detalhe_actor"
FLEET_ENDPOINT = "main.listar_veiculos"


def visible_vehicle_checklists(user, *, via_checklist=False):
    if via_checklist:
        vehicles = apply_prefeitura_scope(Veiculos.query, user, Veiculos.prefeitura_id)
    else:
        vehicles = maintenance_vehicles_query(user)
    query = ChecklistSemanalVeiculo.query.filter(
        ChecklistSemanalVeiculo.veiculo_id.in_(vehicles.with_entities(Veiculos.id))
    )
    tenant = get_user_prefeitura_id(user)
    if tenant is not None and not is_dev_user(user):
        query = query.filter(
            ChecklistSemanalVeiculo.equipe_id.is_(None)
            | ChecklistSemanalVeiculo.equipe.has(Equipe.prefeitura_id == tenant)
        )
    return query


def checklist_defects(checklist):
    from app.modules.piloto_checklists.service import (
        CHECKLIST_VEICULO_BOOL_LABELS, CHECKLIST_VEICULO_TEXT_GROUPS,
    )

    defects = {field: label for field, label in CHECKLIST_VEICULO_BOOL_LABELS if getattr(checklist, field) is False}
    if not defects:
        return [], ""
    urgent = [label for field, label in defects.items() if field in CAMPOS_URGENTES_VEICULO]
    if urgent:
        report = f"Corrigir com urgência: {', '.join(urgent)}."
        others = [label for field, label in defects.items() if field not in CAMPOS_URGENTES_VEICULO]
        if others:
            report += f" Outras pendências: {', '.join(others)}."
    else:
        report = f"Itens com defeito no checklist semanal: {', '.join(defects.values())}."
    descriptions = [
        value for field, group in CHECKLIST_VEICULO_TEXT_GROUPS.items()
        if any(item in defects for item in group) and (value := getattr(checklist, field))
    ]
    if descriptions:
        report += "\n" + "\n".join(descriptions)
    return list(defects.values()), report[:20000]


def _alert_destination(user):
    role = normalize_role(user.tipo_usuario)
    if role not in {"dev", "manutencao"}:
        return None
    fleet_access = can_access_endpoint(user, FLEET_ENDPOINT)
    if fleet_access and can_open_maintenance_os(user):
        return OS_ENDPOINT
    if can_access_endpoint(user, CHECKLIST_ENDPOINT, legacy=role == "dev"):
        return CHECKLIST_ENDPOINT
    return FLEET_ENDPOINT if fleet_access else None


def visible_checklist_notifications(user):
    role = normalize_role(user.tipo_usuario)
    if role not in {"dev", "manutencao"}:
        return db.false()
    scope = visible_vehicle_checklists(user, via_checklist=True)
    visible = db.and_(
        Notificacao.usuario_id == user.id, Notificacao.apagada_em.is_(None),
        Notificacao.checklist_veiculo_id.in_(scope.with_entities(ChecklistSemanalVeiculo.id)),
    )
    if role != "manutencao" or _alert_destination(user) != OS_ENDPOINT:
        visible = visible & Notificacao.urgencia_checklist
    return visible


def _alert_link(destination, checklist):
    if destination is None:
        return None
    if destination == OS_ENDPOINT:
        return url_for(destination, checklist_veiculo_id=checklist.id)
    if destination == FLEET_ENDPOINT:
        return url_for(destination, q=checklist.veiculo.placa)
    actor_id = checklist.piloto_id or checklist.equipe_id
    if not actor_id:
        return url_for("main.admin_checklists_semanais", q=checklist.veiculo.placa)
    day = checklist.data_registro.date()
    return url_for(destination, actor_type="piloto" if checklist.piloto_id else "equipe",
                   actor_id=actor_id, semana_inicio=(day - timedelta(days=day.weekday())).isoformat())


def current_checklist_alert_link(user, checklist_id):
    checklist = db.get_or_404(ChecklistSemanalVeiculo, checklist_id)
    return _alert_link(_alert_destination(user), checklist)


def _alert_recipients(checklist, urgent):
    tenant = maintenance_prefeitura_id(checklist.veiculo)
    role = db.func.lower(db.func.trim(Usuario.tipo_usuario))
    candidates = db.false()
    if tenant is not None and (not checklist.equipe or checklist.equipe.prefeitura_id == tenant):
        candidates = (role == "manutencao") & (Usuario.prefeitura_id == tenant)
    if urgent:
        candidates = candidates | (role == "dev")
    for user in Usuario.query.filter(candidates):
        destination = _alert_destination(user)
        if not urgent and destination != OS_ENDPOINT:
            continue
        scope = visible_vehicle_checklists(user, via_checklist=urgent)
        if scope.filter_by(id=checklist.id).with_entities(ChecklistSemanalVeiculo.id).first():
            yield user.id, _alert_link(destination, checklist)


def _alert_content(checklist):
    defects, report = checklist_defects(checklist)
    if not defects:
        return None
    urgent = any(getattr(checklist, field) is False for field in CAMPOS_URGENTES_VEICULO)
    plate = checklist.veiculo.placa or checklist.veiculo.renomacao
    prefix = Notificacao.TITULO_URGENCIA_CHECKLIST if urgent else "Pendências no checklist"
    message = report if len(report) <= 400 else report[:399].rstrip() + "…"
    return urgent, f"{prefix} · {plate}", message


def _save_alert(checklist, user_id, link, existing, title, message, *, preserve_dismissal=False):
    if existing is None:
        notification = criar_notificacao(user_id, title, message, link, commit=False)
        notification.checklist_veiculo_id = checklist.id
        return
    existing.link = link
    if (existing.titulo, existing.mensagem) != (title, message):
        existing.titulo = title
        existing.mensagem = message
        if not preserve_dismissal:
            existing.criada_em = agora_brasilia_naive()
            existing.lida_em = existing.apagada_em = None


def recover_user_checklist_alert(checklist, user, existing):
    """Recupera o aviso pessoal com o checklist bloqueado e o escopo já verificado."""
    if existing and existing.urgencia_checklist and existing.mensagem:
        return
    content = _alert_content(checklist)
    if content and content[0]:
        _, title, message = content
        link = _alert_link(_alert_destination(user), checklist)
        dismissed = existing is not None and existing.apagada_em is not None and bool(existing.mensagem)
        _save_alert(checklist, user.id, link, existing, title, message, preserve_dismissal=dismissed)


def sync_vehicle_checklist_alerts(checklist):
    db.session.flush()
    existing = {
        notification.usuario_id: notification
        for notification in Notificacao.query.filter_by(checklist_veiculo_id=checklist.id).all()
    }
    content = _alert_content(checklist)
    if content:
        urgent, title, message = content
        for user_id, link in _alert_recipients(checklist, urgent):
            _save_alert(checklist, user_id, link, existing.pop(user_id, None), title, message)

    for notification in existing.values():
        notification.apagada_em = notification.apagada_em or agora_brasilia_naive()
        notification.mensagem = ""
