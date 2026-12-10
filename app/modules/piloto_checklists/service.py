from datetime import datetime, timedelta
from types import SimpleNamespace

from flask import url_for
from sqlalchemy.orm import joinedload

from app.extensions import db
from app.models import (
    Baterias,
    ChecklistSemanalDrone,
    ChecklistSemanalVeiculo,
    Drones,
    Equipe,
    EquipePiloto,
    Notificacao,
    Usuario,
    Veiculos,
)
from app.modules.agenda_notificacoes import agora_brasilia_naive, criar_notificacao
from app.modules.equipamentos.checklist_notificacoes import sync_vehicle_checklist_alerts
from app.shared.access import is_veiculos_supervisor, apply_prefeitura_scope
from app.shared.checklist_veiculo import (
    CAMPOS_URGENTES_VEICULO,
    OPCOES_POR_CAMPO_VEICULO,
    ROTULO_ARREFECIMENTO,
)
from app.shared.vehicle_supervisor import get_supervisor_equipe, supervisor_equipment_query


EQUIPE_OCEANO_USER_TYPE = "equipe_oceano"

CHECKLIST_VEICULO_BOOL_LABELS = [
    ("farois_funcionando", "Farois"),
    ("setas_funcionando", "Setas"),
    ("lanternas_funcionando", "Lanternas"),
    ("piscaalerta_funcionando", "Pisca-alerta"),
    ("luz_painel", "Luz do painel"),
    ("limpador_parabrisa", "Limpador de parabrisa"),
    ("agua_radiador", ROTULO_ARREFECIMENTO),
    ("fluido_freio", "Fluido de freio"),
    ("oleo_motor", "Óleo do motor"),
    ("embreagem", "Embreagem"),
    ("freio_mao", "Freio de mão"),
    ("freio_pe", "Freio do pé"),
    ("vidros", "Vidros"),
    ("retrovisores", "Retrovisores"),
    ("pneus", "Pneus"),
    ("estepe", "Estepe"),
    ("macaco", "Macaco"),
    ("triangulo", "Triangulo"),
    ("chave_roda", "Chave de roda"),
    ("extintor", "Extintor"),
    ("cinto_seguranca", "Cinto de seguranca"),
    ("alarme", "Alarme"),
    ("ar_condicionado", "Ar-condicionado"),
    ("radio", "Radio"),
    ("giroflex", "Giroflex"),
    ("isqueiro", "Isqueiro"),
    ("carregador", "Carregador"),
    ("lataria_frontal", "Lataria frontal"),
    ("lataria_lateral", "Lataria lateral"),
    ("lataria_traseira", "Lataria traseira"),
    ("lataria_porta_frontal", "Porta frontal"),
    ("lataria_porta_traseira", "Porta traseira"),
    ("lataria_porta_lateral", "Porta lateral"),
    ("parachoque_frontal", "Parachoque frontal"),
    ("parachoque_traseiro", "Parachoque traseiro"),
]

CHECKLIST_VEICULO_TEXT_LABELS = [
    ("condicao_luzes_direcao", "Condicao luzes / direcao"),
    ("condicao_luz_painel", "Condicao luz do painel"),
    ("condicao_itens_manutencao", "Condicao manutencao preventiva"),
    ("condicao_embreagem_freios", "Condição da embreagem e dos freios"),
    ("condicao_vidros_retrovisores", "Condicao vidros / retrovisores"),
    ("condicao_pneus_estepe", "Condicao pneus / estepe"),
    ("condicao_itens_seguranca", "Condicao itens de seguranca"),
    ("condicao_itens_carro_interno", "Condicao itens internos"),
    ("condicao_giroflex_isqueiro_carregador", "Condicao giroflex / isqueiro / carregador"),
    ("condicao_lataria", "Condicao lataria"),
    ("condicao_lataria_portas", "Condicao lataria portas"),
    ("condicao_itens_carro_externo", "Condicao itens externos"),
]

CHECKLIST_DRONE_BOOL_LABELS = [
    ("helices_status", "Helices"),
    ("tanque", "Tanque"),
    ("trem_pouso", "Trem de pouso"),
    ("cameras", "Cameras"),
    ("carregador_controle", "Carregador do controle"),
    ("baterias", "Baterias"),
    ("cabos_carregador", "Cabos do carregador"),
    ("correia_pescoco", "Correia de pescoco"),
]

