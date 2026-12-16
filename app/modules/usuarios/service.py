from sqlalchemy import and_, func, or_
from flask import current_app, has_app_context

from app.extensions import db
from app.models import Notificacao, Usuario, Pilotos, Prefeitura
from app.shared.access import (
    CIOEST_USER_TYPE,
    DEV_USER_TYPE,
    DIRECTOR_USER_TYPE,
    FINANCEIRO_ADMIN_USER_TYPE,
    FINANCEIRO_USER_TYPE,
    PREFEITURA_ADMIN_USER_TYPE,
    REGIONAL_USER_TYPE,
    VEICULOS_SUPERVISOR_USER_TYPES,
    is_admin_global_user,
    can_access_prefeitura,
    is_dev_user,
    normalize_regiao,
)
from app.shared.query_filters import id_search_clause
from app.shared.password_policy import validate_password


TI_MANAGER_USER_TYPE = "gestor_ti"
ADMIN_USER_TYPES = (
    DEV_USER_TYPE,
    Usuario.PERFIL_ESTAGIARIO_DEV,
    DIRECTOR_USER_TYPE,
    "admin",
    "operario",
    REGIONAL_USER_TYPE,
    PREFEITURA_ADMIN_USER_TYPE,
    FINANCEIRO_ADMIN_USER_TYPE,
    FINANCEIRO_USER_TYPE,
    "covisa",
    CIOEST_USER_TYPE,
    "sup_veiculos",
    TI_MANAGER_USER_TYPE,
    "agente_endemias",
    "manutencao",
    "ortomosaico",
)
LEGACY_COVISA_USER_TYPE = "visualizar"
LEGACY_COVISA_REGIAO = "COVISA"


def normalize_admin_user_type(tipo_usuario: str | None) -> str:
    tipo_normalizado = (tipo_usuario or "").strip().lower()
    if tipo_normalizado == Usuario.PERFIL_ESTAGIARIO_DEV:
        return DEV_USER_TYPE
    if tipo_normalizado == "covisa":
        return LEGACY_COVISA_USER_TYPE
    if tipo_normalizado in VEICULOS_SUPERVISOR_USER_TYPES:
        return "sup_veiculos"
    return tipo_normalizado


def is_legacy_covisa_user(usuario) -> bool:
    return (
        getattr(usuario, "tipo_usuario", None) == LEGACY_COVISA_USER_TYPE
        and normalize_regiao(getattr(usuario, "regiao", None)) == LEGACY_COVISA_REGIAO
    )


def normalize_admin_user_regiao(tipo_usuario: str, regiao: str | None):
    if (tipo_usuario or "").strip().lower() == "covisa":
        return LEGACY_COVISA_REGIAO
    return normalize_regiao(regiao) or None


def admin_user_types():
    return ADMIN_USER_TYPES


def is_admin_managed_user(usuario) -> bool:
    tipo = getattr(usuario, "tipo_usuario", None)
    return tipo in ADMIN_USER_TYPES or tipo in VEICULOS_SUPERVISOR_USER_TYPES or is_legacy_covisa_user(usuario)


def can_assign_dev_role(actor) -> bool:
    if is_dev_user(actor):
        return True
    return (
        getattr(actor, "tipo_usuario", None) == "admin"
        and not Usuario.query.filter_by(tipo_usuario=DEV_USER_TYPE).first()
    )


def can_assign_director_role(actor) -> bool:
    return is_dev_user(actor)


def can_assign_ti_manager_role(actor) -> bool:
    return (
        is_dev_user(actor) and has_app_context()
        and bool(current_app.config.get("CENTRAL_TI_ENABLED", False))
    )


def can_manage_admin_user(actor, usuario) -> bool:
    if usuario.tipo_usuario == CIOEST_USER_TYPE:
        return is_admin_global_user(actor)
    if not can_access_prefeitura(actor, getattr(usuario, "prefeitura_id", None)):
        return False
    from app.modules.gestao_ti.permissions import active_configuration, can_delegate_profile, profile_code
    if (active_configuration(actor) is not None and not is_admin_global_user(actor)
            and profile_code(usuario) in {"dev", "diretor", "admin", "gestor_ti"}):
        return False
    if (active_configuration(actor) is not None and not is_admin_global_user(actor)
            and not can_delegate_profile(actor, profile_code(usuario), target_user=usuario)):
        return False
    target_type = getattr(usuario, "tipo_usuario", None)
    if target_type in {DEV_USER_TYPE, DIRECTOR_USER_TYPE, TI_MANAGER_USER_TYPE}:
        return is_dev_user(actor)
    return True


