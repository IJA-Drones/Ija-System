from app.modules.gestao_ti.permissions import capability
from sqlalchemy import false, func, select

from app.models import Solicitacao, Usuario


REGIONAL_USER_TYPE = "regional"
COVISA_LEGACY_USER_TYPE = "visualizar"
COVISA_USER_TYPE = "covisa"
CIOEST_USER_TYPE = "cioest"
COVISA_REGIAO = "COVISA"
PREFEITURA_ADMIN_USER_TYPE = "prefeitura_admin"
FINANCEIRO_ADMIN_USER_TYPE = "financeiro_admin"
FINANCEIRO_USER_TYPE = "financeiro"
ADMIN_USER_TYPE = "admin"
DIRECTOR_USER_TYPE = "diretor"
DEV_USER_TYPE = "dev"
VEICULOS_SUPERVISOR_USER_TYPES = {"sup_veiculos", "sup_veiculo"}
GLOBAL_ADMIN_USER_TYPES = {ADMIN_USER_TYPE, DIRECTOR_USER_TYPE, DEV_USER_TYPE}
ADMIN_PANEL_VIEW_TYPES = {
    *GLOBAL_ADMIN_USER_TYPES,
    "operario",
    "visualizar",
    "visualizador",
    COVISA_USER_TYPE,
    CIOEST_USER_TYPE,
    REGIONAL_USER_TYPE,
    PREFEITURA_ADMIN_USER_TYPE,
    *VEICULOS_SUPERVISOR_USER_TYPES,
}
ADMIN_PANEL_EDIT_TYPES = {
    *GLOBAL_ADMIN_USER_TYPES,
    "operario",
    PREFEITURA_ADMIN_USER_TYPE,
    *VEICULOS_SUPERVISOR_USER_TYPES,
}
AGRO_FINANCE_VIEW_TYPES = {
    FINANCEIRO_ADMIN_USER_TYPE,
    FINANCEIRO_USER_TYPE,
}
AGRO_FINANCE_EDIT_TYPES = {
    FINANCEIRO_ADMIN_USER_TYPE,
    FINANCEIRO_USER_TYPE,
}
AGRO_CORPORATE_USER_TYPES = AGRO_FINANCE_VIEW_TYPES | {
    "piloto_agro", "operario", "operador", "visualizador", "visualizar",
}
FINANCEIRO_PANEL_VIEW_TYPES = AGRO_FINANCE_VIEW_TYPES | {DEV_USER_TYPE}


def normalize_role(value: str | None) -> str:
    return (value or "").strip().lower()


def is_veiculos_supervisor(user) -> bool:
    return normalize_role(getattr(user, "tipo_usuario", None)) in VEICULOS_SUPERVISOR_USER_TYPES


def normalize_regiao(value: str | None) -> str:
    return (value or "").strip().upper()


def is_regional_user(user) -> bool:
    return normalize_role(getattr(user, "tipo_usuario", None)) == REGIONAL_USER_TYPE


def is_covisa_user(user) -> bool:
    user_type = normalize_role(getattr(user, "tipo_usuario", None))
    if user_type in {COVISA_USER_TYPE, CIOEST_USER_TYPE}:
        return True
    return user_type == COVISA_LEGACY_USER_TYPE and get_user_regiao(user) == COVISA_REGIAO


def is_prefeitura_admin_user(user) -> bool:
    return normalize_role(getattr(user, "tipo_usuario", None)) == PREFEITURA_ADMIN_USER_TYPE


def is_financeiro_admin_user(user) -> bool:
    return normalize_role(getattr(user, "tipo_usuario", None)) == FINANCEIRO_ADMIN_USER_TYPE


def is_financeiro_user(user) -> bool:
    return normalize_role(getattr(user, "tipo_usuario", None)) == FINANCEIRO_USER_TYPE


def is_agro_finance_user(user) -> bool:
    return normalize_role(getattr(user, "tipo_usuario", None)) in AGRO_FINANCE_VIEW_TYPES


@capability(['area:financeiro'])
def can_access_financeiro_panel(user) -> bool:
    return normalize_role(getattr(user, "tipo_usuario", None)) in FINANCEIRO_PANEL_VIEW_TYPES


@capability(['financeiro.configuracoes.configurar'])
def can_manage_financeiro_settings(user) -> bool:
    return is_financeiro_admin_user(user) or is_dev_user(user)


def is_admin_global_user(user) -> bool:
    return normalize_role(getattr(user, "tipo_usuario", None)) in GLOBAL_ADMIN_USER_TYPES


