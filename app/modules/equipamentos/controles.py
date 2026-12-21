"""Cadastro e consulta de controles, com alocação herdada do drone."""
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.extensions import db
from app.models import ControleRemotoAtualizacao, ControlesRemotos, Drones, Equipamentos, Equipe, EquipePiloto, Pilotos
from app.shared.access import apply_prefeitura_scope, get_user_prefeitura_id
from app.modules.equipamentos.service import MANUTENCAO_STATUS, MANUTENCAO_STATUS_ALIASES, _search_equipment


CONTROL_FIELDS = {
    'modelo': 'Modelo', 'renomacao': 'Identificação', 'numero_serie': 'Número de série',
    'status': 'Situação', 'drone_id': 'Drone vinculado', 'localizacao': 'Localização',
    'piloto': 'Piloto titular', 'auxiliar': 'Auxiliar', 'ordem_servico': 'Ordem de serviço',
}
CONTROL_NOTES_LIMIT = 500


def drone_prefeitura(drone):
    tenant = drone.prefeitura_id
    team_tenant = drone.equipe.prefeitura_id if drone.equipe else None
    if tenant is not None and drone.equipe is not None and tenant != team_tenant:
        raise ValueError("O drone e sua equipe devem pertencer à mesma prefeitura. Revise o cadastro do drone.")
    tenant = tenant if tenant is not None else team_tenant
    if tenant is None:
        raise ValueError("O drone precisa ter prefeitura definida, diretamente ou pela equipe.")
    return tenant


def controle_query(user):
    drones = apply_prefeitura_scope(Drones.query, user, Drones.prefeitura_id).with_entities(Drones.id)
    return apply_prefeitura_scope(ControlesRemotos.query, user, ControlesRemotos.prefeitura_id).filter(
        ControlesRemotos.drone_id.in_(drones)
    )


def maintenance_controls_query(user):
    drone = Equipamentos.__table__.alias("drone_do_controle")
    team = Equipe.__table__
    tenant = func.coalesce(drone.c.prefeitura_id, team.c.prefeitura_id)
    linked_drone = (
        select(drone.c.id).select_from(drone.outerjoin(team, drone.c.equipe_id == team.c.id))
        .where(
            drone.c.id == ControlesRemotos.drone_id,
            tenant.is_not(None),
            (drone.c.equipe_id.is_(None) | drone.c.prefeitura_id.is_(None) | (drone.c.prefeitura_id == team.c.prefeitura_id)),
            (ControlesRemotos.prefeitura_id.is_(None) | (ControlesRemotos.prefeitura_id == tenant)),
        )
    )
    return controle_query(user).filter(linked_drone.exists())


def list_maintenance_controls(user):
    return maintenance_controls_query(user).options(
        selectinload(ControlesRemotos.drone_vinculado).selectinload(Drones.equipe),
    ).order_by(ControlesRemotos.renomacao, ControlesRemotos.id).all()


def list_controles(user, q=None):
    return _search_equipment(controle_query(user), ControlesRemotos, q).options(
        selectinload(ControlesRemotos.drone_vinculado).selectinload(Drones.equipe),
    ).order_by(ControlesRemotos.renomacao, ControlesRemotos.id).all()


def validate_controle_form(data, *, user, existing=None):
    fields = ('modelo', 'renomacao', 'numero_serie', 'drone_id', 'status', 'localizacao', 'observacoes')
    form = {key: (data.get(key) or '').strip() for key in fields}
    form['observacoes'] = form['observacoes'].replace('\r\n', '\n')
    em_manutencao = existing is not None and existing.status in MANUTENCAO_STATUS_ALIASES
    form['status'] = MANUTENCAO_STATUS if em_manutencao else form['status'] or (existing.status if existing else 'Ativo')
    errors = {}
    for key, label in [('modelo', 'modelo'), ('renomacao', 'identificação'), ('numero_serie', 'número de série')]:
        if not form[key]:
            errors[key] = f'Informe o {label}.' if key != 'renomacao' else 'Informe a identificação.'
        elif len(form[key]) > 100:
            errors[key] = 'Use no máximo 100 caracteres.'
    if not em_manutencao and form['status'] not in ('Ativo', 'Inativo'):
        errors['status'] = 'Selecione Ativo ou Inativo.'
    for key, limit in (('localizacao', 150), ('observacoes', CONTROL_NOTES_LIMIT)):
        if len(form[key]) > limit:
            errors[key] = f'Use no máximo {limit} caracteres.'
    if form['numero_serie']:
        query = Equipamentos.query.filter(func.lower(Equipamentos.numero_serie) == form['numero_serie'].lower())
        if existing is not None:
            query = query.filter(Equipamentos.id != existing.id)
        if query.first():
            errors['numero_serie'] = 'Este número de série já está cadastrado em outro equipamento.'
    drone = None
    tenant = None
    try:
        drone_id = int(form['drone_id'])
        drone = apply_prefeitura_scope(Drones.query, user, Drones.prefeitura_id).filter(Drones.id == drone_id).first()
        if drone is None:
            raise ValueError('Selecione um drone disponível para sua conta.')
        tenant = drone_prefeitura(drone)
        # Global editors must also preserve the tenant of an existing control.
        owner_tenant = existing.prefeitura_id if existing is not None else get_user_prefeitura_id(user)
        if existing is not None and owner_tenant is None:
            owner_tenant = drone_prefeitura(existing.drone_vinculado)
        if owner_tenant is not None and owner_tenant != tenant:
            raise ValueError('Controle e drone devem pertencer à mesma prefeitura.')
    except (TypeError, ValueError) as exc:
        errors['drone_id'] = str(exc) if drone is not None else 'Selecione um drone disponível para sua conta.'
    cleaned = {**form, 'drone': drone, 'prefeitura_id': tenant, 'versao': data.get('versao')}
    if em_manutencao or (existing is not None and 'status' not in data):
        cleaned['status'] = None
    if existing is not None:
        for key in ('localizacao', 'observacoes'):
            if key not in data:
                cleaned.pop(key)
    return form, cleaned, errors