CHECKLIST_DRONE_TEXT_LABELS = [
    ("condicao_helices", "Condicao helices"),
    ("condicao_estrutura", "Condicao estrutura"),
    ("condicao_carregador_bateria", "Condicao carregador / bateria"),
    ("condicao_cabos_correia", "Condicao cabos / correia"),
    ("observacoes_equipamento", "Observacoes do equipamento"),
]

CHECKLIST_VEICULO_BOOL_FIELDS = [field for field, _ in CHECKLIST_VEICULO_BOOL_LABELS]
CHECKLIST_VEICULO_TEXT_FIELDS = [field for field, _ in CHECKLIST_VEICULO_TEXT_LABELS]
CHECKLIST_DRONE_BOOL_FIELDS = [field for field, _ in CHECKLIST_DRONE_BOOL_LABELS]
CHECKLIST_DRONE_TEXT_FIELDS = [field for field, _ in CHECKLIST_DRONE_TEXT_LABELS]

# Cada observacao pertence ao grupo de itens correspondente. Se todos os
# itens do grupo voltarem a ficar funcionais, a observacao deixa de ser
# aplicavel e deve ser removida antes de persistir o checklist.
CHECKLIST_VEICULO_TEXT_GROUPS = {
    "condicao_luzes_direcao": ("farois_funcionando", "setas_funcionando", "lanternas_funcionando", "piscaalerta_funcionando"),
    "condicao_luz_painel": ("luz_painel",),
    "condicao_itens_manutencao": ("limpador_parabrisa", "agua_radiador", "fluido_freio", "oleo_motor"),
    "condicao_embreagem_freios": ("embreagem", "freio_mao", "freio_pe"),
    "condicao_vidros_retrovisores": ("vidros", "retrovisores"),
    "condicao_pneus_estepe": ("pneus", "estepe", "macaco", "triangulo", "chave_roda"),
    "condicao_itens_seguranca": ("extintor", "cinto_seguranca"),
    "condicao_itens_carro_interno": ("alarme", "ar_condicionado", "radio"),
    "condicao_giroflex_isqueiro_carregador": ("giroflex", "isqueiro", "carregador"),
    "condicao_lataria": ("lataria_frontal", "lataria_lateral", "lataria_traseira"),
    "condicao_lataria_portas": ("lataria_porta_frontal", "lataria_porta_traseira", "lataria_porta_lateral"),
    "condicao_itens_carro_externo": ("parachoque_frontal", "parachoque_traseiro"),
}

CHECKLIST_DRONE_TEXT_GROUPS = {
    "condicao_helices": ("helices_status",),
    "condicao_estrutura": ("tanque", "trem_pouso", "cameras"),
    "condicao_carregador_bateria": ("carregador_controle", "baterias"),
    "condicao_cabos_correia": ("cabos_carregador", "correia_pescoco"),
}


def _drone_has_tanque(drone):
    return "monitoramento" not in (drone.categoria or "").strip().lower()


class PilotoChecklistError(Exception):
    def __init__(self, message, category="warning", *, redirect_endpoint="main.piloto_checklist_semanal"):
        super().__init__(message)
        self.category = category
        self.redirect_endpoint = redirect_endpoint