def is_director_user(user) -> bool:
    return normalize_role(getattr(user, "tipo_usuario", None)) == DIRECTOR_USER_TYPE


def is_dev_user(user) -> bool:
    return normalize_role(getattr(user, "tipo_usuario", None)) == DEV_USER_TYPE


@capability(['sistema.usuarios.gerenciar'])
def can_manage_user_work_flags(user) -> bool:
    return normalize_role(getattr(user, "tipo_usuario", None)) in {DIRECTOR_USER_TYPE, DEV_USER_TYPE}


def get_user_regiao(user) -> str:
    return normalize_regiao(getattr(user, "regiao", None))


def get_user_prefeitura_id(user):
    if normalize_role(getattr(user, "tipo_usuario", None)) == CIOEST_USER_TYPE:
        return None
    value = getattr(user, "prefeitura_id", None)
    if value is not None:
        return value
    # A pilot's tenant may be stored on the linked pilot record.
    role = normalize_role(getattr(user, "tipo_usuario", None))
    if role == "piloto":
        return getattr(getattr(user, "piloto", None), "prefeitura_id", None)
    if role == "piloto_agro":
        return getattr(getattr(user, "piloto_agro", None), "prefeitura_id", None)
    return None


def get_user_prefeitura_ids(user):
    if normalize_role(getattr(user, "tipo_usuario", None)) == CIOEST_USER_TYPE:
        return tuple(p.id for p in getattr(user, "prefeituras_cioest", ()) if p.ativa)
    prefeitura_id = get_user_prefeitura_id(user)
    return (prefeitura_id,) if prefeitura_id is not None else ()


def can_access_prefeitura(user, prefeitura_id):
    """A capability grants an action, never access to another municipality."""
    if is_admin_global_user(user):
        return True
    return prefeitura_id in get_user_prefeitura_ids(user)


def cioest_export_scope(user):
    if normalize_role(getattr(user, "tipo_usuario", None)) == CIOEST_USER_TYPE:
        return sorted(get_user_prefeitura_ids(user))
    return None


def can_access_municipal_export(user, job):
    # A saved file can contain records from before a change to the user's links.
    return bool(
        user and job and int(job.get("user_id") or 0) == int(user.id)
        and job.get("cioest_prefeituras") == cioest_export_scope(user)
    )


def resolve_linked_prefeitura(prefeitura_id, parent):
    """Keep new/edited associations inside one tenant, including global edits."""
    if parent is None:
        return prefeitura_id
    parent_id = parent.prefeitura_id
    if prefeitura_id is not None and parent_id != prefeitura_id:
        raise ValueError("Os registros vinculados devem pertencer à mesma prefeitura.")
    return parent_id


def register_prefeitura_write_security(bp):
    @bp.before_request
    def require_municipality_for_writes():
        from flask import request
        from flask_login import current_user
        from app.core.errors import _render_error
        from app.modules.gestao_ti.permissions import route_options

        if request.method not in {"POST", "PUT", "PATCH", "DELETE"}:
            return None
        if not current_user.is_authenticated or is_admin_global_user(current_user):
            return None
        options = route_options(request.endpoint, request.method, request.args) or ()
        if any(code.startswith(("prefeitura.", "sistema.estoque.")) for code in options):
            # These handlers resolve a municipality from a scoped record or an
            # explicit selection and check it before writing.
            if (current_user.tipo_usuario == CIOEST_USER_TYPE and request.endpoint in {
                "main.novo", "main.atualizar", "main.configuracoes_documentos", "main.configuracoes_contatos",
                "main.configuracoes_email", "main.denuncia_encaminhar_coordenadoria",
                "main.denuncia_arquivar", "main.relatos_saude_detalhe",
            } and get_user_prefeitura_ids(current_user)):
                return None
            if get_user_prefeitura_id(current_user) is None:
                return _render_error(403, "Prefeitura não vinculada",
                    "Sua conta precisa estar vinculada a uma prefeitura para salvar dados. "
                    "Solicite a correção do cadastro ao administrador.")
        return None


