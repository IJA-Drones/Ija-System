from app.modules.gestao_ti.permissions import route_access
from app.modules.gestao_ti.permissions import capability
import json
import os
from datetime import datetime
from math import ceil

from sqlalchemy import and_, extract, func, or_
from sqlalchemy.orm import aliased, joinedload

from app.shared.pdf_watermark import query_prefeitura_ids, solicitacao_prefeitura_expr, solicitacao_prefeitura_id
from app.extensions import db
from app.models import DjiFlightKmlRoute, Equipe, OrdemServico, Solicitacao, Usuario
from app.shared.access import (
    ADMIN_PANEL_VIEW_TYPES,
    apply_prefeitura_scope,
    apply_regiao_scope,
    apply_solicitacao_prefeitura_scope,
    apply_solicitacao_regiao_scope,
    is_regional_user,
    normalize_regiao,
)
from app.shared.query_filters import (
    aplicar_filtros_base,
    get_multi_int_values,
    get_multi_values,
    id_search_clause,
    larva_answer_clause,
    multi_value_to_query,
    normalize_larva_filter,
    query_args_without_page,
)


RELATORIOS_MENU_TYPES = ADMIN_PANEL_VIEW_TYPES
RELATORIOS_COLETA_IMAGENS_TYPES = RELATORIOS_MENU_TYPES | {"uvis"}
RELATORIO_OS_PLACEHOLDER_VALUES = ("", "SELECIONE", "SELECIONE...")
STATUS_OS_CONCLUIDAS = ("CONCLUIDO", "CONCLUÍDO")
COLETA_IMAGENS_MONTH_NAMES = {
    1: "Janeiro",
    2: "Fevereiro",
    3: "Marco",
    4: "Abril",
    5: "Maio",
    6: "Junho",
    7: "Julho",
    8: "Agosto",
    9: "Setembro",
    10: "Outubro",
    11: "Novembro",
    12: "Dezembro",
}
RETORNOS_AUTOMATICOS_MONTH_NAMES = COLETA_IMAGENS_MONTH_NAMES


def _parse_relatorio_os_date_filter(args, name):
    value = (args.get(name) or "").strip()
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError:
        return None


def _parse_optional_int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _resolve_relatorio_regiao_filter(user, args):
    if getattr(user, "tipo_usuario", None) == "uvis" or is_regional_user(user):
        return (getattr(user, "regiao", None) or "").strip()
    return (args.get("regiao") or "").strip()


def build_relatorio_regioes_disponiveis(user):
    user_type = getattr(user, "tipo_usuario", None)
    if user_type == "uvis":
        regiao = (getattr(user, "regiao", None) or "").strip()
        return [regiao] if regiao else []

    query = (
        db.session.query(Usuario.regiao)
        .filter(
            Usuario.tipo_usuario == "uvis",
            Usuario.regiao.isnot(None),
            Usuario.regiao != "",
        )
    )
    query = apply_prefeitura_scope(query, user, Usuario.prefeitura_id)
    query = apply_regiao_scope(query, user, Usuario.regiao)
    return [regiao for (regiao,) in query.distinct().order_by(Usuario.regiao.asc()).all() if regiao]


def build_relatorio_equipes_disponiveis(user, regiao: str | None = None):
    query = Equipe.query.filter(Equipe.ativa.is_(True))
    query = apply_prefeitura_scope(query, user, Equipe.prefeitura_id)
    query = apply_regiao_scope(query, user, Equipe.regiao)
    if regiao and not is_regional_user(user):
        query = query.filter(func.upper(func.coalesce(Equipe.regiao, "")) == normalize_regiao(regiao))
    return query.order_by(Equipe.regiao.asc(), Equipe.nome_equipe.asc()).all()


def _apply_requested_regiao_filter(query, regiao):
    if not regiao:
        return query
    return query.filter(
        Solicitacao.usuario.has(
            func.upper(func.coalesce(Usuario.regiao, "")) == normalize_regiao(regiao)
        )
    )


def _apply_requested_equipe_filter(query, equipe_id):
    if not equipe_id:
        return query
    return query.filter(
        or_(
            Solicitacao.equipe_id == equipe_id,
            Solicitacao.ordem_servico.has(OrdemServico.equipe_id == equipe_id),
        )
    )


def _resolve_relatorio_solicitacoes_filters(user, args):
    mes = args.get("mes", datetime.now().month, type=int)
    ano = args.get("ano", datetime.now().year, type=int)
    uvis_ids = [user.id] if getattr(user, "tipo_usuario", None) == "uvis" else get_multi_int_values(args, "uvis_id")
    foco_values = get_multi_values(args, "foco")
    regiao = _resolve_relatorio_regiao_filter(user, args)
    equipe_id = _parse_optional_int(args.get("equipe_id"))
    return {
        "mes": mes,
        "ano": ano,
        "filtro_data": f"{ano}-{mes:02d}",
        "uvis_id": uvis_ids[0] if uvis_ids else None,
        "uvis_ids": uvis_ids,
        "foco": foco_values[0] if foco_values else "",
        "foco_values": foco_values,
        "regiao": regiao,
        "equipe_id": equipe_id,
    }


def _apply_relatorio_solicitacoes_filters(query, user, filtros, *, include_month=True):
    query = apply_solicitacao_prefeitura_scope(query, user)
    query = apply_solicitacao_regiao_scope(query, user)

    if include_month:
        query = aplicar_filtros_base(query, filtros["filtro_data"], filtros["uvis_ids"])
    elif filtros["uvis_ids"]:
        query = query.filter(Solicitacao.usuario_id.in_(filtros["uvis_ids"]))

    if filtros["foco_values"]:
        query = query.filter(Solicitacao.foco.in_(filtros["foco_values"]))
    query = _apply_requested_regiao_filter(query, filtros["regiao"])
    query = _apply_requested_equipe_filter(query, filtros["equipe_id"])
    return query


def _relatorio_os_data_expr():
    return func.coalesce(
        OrdemServico.data_aplicacao,
        func.date(OrdemServico.respondido_em),
        Solicitacao.data_agendamento,
    )


def _resolve_relatorio_os_filters(user, args):
    if getattr(user, "tipo_usuario", None) == "uvis":
        uvis_ids = [user.id]
    else:
        uvis_ids = get_multi_int_values(args, "uvis_id")
    foco_values = get_multi_values(args, "foco")

    return {
        "mes": args.get("mes", datetime.now().month, type=int),
        "ano": args.get("ano", datetime.now().year, type=int),
        "uvis_id": uvis_ids[0] if uvis_ids else None,
        "uvis_ids": uvis_ids,
        "regiao": _resolve_relatorio_regiao_filter(user, args),
        "equipe_id": _parse_optional_int(args.get("equipe_id")),
        "status": (args.get("status") or "").strip(),
        "tipo_visita": (args.get("tipo_visita") or "").strip(),
        "tipo_imovel": (args.get("tipo_imovel") or "").strip(),
        "tipo_operacao": ((args.get("tipo_operacao") or args.get("operacao") or "").strip()),
        "foco": foco_values[0] if foco_values else "",
        "foco_values": foco_values,
        "protocolo": (args.get("protocolo") or "").strip(),
        "data_ini": _parse_relatorio_os_date_filter(args, "data_ini"),
        "data_fim": _parse_relatorio_os_date_filter(args, "data_fim"),
    }


def _apply_relatorio_os_filters(query, filtros, *, monthly=False):
    data_ref = _relatorio_os_data_expr()
    status = filtros["status"]
    if status:
        if status in STATUS_OS_CONCLUIDAS:
            query = query.filter(Solicitacao.status.in_(STATUS_OS_CONCLUIDAS))
        else:
            query = query.filter(Solicitacao.status == status)

    if filtros["tipo_visita"]:
        query = query.filter(Solicitacao.tipo_visita == filtros["tipo_visita"])

    if filtros["tipo_imovel"]:
        query = query.filter(Solicitacao.tipo_imovel == filtros["tipo_imovel"])

    if filtros["tipo_operacao"]:
        query = query.filter(Solicitacao.tipo_operacao == filtros["tipo_operacao"])

    if filtros["regiao"]:
        query = query.filter(func.upper(func.coalesce(Usuario.regiao, "")) == normalize_regiao(filtros["regiao"]))

    if filtros["equipe_id"]:
        query = query.filter(
            or_(
                OrdemServico.equipe_id == filtros["equipe_id"],
                Solicitacao.equipe_id == filtros["equipe_id"],
            )
        )

    if filtros["foco_values"]:
        query = query.filter(Solicitacao.foco.in_(filtros["foco_values"]))

    if filtros["protocolo"]:
        like = f"%{filtros['protocolo']}%"
        query = query.filter(
            or_(
                id_search_clause(Solicitacao.id, filtros["protocolo"], prefixes=("id", "os")),
                func.coalesce(Solicitacao.protocolo, "").ilike(like),
            )
        )

    if filtros["data_ini"]:
        query = query.filter(data_ref >= filtros["data_ini"])

    if filtros["data_fim"]:
        query = query.filter(data_ref <= filtros["data_fim"])

    if monthly:
        return query

    if not filtros["data_ini"] and not filtros["data_fim"]:
        query = query.filter(
            or_(
                and_(
                    OrdemServico.respondido_em.isnot(None),
                    extract("year", OrdemServico.respondido_em) == filtros["ano"],
                    extract("month", OrdemServico.respondido_em) == filtros["mes"],
                ),
                and_(
                    OrdemServico.respondido_em.is_(None),
                    OrdemServico.data_aplicacao.isnot(None),
                    extract("year", OrdemServico.data_aplicacao) == filtros["ano"],
                    extract("month", OrdemServico.data_aplicacao) == filtros["mes"],
                ),
            )
        )

    return query