def build_piloto_checklist_context(user, args):
    state = _build_equipment_state(user, args)
    week_bounds = _week_bounds()

    veiculo_ids = [item.id for item in state["veiculos_equipe"]]
    drone_ids = [item.id for item in state["drones_equipe"]]
    equipe_principal = state["equipe"]

    veiculo_padrao_id = args.get("veiculo_id", type=int)
    veiculo_autopreenchido = veiculo_padrao_id not in veiculo_ids
    if veiculo_padrao_id not in veiculo_ids:
        ativos = [item for item in state["veiculos_equipe"] if (item.status or "").strip().lower() == "ativo"]
        principais = [item for item in ativos if is_veiculos_supervisor(user) and item.supervisor_usuario_id == user.id]
        if not principais:
            principais = [item for item in ativos if equipe_principal and item.equipe_id == equipe_principal.id]
        opcoes = principais or ativos
        veiculo_padrao_id = opcoes[0].id if len(opcoes) == 1 else None

    drone_padrao_id = args.get("drone_id", type=int)
    drone_autopreenchido = drone_padrao_id not in drone_ids
    if drone_padrao_id not in drone_ids:
        principais = [item for item in state["drones_equipe"] if equipe_principal and item.equipe_id == equipe_principal.id]
        opcoes = principais or state["drones_equipe"]
        drone_padrao_id = opcoes[0].id if len(opcoes) == 1 else None

    return {
        "equipe": state["equipe"],
        "campos_urgentes": CAMPOS_URGENTES_VEICULO,
        "rotulo_arrefecimento": ROTULO_ARREFECIMENTO,
        "opcoes_arrefecimento": OPCOES_POR_CAMPO_VEICULO["agua_radiador"],
        "piloto_nome": state["piloto_nome"],
        "papel_equipe": state["papel_equipe"],
        "veiculos_equipe": state["veiculos_equipe"],
        "drones_equipe": state["drones_equipe"],
        "veiculo_padrao_id": veiculo_padrao_id,
        "drone_padrao_id": drone_padrao_id,
        "veiculo_autopreenchido": veiculo_autopreenchido and veiculo_padrao_id is not None,
        "drone_autopreenchido": drone_autopreenchido and drone_padrao_id is not None,
        "veiculo_meta": state["veiculo_meta"],
        "drone_meta": state["drone_meta"],
        "veiculo_prefill": state["veiculo_prefill"],
        "drone_prefill": state["drone_prefill"],
        "semana_inicio": week_bounds["inicio"].strftime("%d/%m/%Y"),
        "semana_fim": week_bounds["fim"].strftime("%d/%m/%Y"),
        "agora": agora_brasilia_naive().strftime("%d/%m/%Y %H:%M"),
    }


def save_piloto_checklist(user, form_data):
    state = _build_equipment_state(user, include_prefill=False)
    week_bounds = _week_bounds()
    actor_filter = _checklist_actor_filter(user, state["equipe"])

    veiculo_ids = [item.id for item in state["veiculos_equipe"]]
    drone_ids = [item.id for item in state["drones_equipe"]]

    veiculo_id = form_data.get("veiculo_id", type=int)
    drone_id = form_data.get("drone_id", type=int)
    assinatura_piloto = _clean_str(form_data.get("assinatura_piloto"))
    nome_responsavel = _clean_str(form_data.get("nome_responsavel")) or state["piloto_nome"]

    if state["veiculos_equipe"] and veiculo_id and veiculo_id not in veiculo_ids:
        raise PilotoChecklistError("Selecione um veiculo valido da sua equipe.")

    if state["drones_equipe"] and drone_id and drone_id not in drone_ids:
        raise PilotoChecklistError("Selecione um drone valido da sua equipe.")

    if not veiculo_id and not drone_id:
        raise PilotoChecklistError("Selecione ao menos um veiculo ou um drone para registrar o checklist.")

    if not assinatura_piloto:
        raise PilotoChecklistError("A assinatura do responsavel e obrigatoria.")

    try:
        if veiculo_id:
            checklist = _save_vehicle_checklist(
                user=user,
                veiculo_id=veiculo_id,
                veiculos_equipe=state["veiculos_equipe"],
                form_data=form_data,
                assinatura_piloto=assinatura_piloto,
                actor_filter=actor_filter,
                week_bounds=week_bounds,
            )
            sync_vehicle_checklist_alerts(checklist)

        if drone_id:
            _save_drone_checklist(
                user=user,
                drone_id=drone_id,
                baterias_por_drone=state["baterias_por_drone"],
                form_data=form_data,
                assinatura_piloto=assinatura_piloto,
                nome_responsavel=nome_responsavel,
                actor_filter=actor_filter,
                week_bounds=week_bounds,
            )

        db.session.flush()

        pendencias_semanais, urgencias_semanais = _coletar_pendencias_checklists_semanais(
            actor_filter,
            week_bounds["inicio_dt"],
            week_bounds["proxima_dt"],
        )
        _sincronizar_pendencias(user, state["piloto_nome"], pendencias_semanais, week_bounds["inicio"])
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise

    return {
        "veiculo_id": veiculo_id,
        "drone_id": drone_id,
        "pendencias_semanais": pendencias_semanais,
        "urgencias_semanais": urgencias_semanais,
    }