def central_ti_team_ids(user):
    """None means no team restriction; an empty tuple means no linked team."""
    role = normalize_role(getattr(user, "tipo_usuario", None))
    if role not in {"piloto", "equipe_oceano"}:
        return None
    from flask import g, has_request_context
    key = getattr(user, "id", None)
    cache = g.setdefault("_central_ti_team_ids", {}) if has_request_context() else {}
    if key in cache:
        return cache[key]
    from app.models import Equipe, EquipePiloto
    query = Equipe.query.filter(Equipe.ativa.is_(True))
    if role == "piloto":
        pilot_id = getattr(user, "piloto_id", None)
        if not pilot_id:
            return ()
        query = query.filter(Equipe.membros.any(EquipePiloto.piloto_id == pilot_id))
    else:
        try:
            query = query.filter(Equipe.id == int(getattr(user, "codigo_setor", "")))
        except (ValueError, TypeError):
            return ()
    tenant = get_user_prefeitura_id(user)
    if tenant is not None:
        query = query.filter(Equipe.prefeitura_id == tenant)
    cache[key] = tuple(row[0] for row in query.with_entities(Equipe.id).all())
    return cache[key]


def equipe_atende_cioest(equipe_id, prefeitura_id):
    from app.models import Prefeitura, cioest_prefeituras, equipe_cioest_atendimento

    grants = equipe_cioest_atendimento
    links = cioest_prefeituras
    municipality = Prefeitura.__table__.alias("municipio_atendido")
    return (
        select(grants.c.equipe_id)
        .join(Usuario.__table__, Usuario.id == grants.c.cioest_id)
        .join(links, links.c.usuario_id == grants.c.cioest_id)
        .join(municipality, municipality.c.id == links.c.prefeitura_id)
        .where(grants.c.equipe_id == equipe_id, links.c.prefeitura_id == prefeitura_id,
               Usuario.tipo_usuario == CIOEST_USER_TYPE, municipality.c.ativa.is_(True))
        .correlate_except(grants, Usuario.__table__, links, municipality)
        .exists()
    )


def _drone_link_scope(model, drone_condition):
    """Resolve linked children for both their own list and the equipment overview."""
    from app.models import Baterias, ControlesRemotos, Equipamentos
    if model is Equipamentos:
        return model.id.in_(select(Baterias.id).where(
            Baterias.drone_vinculado.has(drone_condition)).correlate(None)) | model.id.in_(
                select(ControlesRemotos.id).where(
                    ControlesRemotos.drone_vinculado.has(drone_condition)).correlate(None))
    return model.drone_vinculado.has(drone_condition)