def _is_relatorio_os_informed_value(value):
    return (value or "").strip().upper() not in RELATORIO_OS_PLACEHOLDER_VALUES


def _agrupar_os_por_valores_informados(base_query, campo):
    rows = (
        base_query
        .with_entities(campo, func.count(OrdemServico.id))
        .filter(func.upper(func.trim(func.coalesce(campo, ""))).notin_(RELATORIO_OS_PLACEHOLDER_VALUES))
        .group_by(campo)
        .order_by(func.count(OrdemServico.id).desc())
        .all()
    )
    return [(valor, total) for valor, total in rows if _is_relatorio_os_informed_value(valor)]


@capability(['prefeitura.relatorios.consultar'])
def can_access_relatorios_menu(user) -> bool:
    return getattr(user, "tipo_usuario", None) in RELATORIOS_MENU_TYPES


@capability(['prefeitura.relatorios.consultar'])
def can_access_relatorio_coleta_imagens(user) -> bool:
    return getattr(user, "tipo_usuario", None) in RELATORIOS_COLETA_IMAGENS_TYPES


def registrar_visualizacao_coleta_imagens(user, os_id):
    if getattr(user, "tipo_usuario", None) != "uvis":
        raise PermissionError("Apenas usuarios UVIS podem registrar o OK de visualizacao.")

    ordem = (
        apply_solicitacao_prefeitura_scope(
            db.session.query(OrdemServico).join(Solicitacao, Solicitacao.id == OrdemServico.solicitacao_id), user
        )
        .filter(
            Solicitacao.id == os_id,
            Solicitacao.usuario_id == user.id,
        )
        .first()
    )
    if not ordem:
        raise ValueError("OS nao encontrada para esta UVIS.")

    if not ordem.uvis_visualizado:
        ordem.uvis_visualizado = True
        ordem.uvis_visualizado_em = datetime.now()
        ordem.uvis_visualizado_por_id = user.id
        db.session.commit()

    return ordem


class SimplePagination:
    def __init__(self, items, page, per_page, total=None, already_sliced=False):
        self.total = len(items) if total is None else int(total or 0)
        self.per_page = per_page
        self.pages = max(1, ceil(self.total / per_page)) if self.total else 1
        self.page = max(1, min(page, self.pages))
        self.has_prev = self.page > 1
        self.has_next = self.page < self.pages
        self.prev_num = self.page - 1
        self.next_num = self.page + 1
        if already_sliced:
            self.items = items
        else:
            start = (self.page - 1) * self.per_page
            end = start + self.per_page
            self.items = items[start:end]

    def iter_pages(self, left_edge=2, left_current=2, right_current=4, right_edge=2):
        last = 0
        for num in range(1, self.pages + 1):
            if (
                num <= left_edge
                or (self.page - left_current - 1 < num < self.page + right_current)
                or num > self.pages - right_edge
            ):
                if last + 1 != num:
                    yield None
                yield num
                last = num


def build_uvis_disponiveis(user, regiao: str | None = None):
    from app.shared.municipality_visibility import visible_prefeitura_links
    user_type = getattr(user, "tipo_usuario", None)
    if not route_access(user, user_type in RELATORIOS_COLETA_IMAGENS_TYPES):
        return []

    query = db.session.query(Usuario.id, Usuario.nome_uvis).filter(Usuario.tipo_usuario == "uvis")
    query = visible_prefeitura_links(query, Usuario.prefeitura_id)
    query = apply_prefeitura_scope(query, user, Usuario.prefeitura_id)
    if user_type == "uvis":
        query = query.filter(Usuario.id == user.id)
    else:
        query = apply_regiao_scope(query, user, Usuario.regiao)
    if regiao and user_type != "uvis":
        query = query.filter(func.upper(func.coalesce(Usuario.regiao, "")) == normalize_regiao(regiao))
    return query.order_by(Usuario.nome_uvis).all()


def build_regioes_disponiveis(user):
    user_type = getattr(user, "tipo_usuario", None)
    if not route_access(user, user_type in RELATORIOS_COLETA_IMAGENS_TYPES):
        return []
    if user_type == "uvis":
        regiao = (getattr(user, "regiao", None) or "").strip()
        return [regiao] if regiao else []

    query = (
        db.session.query(Usuario.regiao)
        .filter(
            Usuario.tipo_usuario == "uvis",
            Usuario.regiao.isnot(None),
            Usuario.regiao != "",
        )
    )
    query = apply_prefeitura_scope(query, user, Usuario.prefeitura_id)
    query = apply_regiao_scope(query, user, Usuario.regiao)
    return [value for (value,) in query.distinct().order_by(Usuario.regiao.asc()).all() if value]


def _parse_media_list(value):
    if not value:
        return []
    if isinstance(value, list):
        return [str(item).replace("\\", "/") for item in value if item]
    try:
        parsed = json.loads(value)
    except Exception:
        return []
    if not isinstance(parsed, list):
        return []
    return [str(item).replace("\\", "/") for item in parsed if item]


def _format_endereco(solicitacao):
    if not solicitacao:
        return "-"
    return (
        f"{solicitacao.logradouro or ''}, {solicitacao.numero or 'S/N'} - "
        f"{solicitacao.bairro or ''} - {solicitacao.cidade or ''}/{solicitacao.uf or ''}"
    ).strip(" -")


def _format_data_coleta(ordem, solicitacao):
    if ordem and ordem.data_aplicacao:
        return ordem.data_aplicacao.strftime("%d/%m/%Y")
    if ordem and ordem.respondido_em:
        return ordem.respondido_em.strftime("%d/%m/%Y")
    if solicitacao and solicitacao.data_agendamento:
        return solicitacao.data_agendamento.strftime("%d/%m/%Y")
    return "-"


def _coleta_period_exprs():
    ano_ref = func.coalesce(
        extract("year", OrdemServico.data_aplicacao),
        extract("year", OrdemServico.respondido_em),
        extract("year", Solicitacao.data_agendamento),
    )
    mes_ref = func.coalesce(
        extract("month", OrdemServico.data_aplicacao),
        extract("month", OrdemServico.respondido_em),
        extract("month", Solicitacao.data_agendamento),
    )
    return ano_ref, mes_ref


def _parse_coleta_date_filter(args, name):
    value = (args.get(name) or "").strip()
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError:
        return None


def _coleta_data_expr():
    return func.coalesce(
        OrdemServico.data_aplicacao,
        func.date(OrdemServico.respondido_em),
        Solicitacao.data_agendamento,
    )


def _format_coleta_date(value):
    return value.strftime("%d/%m/%Y") if value else ""


def _format_coleta_periodo_label(mes=None, ano=None, data_inicio=None, data_fim=None):
    if data_inicio and data_fim:
        return f"{_format_coleta_date(data_inicio)} a {_format_coleta_date(data_fim)}"
    if data_inicio:
        return f"A partir de {_format_coleta_date(data_inicio)}"
    if data_fim:
        return f"Ate {_format_coleta_date(data_fim)}"

    nome_mes = COLETA_IMAGENS_MONTH_NAMES.get(int(mes)) if mes else None
    if nome_mes and ano:
        return f"{nome_mes} de {ano}"
    if ano:
        return f"Ano {ano}"
    if nome_mes:
        return nome_mes
    return "Todos os periodos"


def _serialize_coleta_imagem_row(ordem, solicitacao, usuario):
    outras_imagens = _parse_media_list(getattr(ordem, "outras_imagens", None))
    regiao_nome = (
        getattr(usuario, "regiao", None)
        or getattr(getattr(solicitacao, "equipe", None), "regiao", None)
        or "Nao informado"
    )
    latitude = solicitacao.latitude if solicitacao and solicitacao.latitude is not None else "-"
    longitude = solicitacao.longitude if solicitacao and solicitacao.longitude is not None else "-"

    return {
        "solicitacao_id": solicitacao.id if solicitacao else None,
        "prefeitura_id": solicitacao_prefeitura_id(solicitacao),
        "ordem_id": ordem.id if ordem else None,
        "uvis_nome": (usuario.nome_uvis if usuario else "") or "Nao informado",
        "regiao_nome": regiao_nome,
        "foco": (solicitacao.foco if solicitacao else "") or "Nao informado",
        "endereco": _format_endereco(solicitacao),
        "cep": (solicitacao.cep if solicitacao else "") or "-",
        "coordenadas": f"{latitude}, {longitude}",
        "data_coleta_label": _format_data_coleta(ordem, solicitacao),
        "imagem_principal_path": getattr(ordem, "imagem_principal", None),
        "outras_imagens_paths": outras_imagens,
        "outras_imagens_count": len(outras_imagens),
        "video_path": getattr(ordem, "video", None),
        "tem_video": bool(getattr(ordem, "video", None)),
        "uvis_visualizado": bool(getattr(ordem, "uvis_visualizado", False)),
        "uvis_visualizado_em": getattr(ordem, "uvis_visualizado_em", None),
        "uvis_visualizado_por_nome": (
            getattr(getattr(ordem, "uvis_visualizado_por", None), "nome_uvis", None)
            or getattr(getattr(ordem, "uvis_visualizado_por", None), "login", None)
            or ""
        ),
        "total_midias": 1 + len(outras_imagens) + (1 if getattr(ordem, "video", None) else 0),
        "quantidade_imagens_registradas": getattr(ordem, "quantidade_imagens_registradas", None),
        "quantidade_videos_registradas": getattr(ordem, "quantidade_videos_registradas", None),
    }