def _build_equipment_state(user, args=None, include_prefill=True):
    is_supervisor = is_veiculos_supervisor(user)
    vinculo = _piloto_vinculo_ativo(user)
    equipe = get_supervisor_equipe(user) if is_supervisor else _equipe_operacional_ativa(user)
    if not equipe and not is_supervisor:
        raise PilotoChecklistError(
            "Voce ainda nao esta vinculado a nenhuma equipe ativa.",
            redirect_endpoint="main.piloto_os",
        )

    piloto_nome = _piloto_nome(user)

    veiculos_query = apply_prefeitura_scope(Veiculos.query, user, Veiculos.prefeitura_id)
    if is_supervisor:
        veiculos_query = supervisor_equipment_query(Veiculos, user)
    else:
        veiculos_query = veiculos_query.filter(
            db.or_(
                Veiculos.equipe_id == equipe.id,
                db.func.lower(Veiculos.responsavel) == piloto_nome.lower(),
                db.func.lower(Veiculos.responsavel) == equipe.nome_equipe.lower(),
            )
        )
    veiculos_equipe = veiculos_query.distinct().order_by(
        Veiculos.operacao.asc(), Veiculos.modelo.asc(), Veiculos.placa.asc()
    ).all()

    drones_query = apply_prefeitura_scope(Drones.query, user, Drones.prefeitura_id).filter(Drones.status == "Ativo")
    if is_supervisor:
        drones_query = supervisor_equipment_query(Drones, user).filter(Drones.status == "Ativo")
    else:
        drones_query = drones_query.filter(Drones.equipe_id == equipe.id)
    drones_equipe = (
        drones_query
        .order_by(Drones.renomacao.asc())
        .all()
    )

    veiculo_ids = [item.id for item in veiculos_equipe]
    drone_ids = [item.id for item in drones_equipe]

    veiculo_meta = {
        str(item.id): {
            "id": item.id,
            "label": f"{item.modelo} - {item.placa}",
            "km_atual": float(item.km_atual or 0),
            "operacao": item.operacao or "",
            "responsavel": item.responsavel or "",
        }
        for item in veiculos_equipe
    }

    baterias_por_drone = {}
    if drone_ids:
        baterias_por_drone = {
            int(drone_id): total
            for drone_id, total in (
                db.session.query(Baterias.drone_id, db.func.count(Baterias.id))
                .filter(Baterias.drone_id.in_(drone_ids))
                .group_by(Baterias.drone_id)
                .all()
            )
        }

    drone_meta = {
        str(item.id): {
            "id": item.id,
            "label": f"{item.renomacao} - {item.modelo}",
            "renomacao": item.renomacao or "",
            "modelo": item.modelo or "",
            "numero_serie": item.numero_serie or "",
            "registro_anatel": item.registro_anatel or "",
            "registro_anac": item.registro_anac or "",
            "num_baterias": int(baterias_por_drone.get(item.id, 0) or 0),
            "has_tanque": _drone_has_tanque(item),
        }
        for item in drones_equipe
    }

    veiculo_prefill = {}
    drone_prefill = {}
    if include_prefill:
        veiculo_prefill = _build_veiculo_prefill(veiculo_ids)
        drone_prefill = _build_drone_prefill(drone_ids)

    return {
        "vinculo": vinculo,
        "equipe": equipe,
        "papel_equipe": "supervisor" if is_supervisor else ("equipe" if _is_equipe_oceano(user) else ((vinculo.papel or "").lower() if vinculo else "")),
        "piloto_nome": piloto_nome,
        "veiculos_equipe": veiculos_equipe,
        "drones_equipe": drones_equipe,
        "veiculo_meta": veiculo_meta,
        "drone_meta": drone_meta,
        "baterias_por_drone": baterias_por_drone,
        "veiculo_prefill": veiculo_prefill,
        "drone_prefill": drone_prefill,
    }