def apply_prefeitura_scope(query, user, column):
    # A company opened through Central Financeiro owns an isolated municipal
    # tenant. This request-local scope takes precedence over a global finance
    # user's usual unrestricted Agro scope and keeps different browser tabs safe.
    from flask import g, has_request_context
    empresa = getattr(g, "financeiro_empresa", None) if has_request_context() else None
    if empresa and empresa.get("prefeitura_id") is not None:
        if normalize_role(getattr(user, "tipo_usuario", None)) == CIOEST_USER_TYPE and not can_access_prefeitura(user, empresa["prefeitura_id"]):
            return query.filter(false())
        return query.filter(column == empresa["prefeitura_id"])
    if empresa and empresa.get("slug") == "ija":
        # IJA includes its legacy municipal records, but other companies own their
        # assigned tenants even when the current finance role has global access.
        from app.models import FinanceiroEmpresaPerfil
        outros = select(FinanceiroEmpresaPerfil.prefeitura_id).where(
            FinanceiroEmpresaPerfil.empresa_slug != "ija",
            FinanceiroEmpresaPerfil.prefeitura_id.isnot(None),
        )
        query = query.filter(column.is_(None) | column.not_in(outros))

    role = normalize_role(getattr(user, "tipo_usuario", None)) if user is not None else None
    if role in GLOBAL_ADMIN_USER_TYPES:
        return query
    if user is None:
        return query.filter(false())

    from app.modules.gestao_ti.permissions import active_configuration
    configured = active_configuration(user) is not None
    teams = central_ti_team_ids(user)
    if teams is not None:
        model = getattr(column, "class_", None)
        if model is not None and model.__name__ == "Equipe":
            query = query.filter(model.id.in_(teams))
        elif model is Usuario:
            from app.extensions import db
            query = query.filter(Usuario.id.in_(
                db.select(Solicitacao.usuario_id).where(Solicitacao.equipe_id.in_(teams))
            ))
        elif model is Solicitacao:
            query = query.filter(Solicitacao.equipe_id.in_(teams) | (
                Solicitacao.equipe_id.is_(None)
                & Solicitacao.gerada_automaticamente.is_(True)
                & Solicitacao.origem_retorno.has(Solicitacao.equipe_id.in_(teams))
            ))
        elif model is not None and hasattr(model, "equipe_id"):
            if model.__name__ in {"Baterias", "ControlesRemotos", "Equipamentos"}:
                from app.models import Drones
                inherited_drone = _drone_link_scope(model, Drones.equipe_id.in_(teams))
                query = query.filter(model.equipe_id.in_(teams) | (
                    model.equipe_id.is_(None) & inherited_drone
                ))
            else:
                query = query.filter(model.equipe_id.in_(teams))
    if configured and role == "piloto_agro":
        pilot = getattr(user, "piloto_agro", None)
        team = getattr(pilot, "equipe_agro_id", None) if getattr(pilot, "ativo", False) else None
        model = getattr(column, "class_", None)
        if model is not None and hasattr(model, "equipe_agro_id"):
            query = query.filter(model.equipe_agro_id == team) if team else query.filter(false())
        elif model is not None and model.__name__ == "EquipeAgro":
            query = query.filter(model.id == team) if team else query.filter(false())
    prefeitura_ids = get_user_prefeitura_ids(user)
    if not prefeitura_ids:
        # Corporate finance has a separate scope. Municipal accounts without
        # a tenant must not silently inherit access to every municipality.
        model = getattr(column, "class_", None)
        if model is not None and "Agro" in model.__name__ and not is_covisa_user(user):
            if role in AGRO_CORPORATE_USER_TYPES:
                return query
        return query.filter(false())

    from app.models import Baterias, ControlesRemotos, Drones, Equipamentos, Equipe
    model = getattr(column, "class_", None)
    if model is not None and issubclass(model, Equipamentos):
        # Legacy equipment may inherit a municipality from its registered team.
        # An explicit, conflicting municipality always wins and is denied.
        inherited_team = model.equipe.has(Equipe.prefeitura_id.in_(prefeitura_ids))
        if model is Equipamentos or issubclass(model, (Baterias, ControlesRemotos)):
            # A legacy battery without its own allocation follows its registered
            # drone. Explicit municipality/team assignments never get overridden.
            inherited_drone = _drone_link_scope(model,
                Drones.prefeitura_id.in_(prefeitura_ids) | (
                    Drones.prefeitura_id.is_(None)
                    & Drones.equipe.has(Equipe.prefeitura_id.in_(prefeitura_ids))
                )
            )
            inherited_team = inherited_team | (model.equipe_id.is_(None) & inherited_drone)
        return query.filter(column.in_(prefeitura_ids) | (column.is_(None) & inherited_team))
    if empresa and empresa.get("slug") == "ija":
        if role != CIOEST_USER_TYPE:
            return query.filter(column == empresa.get("prefeitura_ija_do_usuario", prefeitura_ids[0]))
        prefeitura_ija = empresa.get("prefeitura_ija_do_usuario")
        if prefeitura_ija is not None:
            query = query.filter(column == prefeitura_ija)
    tenant_condition = column.in_(prefeitura_ids)
    if model is Solicitacao and teams is not None:
        # Operational access to another city is limited to work assigned to the user's own teams.
        tenant_condition |= equipe_atende_cioest(Solicitacao.equipe_id, Solicitacao.prefeitura_id)
    return query.filter(tenant_condition)


def apply_solicitacao_prefeitura_scope(query, user):
    query = apply_prefeitura_scope(query, user, Solicitacao.prefeitura_id)
    role = normalize_role(getattr(user, "tipo_usuario", None))
    if role == "uvis":
        query = query.filter(Solicitacao.usuario_id == user.id)
    elif role == "equipe_uvis":
        owner = getattr(user, "equipe_uvis_uvis_usuario_id", None)
        query = query.filter(Solicitacao.usuario_id == owner) if owner else query.filter(false())
    return query


def apply_regiao_scope(query, user, column):
    if not is_regional_user(user):
        return query

    user_regiao = get_user_regiao(user)
    if not user_regiao:
        return query.filter(false())

    return query.filter(func.upper(func.coalesce(column, "")) == user_regiao)


def apply_solicitacao_regiao_scope(query, user):
    if not is_regional_user(user):
        return query

    user_regiao = get_user_regiao(user)
    if not user_regiao:
        return query.filter(false())

    return query.filter(
        Solicitacao.usuario.has(func.upper(func.coalesce(Usuario.regiao, "")) == user_regiao)
    )


def can_access_regiao(user, regiao: str | None) -> bool:
    if not is_regional_user(user):
        return True

    user_regiao = get_user_regiao(user)
    return bool(user_regiao) and user_regiao == normalize_regiao(regiao)