def _resolve_coleta_imagens_filters(user, args):
    user_type = getattr(user, "tipo_usuario", None)
    foco_values = get_multi_values(args, "foco")
    filters = {
        "mes": args.get("mes", type=int),
        "ano": args.get("ano", type=int),
        "os_id": args.get("os_id", type=int),
        "data_inicio": _parse_coleta_date_filter(args, "data_inicio"),
        "data_fim": _parse_coleta_date_filter(args, "data_fim"),
        "busca": (args.get("busca") or "").strip(),
        "foco": foco_values[0] if foco_values else "",
        "foco_values": foco_values,
        "larva_visualizada": normalize_larva_filter(args.get("larva_visualizada"), strict=False),
        "midia": (args.get("midia") or "").strip(),
        "ok_uvis": (args.get("ok_uvis") or "").strip(),
        "ordenar": (args.get("ordenar") or "uvis_data").strip(),
        "equipe_id": _parse_optional_int(args.get("equipe_id")),
    }
    if filters["midia"] not in {"com_video", "sem_video", "com_complementares", "sem_complementares"}:
        filters["midia"] = ""
    if filters["ok_uvis"] not in {"ok", "pendente"}:
        filters["ok_uvis"] = ""
    if filters["ordenar"] not in {"uvis_data", "data_desc", "data_asc", "os_desc", "os_asc"}:
        filters["ordenar"] = "uvis_data"
    if filters["data_inicio"] or filters["data_fim"]:
        filters["mes"] = None
        filters["ano"] = None

    if user_type == "uvis":
        filters["regiao"] = (getattr(user, "regiao", None) or "").strip()
        filters["uvis_id"] = user.id
        filters["uvis_ids"] = [user.id]
        return filters
    if is_regional_user(user):
        filters["regiao"] = (getattr(user, "regiao", None) or "").strip()
        filters["uvis_ids"] = get_multi_int_values(args, "uvis_id")
        filters["uvis_id"] = filters["uvis_ids"][0] if filters["uvis_ids"] else None
        return filters

    filters["regiao"] = (args.get("regiao") or "").strip()
    filters["uvis_ids"] = get_multi_int_values(args, "uvis_id")
    filters["uvis_id"] = filters["uvis_ids"][0] if filters["uvis_ids"] else None
    return filters


def _build_coleta_imagens_query(
    user,
    *,
    regiao="",
    uvis_id=None,
    uvis_ids=None,
    mes=None,
    ano=None,
    os_id=None,
    data_inicio=None,
    data_fim=None,
    busca="",
    foco="",
    foco_values=None,
    larva_visualizada=None,
    midia="",
    ok_uvis="",
    equipe_id=None,
):
    query = (
        db.session.query(OrdemServico, Solicitacao, Usuario)
        .join(Solicitacao, Solicitacao.id == OrdemServico.solicitacao_id)
        .join(Usuario, Usuario.id == Solicitacao.usuario_id)
        .filter(func.length(func.trim(func.coalesce(OrdemServico.imagem_principal, ""))) > 0)
    )
    query = apply_solicitacao_prefeitura_scope(query, user)
    query = apply_regiao_scope(query, user, Usuario.regiao)

    if regiao:
        query = query.filter(func.upper(func.coalesce(Usuario.regiao, "")) == normalize_regiao(regiao))
    uvis_ids = list(uvis_ids or ([] if uvis_id in (None, "") else [uvis_id]))
    if uvis_ids:
        query = query.filter(Solicitacao.usuario_id.in_(uvis_ids))
    if ano or mes:
        ano_ref, mes_ref = _coleta_period_exprs()
        if ano:
            query = query.filter(ano_ref == ano)
        if mes:
            query = query.filter(mes_ref == mes)
    if os_id:
        query = query.filter(Solicitacao.id == os_id)
    if data_inicio or data_fim:
        data_ref = _coleta_data_expr()
        if data_inicio:
            query = query.filter(data_ref >= data_inicio)
        if data_fim:
            query = query.filter(data_ref <= data_fim)
    foco_values = list(foco_values or ([] if not foco else [foco]))
    if foco_values:
        query = query.filter(Solicitacao.foco.in_(foco_values))
    if larva_visualizada:
        query = query.filter(larva_answer_clause(OrdemServico.larva_visualizada, larva_visualizada))
    if equipe_id:
        query = query.filter(
            or_(
                OrdemServico.equipe_id == equipe_id,
                Solicitacao.equipe_id == equipe_id,
            )
        )
    if busca:
        like = f"%{busca}%"
        query = query.filter(or_(
            db.cast(Solicitacao.id, db.String).ilike(like),
            func.coalesce(OrdemServico.identificador_os, "").ilike(like),
            func.coalesce(Solicitacao.protocolo, "").ilike(like),
            func.coalesce(Usuario.nome_uvis, "").ilike(like),
            func.coalesce(Usuario.regiao, "").ilike(like),
            func.coalesce(Solicitacao.foco, "").ilike(like),
            func.coalesce(Solicitacao.cep, "").ilike(like),
            func.coalesce(Solicitacao.logradouro, "").ilike(like),
            func.coalesce(Solicitacao.numero, "").ilike(like),
            func.coalesce(Solicitacao.bairro, "").ilike(like),
            func.coalesce(Solicitacao.cidade, "").ilike(like),
        ))
    if midia == "com_video":
        query = query.filter(func.length(func.trim(func.coalesce(OrdemServico.video, ""))) > 0)
    elif midia == "sem_video":
        query = query.filter(func.length(func.trim(func.coalesce(OrdemServico.video, ""))) == 0)
    elif midia == "com_complementares":
        query = query.filter(func.length(func.trim(func.coalesce(OrdemServico.outras_imagens, ""))) > 2)
    elif midia == "sem_complementares":
        query = query.filter(func.length(func.trim(func.coalesce(OrdemServico.outras_imagens, ""))) <= 2)
    if ok_uvis == "ok":
        query = query.filter(OrdemServico.uvis_visualizado.is_(True))
    elif ok_uvis == "pendente":
        query = query.filter(OrdemServico.uvis_visualizado.is_(False))

    return query


def _coleta_imagens_order_by(ordenar):
    data_ref = _coleta_data_expr()
    if ordenar == "data_desc":
        return [data_ref.desc(), OrdemServico.id.desc()]
    if ordenar == "data_asc":
        return [data_ref.asc(), OrdemServico.id.asc()]
    if ordenar == "os_desc":
        return [Solicitacao.id.desc()]
    if ordenar == "os_asc":
        return [Solicitacao.id.asc()]
    return [
        Usuario.nome_uvis.asc(),
        OrdemServico.data_aplicacao.desc(),
        OrdemServico.respondido_em.desc(),
        OrdemServico.id.desc(),
    ]


def _agrupar_por(base_query, campo):
    resultados = (
        base_query
        .with_entities(campo, db.func.count(Solicitacao.id))
        .group_by(campo)
        .order_by(db.func.count(Solicitacao.id).desc())
        .all()
    )
    return [(valor or "Nao informado", total) for valor, total in resultados]


def build_relatorios_solicitacoes_context(user, args):
    filtros = _resolve_relatorio_solicitacoes_filters(user, args)
    uvis_disponiveis = build_uvis_disponiveis(user, filtros["regiao"])
    regioes_disponiveis = build_relatorio_regioes_disponiveis(user)
    equipes_disponiveis = build_relatorio_equipes_disponiveis(user, filtros["regiao"])

    mes_atual = filtros["mes"]
    ano_atual = filtros["ano"]

    base_query = _apply_relatorio_solicitacoes_filters(db.session.query(Solicitacao), user, filtros)
    print("SQL EXECUTADO:", str(base_query.statement.compile(dialect=db.engine.dialect)))

    status_counts = {
        status: total
        for status, total in (
            base_query
            .with_entities(Solicitacao.status, db.func.count(Solicitacao.id))
            .group_by(Solicitacao.status)
            .all()
        )
    }

    dados_regiao = [
        (regiao or "Nao informado", total)
        for regiao, total in (
            base_query.join(Usuario)
            .with_entities(Usuario.regiao, db.func.count(Solicitacao.id))
            .group_by(Usuario.regiao)
            .order_by(db.func.count(Solicitacao.id).desc())
            .all()
        )
    ]

    dados_unidade = [
        (uvis or "Nao informado", total)
        for uvis, total in (
            base_query.join(Usuario)
            .filter(Usuario.tipo_usuario == "uvis")
            .with_entities(Usuario.nome_uvis, db.func.count(Solicitacao.id))
            .group_by(Usuario.nome_uvis)
            .order_by(db.func.count(Solicitacao.id).desc())
            .all()
        )
    ]

    dados_mensais = [
        (f"{int(ano_h):04d}-{int(mes_h):02d}", total)
        for ano_h, mes_h, total in (
            _apply_relatorio_solicitacoes_filters(
                db.session.query(
                    extract("year", Solicitacao.data_agendamento),
                    extract("month", Solicitacao.data_agendamento),
                    func.count(Solicitacao.id),
                )
                .filter(Solicitacao.data_agendamento.isnot(None)),
                user,
                filtros,
                include_month=False,
            )
            .group_by(extract("year", Solicitacao.data_agendamento), extract("month", Solicitacao.data_agendamento))
            .order_by(extract("year", Solicitacao.data_agendamento), extract("month", Solicitacao.data_agendamento))
            .all()
        )
    ]

    anos_disponiveis = sorted({mes.split("-")[0] for mes, _ in dados_mensais}, reverse=True) if dados_mensais else [ano_atual]

    print(f"DEBUG FILTRO: Mes selecionado: {mes_atual} | String gerada: {filtros['filtro_data']}")

    total_concluidas = sum(
        total for status, total in status_counts.items()
        if "CONCLU" in (status or "").upper()
    )
    total_canceladas = status_counts.get("CANCELADO", 0)

    return {
        "total_solicitacoes": sum(status_counts.values()),
        "total_aprovadas": status_counts.get("APROVADO", 0),
        "total_aprovadas_com_recomendacoes": status_counts.get("APROVADO COM RECOMENDAÇÕES", 0),
        "total_concluidas": total_concluidas,
        "total_canceladas": total_canceladas,
        "total_recusadas": status_counts.get("NEGADO", 0),
        "total_analise": status_counts.get("EM ANÁLISE", 0),
        "total_pendentes": status_counts.get("PENDENTE", 0),
        "dados_regiao": dados_regiao,
        "dados_status": _agrupar_por(base_query, Solicitacao.status),
        "dados_foco": _agrupar_por(base_query, Solicitacao.foco),
        "dados_tipo_operacao": _agrupar_por(base_query, Solicitacao.tipo_operacao),
        "dados_tipo_visita": _agrupar_por(base_query, Solicitacao.tipo_visita),
        "dados_tipo_imovel": _agrupar_por(base_query, Solicitacao.tipo_imovel),
        "dados_altura_voo": _agrupar_por(base_query, Solicitacao.altura_voo),
        "dados_unidade": dados_unidade,
        "dados_mensais": dados_mensais,
        "mes_selecionado": mes_atual,
        "ano_selecionado": ano_atual,
        "anos_disponiveis": anos_disponiveis,
        "uvis_id_selecionado": filtros["uvis_id"],
        "uvis_ids_selecionados": filtros["uvis_ids"],
        "uvis_disponiveis": uvis_disponiveis,
        "regioes_disponiveis": regioes_disponiveis,
        "equipes_disponiveis": equipes_disponiveis,
        "regiao_selecionada": filtros["regiao"],
        "equipe_id_selecionado": filtros["equipe_id"],
        "pode_filtrar_regiao": not (getattr(user, "tipo_usuario", None) == "uvis" or is_regional_user(user)),
        "foco_selecionado": filtros["foco"],
        "foco_values_selecionados": filtros["foco_values"],
        "filtros_exportacao": {
            "mes": mes_atual,
            "ano": ano_atual,
            "uvis_id": multi_value_to_query(filtros["uvis_ids"]),
            "regiao": filtros["regiao"],
            "equipe_id": filtros["equipe_id"] or "",
            "foco": multi_value_to_query(filtros["foco_values"]),
        },
        "filtros": {**filtros, "total": sum(status_counts.values())},
    }