def _build_veiculo_prefill(veiculo_ids):
    if not veiculo_ids:
        return {}

    prefill = {}
    ultimos = (
        ChecklistSemanalVeiculo.query
        .filter(ChecklistSemanalVeiculo.veiculo_id.in_(veiculo_ids))
        .order_by(
            ChecklistSemanalVeiculo.veiculo_id.asc(),
            ChecklistSemanalVeiculo.data_registro.desc(),
        )
        .all()
    )
    for item in ultimos:
        key = str(item.veiculo_id)
        if key not in prefill:
            prefill[key] = _serialize_checklist_veiculo(item)
    return prefill


def _build_drone_prefill(drone_ids):
    if not drone_ids:
        return {}

    prefill = {}
    ultimos = (
        ChecklistSemanalDrone.query
        .filter(ChecklistSemanalDrone.drone_id.in_(drone_ids))
        .order_by(
            ChecklistSemanalDrone.drone_id.asc(),
            ChecklistSemanalDrone.data_registro.desc(),
        )
        .all()
    )
    for item in ultimos:
        key = str(item.drone_id)
        if key not in prefill:
            prefill[key] = _serialize_checklist_drone(item)
    return prefill


def _save_vehicle_checklist(user, veiculo_id, veiculos_equipe, form_data, assinatura_piloto, actor_filter, week_bounds):
    veiculo = next((item for item in veiculos_equipe if item.id == veiculo_id), None)
    if not veiculo:
        raise PilotoChecklistError("Selecione um veiculo valido da sua equipe.")

    # O primeiro envio da semana ainda não tem um checklist que possa ser bloqueado.
    db.session.execute(
        db.select(Veiculos.id).where(Veiculos.id == veiculo_id).with_for_update(of=Veiculos.__table__)
    ).scalar_one()
    checklist = (
        ChecklistSemanalVeiculo.query
        .filter(
            ChecklistSemanalVeiculo.veiculo_id == veiculo_id,
            actor_filter["veiculo"],
            ChecklistSemanalVeiculo.data_registro >= week_bounds["inicio_dt"],
            ChecklistSemanalVeiculo.data_registro < week_bounds["proxima_dt"],
        )
        .with_for_update(of=ChecklistSemanalVeiculo)
        .populate_existing()
        .first()
    )
    if not checklist:
        checklist = ChecklistSemanalVeiculo(
            veiculo_id=veiculo_id,
            piloto_id=actor_filter["piloto_id"],
            equipe_id=veiculo.equipe_id or actor_filter["equipe_id"],
        )
        db.session.add(checklist)

    checklist.data_registro = agora_brasilia_naive()
    checklist.km_leitura = float(veiculo.km_atual or 0)

    for field in CHECKLIST_VEICULO_BOOL_FIELDS:
        setattr(checklist, field, _bool_from_form(form_data.get(field), default=True))
    for field in CHECKLIST_VEICULO_TEXT_FIELDS:
        has_issue = any(
            _bool_from_form(form_data.get(bool_field), default=True) is False
            for bool_field in CHECKLIST_VEICULO_TEXT_GROUPS[field]
        )
        setattr(checklist, field, _clean_str(form_data.get(field)) if has_issue else None)

    checklist.assinatura_piloto = assinatura_piloto
    return checklist


def _save_drone_checklist(user, drone_id, baterias_por_drone, form_data, assinatura_piloto, nome_responsavel, actor_filter, week_bounds):
    checklist = (
        ChecklistSemanalDrone.query
        .filter(
            ChecklistSemanalDrone.drone_id == drone_id,
            actor_filter["drone"],
            ChecklistSemanalDrone.data_registro >= week_bounds["inicio_dt"],
            ChecklistSemanalDrone.data_registro < week_bounds["proxima_dt"],
        )
        .first()
    )
    if not checklist:
        drone = db.session.get(Drones, drone_id)
        checklist = ChecklistSemanalDrone(
            drone=drone,
            piloto_id=actor_filter["piloto_id"],
            equipe_id=drone.equipe_id or actor_filter["equipe_id"],
        )
        db.session.add(checklist)

    checklist.data_registro = agora_brasilia_naive()

    for field in CHECKLIST_DRONE_BOOL_FIELDS:
        if field == "tanque" and not _drone_has_tanque(checklist.drone):
            setattr(checklist, field, None)
        else:
            setattr(checklist, field, _bool_from_form(form_data.get(field), default=True))
    for field in CHECKLIST_DRONE_TEXT_FIELDS:
        if field in CHECKLIST_DRONE_TEXT_GROUPS:
            has_issue = any(
                _bool_from_form(form_data.get(bool_field), default=True) is False
                for bool_field in CHECKLIST_DRONE_TEXT_GROUPS[field]
            )
            setattr(checklist, field, _clean_str(form_data.get(field)) if has_issue else None)
        else:
            setattr(checklist, field, _clean_str(form_data.get(field)))

    default_baterias = baterias_por_drone.get(drone_id, 0)
    checklist.num_baterias = _to_int(form_data.get("num_baterias")) or int(default_baterias or 0)
    checklist.num_baterias_wb = _to_int(form_data.get("num_baterias_wb")) or 0
    checklist.assinatura_piloto = assinatura_piloto
    checklist.nome_responsavel = nome_responsavel
    checklist.assinatura_piloto_responsavel = assinatura_piloto


