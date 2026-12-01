"""Recupera urgências anteriores à emissão de avisos pessoais da frota."""
from sqlalchemy.orm import defer, joinedload

from app.extensions import db
from app.models import ChecklistSemanalVeiculo, Notificacao, Veiculos
from app.modules.equipamentos.checklist_notificacoes import (
    recover_user_checklist_alert, visible_checklist_notifications, visible_vehicle_checklists,
)
from app.shared.access import apply_prefeitura_scope, normalize_role
from app.shared.checklist_veiculo import CAMPOS_URGENTES_VEICULO


def _latest_checklist_ids(user, vehicle_ids=None):
    checklist = ChecklistSemanalVeiculo
    latest = (
        db.select(checklist.id).where(checklist.veiculo_id == Veiculos.id)
        .order_by(checklist.data_registro.desc(), checklist.id.desc()).limit(1)
        .correlate(Veiculos).scalar_subquery()
    )
    latest_ids = db.select(latest).select_from(Veiculos)
    latest_ids = apply_prefeitura_scope(latest_ids, user, Veiculos.prefeitura_id)
    if vehicle_ids is not None:
        latest_ids = latest_ids.where(Veiculos.id.in_(vehicle_ids))
    return latest_ids


def _pending_alerts(user, latest_ids):
    checklist = ChecklistSemanalVeiculo
    # Um aviso legado é promovido mesmo quando dispensado, preservando a dispensa.
    # O sistema esvazia a mensagem dos avisos que retirou por falta de acesso.
    needs_recovery = db.or_(
        Notificacao.id.is_(None),
        ~Notificacao.urgencia_checklist,
        Notificacao.apagada_em.is_not(None) & (Notificacao.mensagem == ""),
    )
    return (
        visible_vehicle_checklists(user, via_checklist=True)
        .outerjoin(Notificacao, db.and_(
            Notificacao.checklist_veiculo_id == checklist.id, Notificacao.usuario_id == user.id,
        ))
        .filter(checklist.id.in_(latest_ids), needs_recovery, db.or_(
            *(getattr(checklist, field).is_(False) for field in sorted(CAMPOS_URGENTES_VEICULO)),
        ))
    )


def missing_unread_count_expression(user):
    if normalize_role(user.tipo_usuario) not in {"dev", "manutencao"}:
        return 0
    # O sino já inclui a pendência comum visível e não lida. A dispensa manual
    # conserva a mensagem e continua valendo depois da promoção para urgência.
    return (
        _pending_alerts(user, _latest_checklist_ids(user))
        .filter(
            Notificacao.apagada_em.is_(None) | (Notificacao.mensagem == ""),
            db.or_(Notificacao.id.is_(None), Notificacao.lida_em.is_not(None), ~visible_checklist_notifications(user)),
        )
        .with_entities(db.func.count()).correlate(None).scalar_subquery()
    )


def recover_vehicle_checklist_alerts(user):
    if normalize_role(user.tipo_usuario) not in {"dev", "manutencao"}:
        return
    checklist = ChecklistSemanalVeiculo
    pending_vehicles = _pending_alerts(user, _latest_checklist_ids(user)).with_entities(checklist.veiculo_id)
    # Mesma ordem de bloqueio do envio pelo piloto. Uma nova inspeção pode ter
    # sido salva enquanto aguardávamos, então reavaliamos o último registro.
    vehicle_ids = db.session.scalars(
        db.select(Veiculos.id).where(Veiculos.id.in_(pending_vehicles)).order_by(Veiculos.id)
        .with_for_update(of=Veiculos.__table__)
    ).all()
    if not vehicle_ids:
        return
    checklist_ids = db.session.scalars(
        db.select(checklist.id).where(checklist.id.in_(_latest_checklist_ids(user, vehicle_ids)))
        .order_by(checklist.id).with_for_update(of=checklist)
    ).all()
    # A correção administrativa bloqueia o checklist e pode emitir o aviso
    # enquanto esperamos. Ler a notificação depois do lock vê essa emissão.
    records = (
        _pending_alerts(user, checklist_ids).add_entity(Notificacao)
        .options(defer(checklist.assinatura_piloto), joinedload(checklist.veiculo).joinedload(Veiculos.equipe))
        .order_by(checklist.id).populate_existing().all()
    )
    for record, notification in records:
        recover_user_checklist_alert(record, user, notification)