def build_relatorios_os_context(user, args):
    filtros = _resolve_relatorio_os_filters(user, args)
    uvis_disponiveis = build_uvis_disponiveis(user, filtros["regiao"])
    regioes_disponiveis = build_relatorio_regioes_disponiveis(user)
    equipes_disponiveis = build_relatorio_equipes_disponiveis(user, filtros["regiao"])

    base_query = (
        db.session.query(OrdemServico)
        .join(Solicitacao, Solicitacao.id == OrdemServico.solicitacao_id)
        .join(Usuario, Usuario.id == Solicitacao.usuario_id)
    )
    base_query = apply_solicitacao_prefeitura_scope(base_query, user)
    base_query = apply_regiao_scope(base_query, user, Usuario.regiao)
    if filtros["uvis_ids"]:
        base_query = base_query.filter(Solicitacao.usuario_id.in_(filtros["uvis_ids"]))
    base_query = _apply_relatorio_os_filters(base_query, filtros)

    def agrupar_por(campo):
        return [
            (valor or "Nao informado", total)
            for valor, total in (
                base_query
                .with_entities(campo, func.count(OrdemServico.id))
                .group_by(campo)
                .order_by(func.count(OrdemServico.id).desc())
                .all()
            )
        ]

    dados_mensais = []
    mensal_query = (
        db.session.query(
            func.coalesce(
                extract("year", OrdemServico.respondido_em),
                extract("year", OrdemServico.data_aplicacao),
            ).label("ano_ref"),
            func.coalesce(
                extract("month", OrdemServico.respondido_em),
                extract("month", OrdemServico.data_aplicacao),
            ).label("mes_ref"),
            func.count(OrdemServico.id),
        )
        .join(Solicitacao, Solicitacao.id == OrdemServico.solicitacao_id)
        .join(Usuario, Usuario.id == Solicitacao.usuario_id)
    )
    mensal_query = apply_solicitacao_prefeitura_scope(mensal_query, user)
    mensal_query = apply_regiao_scope(mensal_query, user, Usuario.regiao)

    if filtros["uvis_ids"]:
        mensal_query = mensal_query.filter(Solicitacao.usuario_id.in_(filtros["uvis_ids"]))
    mensal_query = _apply_relatorio_os_filters(mensal_query, filtros, monthly=True)

    for ano_h, mes_h, total in (
        mensal_query
        .filter(
            or_(
                OrdemServico.respondido_em.isnot(None),
                OrdemServico.data_aplicacao.isnot(None),
            )
        )
        .group_by("ano_ref", "mes_ref")
        .order_by("ano_ref", "mes_ref")
        .all()
    ):
        if ano_h and mes_h:
            dados_mensais.append((f"{int(ano_h):04d}-{int(mes_h):02d}", total))

    anos_disponiveis = sorted({mes.split("-")[0] for mes, _ in dados_mensais}, reverse=True) if dados_mensais else [filtros["ano"]]

    return {
        "total_os": base_query.count(),
        "total_concluidas": base_query.filter(Solicitacao.status.in_(STATUS_OS_CONCLUIDAS)).count(),
        "total_larva_sim": base_query.filter(func.upper(func.coalesce(OrdemServico.larva_visualizada, "")) == "SIM").count(),
        "total_tratamento_adicional": base_query.filter(func.upper(func.coalesce(OrdemServico.tratamento_adicional_realizado, "")) == "SIM").count(),
        "total_nao_realizadas": base_query.filter(func.length(func.trim(func.coalesce(OrdemServico.motivo_nao_realizacao, ""))) > 0).count(),
        "total_com_kml": base_query.filter(OrdemServico.dji_kml_route_id.isnot(None)).count(),
        "dados_situacao_aplicacao": agrupar_por(OrdemServico.situacao_aplicacao),
        "dados_tipo_aplicacao": _agrupar_os_por_valores_informados(base_query, OrdemServico.tipo_aplicacao),
        "dados_larva": agrupar_por(OrdemServico.larva_visualizada),
        "dados_piloto": agrupar_por(OrdemServico.piloto),
        "dados_unidade": [
            (uvis or "Nao informado", total)
            for uvis, total in (
                base_query
                .with_entities(Usuario.nome_uvis, func.count(OrdemServico.id))
                .group_by(Usuario.nome_uvis)
                .order_by(func.count(OrdemServico.id).desc())
                .all()
            )
        ],
        "dados_mensais": dados_mensais,
        "mes_selecionado": filtros["mes"],
        "ano_selecionado": filtros["ano"],
        "anos_disponiveis": anos_disponiveis,
        "uvis_id_selecionado": filtros["uvis_id"],
        "uvis_ids_selecionados": filtros["uvis_ids"],
        "uvis_disponiveis": uvis_disponiveis,
        "regioes_disponiveis": regioes_disponiveis,
        "equipes_disponiveis": equipes_disponiveis,
        "regiao_selecionada": filtros["regiao"],
        "equipe_id_selecionado": filtros["equipe_id"],
        "pode_filtrar_regiao": not (getattr(user, "tipo_usuario", None) == "uvis" or is_regional_user(user)),
        "filters": filtros,
        "filtros_exportacao": {
            "mes": filtros["mes"],
            "ano": filtros["ano"],
            "uvis_id": multi_value_to_query(filtros["uvis_ids"]),
            "regiao": filtros["regiao"],
            "equipe_id": filtros["equipe_id"] or "",
            "status": filtros["status"],
            "tipo_visita": filtros["tipo_visita"],
            "tipo_imovel": filtros["tipo_imovel"],
            "tipo_operacao": filtros["tipo_operacao"],
            "foco": multi_value_to_query(filtros["foco_values"]),
            "protocolo": filtros["protocolo"],
            "data_ini": filtros["data_ini"].isoformat() if filtros["data_ini"] else "",
            "data_fim": filtros["data_fim"].isoformat() if filtros["data_fim"] else "",
        },
    }


def _resolve_retornos_automaticos_filters(args):
    data_ini = _parse_relatorio_os_date_filter(args, "data_ini")
    data_fim = _parse_relatorio_os_date_filter(args, "data_fim")
    if data_ini and data_fim and data_fim < data_ini:
        data_ini, data_fim = data_fim, data_ini

    return {
        "data_ini": data_ini,
        "data_fim": data_fim,
        "equipe_id": get_multi_int_values(args, "equipe_id"),
        "unidade_values": get_multi_values(args, "unidade"),
        "regiao": (args.get("regiao") or "").strip().upper(),
        "status": (args.get("status") or "").strip(),
        "situacao_operacional": (args.get("situacao_operacional") or "").strip().upper(),
        "apoio_cet": (args.get("apoio_cet") or "").strip().upper(),
        "tipo_visita": (args.get("tipo_visita") or "").strip(),
        "tipo_imovel": (args.get("tipo_imovel") or "").strip(),
        "tipo_operacao": ((args.get("tipo_operacao") or args.get("operacao") or "").strip()),
        "foco_values": get_multi_values(args, "foco"),
        "protocolo": (args.get("protocolo") or "").strip(),
        "endereco": (args.get("endereco") or "").strip(),
    }


def _retorno_automatico_base_filter():
    return or_(
        Solicitacao.gerada_automaticamente.is_(True),
        Solicitacao.origem_retorno_id.isnot(None),
    )