def sincronizar_pendencias_registro(checklist):
    """Atualiza os alertas da semana original depois de uma correcao administrativa."""
    inicio = checklist.data_registro.date()
    inicio -= timedelta(days=inicio.weekday())
    inicio_dt = datetime.combine(inicio, datetime.min.time())
    if checklist.piloto_id:
        actor_filter = {
            "veiculo": ChecklistSemanalVeiculo.piloto_id == checklist.piloto_id,
            "drone": ChecklistSemanalDrone.piloto_id == checklist.piloto_id,
        }
        nome = checklist.piloto.nome_piloto if checklist.piloto else "-"
    else:
        actor_filter = {
            "veiculo": ChecklistSemanalVeiculo.equipe_id == checklist.equipe_id,
            "drone": ChecklistSemanalDrone.equipe_id == checklist.equipe_id,
        }
        nome = checklist.equipe.nome_equipe if checklist.equipe else "-"
    pendencias, _ = _coletar_pendencias_checklists_semanais(
        actor_filter, inicio_dt, inicio_dt + timedelta(days=7),
    )
    _sincronizar_pendencias(SimpleNamespace(piloto_id=checklist.piloto_id), nome, pendencias, inicio)
    if isinstance(checklist, ChecklistSemanalVeiculo):
        sync_vehicle_checklist_alerts(checklist)


def _sincronizar_pendencias(user, piloto_nome, pendencias_semanais, semana_inicio):
    if getattr(user, "piloto_id", None):
        detalhe_link = url_for(
            "main.admin_checklist_semanal_detalhe",
            piloto_id=user.piloto_id,
            semana_inicio=semana_inicio.isoformat(),
        )
    else:
        detalhe_link = url_for("main.admin_checklists_semanais", q=piloto_nome)
    titulo = f"Pendencias no checklist semanal de {piloto_nome}"
    admin_ids = [
        row[0]
        for row in db.session.query(Usuario.id)
        .filter(Usuario.tipo_usuario.in_(("dev", "diretor", "admin")))
        .all()
    ]
    _sincronizar_notificacoes_pendencia_checklist(
        admin_ids=admin_ids,
        link=detalhe_link,
        titulo=titulo,
        mensagem=" | ".join(pendencias_semanais) if pendencias_semanais else None,
    )


def _sincronizar_notificacoes_pendencia_checklist(admin_ids, link, titulo, mensagem=None):
    if not admin_ids or not link:
        return

    existentes = {}
    for notificacao in (
        Notificacao.query
        .filter(
            Notificacao.usuario_id.in_(admin_ids),
            Notificacao.link == link,
            Notificacao.checklist_veiculo_id.is_(None),
        )
        .order_by(Notificacao.id.desc())
        .all()
    ):
        if notificacao.usuario_id not in existentes:
            existentes[notificacao.usuario_id] = notificacao

    agora = agora_brasilia_naive()
    if mensagem:
        for admin_id in admin_ids:
            notificacao = existentes.get(admin_id)
            if notificacao:
                notificacao.titulo = titulo
                notificacao.mensagem = mensagem
                notificacao.criada_em = agora
                notificacao.lida_em = None
                notificacao.apagada_em = None
            else:
                criar_notificacao(
                    usuario_id=admin_id,
                    titulo=titulo,
                    mensagem=mensagem,
                    link=link,
                    commit=False,
                )
        return

    for notificacao in existentes.values():
        if notificacao.apagada_em is None:
            notificacao.apagada_em = agora