def lock_control_teams(*team_ids):
    ids = {team_id for team_id in team_ids if team_id is not None}
    if ids:
        db.session.execute(select(Equipe.id).where(Equipe.id.in_(ids)).order_by(Equipe.id).with_for_update()).all()


def control_operators(team_id, prefeitura_id):
    operators = dict(piloto=None, auxiliar=None)
    if team_id is None or prefeitura_id is None:
        return operators
    rows = db.session.execute(
        select(EquipePiloto.papel, Pilotos.id, Pilotos.nome_piloto)
        .join(Pilotos, Pilotos.id == EquipePiloto.piloto_id)
        .join(Equipe, Equipe.id == EquipePiloto.equipe_id)
        .where(Equipe.id == team_id, Equipe.prefeitura_id == prefeitura_id, Pilotos.prefeitura_id == prefeitura_id,
               EquipePiloto.papel.in_(operators))
    )
    operators.update((role, f'{name} (#{pilot_id})') for role, pilot_id, name in rows)
    return operators


def controls_for_team(team):
    drones = Drones.query.filter(
        Drones.equipe_id == team.id, (Drones.prefeitura_id.is_(None) | (Drones.prefeitura_id == team.prefeitura_id)),
    ).with_entities(Drones.id)
    return ControlesRemotos.query.filter(
        ControlesRemotos.drone_id.in_(drones),
        (ControlesRemotos.prefeitura_id.is_(None) | (ControlesRemotos.prefeitura_id == team.prefeitura_id)),
    ).all()


def record_control_changes(controle, before, after, *, user, tipo='edicao', prefeitura_id=None):
    changes = {key: {'antes': before.get(key), 'depois': value} for key, value in after.items() if before.get(key) != value}
    if not changes:
        return
    tenant = prefeitura_id if prefeitura_id is not None else controle.prefeitura_id
    if tenant is None:
        return
    db.session.add(ControleRemotoAtualizacao(
        controle=controle, prefeitura_id=tenant, usuario_id=getattr(user, 'id', None),
        usuario_nome=(getattr(user, 'nome_uvis', None) or getattr(user, 'login', None) or 'Sistema')[:200],
        criado_em=datetime.now(timezone.utc).replace(tzinfo=None), tipo=tipo, alteracoes=changes,
    ))


def _controle_snapshot(controle):
    values = {key: getattr(controle, key) for key in ('modelo', 'renomacao', 'numero_serie', 'status', 'drone_id', 'localizacao')}
    drone = controle.drone_vinculado
    if drone:
        values['drone_id'] = f'{drone.renomacao} · {drone.numero_serie or "Sem série"} (#{drone.id})'
        tenant = controle.prefeitura_id or drone.prefeitura_id or (drone.equipe.prefeitura_id if drone.equipe else None)
        values.update(control_operators(drone.equipe_id, tenant))
    return values


def save_controle(cleaned, *, user, existing=None):
    if existing is not None:
        db.session.execute(select(Equipamentos.id).where(Equipamentos.id == existing.id).with_for_update()).scalar_one()
        db.session.refresh(existing)
        from app.modules.equipamentos.movimentacoes import validar_edicao_controle
        validar_edicao_controle(existing, cleaned)
    controle = existing if existing is not None else ControlesRemotos()
    drone = cleaned['drone']
    drones = {drone.id: drone}
    if existing is not None:
        drones[controle.drone_id] = controle.drone_vinculado
    db.session.execute(
        select(Equipamentos.id).where(Equipamentos.id.in_(drones)).order_by(Equipamentos.id).with_for_update()
    ).all()
    for linked_drone in drones.values():
        db.session.refresh(linked_drone)
    lock_control_teams(*(linked_drone.equipe_id for linked_drone in drones.values()))
    available = apply_prefeitura_scope(Drones.query, user, Drones.prefeitura_id).filter(Drones.id == drone.id)
    if drone_prefeitura(drone) != cleaned['prefeitura_id'] or available.first() is None:
        raise ValueError('O vínculo do drone mudou. Selecione um drone disponível para sua conta.')
    if existing is not None and controle_query(user).filter_by(id=controle.id).first() is None:
        raise ValueError('O controle não está mais disponível para sua conta.')
    before = _controle_snapshot(controle) if existing is not None else {}
    for key in ('modelo', 'renomacao', 'numero_serie'):
        setattr(controle, key, cleaned[key])
    for key in ('localizacao', 'observacoes'):
        if key in cleaned:
            setattr(controle, key, cleaned[key] or None)
    if cleaned['status'] is not None and controle.status not in MANUTENCAO_STATUS_ALIASES:
        controle.status = cleaned['status']
    controle.drone_vinculado = drone
    controle.prefeitura_id = cleaned['prefeitura_id']
    # Only the drone owns the allocation; do not copy equipe_id to this row.
    controle.equipe_id = None
    db.session.add(controle)
    after = _controle_snapshot(controle)
    if existing is not None and before["localizacao"] != controle.localizacao:
        from app.modules.equipamentos.movimentacoes import registrar_mudanca_local_controle
        registrar_mudanca_local_controle(controle, before["localizacao"], user)
    record_control_changes(controle, before, after, user=user, tipo='cadastro' if existing is None else 'edicao')
    db.session.commit()
    return controle


def controle_form(controle):
    return {key: getattr(controle, key) or '' for key in (
        'modelo', 'renomacao', 'numero_serie', 'drone_id', 'status', 'localizacao', 'observacoes',
    )}