def _build_retornos_automaticos_query(user, filtros):
    origem_solicitacao = aliased(Solicitacao)
    origem_ordem = aliased(OrdemServico)
    query = (
        Solicitacao.query
        .options(
            joinedload(Solicitacao.usuario),
            joinedload(Solicitacao.equipe),
            joinedload(Solicitacao.origem_retorno).joinedload(Solicitacao.equipe),
            joinedload(Solicitacao.origem_retorno).joinedload(Solicitacao.ordem_servico).joinedload(OrdemServico.equipe),
            joinedload(Solicitacao.ordem_servico).joinedload(OrdemServico.equipe),
            joinedload(Solicitacao.ordem_servico).joinedload(OrdemServico.drone),
            joinedload(Solicitacao.ordem_servico).joinedload(OrdemServico.drone_monitoramento),
        )
        .outerjoin(OrdemServico, OrdemServico.solicitacao_id == Solicitacao.id)
        .outerjoin(origem_solicitacao, origem_solicitacao.id == Solicitacao.origem_retorno_id)
        .outerjoin(origem_ordem, origem_ordem.solicitacao_id == origem_solicitacao.id)
        .join(Usuario, Usuario.id == Solicitacao.usuario_id)
        .filter(_retorno_automatico_base_filter())
    )
    query = apply_solicitacao_prefeitura_scope(query, user)
    query = apply_regiao_scope(query, user, Usuario.regiao)

    if filtros["data_ini"]:
        query = query.filter(Solicitacao.data_agendamento >= filtros["data_ini"])

    if filtros["data_fim"]:
        query = query.filter(Solicitacao.data_agendamento <= filtros["data_fim"])

    if filtros["equipe_id"]:
        query = query.filter(
            or_(
                Solicitacao.equipe_id.in_(filtros["equipe_id"]),
                OrdemServico.equipe_id.in_(filtros["equipe_id"]),
                origem_solicitacao.equipe_id.in_(filtros["equipe_id"]),
                origem_ordem.equipe_id.in_(filtros["equipe_id"]),
            )
        )

    if filtros["unidade_values"]:
        query = query.filter(Usuario.nome_uvis.in_(filtros["unidade_values"]))

    if filtros["regiao"]:
        query = query.filter(func.upper(func.coalesce(Usuario.regiao, "")) == filtros["regiao"])

    if filtros["status"]:
        status = filtros["status"]
        if status in STATUS_OS_CONCLUIDAS:
            query = query.filter(Solicitacao.status.in_(STATUS_OS_CONCLUIDAS))
        else:
            query = query.filter(Solicitacao.status == status)

    if filtros["apoio_cet"] == "SIM":
        query = query.filter(Solicitacao.apoio_cet.is_(True))
    elif filtros["apoio_cet"] == "NAO":
        query = query.filter(or_(Solicitacao.apoio_cet.is_(False), Solicitacao.apoio_cet.is_(None)))

    if filtros["tipo_visita"]:
        query = query.filter(Solicitacao.tipo_visita == filtros["tipo_visita"])

    if filtros["tipo_imovel"]:
        query = query.filter(Solicitacao.tipo_imovel == filtros["tipo_imovel"])

    if filtros["tipo_operacao"]:
        query = query.filter(Solicitacao.tipo_operacao == filtros["tipo_operacao"])

    if filtros["foco_values"]:
        query = query.filter(Solicitacao.foco.in_(filtros["foco_values"]))

    if filtros["protocolo"]:
        like = f"%{filtros['protocolo']}%"
        query = query.filter(
            or_(
                id_search_clause(Solicitacao.id, filtros["protocolo"], prefixes=("id", "os")),
                id_search_clause(Solicitacao.origem_retorno_id, filtros["protocolo"], prefixes=("origem", "id", "os")),
                func.coalesce(Solicitacao.protocolo, "").ilike(like),
                func.coalesce(OrdemServico.identificador_os, "").ilike(like),
                func.coalesce(origem_solicitacao.protocolo, "").ilike(like),
                func.coalesce(origem_ordem.identificador_os, "").ilike(like),
            )
        )

    if filtros["endereco"]:
        like = f"%{filtros['endereco']}%"
        query = query.filter(
            or_(
                func.coalesce(Solicitacao.logradouro, "").ilike(like),
                func.coalesce(Solicitacao.numero, "").ilike(like),
                func.coalesce(Solicitacao.bairro, "").ilike(like),
                func.coalesce(Solicitacao.cidade, "").ilike(like),
                func.coalesce(Solicitacao.cep, "").ilike(like),
                func.coalesce(Solicitacao.complemento, "").ilike(like),
            )
        )

    return query


def _retorno_automatico_equipe(solicitacao):
    ordem = solicitacao.ordem_servico
    origem = solicitacao.origem_retorno
    origem_ordem = origem.ordem_servico if origem else None
    return (
        (ordem.equipe if ordem else None)
        or solicitacao.equipe
        or (origem_ordem.equipe if origem_ordem else None)
        or (origem.equipe if origem else None)
    )


def _format_retorno_automatico_endereco(solicitacao):
    partes = []
    if solicitacao.logradouro:
        partes.append(f"{solicitacao.logradouro}, {solicitacao.numero or 'S/N'}")
    if solicitacao.bairro:
        partes.append(solicitacao.bairro)
    cidade_uf = "/".join(item for item in [solicitacao.cidade, solicitacao.uf] if item)
    if cidade_uf:
        partes.append(cidade_uf)
    endereco = " - ".join(partes) or "Endereco nao informado"
    if solicitacao.complemento:
        endereco = f"{endereco} - {solicitacao.complemento}"
    return endereco


def _retorno_automatico_situacao_operacional(solicitacao, hoje, dias_ate):
    ordem = solicitacao.ordem_servico
    status = (solicitacao.status or "").strip().upper()

    if "CANCEL" in status:
        return {
            "key": "CANCELADO",
            "label": "Cancelado",
            "classe": "bg-dark-subtle text-dark border border-dark-subtle",
        }

    if "CONCLU" in status or (ordem and ordem.respondido_em):
        return {
            "key": "CONCLUIDO",
            "label": "Concluido",
            "classe": "bg-success-subtle text-success border border-success-subtle",
        }

    if dias_ate is None:
        return {
            "key": "SEM_DATA",
            "label": "Sem data",
            "classe": "bg-light text-dark border",
        }

    if dias_ate < 0 and ordem and not ordem.respondido_em:
        return {
            "key": "SEM_FECHAMENTO",
            "label": "Sem fechamento no sistema",
            "classe": "bg-warning-subtle text-dark border border-warning-subtle",
        }

    if dias_ate < 0:
        return {
            "key": "DATA_VENCIDA",
            "label": "Data vencida",
            "classe": "bg-danger-subtle text-danger border border-danger-subtle",
        }

    if dias_ate == 0:
        return {
            "key": "HOJE",
            "label": "Hoje",
            "classe": "bg-info-subtle text-primary border border-info-subtle",
        }

    return {
        "key": "PENDENTE_FUTURO",
        "label": "Pendente futuro",
        "classe": "bg-light text-dark border",
    }


def _serialize_retorno_automatico_relatorio(solicitacao, hoje):
    ordem = solicitacao.ordem_servico
    equipe = _retorno_automatico_equipe(solicitacao)
    data_agendamento = solicitacao.data_agendamento
    dias_ate = (data_agendamento - hoje).days if data_agendamento else None
    situacao_operacional = _retorno_automatico_situacao_operacional(solicitacao, hoje, dias_ate)

    drone = ""
    drone_monitoramento = ""
    if ordem:
        drone = (
            ordem.drone_denominacao
            or (ordem.drone.renomacao if ordem.drone else "")
            or ordem.prefixo_aeronave_pulverizacao
            or ""
        )
        drone_monitoramento = (
            ordem.drone_monitoramento_denominacao
            or (ordem.drone_monitoramento.renomacao if ordem.drone_monitoramento else "")
            or ordem.prefixo_aeronave_monitoramento
            or ""
        )

    return {
        "id": solicitacao.id,
        "origem_id": solicitacao.origem_retorno_id,
        "protocolo": solicitacao.protocolo or "",
        "identificador_os": (ordem.identificador_os if ordem else "") or "",
        "status": solicitacao.status or "",
        "data_agendamento": data_agendamento,
        "hora_agendamento": solicitacao.hora_agendamento,
        "dias_ate": dias_ate,
        "atrasado": situacao_operacional["key"] in {"SEM_FECHAMENTO", "DATA_VENCIDA"},
        "situacao_operacional": situacao_operacional,
        "endereco": _format_retorno_automatico_endereco(solicitacao),
        "bairro": solicitacao.bairro or "",
        "foco": solicitacao.foco or "",
        "tipo_operacao": solicitacao.tipo_operacao or "",
        "uvis": (solicitacao.usuario.nome_uvis if solicitacao.usuario else "") or "-",
        "equipe_id": equipe.id if equipe else None,
        "equipe_nome": (equipe.nome_equipe if equipe else "") or "Sem equipe",
        "piloto": (ordem.piloto if ordem else "") or "",
        "auxiliar": (ordem.auxiliar if ordem else "") or "",
        "drone": drone,
        "drone_monitoramento": drone_monitoramento,
    }


def _build_retornos_equipes_disponiveis(user):
    query = Equipe.query.filter(Equipe.ativa.is_(True))
    query = apply_prefeitura_scope(query, user, Equipe.prefeitura_id)
    if is_regional_user(user):
        regiao = normalize_regiao(getattr(user, "regiao", None))
        if regiao:
            query = query.filter(func.upper(func.coalesce(Equipe.regiao, "")) == regiao)
    return query.order_by(Equipe.nome_equipe.asc()).all()


def _retorno_automatico_sort_key(item):
    data_ordem = item["data_agendamento"].toordinal() if item["data_agendamento"] else 0
    hora = item["hora_agendamento"]
    hora_ordem = (hora.hour * 3600 + hora.minute * 60 + hora.second) if hora else 0
    return (
        1 if item["atrasado"] else 0,
        -data_ordem,
        -hora_ordem,
        int(item["id"] or 0),
    )