def get_admin_user_type_form_value(usuario) -> str:
    if is_legacy_covisa_user(usuario):
        return "covisa"
    tipo = (usuario.tipo_perfil or "").strip().lower()
    return "sup_veiculos" if tipo in VEICULOS_SUPERVISOR_USER_TYPES else tipo


def login_em_uso(login: str, exclude_user_id=None):
    if not login:
        return None

    query = Usuario.query.filter(Usuario.login == login)
    if exclude_user_id is not None:
        query = query.filter(Usuario.id != exclude_user_id)
    return query.first()


def build_admin_users_query(q: str, tipo: str):
    query = Usuario.query.filter(
        or_(
            Usuario.tipo_usuario.in_(
                (
                    DEV_USER_TYPE,
                    DIRECTOR_USER_TYPE,
                    "admin",
                    "operario",
                    REGIONAL_USER_TYPE,
                    PREFEITURA_ADMIN_USER_TYPE,
                    FINANCEIRO_ADMIN_USER_TYPE,
                    FINANCEIRO_USER_TYPE,
                    TI_MANAGER_USER_TYPE,
                    CIOEST_USER_TYPE,
                    "manutencao",
                    "ortomosaico",
                    *VEICULOS_SUPERVISOR_USER_TYPES,
                )
            ),
            and_(
                Usuario.tipo_usuario == LEGACY_COVISA_USER_TYPE,
                func.upper(func.coalesce(Usuario.regiao, "")) == LEGACY_COVISA_REGIAO,
            ),
        )
    )

    if tipo in ADMIN_USER_TYPES:
        if tipo == "covisa":
            query = query.filter(
                Usuario.tipo_usuario == LEGACY_COVISA_USER_TYPE,
                func.upper(func.coalesce(Usuario.regiao, "")) == LEGACY_COVISA_REGIAO,
            )
        elif tipo in VEICULOS_SUPERVISOR_USER_TYPES:
            query = query.filter(Usuario.tipo_usuario.in_(VEICULOS_SUPERVISOR_USER_TYPES))
        elif tipo in {DEV_USER_TYPE, Usuario.PERFIL_ESTAGIARIO_DEV}:
            query = query.filter(Usuario.tipo_perfil == tipo)
        else:
            query = query.filter(Usuario.tipo_usuario == tipo)

    if q:
        like = f"%{q}%"
        query = query.filter(
            or_(
                id_search_clause(Usuario.id, q),
                Usuario.nome_uvis.ilike(like),
                Usuario.login.ilike(like),
            )
        )

    return query.order_by(Usuario.tipo_usuario.asc(), Usuario.nome_uvis.asc())


def validate_cioest_prefeituras(raw_ids, prefeituras, errors):
    from app.shared.municipality_visibility import municipality_visible

    selected = set(raw_ids)
    allowed = {str(p.id): p for p in prefeituras if p.ativa and municipality_visible(p)}
    if not selected or not selected.issubset(allowed):
        errors["prefeituras_cioest"] = "Selecione pelo menos uma prefeitura ativa da lista."
        return []
    return [prefeitura for key, prefeitura in allowed.items() if key in selected]