def _coletar_pendencias_checklists_semanais(actor_filter, inicio_semana_dt, proxima_semana_dt):
    pendencias = []
    urgencias = []

    checklists_veiculo = (
        ChecklistSemanalVeiculo.query
        .options(joinedload(ChecklistSemanalVeiculo.veiculo))
        .filter(
            actor_filter["veiculo"],
            ChecklistSemanalVeiculo.data_registro >= inicio_semana_dt,
            ChecklistSemanalVeiculo.data_registro < proxima_semana_dt,
        )
        .order_by(ChecklistSemanalVeiculo.data_registro.desc())
        .all()
    )
    for checklist in checklists_veiculo:
        itens = itens_status_checklist(checklist, CHECKLIST_VEICULO_BOOL_LABELS, CAMPOS_URGENTES_VEICULO)
        comuns = [item["label"] for item in itens if not item["ok"] and not item["urgente"]]
        urgentes = [item["label"] for item in itens if item["urgente"]]
        identificacao = _identificacao_checklist_veiculo(checklist)
        if comuns:
            pendencias.append(f"Veiculo {identificacao}: {', '.join(comuns)}")
        if urgentes:
            urgencias.append(f"Veículo {identificacao}: {', '.join(urgentes)}")

    checklists_drone = (
        ChecklistSemanalDrone.query
        .options(joinedload(ChecklistSemanalDrone.drone))
        .filter(
            actor_filter["drone"],
            ChecklistSemanalDrone.data_registro >= inicio_semana_dt,
            ChecklistSemanalDrone.data_registro < proxima_semana_dt,
        )
        .order_by(ChecklistSemanalDrone.data_registro.desc())
        .all()
    )
    for checklist in checklists_drone:
        itens = itens_status_checklist(checklist, CHECKLIST_DRONE_BOOL_LABELS)
        defeitos = [item["label"] for item in itens if not item["ok"]]
        if defeitos:
            pendencias.append(f"Drone {_identificacao_checklist_drone(checklist)}: {', '.join(defeitos)}")

    return pendencias, urgencias


def itens_status_checklist(checklist, labels, campos_urgentes=()):
    itens = []
    for field, label in labels:
        if field == "tanque" and not _drone_has_tanque(checklist.drone):
            continue
        resposta = getattr(checklist, field)
        item = {
            "label": label,
            "ok": bool(resposta),
            "urgente": resposta is False and field in campos_urgentes,
        }
        if field in OPCOES_POR_CAMPO_VEICULO and resposta is not None:
            opcao_ok, opcao_falha = OPCOES_POR_CAMPO_VEICULO[field]
            item["resposta_label"] = opcao_ok if resposta else opcao_falha
        itens.append(item)
    return itens


def _identificacao_checklist_veiculo(checklist):
    veiculo = checklist.veiculo
    if veiculo and veiculo.placa:
        return veiculo.placa
    if veiculo and veiculo.modelo:
        return veiculo.modelo
    return f"ID {checklist.veiculo_id}"


def _identificacao_checklist_drone(checklist):
    drone = checklist.drone
    if drone and drone.renomacao:
        return drone.renomacao
    if drone and drone.modelo:
        return drone.modelo
    return f"ID {checklist.drone_id}"


def _piloto_vinculo_ativo(user):
    if not getattr(user, "piloto_id", None):
        return None

    return (
        apply_prefeitura_scope(EquipePiloto.query.join(Equipe, Equipe.id == EquipePiloto.equipe_id), user, Equipe.prefeitura_id)
        .options(joinedload(EquipePiloto.equipe))
        .filter(
            EquipePiloto.piloto_id == user.piloto_id,
            Equipe.ativa.is_(True),
        )
        .order_by(
            db.case((EquipePiloto.papel == "piloto", 0), else_=1),
            EquipePiloto.criado_em.desc(),
        )
        .first()
    )


def _is_equipe_oceano(user):
    return getattr(user, "tipo_usuario", None) == EQUIPE_OCEANO_USER_TYPE