def _retorno_automatico_month_key(item):
    data = item["data_agendamento"]
    if not data:
        return "sem-data", "Sem data"
    return f"{data.year:04d}-{data.month:02d}", f"{RETORNOS_AUTOMATICOS_MONTH_NAMES[data.month]}/{data.year}"


def _get_retornos_page_arg(args, name, default, minimum=1, maximum=None):
    try:
        value = args.get(name, default, type=int)
    except TypeError:
        try:
            value = int(args.get(name, default))
        except (TypeError, ValueError):
            value = default
    except ValueError:
        value = default

    value = max(minimum, value)
    if maximum is not None:
        value = min(maximum, value)
    return value


def build_retornos_automaticos_context(user, args, *, equipe_detalhe_id=None, sem_equipe=False):
    filtros = _resolve_retornos_automaticos_filters(args)
    hoje = datetime.now().date()
    equipes_disponiveis = _build_retornos_equipes_disponiveis(user)
    equipe_detalhe = None
    if equipe_detalhe_id is not None:
        equipe_detalhe = next((equipe for equipe in equipes_disponiveis if equipe.id == equipe_detalhe_id), None)
        if not equipe_detalhe:
            raise PermissionError("Equipe nao encontrada ou fora do seu acesso.")
        filtros["equipe_id"] = [equipe_detalhe_id]

    query = _build_retornos_automaticos_query(user, filtros)
    solicitacoes = (
        query
        .order_by(
            Solicitacao.data_agendamento.asc(),
            Solicitacao.hora_agendamento.asc(),
            Solicitacao.id.asc(),
        )
        .all()
    )
    itens = [_serialize_retorno_automatico_relatorio(solicitacao, hoje) for solicitacao in solicitacoes]
    if filtros["situacao_operacional"]:
        itens = [
            item
            for item in itens
            if item["situacao_operacional"]["key"] == filtros["situacao_operacional"]
        ]
    if sem_equipe:
        itens = [item for item in itens if not item["equipe_id"]]
    itens.sort(key=_retorno_automatico_sort_key)
    total_itens = len(itens)

    equipes_map = {}
    equipes_filtradas = set(filtros["equipe_id"])
    if not sem_equipe:
        for equipe in equipes_disponiveis:
            if equipes_filtradas and equipe.id not in equipes_filtradas:
                continue
            equipes_map[equipe.id] = {
                "id": equipe.id,
                "nome": equipe.nome_equipe or f"PLOA {equipe.id}",
                "total": 0,
                "atrasados": 0,
                "proximos_7": 0,
                "sem_fechamento": 0,
                "data_vencida": 0,
                "concluidos": 0,
                "pendentes_futuros": 0,
                "meses_map": {},
                "itens": [],
            }

    for item in itens:
        key = item["equipe_id"] or "sem-equipe"
        equipe_item = equipes_map.setdefault(
            key,
            {
                "id": item["equipe_id"],
                "nome": item["equipe_nome"],
                "total": 0,
                "atrasados": 0,
                "proximos_7": 0,
                "sem_fechamento": 0,
                "data_vencida": 0,
                "concluidos": 0,
                "pendentes_futuros": 0,
                "meses_map": {},
                "itens": [],
            },
        )
        equipe_item["total"] += 1
        equipe_item["atrasados"] += 1 if item["atrasado"] else 0
        equipe_item["proximos_7"] += 1 if item["dias_ate"] is not None and 0 <= item["dias_ate"] <= 7 else 0
        situacao_key = item["situacao_operacional"]["key"]
        equipe_item["sem_fechamento"] += 1 if situacao_key == "SEM_FECHAMENTO" else 0
        equipe_item["data_vencida"] += 1 if situacao_key == "DATA_VENCIDA" else 0
        equipe_item["concluidos"] += 1 if situacao_key == "CONCLUIDO" else 0
        equipe_item["pendentes_futuros"] += 1 if situacao_key == "PENDENTE_FUTURO" else 0
        mes_key, mes_label = _retorno_automatico_month_key(item)
        mes_item = equipe_item["meses_map"].setdefault(
            mes_key,
            {
                "key": mes_key,
                "label": mes_label,
                "total": 0,
                "sem_fechamento": 0,
                "data_vencida": 0,
                "concluidos": 0,
            },
        )
        mes_item["total"] += 1
        mes_item["sem_fechamento"] += 1 if situacao_key == "SEM_FECHAMENTO" else 0
        mes_item["data_vencida"] += 1 if situacao_key == "DATA_VENCIDA" else 0
        mes_item["concluidos"] += 1 if situacao_key == "CONCLUIDO" else 0
        equipe_item["itens"].append(item)

    for equipe_item in equipes_map.values():
        equipe_item["meses"] = list(equipe_item["meses_map"].values())
        equipe_item.pop("meses_map", None)

    equipes_cards = sorted(
        equipes_map.values(),
        key=lambda equipe: (
            equipe["nome"] == "Sem equipe",
            equipe["total"] == 0,
            equipe["nome"].upper(),
        ),
    )
    equipe_card_detalhe = None
    if equipe_detalhe_id is not None:
        equipe_card_detalhe = equipes_map.get(equipe_detalhe_id)
    elif sem_equipe:
        equipe_card_detalhe = equipes_map.get("sem-equipe")
        if not equipe_card_detalhe:
            equipe_card_detalhe = {
                "id": None,
                "nome": "Sem equipe",
                "total": 0,
                "atrasados": 0,
                "proximos_7": 0,
                "sem_fechamento": 0,
                "data_vencida": 0,
                "concluidos": 0,
                "pendentes_futuros": 0,
                "meses": [],
                "itens": [],
            }

    status_query = (
        Solicitacao.query
        .join(Usuario, Usuario.id == Solicitacao.usuario_id)
        .filter(_retorno_automatico_base_filter())
    )
    status_query = apply_solicitacao_prefeitura_scope(status_query, user)
    status_query = apply_regiao_scope(status_query, user, Usuario.regiao)
    status_disponiveis = [
        status
        for (status,) in (
            status_query
            .with_entities(Solicitacao.status)
            .distinct()
            .order_by(Solicitacao.status.asc())
            .all()
        )
        if status
    ]
    if filtros["status"] and filtros["status"] not in status_disponiveis:
        status_disponiveis.append(filtros["status"])

    page = _get_retornos_page_arg(args, "page", 1)
    per_page = _get_retornos_page_arg(args, "per_page", 25, minimum=10, maximum=100)
    retornos_paginacao = SimplePagination(itens, page, per_page)
    pagination_args = query_args_without_page(args)
    if equipe_detalhe_id is not None:
        pagination_args["equipe_id"] = equipe_detalhe_id
    filtros_exportacao = {
        "data_ini": filtros["data_ini"].isoformat() if filtros["data_ini"] else "",
        "data_fim": filtros["data_fim"].isoformat() if filtros["data_fim"] else "",
        "equipe_id": multi_value_to_query(filtros["equipe_id"]),
        "unidade": multi_value_to_query(filtros["unidade_values"]),
        "regiao": filtros["regiao"],
        "status": filtros["status"],
        "situacao_operacional": filtros["situacao_operacional"],
        "apoio_cet": filtros["apoio_cet"],
        "tipo_visita": filtros["tipo_visita"],
        "tipo_imovel": filtros["tipo_imovel"],
        "tipo_operacao": filtros["tipo_operacao"],
        "foco": multi_value_to_query(filtros["foco_values"]),
        "protocolo": filtros["protocolo"],
        "endereco": filtros["endereco"],
    }
    central_return_args = dict(filtros_exportacao)
    if equipe_detalhe_id is not None or sem_equipe:
        central_return_args.pop("equipe_id", None)

    return {
        "filters": filtros,
        "filtros_exportacao": filtros_exportacao,
        "central_return_args": central_return_args,
        "hoje": hoje,
        "retornos": retornos_paginacao.items,
        "retornos_paginacao": retornos_paginacao,
        "pagination_args": pagination_args,
        "equipes_cards": equipes_cards,
        "equipes_disponiveis": equipes_disponiveis,
        "uvis_disponiveis": build_uvis_disponiveis(user, filtros["regiao"]),
        "status_disponiveis": status_disponiveis,
        "total_retornos": total_itens,
        "total_equipes": len([equipe for equipe in equipes_cards if equipe["id"] and equipe["total"]]),
        "total_sem_equipe": sum(1 for item in itens if not item["equipe_id"]),
        "total_atrasados": sum(1 for item in itens if item["atrasado"]),
        "total_sem_fechamento": sum(1 for item in itens if item["situacao_operacional"]["key"] == "SEM_FECHAMENTO"),
        "total_data_vencida": sum(1 for item in itens if item["situacao_operacional"]["key"] == "DATA_VENCIDA"),
        "total_concluidos": sum(1 for item in itens if item["situacao_operacional"]["key"] == "CONCLUIDO"),
        "total_pendentes_futuros": sum(1 for item in itens if item["situacao_operacional"]["key"] == "PENDENTE_FUTURO"),
        "total_proximos_7": sum(
            1 for item in itens if item["dias_ate"] is not None and 0 <= item["dias_ate"] <= 7
        ),
        "equipe_detalhe": equipe_detalhe,
        "equipe_card_detalhe": equipe_card_detalhe,
        "sem_equipe_detalhe": sem_equipe,
    }