def validate_new_admin_user(
    nome: str,
    login: str,
    tipo_usuario: str,
    regiao: str,
    prefeitura_id,
    senha: str,
    senha2: str,
):
    errors = {}

    if not nome:
        errors["nome"] = "Informe o nome."
    if not login:
        errors["login"] = "Informe o login."
    if tipo_usuario not in ADMIN_USER_TYPES:
        errors["tipo_usuario"] = "Selecione um tipo valido."
    if tipo_usuario == TI_MANAGER_USER_TYPE and not current_app.config.get("CENTRAL_TI_ENABLED", False):
        errors["tipo_usuario"] = "Ative a Central de TI antes de criar esse perfil."
    if tipo_usuario == REGIONAL_USER_TYPE and not normalize_regiao(regiao):
        errors["regiao"] = "Informe a regiao do usuario regional."
    if tipo_usuario in {PREFEITURA_ADMIN_USER_TYPE, REGIONAL_USER_TYPE, "covisa", "visualizar", "sup_veiculos", "agente_endemias", "manutencao", "ortomosaico"} and not prefeitura_id:
        errors["prefeitura_id"] = "Selecione a prefeitura desse usuario."
    if tipo_usuario in {"agente_endemias", "manutencao", "ortomosaico"} and prefeitura_id and not Prefeitura.query.filter_by(id=prefeitura_id, ativa=True).first():
        errors["prefeitura_id"] = "Selecione uma prefeitura ativa para esse usuario."
    if not senha:
        errors["senha"] = "Informe uma senha."
    elif password_error := validate_password(senha):
        errors["senha"] = password_error
    if not senha2:
        errors["senha2"] = "Confirme a senha."
    if senha and senha2 and senha != senha2:
        errors["senha2"] = "As senhas nao conferem."
    if login and login_em_uso(login):
        errors["login"] = "Esse login ja esta em uso."

    return errors


def validate_edit_admin_user(
    nome_uvis: str,
    login: str,
    tipo_usuario: str,
    regiao: str,
    prefeitura_id,
    senha: str,
    senha2: str,
    usuario_id: int,
):
    errors = {}

    if not nome_uvis:
        errors["nome_uvis"] = "Informe o nome."
    if not login:
        errors["login"] = "Informe o login."
    if tipo_usuario not in ADMIN_USER_TYPES:
        errors["tipo_usuario"] = "Tipo invalido."
    if tipo_usuario == TI_MANAGER_USER_TYPE and not current_app.config.get("CENTRAL_TI_ENABLED", False):
        errors["tipo_usuario"] = "A Central de TI está desativada."
    if tipo_usuario == REGIONAL_USER_TYPE and not normalize_regiao(regiao):
        errors["regiao"] = "Informe a regiao do usuario regional."
    if tipo_usuario in {PREFEITURA_ADMIN_USER_TYPE, REGIONAL_USER_TYPE, "covisa", "visualizar", "sup_veiculos", "agente_endemias", "manutencao", "ortomosaico"} and not prefeitura_id:
        errors["prefeitura_id"] = "Selecione a prefeitura desse usuario."
    if tipo_usuario in {"agente_endemias", "manutencao", "ortomosaico"} and prefeitura_id and not Prefeitura.query.filter_by(id=prefeitura_id, ativa=True).first():
        errors["prefeitura_id"] = "Selecione uma prefeitura ativa para esse usuario."

    if senha or senha2:
        if len(senha) < 4:
            errors["senha"] = "Senha muito curta (min. 4)."
        if senha and (password_error := validate_password(senha)):
            errors["senha"] = password_error
        if senha != senha2:
            errors["senha2"] = "As senhas nao conferem."

    if login and login_em_uso(login, exclude_user_id=usuario_id):
        errors["login"] = "Esse login ja esta em uso."

    return errors


def validate_password_reset(senha: str, senha2: str, **_kwargs):
    if not senha or not senha2:
        return "Informe e confirme a senha."

    if senha != senha2:
        return "As senhas nao conferem."

    return validate_password(senha)


def delete_admin_user(usuario):
    Notificacao.query.filter(Notificacao.usuario_id == usuario.id).delete(synchronize_session=False)
    db.session.delete(usuario)


def garantir_piloto_para_supervisor(usuario):
    """Usa a identidade de piloto existente para registrar autoria sem equipe."""
    tipo_normalizado = (usuario.tipo_usuario or "").strip().lower()
    if tipo_normalizado not in VEICULOS_SUPERVISOR_USER_TYPES:
        return
    if getattr(usuario, "piloto_id", None):
        compartilhado = Usuario.query.filter(
            Usuario.piloto_id == usuario.piloto_id,
            Usuario.id != usuario.id,
        ).first()
        if not compartilhado:
            piloto = db.session.get(Pilotos, usuario.piloto_id)
            if piloto:
                piloto.nome_piloto = usuario.nome_uvis or usuario.login
                piloto.prefeitura_id = usuario.prefeitura_id
                return
    novo_piloto = Pilotos(
        nome_piloto=usuario.nome_uvis or usuario.login,
        prefeitura_id=getattr(usuario, "prefeitura_id", None),
    )
    db.session.add(novo_piloto)
    db.session.flush()
    usuario.piloto_id = novo_piloto.id