def _parse_equipe_oceano_id(user):
    raw = (getattr(user, "codigo_setor", None) or "").strip()
    if not raw:
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def _equipe_operacional_ativa(user):
    if _is_equipe_oceano(user):
        equipe_id = _parse_equipe_oceano_id(user)
        if not equipe_id:
            return None
        query = Equipe.query.filter(Equipe.id == equipe_id, Equipe.ativa.is_(True))
        query = apply_prefeitura_scope(query, user, Equipe.prefeitura_id)
        return query.first()

    vinculo = _piloto_vinculo_ativo(user)
    if not vinculo or not vinculo.equipe_id:
        return None
    return vinculo.equipe


def _checklist_actor_filter(user, equipe):
    if _is_equipe_oceano(user):
        equipe_id = equipe.id if equipe else _parse_equipe_oceano_id(user)
        return {
            "piloto_id": None,
            "equipe_id": equipe_id,
            "veiculo": ChecklistSemanalVeiculo.equipe_id == equipe_id,
            "drone": ChecklistSemanalDrone.equipe_id == equipe_id,
        }
    if is_veiculos_supervisor(user):
        from app.modules.usuarios.service import garantir_piloto_para_supervisor
        garantir_piloto_para_supervisor(user)
        piloto_id = user.piloto_id
        return {
            "piloto_id": piloto_id,
            "equipe_id": None,
            "veiculo": ChecklistSemanalVeiculo.piloto_id == piloto_id,
            "drone": ChecklistSemanalDrone.piloto_id == piloto_id,
        }

    piloto_id = getattr(user, "piloto_id", None)
    return {
        "piloto_id": piloto_id,
        "equipe_id": None,
        "veiculo": ChecklistSemanalVeiculo.piloto_id == piloto_id,
        "drone": ChecklistSemanalDrone.piloto_id == piloto_id,
    }


def _piloto_nome(user):
    if _is_equipe_oceano(user):
        equipe = _equipe_operacional_ativa(user)
        if equipe:
            return equipe.nome_equipe

    if getattr(user, "piloto", None) and user.piloto:
        return user.piloto.nome_piloto
    return getattr(user, "nome_uvis", "") or ""


def _serialize_checklist_veiculo(checklist):
    data = {}
    for field in CHECKLIST_VEICULO_BOOL_FIELDS + CHECKLIST_VEICULO_TEXT_FIELDS:
        data[field] = getattr(checklist, field)
    data["km_leitura"] = checklist.km_leitura
    data["assinatura_piloto"] = checklist.assinatura_piloto or ""
    return data


def _serialize_checklist_drone(checklist):
    data = {}
    for field in CHECKLIST_DRONE_BOOL_FIELDS + CHECKLIST_DRONE_TEXT_FIELDS:
        data[field] = getattr(checklist, field)
    data["num_baterias"] = checklist.num_baterias
    data["num_baterias_wb"] = checklist.num_baterias_wb
    data["assinatura_piloto"] = checklist.assinatura_piloto or ""
    data["nome_responsavel"] = checklist.nome_responsavel or ""
    data["assinatura_piloto_responsavel"] = checklist.assinatura_piloto_responsavel or ""
    return data


def _bool_from_form(value, default=True):
    value = _clean(value)
    if value is None:
        return default
    return str(value).strip().lower() in {"1", "true", "on", "sim", "ok", "bom"}


def _clean(value):
    if value is None:
        return None
    value = str(value).strip()
    return value if value != "" else None


def _clean_str(value):
    if value is None:
        return ""
    return str(value).strip()


def _to_int(value):
    value = _clean(value)
    if value is None:
        return None
    try:
        return int(float(value))
    except Exception:
        return None


def _week_bounds():
    hoje = agora_brasilia_naive().date()
    inicio = hoje - timedelta(days=hoje.weekday())
    fim = inicio + timedelta(days=6)
    inicio_dt = datetime.combine(inicio, datetime.min.time())
    proxima_dt = inicio_dt + timedelta(days=7)
    return {
        "inicio": inicio,
        "fim": fim,
        "inicio_dt": inicio_dt,
        "proxima_dt": proxima_dt,
    }