def build_relatorio_os_export_data(user, args, *, include_ordens=False, only_concluidas=False):
    filtros = _resolve_relatorio_os_filters(user, args)

    base_query = (
        db.session.query(OrdemServico)
        .join(Solicitacao, Solicitacao.id == OrdemServico.solicitacao_id)
        .join(Usuario, Usuario.id == Solicitacao.usuario_id)
    )
    base_query = apply_solicitacao_prefeitura_scope(base_query, user)
    base_query = apply_regiao_scope(base_query, user, Usuario.regiao)
    if filtros["uvis_ids"]:
        base_query = base_query.filter(Solicitacao.usuario_id.in_(filtros["uvis_ids"]))
    base_query = _apply_relatorio_os_filters(base_query, filtros)
    if only_concluidas:
        base_query = base_query.filter(Solicitacao.status.in_(STATUS_OS_CONCLUIDAS))

    total_os = base_query.count()
    total_concluidas = base_query.filter(Solicitacao.status.in_(STATUS_OS_CONCLUIDAS)).count()
    total_larva_sim = base_query.filter(func.upper(func.coalesce(OrdemServico.larva_visualizada, "")) == "SIM").count()
    total_tratamento_adicional = base_query.filter(
        func.upper(func.coalesce(OrdemServico.tratamento_adicional_realizado, "")) == "SIM"
    ).count()
    total_nao_realizadas = base_query.filter(
        func.length(func.trim(func.coalesce(OrdemServico.motivo_nao_realizacao, ""))) > 0
    ).count()
    total_com_kml = base_query.filter(OrdemServico.dji_kml_route_id.isnot(None)).count()

    def agrupar_por(campo):
        return [
            (valor or "Nao informado", total)
            for valor, total in (
                base_query
                .with_entities(campo, func.count(OrdemServico.id))
                .group_by(campo)
                .order_by(func.count(OrdemServico.id).desc())
                .all()
            )
        ]

    dados_situacao_aplicacao = agrupar_por(OrdemServico.situacao_aplicacao)
    dados_tipo_aplicacao = _agrupar_os_por_valores_informados(base_query, OrdemServico.tipo_aplicacao)
    dados_larva = agrupar_por(OrdemServico.larva_visualizada)
    dados_piloto = agrupar_por(OrdemServico.piloto)

    dados_unidade = [
        (uvis or "Nao informado", total)
        for uvis, total in (
            base_query
            .with_entities(Usuario.nome_uvis, func.count(OrdemServico.id))
            .group_by(Usuario.nome_uvis)
            .order_by(func.count(OrdemServico.id).desc())
            .all()
        )
    ]

    mensal_query = (
        db.session.query(
            func.coalesce(
                extract("year", OrdemServico.respondido_em),
                extract("year", OrdemServico.data_aplicacao),
            ).label("ano_ref"),
            func.coalesce(
                extract("month", OrdemServico.respondido_em),
                extract("month", OrdemServico.data_aplicacao),
            ).label("mes_ref"),
            func.count(OrdemServico.id),
        )
        .join(Solicitacao, Solicitacao.id == OrdemServico.solicitacao_id)
        .join(Usuario, Usuario.id == Solicitacao.usuario_id)
    )
    mensal_query = apply_solicitacao_prefeitura_scope(mensal_query, user)
    mensal_query = apply_regiao_scope(mensal_query, user, Usuario.regiao)

    if filtros["uvis_ids"]:
        mensal_query = mensal_query.filter(Solicitacao.usuario_id.in_(filtros["uvis_ids"]))
    mensal_query = _apply_relatorio_os_filters(mensal_query, filtros, monthly=True)

    if only_concluidas:
        mensal_query = mensal_query.filter(Solicitacao.status.in_(STATUS_OS_CONCLUIDAS))

    dados_mensais = [
        (f"{int(ano_h):04d}-{int(mes_h):02d}", total)
        for ano_h, mes_h, total in (
            mensal_query
            .filter(
                or_(
                    OrdemServico.respondido_em.isnot(None),
                    OrdemServico.data_aplicacao.isnot(None),
                )
            )
            .group_by("ano_ref", "mes_ref")
            .order_by("ano_ref", "mes_ref")
            .all()
        )
        if ano_h and mes_h
    ]

    nome_uvis = None
    if len(filtros["uvis_ids"]) == 1:
        nome_uvis = (
            apply_regiao_scope(
                apply_prefeitura_scope(
                    db.session.query(Usuario.nome_uvis).filter(Usuario.id == filtros["uvis_ids"][0]),
                    user,
                    Usuario.prefeitura_id,
                ),
                user,
                Usuario.regiao,
            )
            .scalar()
        )
    elif len(filtros["uvis_ids"]) > 1:
        nome_uvis = f"{len(filtros['uvis_ids'])} Unidades selecionadas"

    nome_equipe = None
    if filtros["equipe_id"]:
        nome_equipe = (
            apply_regiao_scope(
                apply_prefeitura_scope(
                    db.session.query(Equipe.nome_equipe).filter(Equipe.id == filtros["equipe_id"]),
                    user,
                    Equipe.prefeitura_id,
                ),
                user,
                Equipe.regiao,
            )
            .scalar()
        )

    ordens = []
    if include_ordens:
        ordens = (
            base_query
            .options(
                db.joinedload(OrdemServico.solicitacao).joinedload(Solicitacao.usuario),
                db.joinedload(OrdemServico.solicitacao).joinedload(Solicitacao.prefeitura),
                db.joinedload(OrdemServico.solicitacao).joinedload(Solicitacao.equipe),
                db.joinedload(OrdemServico.equipe),
                db.joinedload(OrdemServico.dji_kml_route),
                db.joinedload(OrdemServico.dji_kml_route).joinedload(DjiFlightKmlRoute.flight_record),
            )
            .order_by(
                OrdemServico.respondido_em.desc(),
                OrdemServico.data_aplicacao.desc(),
                OrdemServico.id.desc(),
            )
            .all()
        )

    return {
        "mes": filtros["mes"],
        "ano": filtros["ano"],
        "uvis_id": filtros["uvis_id"],
        "uvis_ids": filtros["uvis_ids"],
        "uvis_nome": nome_uvis or "Todas as Unidades",
        "regiao": filtros["regiao"],
        "regiao_nome": filtros["regiao"] or "Todas as Regioes",
        "equipe_id": filtros["equipe_id"],
        "equipe_nome": nome_equipe or "Todas as Equipes",
        "total_os": total_os,
        "total_concluidas": total_concluidas,
        "total_larva_sim": total_larva_sim,
        "total_tratamento_adicional": total_tratamento_adicional,
        "total_nao_realizadas": total_nao_realizadas,
        "total_com_kml": total_com_kml,
        "dados_situacao_aplicacao": dados_situacao_aplicacao,
        "dados_tipo_aplicacao": dados_tipo_aplicacao,
        "dados_larva": dados_larva,
        "dados_piloto": dados_piloto,
        "dados_unidade": dados_unidade,
        "dados_mensais": dados_mensais,
        "ordens": ordens,
        "prefeitura_ids": (query_prefeitura_ids(base_query, solicitacao_prefeitura_expr())
                           + query_prefeitura_ids(mensal_query, solicitacao_prefeitura_expr())),
    }


def _coleta_imagens_max_export_items():
    try:
        value = int(os.getenv("RELATORIO_COLETA_IMAGENS_MAX_EXPORT_ITEMS", "40"))
    except (TypeError, ValueError):
        value = 40
    return value if value > 0 else None


def _coleta_imagens_complementares_count(query):
    total = 0
    rows = query.with_entities(OrdemServico.outras_imagens).yield_per(200)
    for (outras_imagens,) in rows:
        total += len(_parse_media_list(outras_imagens))
    return total


def _coleta_imagens_group_count(query, campo):
    return [
        (valor or "Nao informado", total)
        for valor, total in (
            query
            .with_entities(campo, func.count(OrdemServico.id))
            .group_by(campo)
            .order_by(func.count(OrdemServico.id).desc())
            .all()
        )
    ]


def build_coleta_imagens_uvis_ids_com_registro(user, args):
    filtros = _resolve_coleta_imagens_filters(user, args)
    query = _build_coleta_imagens_query(
        user,
        regiao=filtros["regiao"],
        uvis_ids=filtros["uvis_ids"],
        mes=filtros["mes"],
        ano=filtros["ano"],
        os_id=filtros["os_id"],
        data_inicio=filtros["data_inicio"],
        data_fim=filtros["data_fim"],
        busca=filtros["busca"],
        foco_values=filtros["foco_values"],
        larva_visualizada=filtros["larva_visualizada"],
        midia=filtros["midia"],
        ok_uvis=filtros["ok_uvis"],
        equipe_id=filtros["equipe_id"],
    )
    return [
        int(uvis_id)
        for uvis_id, _total in (
            query
            .with_entities(Solicitacao.usuario_id, func.count(OrdemServico.id))
            .group_by(Solicitacao.usuario_id)
            .order_by(func.count(OrdemServico.id).desc())
            .all()
        )
        if uvis_id
    ]


def build_relatorio_coleta_imagens_export_data(user, args, *, page=None, per_page=None, max_items=None):
    user_type = getattr(user, "tipo_usuario", None)
    is_uvis = user_type == "uvis"
    is_regional = is_regional_user(user)

    filtros = _resolve_coleta_imagens_filters(user, args)
    regiao_selecionada = filtros["regiao"]
    uvis_id = filtros["uvis_id"]
    uvis_ids = filtros["uvis_ids"]
    mes_selecionado = filtros["mes"]
    ano_selecionado = filtros["ano"]
    os_id_selecionado = filtros["os_id"]
    data_inicio_selecionada = filtros["data_inicio"]
    data_fim_selecionada = filtros["data_fim"]
    busca_selecionada = filtros["busca"]
    foco_selecionado = filtros["foco"]
    foco_values_selecionados = filtros["foco_values"]
    larva_visualizada_selecionada = filtros["larva_visualizada"]
    midia_selecionada = filtros["midia"]
    ok_uvis_selecionado = filtros["ok_uvis"]
    ordenar_selecionado = filtros["ordenar"]
    equipe_id_selecionado = filtros["equipe_id"]

    periodos_query = _build_coleta_imagens_query(
        user,
        regiao=regiao_selecionada,
        uvis_ids=uvis_ids,
        equipe_id=equipe_id_selecionado,
    )
    base_query = _build_coleta_imagens_query(
        user,
        regiao=regiao_selecionada,
        uvis_ids=uvis_ids,
        mes=mes_selecionado,
        ano=ano_selecionado,
        os_id=os_id_selecionado,
        data_inicio=data_inicio_selecionada,
        data_fim=data_fim_selecionada,
        busca=busca_selecionada,
        foco_values=foco_values_selecionados,
        larva_visualizada=larva_visualizada_selecionada,
        midia=midia_selecionada,
        ok_uvis=ok_uvis_selecionado,
        equipe_id=equipe_id_selecionado,
    )

    total_levantamentos = base_query.count()
    rows_query = base_query.order_by(*_coleta_imagens_order_by(ordenar_selecionado))
    export_limit_aplicado = False
    if page is not None and per_page is not None:
        safe_page = max(1, int(page or 1))
        safe_per_page = max(1, int(per_page or 9))
        rows_query = rows_query.offset((safe_page - 1) * safe_per_page).limit(safe_per_page)
    elif max_items:
        export_limit_aplicado = total_levantamentos > max_items
        rows_query = rows_query.limit(max_items)

    rows = rows_query.all()

    levantamentos = [_serialize_coleta_imagem_row(ordem, solicitacao, usuario) for ordem, solicitacao, usuario in rows]

    dados_unidade = _coleta_imagens_group_count(base_query, Usuario.nome_uvis)
    dados_regiao = _coleta_imagens_group_count(base_query, Usuario.regiao)

    total_imagens_complementares = _coleta_imagens_complementares_count(base_query)
    total_videos = base_query.filter(func.length(func.trim(func.coalesce(OrdemServico.video, ""))) > 0).count()
    total_ok_uvis = base_query.filter(OrdemServico.uvis_visualizado.is_(True)).count()
    total_midias = total_levantamentos + total_imagens_complementares + total_videos
    total_uvis = len([nome for nome, _ in dados_unidade if nome and nome != "Nao informado"])
    total_regioes = len([nome for nome, _ in dados_regiao if nome and nome != "Nao informado"])

    uvis_disponiveis = build_uvis_disponiveis(user, regiao_selecionada)
    regioes_disponiveis = build_regioes_disponiveis(user)
    equipes_disponiveis = build_relatorio_equipes_disponiveis(user, regiao_selecionada)
    focos_disponiveis = [
        foco
        for (foco,) in (
            periodos_query
            .with_entities(Solicitacao.foco)
            .filter(Solicitacao.foco.isnot(None), Solicitacao.foco != "")
            .distinct()
            .order_by(Solicitacao.foco.asc())
            .all()
        )
        if foco
    ]
    ano_ref, mes_ref = _coleta_period_exprs()
    dados_mensais = [
        (f"{int(ano_h):04d}-{int(mes_h):02d}", total)
        for ano_h, mes_h, total in (
            periodos_query
            .with_entities(ano_ref.label("ano_ref"), mes_ref.label("mes_ref"), func.count(OrdemServico.id))
            .filter(ano_ref.isnot(None), mes_ref.isnot(None))
            .group_by("ano_ref", "mes_ref")
            .order_by("ano_ref", "mes_ref")
            .all()
        )
        if ano_h and mes_h
    ]
    anos_disponiveis = sorted({int(periodo.split("-")[0]) for periodo, _ in dados_mensais}, reverse=True) if dados_mensais else [datetime.now().year]

    nome_uvis = None
    if len(uvis_ids) == 1:
        nome_uvis = (
            apply_regiao_scope(
                db.session.query(Usuario.nome_uvis).filter(Usuario.id == uvis_ids[0]),
                user,
                Usuario.regiao,
            )
            .scalar()
        )
    elif len(uvis_ids) > 1:
        nome_uvis = f"{len(uvis_ids)} UVIS selecionadas"
    if is_uvis and not nome_uvis:
        nome_uvis = getattr(user, "nome_uvis", None)

    if is_uvis:
        descricao_painel = "Acompanhe as fotos vinculadas as suas OS e exporte o relatorio em PDF."
        voltar_endpoint = "main.dashboard"
        voltar_label = "Voltar ao painel"
    elif is_regional:
        descricao_painel = "Acompanhe as fotos vinculadas as OS das UVIS da sua regiao e exporte o relatorio em PDF."
        voltar_endpoint = "main.relatorios"
        voltar_label = "Voltar aos relatorios"
    else:
        descricao_painel = "Painel administrativo dos levantamentos com foto principal vinculados as OS."
        voltar_endpoint = "main.relatorios"
        voltar_label = "Voltar"

    periodo_label = _format_coleta_periodo_label(
        mes_selecionado,
        ano_selecionado,
        data_inicio_selecionada,
        data_fim_selecionada,
    )
    filtros_exportacao = {
        "mes": mes_selecionado,
        "ano": ano_selecionado,
        "uvis_id": multi_value_to_query(uvis_ids),
        "regiao": regiao_selecionada,
        "equipe_id": equipe_id_selecionado or "",
        "os_id": os_id_selecionado,
        "data_inicio": data_inicio_selecionada.isoformat() if data_inicio_selecionada else "",
        "data_fim": data_fim_selecionada.isoformat() if data_fim_selecionada else "",
        "busca": busca_selecionada,
        "foco": multi_value_to_query(foco_values_selecionados),
        "larva_visualizada": larva_visualizada_selecionada,
        "midia": midia_selecionada,
        "ok_uvis": ok_uvis_selecionado,
        "ordenar": ordenar_selecionado,
    }
    pagination_args = {
        key: value
        for key, value in filtros_exportacao.items()
        if value not in (None, "")
    }
    pode_filtrar_uvis = not is_uvis
    pode_filtrar_regiao = not (is_uvis or is_regional)
    filtros_coleta_ativos = any([
        mes_selecionado,
        ano_selecionado,
        os_id_selecionado,
        data_inicio_selecionada,
        data_fim_selecionada,
        busca_selecionada,
        foco_values_selecionados,
        larva_visualizada_selecionada,
        midia_selecionada,
        ok_uvis_selecionado,
        ordenar_selecionado != "uvis_data",
        equipe_id_selecionado,
        bool(regiao_selecionada) and pode_filtrar_regiao,
        bool(uvis_ids) and not is_uvis,
    ])

    return {
        "levantamentos": levantamentos,
        "total_levantamentos": total_levantamentos,
        "total_levantamentos_exportados": len(levantamentos),
        "export_limit_aplicado": export_limit_aplicado,
        "max_items_exportacao": max_items,
        "total_uvis_com_registro": total_uvis,
        "total_regioes_com_registro": total_regioes,
        "total_imagens_complementares": total_imagens_complementares,
        "total_videos": total_videos,
        "total_ok_uvis": total_ok_uvis,
        "total_midias": total_midias,
        "dados_unidade": dados_unidade,
        "dados_regiao": dados_regiao,
        "uvis_disponiveis": uvis_disponiveis,
        "regioes_disponiveis": regioes_disponiveis,
        "equipes_disponiveis": equipes_disponiveis,
        "focos_disponiveis": focos_disponiveis,
        "uvis_id_selecionado": uvis_id,
        "uvis_ids_selecionados": uvis_ids,
        "regiao_selecionada": regiao_selecionada,
        "equipe_id_selecionado": equipe_id_selecionado,
        "mes_selecionado": mes_selecionado,
        "ano_selecionado": ano_selecionado,
        "os_id_selecionado": os_id_selecionado,
        "data_inicio_selecionada": data_inicio_selecionada.isoformat() if data_inicio_selecionada else "",
        "data_fim_selecionada": data_fim_selecionada.isoformat() if data_fim_selecionada else "",
        "busca_selecionada": busca_selecionada,
        "foco_selecionado": foco_selecionado,
        "foco_values_selecionados": foco_values_selecionados,
        "larva_visualizada_selecionada": larva_visualizada_selecionada,
        "midia_selecionada": midia_selecionada,
        "ok_uvis_selecionado": ok_uvis_selecionado,
        "ordenar_selecionado": ordenar_selecionado,
        "anos_disponiveis": anos_disponiveis,
        "dados_mensais": dados_mensais,
        "periodo_label": periodo_label,
        "filtros_exportacao": filtros_exportacao,
        "pagination_args": pagination_args,
        "filtros_coleta_ativos": filtros_coleta_ativos,
        "uvis_nome_selecionado": nome_uvis or "Todas as Unidades",
        "regiao_nome_selecionada": regiao_selecionada or "Todas as Regioes",
        "descricao_painel": descricao_painel,
        "voltar_endpoint": voltar_endpoint,
        "voltar_label": voltar_label,
        "os_detail_endpoint": "main.uvis_os_formulario_view" if is_uvis else "main.admin_os_formulario_view",
        "pode_filtrar_uvis": pode_filtrar_uvis,
        "pode_filtrar_regiao": pode_filtrar_regiao,
    }


def build_relatorios_coleta_imagens_context(user, args):
    page = args.get("page", 1, type=int)
    per_page = 9
    data = build_relatorio_coleta_imagens_export_data(user, args, page=page, per_page=per_page)
    paginacao = SimplePagination(
        data["levantamentos"],
        page,
        per_page=per_page,
        total=data["total_levantamentos"],
        already_sliced=True,
    )

    return {
        **data,
        "paginacao": paginacao,
    }
