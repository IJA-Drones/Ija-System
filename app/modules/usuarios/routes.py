from app.modules.gestao_ti.permissions import route_access
from app.modules.gestao_ti.permissions import active_configuration, can_delegate_profile, require_permission
import re
import unicodedata

from flask import abort, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from app.extensions import db
from app.shared.password_policy import password_input
from app.models import Prefeitura, Usuario, Pilotos
from app.modules.suporte_interno.service import can_manage_team_board
from app.modules.usuarios.service import (
    build_admin_users_query,
    can_assign_director_role,
    can_assign_dev_role,
    can_assign_ti_manager_role,
    can_manage_admin_user,
    delete_admin_user,
    get_admin_user_type_form_value,
    is_admin_managed_user,
    normalize_admin_user_type,
    normalize_admin_user_regiao,
    validate_edit_admin_user,
    validate_cioest_prefeituras,
    validate_new_admin_user,
    validate_password_reset,
    garantir_piloto_para_supervisor, # ➔ IMPORTAÇÃO ADICIONADA AQUI
    TI_MANAGER_USER_TYPE,
)
from app.shared.query_filters import id_search_clause
from app.shared.access import (
    CIOEST_USER_TYPE,
    DEV_USER_TYPE,
    DIRECTOR_USER_TYPE,
    VEICULOS_SUPERVISOR_USER_TYPES,
    is_veiculos_supervisor,
    can_manage_user_work_flags,
    is_admin_global_user,
    apply_prefeitura_scope,
    can_access_prefeitura,
    is_dev_user,
)


def _admin_only():
    if not route_access(current_user, is_admin_global_user(current_user)):
        flash("Acesso restrito.", "danger")
        return False
    return True


def _pode_atribuir_perfil_estagio():
    return can_manage_team_board(current_user) and can_manage_user_work_flags(current_user)


def _validar_perfil_desenvolvimento(perfil, trabalha_oa, usuario=None):
    if perfil not in {DEV_USER_TYPE, Usuario.PERFIL_ESTAGIARIO_DEV} or _pode_atribuir_perfil_estagio():
        return
    if perfil == Usuario.PERFIL_ESTAGIARIO_DEV and not (usuario and usuario.estagiario_dev):
        abort(403)
    if (perfil == DEV_USER_TYPE and trabalha_oa and not can_manage_team_board(usuario)
            and not (usuario and usuario.id == current_user.id)):
        abort(403)


def _slugify_prefeitura(value: str) -> str:
    text = unicodedata.normalize("NFKD", value or "").encode("ascii", "ignore").decode("ascii")
    text = re.sub(r"[^a-zA-Z0-9]+", "-", text).strip("-").lower()
    return text


def _render_admin_prefeitura_nova(form=None):
    return render_template(
        "admin_prefeitura_nova.html",
        form=form or {
            "nome": "",
            "slug": "",
            "ativa": "1",
        },
    )


def _render_admin_prefeitura_editar(prefeitura, form=None):
    return render_template(
        "admin_prefeitura_editar.html",
        prefeitura=prefeitura,
        form=form or {
            "nome": prefeitura.nome or "",
            "slug": prefeitura.slug or "",
            "ativa": "1" if prefeitura.ativa else "0",
        },
    )


def _prefeitura_dependency_labels(prefeitura):
    relations = [
        ("usuarios", "usuarios"),
        ("usuarios_cioest", "usuários Cioest"),
        ("solicitacoes", "solicitacoes"),
        ("clientes", "clientes"),
        ("clientes_agro", "clientes agro"),
        ("orcamentos_agro", "orcamentos agro"),
        ("contratos_agro", "contratos agro"),
        ("ordens_servico_agro", "ordens de servico agro"),
        ("financeiros_agro", "financeiro agro"),
        ("financeiros_agro_entradas", "entradas financeiras agro"),
        ("financeiros_agro_saidas", "saidas financeiras agro"),
        ("financeiros_agro_caixa_diarios", "caixas diarios agro"),
        ("pilotos", "pilotos"),
        ("pilotos_agro", "pilotos agro"),
        ("equipes", "equipes"),
        ("equipes_agro", "equipes agro"),
        ("equipamentos", "equipamentos"),
        ("equipamentos_agro", "equipamentos agro"),
    ]

    linked = []
    for attr_name, label in relations:
        if getattr(prefeitura, attr_name, None):
            linked.append(label)
    return linked


def register_routes(bp):
    @bp.context_processor
    def permissao_perfil_estagio():
        if request.endpoint in {"main.admin_usuario_novo", "main.admin_usuario_editar"}:
            return {"pode_atribuir_estagio": _pode_atribuir_perfil_estagio()}
        return {}

    @bp.app_context_processor
    def inject_ti_manager_creation_access():
        return {"can_assign_ti_manager": can_assign_ti_manager_role(current_user)}

    @bp.route("/admin/prefeituras/nova", methods=["GET", "POST"], endpoint="admin_prefeitura_nova")
    @login_required
    def admin_prefeitura_nova():
        if not is_admin_global_user(current_user):
            abort(403)
        if not _admin_only():
            return redirect(url_for("main.dashboard"))

        form = {
            "nome": "",
            "slug": "",
            "ativa": "1",
        }

        if request.method == "POST":
            nome = (request.form.get("nome") or "").strip()
            slug_raw = (request.form.get("slug") or "").strip()
            slug = _slugify_prefeitura(slug_raw or nome)
            ativa = (request.form.get("ativa") or "1") == "1"
            form = {
                "nome": nome,
                "slug": slug_raw,
                "ativa": "1" if ativa else "0",
            }

            if not nome:
                flash("Informe o nome da prefeitura.", "warning")
                return _render_admin_prefeitura_nova(form)
            if not slug:
                flash("Informe um slug valido.", "warning")
                return _render_admin_prefeitura_nova(form)

            existente_slug = Prefeitura.query.filter(Prefeitura.slug == slug).first()
            if existente_slug:
                flash("Ja existe uma prefeitura com esse slug.", "danger")
                return _render_admin_prefeitura_nova(form)

            existente_nome = Prefeitura.query.filter(Prefeitura.nome == nome).first()
            if existente_nome:
                flash("Ja existe uma prefeitura com esse nome.", "danger")
                return _render_admin_prefeitura_nova(form)

            nova = Prefeitura(nome=nome, slug=slug, ativa=ativa)
            try:
                db.session.add(nova)
                db.session.commit()
                flash("Prefeitura cadastrada com sucesso!", "success")
            except IntegrityError:
                db.session.rollback()
                flash("Nao foi possivel cadastrar: nome ou slug ja utilizado.", "danger")
                return _render_admin_prefeitura_nova(form)
            except Exception:
                db.session.rollback()
                current_app.logger.exception("Erro ao cadastrar prefeitura.")
                flash("Erro interno ao cadastrar prefeitura. Tente novamente.", "danger")
                return _render_admin_prefeitura_nova(form)

            return redirect(url_for("main.admin_prefeituras"))

        return _render_admin_prefeitura_nova(form)

    @bp.route("/admin/prefeituras", methods=["GET"], endpoint="admin_prefeituras")
    @login_required
    def admin_prefeituras():
        if not _admin_only():
            return redirect(url_for("main.dashboard"))

        q = (request.args.get("q") or "").strip()
        ativa = (request.args.get("ativa") or "").strip()

        query = apply_prefeitura_scope(Prefeitura.query, current_user, Prefeitura.id).options(selectinload(Prefeitura.usuarios))
        from app.shared.municipality_visibility import visible_prefeitura_links
        query = visible_prefeitura_links(query, Prefeitura.id)

        if q:
            term = f"%{q}%"
            query = query.filter(
                or_(
                    id_search_clause(Prefeitura.id, q),
                    Prefeitura.nome.ilike(term),
                    Prefeitura.slug.ilike(term),
                )
            )

        if ativa == "1":
            query = query.filter(Prefeitura.ativa.is_(True))
        elif ativa == "0":
            query = query.filter(Prefeitura.ativa.is_(False))

        prefeituras = query.order_by(Prefeitura.nome.asc()).all()
        return render_template(
            "admin_prefeituras.html",
            prefeituras=prefeituras,
            q=q,
            ativa=ativa,
        )

    @bp.route("/admin/prefeituras/<int:id>/editar", methods=["GET", "POST"], endpoint="admin_prefeitura_editar")
    @login_required
    def admin_prefeitura_editar(id):
        if not _admin_only():
            return redirect(url_for("main.dashboard"))

        prefeitura = apply_prefeitura_scope(Prefeitura.query, current_user, Prefeitura.id).filter(Prefeitura.id == id).first_or_404()
        form = {
            "nome": prefeitura.nome or "",
            "slug": prefeitura.slug or "",
            "ativa": "1" if prefeitura.ativa else "0",
        }

        if request.method == "POST":
            nome = (request.form.get("nome") or "").strip()
            slug_raw = (request.form.get("slug") or "").strip()
            slug = _slugify_prefeitura(slug_raw or nome)
            ativa = (request.form.get("ativa") or "0") == "1"
            form = {
                "nome": nome,
                "slug": slug_raw,
                "ativa": "1" if ativa else "0",
            }

            if not nome:
                flash("Informe o nome da prefeitura.", "warning")
                return _render_admin_prefeitura_editar(prefeitura, form)
            if not slug:
                flash("Informe um slug valido.", "warning")
                return _render_admin_prefeitura_editar(prefeitura, form)

            existe_slug = Prefeitura.query.filter(Prefeitura.slug == slug, Prefeitura.id != prefeitura.id).first()
            if existe_slug:
                flash("Ja existe outra prefeitura com esse slug.", "danger")
                return _render_admin_prefeitura_editar(prefeitura, form)

            existe_nome = Prefeitura.query.filter(Prefeitura.nome == nome, Prefeitura.id != prefeitura.id).first()
            if existe_nome:
                flash("Ja existe outra prefeitura com esse nome.", "danger")
                return _render_admin_prefeitura_editar(prefeitura, form)

            prefeitura.nome = nome
            prefeitura.slug = slug
            prefeitura.ativa = ativa

            try:
                db.session.commit()
                flash("Prefeitura atualizada com sucesso!", "success")
                return redirect(url_for("main.admin_prefeituras"))
            except IntegrityError:
                db.session.rollback()
                flash("Nao foi possivel atualizar: nome ou slug ja utilizado.", "danger")
            except Exception:
                db.session.rollback()
                current_app.logger.exception("Erro ao atualizar prefeitura %s.", prefeitura.id)
                flash("Erro interno ao atualizar prefeitura. Tente novamente.", "danger")

            return _render_admin_prefeitura_editar(prefeitura, form)

        return _render_admin_prefeitura_editar(prefeitura, form)

    @bp.route("/admin/prefeituras/<int:id>/excluir", methods=["POST"], endpoint="admin_prefeitura_excluir")
    @login_required
    def admin_prefeitura_excluir(id):
        if not _admin_only():
            return redirect(url_for("main.dashboard"))

        prefeitura = apply_prefeitura_scope(Prefeitura.query, current_user, Prefeitura.id).filter(Prefeitura.id == id).first_or_404()
        linked = _prefeitura_dependency_labels(prefeitura)
        if linked:
            linked_preview = ", ".join(linked[:4])
            if len(linked) > 4:
                linked_preview = f"{linked_preview} e outros vinculos"
            flash(
                f"Nao e possivel excluir esta prefeitura porque ainda existem registros vinculados: {linked_preview}.",
                "danger",
            )
            return redirect(url_for("main.admin_prefeituras"))

        try:
            db.session.delete(prefeitura)
            db.session.commit()
            flash("Prefeitura excluida com sucesso!", "success")
        except IntegrityError:
            db.session.rollback()
            flash(
                "Nao foi possivel excluir a prefeitura porque ainda existem registros vinculados a ela no sistema.",
                "danger",
            )
        except Exception:
            db.session.rollback()
            current_app.logger.exception("Erro ao excluir prefeitura %s.", prefeitura.id)
            flash("Erro interno ao excluir prefeitura. Tente novamente.", "danger")

        return redirect(url_for("main.admin_prefeituras"))

    @bp.route("/admin/usuarios/novo", methods=["GET", "POST"], endpoint="admin_usuario_novo")
    @login_required
    def admin_usuario_novo():
        if not route_access(current_user, is_admin_global_user(current_user)):
            flash("Voce nao tem permissao para acessar esta pagina.", "danger")
            return redirect(url_for("main.dashboard"))

        prefeituras = apply_prefeitura_scope(Prefeitura.query, current_user, Prefeitura.id).filter(Prefeitura.ativa.is_(True)).order_by(Prefeitura.nome.asc()).all()
        errors = {}
        form = {}

        if request.method == "POST":
            nome = (request.form.get("nome") or "").strip()
            login = (request.form.get("login") or "").strip()
            tipo_usuario_form = (request.form.get("tipo_usuario") or "").strip().lower()
            tipo_usuario = normalize_admin_user_type(tipo_usuario_form)
            estagiario_dev = tipo_usuario_form == Usuario.PERFIL_ESTAGIARIO_DEV
            if not can_delegate_profile(current_user, tipo_usuario_form):
                abort(403)
            regiao = normalize_admin_user_regiao(
                tipo_usuario_form,
                (request.form.get("regiao") or "").strip() or None,
            )
            prefeitura_id = request.form.get("prefeitura_id", type=int)
            cioest_ids = request.form.getlist("prefeituras_cioest")
            if tipo_usuario == CIOEST_USER_TYPE:
                if not is_admin_global_user(current_user):
                    abort(403)
                prefeitura_id = None
            if not can_access_prefeitura(current_user, prefeitura_id):
                abort(403)
            codigo_setor = (request.form.get("codigo_setor") or "").strip() or None
            can_manage_work_flags = can_manage_user_work_flags(current_user)
            trabalha_oceano_azul = estagiario_dev or tipo_usuario == "manutencao" or (
                can_manage_work_flags and request.form.get("trabalha_oceano_azul") == "1"
            )
            _validar_perfil_desenvolvimento(tipo_usuario_form, trabalha_oceano_azul)
            trabalha_agro = can_manage_work_flags and request.form.get("trabalha_agro") == "1"
            suporte_operacional = request.form.get("suporte_operacional") == "1"
            suporte_tecnico = request.form.get("suporte_tecnico") == "1"
            senha = password_input(request.form.get("senha"))
            senha2 = password_input(request.form.get("senha2"))

            form = {
                "nome": nome,
                "login": login,
                "tipo_usuario": tipo_usuario_form,
                "regiao": regiao or "",
                "prefeitura_id": prefeitura_id or "",
                "prefeituras_cioest": cioest_ids,
                "codigo_setor": codigo_setor or "",
                "trabalha_oceano_azul": "1" if trabalha_oceano_azul else "",
                "trabalha_agro": "1" if trabalha_agro else "",
                "suporte_operacional": "1" if suporte_operacional else "",
                "suporte_tecnico": "1" if suporte_tecnico else "",
                "senha": senha,
                "senha2": senha2,
            }

            if tipo_usuario_form == TI_MANAGER_USER_TYPE and not can_assign_ti_manager_role(current_user):
                abort(403)
            if tipo_usuario == DEV_USER_TYPE and not can_assign_dev_role(current_user):
                errors["tipo_usuario"] = "Apenas um desenvolvedor pode criar outra conta dev."
                flash(errors["tipo_usuario"], "danger")
                return render_template(
                    "admin_usuario_novo.html",
                    errors=errors,
                    form=form,
                    prefeituras=prefeituras,
                    can_assign_dev=False,
                    can_assign_director=can_assign_director_role(current_user),
                    can_manage_work_flags=can_manage_work_flags,
                )
            if tipo_usuario_form == DIRECTOR_USER_TYPE and not can_assign_director_role(current_user):
                errors["tipo_usuario"] = "Apenas um desenvolvedor pode criar uma conta diretor."
                flash(errors["tipo_usuario"], "danger")
                return render_template(
                    "admin_usuario_novo.html",
                    errors=errors,
                    form=form,
                    prefeituras=prefeituras,
                    can_assign_dev=can_assign_dev_role(current_user),
                    can_assign_director=False,
                    can_manage_work_flags=can_manage_work_flags,
                )

            errors = validate_new_admin_user(
                nome,
                login,
                tipo_usuario_form,
                regiao,
                prefeitura_id,
                senha,
                senha2,
            )
            cioest_prefeituras = (
                validate_cioest_prefeituras(cioest_ids, prefeituras, errors)
                if tipo_usuario == CIOEST_USER_TYPE else []
            )
            if tipo_usuario in VEICULOS_SUPERVISOR_USER_TYPES:
                codigo_setor = None
            if errors:
                flash("Revise os campos destacados.", "warning")
                return render_template(
                    "admin_usuario_novo.html",
                    errors=errors,
                    form=form,
                    prefeituras=prefeituras,
                    can_assign_dev=can_assign_dev_role(current_user),
                    can_assign_director=can_assign_director_role(current_user),
                    can_manage_work_flags=can_manage_work_flags,
                )

            novo = Usuario(
                nome_uvis=nome,
                regiao=regiao,
                prefeitura_id=prefeitura_id,
                prefeituras_cioest=cioest_prefeituras,
                codigo_setor=codigo_setor,
                login=login,
                tipo_usuario=tipo_usuario,
                estagiario_dev=estagiario_dev,
                trabalha_oceano_azul=trabalha_oceano_azul,
                trabalha_agro=trabalha_agro,
                suporte_operacional=suporte_operacional,
                suporte_tecnico=suporte_tecnico,
            )
            novo.set_senha(senha)

            try:
                db.session.add(novo)
                
                # ➔ ADICIONADO AQUI: Garante que o supervisor criado tenha um piloto_id
                garantir_piloto_para_supervisor(novo)
                
                db.session.commit()
                flash("Usuario criado com sucesso!", "success")
                return redirect(url_for("main.admin_usuarios_listar"))
            except IntegrityError:
                db.session.rollback()
                errors["login"] = "Esse login ja esta em uso."
                flash(errors["login"], "danger")
            except Exception:
                db.session.rollback()
                current_app.logger.exception("Erro ao criar usuario administrativo.")
                flash("Erro interno ao criar o usuario. Tente novamente.", "danger")

        return render_template(
            "admin_usuario_novo.html",
            errors=errors,
            form=form,
            prefeituras=prefeituras,
            can_assign_dev=can_assign_dev_role(current_user),
            can_assign_director=can_assign_director_role(current_user),
            can_manage_work_flags=can_manage_user_work_flags(current_user),
        )

    @bp.route("/admin/usuarios", methods=["GET"], endpoint="admin_usuarios_listar")
    @login_required
    def admin_usuarios_listar():
        if not _admin_only():
            return redirect(url_for("main.dashboard"))

        q = (request.args.get("q") or "").strip()
        tipo = (request.args.get("tipo") or "").strip().lower()
        page = request.args.get("page", 1, type=int)

        query = build_admin_users_query(q, tipo).options(selectinload(Usuario.prefeituras_cioest))
        paginacao = apply_prefeitura_scope(query, current_user, Usuario.prefeitura_id).paginate(page=page, per_page=10, error_out=False)

        return render_template(
            "admin_usuarios_listar.html",
            usuarios=paginacao.items,
            paginacao=paginacao,
            q=q,
            tipo=tipo,
            can_manage_dev_accounts=is_dev_user(current_user),
        )

    @bp.route("/admin/usuarios/<int:id>/editar", methods=["GET", "POST"], endpoint="admin_usuario_editar")
    @login_required
    def admin_usuario_editar(id):
        if not route_access(current_user, is_admin_global_user(current_user)):
            abort(403)

        query = Usuario.query.filter(Usuario.id == id)
        if request.method == "POST":
            query = query.with_for_update(of=Usuario)
        usuario = query.first_or_404()
        prefeituras = apply_prefeitura_scope(Prefeitura.query, current_user, Prefeitura.id).filter(Prefeitura.ativa.is_(True)).order_by(Prefeitura.nome.asc()).all()
        if not is_admin_managed_user(usuario):
            flash("Registro invalido para edicao.", "warning")
            return redirect(url_for("main.admin_usuarios_listar"))
        if not can_manage_admin_user(current_user, usuario):
            abort(403)

        errors = {}
        form = {}

        if request.method == "POST":
            nome_uvis = (request.form.get("nome_uvis") or "").strip()
            login = (request.form.get("login") or "").strip()
            prefeitura_id = request.form.get("prefeitura_id", type=int)
            cioest_ids = request.form.getlist("prefeituras_cioest")
            codigo_setor = (request.form.get("codigo_setor") or "").strip() or None
            can_manage_work_flags = can_manage_user_work_flags(current_user)
            trabalha_agro = (
                request.form.get("trabalha_agro") == "1"
                if can_manage_work_flags
                else bool(usuario.trabalha_agro)
            )
            suporte_operacional = request.form.get("suporte_operacional") == "1"
            suporte_tecnico = request.form.get("suporte_tecnico") == "1"

            if usuario.id == current_user.id:
                tipo_usuario = usuario.tipo_usuario
                tipo_usuario_form = get_admin_user_type_form_value(usuario)
            else:
                tipo_usuario_form = (request.form.get("tipo_usuario") or "").strip().lower()
                tipo_usuario = normalize_admin_user_type(tipo_usuario_form)
                if tipo_usuario_form != get_admin_user_type_form_value(usuario):
                    require_permission(current_user, "sistema.usuarios.gerenciar")
                    if not can_delegate_profile(current_user, tipo_usuario_form):
                        abort(403)
                if tipo_usuario == DEV_USER_TYPE and not can_assign_dev_role(current_user):
                    abort(403)
                if tipo_usuario_form == DIRECTOR_USER_TYPE and not can_assign_director_role(current_user):
                    abort(403)
                if tipo_usuario_form == TI_MANAGER_USER_TYPE and not can_assign_ti_manager_role(current_user):
                    abort(403)
            estagiario_dev = tipo_usuario_form == Usuario.PERFIL_ESTAGIARIO_DEV
            if tipo_usuario == CIOEST_USER_TYPE:
                if not is_admin_global_user(current_user):
                    abort(403)
                prefeitura_id = None
            if not can_access_prefeitura(current_user, prefeitura_id):
                abort(403)
            trabalha_oceano_azul = (
                True if estagiario_dev or tipo_usuario == "manutencao" else (
                    request.form.get("trabalha_oceano_azul") == "1"
                    if can_manage_work_flags else bool(usuario.trabalha_oceano_azul)
                )
            )
            _validar_perfil_desenvolvimento(tipo_usuario_form, trabalha_oceano_azul, usuario)
            regiao = normalize_admin_user_regiao(
                tipo_usuario_form,
                (request.form.get("regiao") or "").strip() or None,
            )

            senha = password_input(request.form.get("senha"))
            senha2 = password_input(request.form.get("senha2"))

            form = {
                "nome_uvis": nome_uvis,
                "login": login,
                "regiao": regiao or "",
                "prefeitura_id": prefeitura_id or "",
                "prefeituras_cioest": cioest_ids,
                "codigo_setor": codigo_setor or "",
                "trabalha_oceano_azul": "1" if trabalha_oceano_azul else "",
                "trabalha_agro": "1" if trabalha_agro else "",
                "suporte_operacional": "1" if suporte_operacional else "",
                "suporte_tecnico": "1" if suporte_tecnico else "",
                "tipo_usuario": tipo_usuario_form,
            }

            errors = validate_edit_admin_user(
                nome_uvis=nome_uvis,
                login=login,
                tipo_usuario=tipo_usuario_form,
                regiao=regiao,
                prefeitura_id=prefeitura_id,
                senha=senha,
                senha2=senha2,
                usuario_id=usuario.id,
            )
            cioest_prefeituras = (
                validate_cioest_prefeituras(cioest_ids, prefeituras, errors)
                if tipo_usuario == CIOEST_USER_TYPE else []
            )
            if tipo_usuario in VEICULOS_SUPERVISOR_USER_TYPES:
                codigo_setor = usuario.codigo_setor if is_veiculos_supervisor(usuario) else None
            if errors:
                return render_template(
                    "admin_usuario_editar.html",
                    usuario=usuario,
                    errors=errors,
                    form=form,
                    prefeituras=prefeituras,
                    can_assign_dev=can_assign_dev_role(current_user),
                    can_assign_director=can_assign_director_role(current_user),
                    can_manage_work_flags=can_manage_work_flags,
                )

            usuario.nome_uvis = nome_uvis
            usuario.login = login
            usuario.regiao = regiao
            usuario.prefeitura_id = prefeitura_id
            if tipo_usuario == CIOEST_USER_TYPE or usuario.tipo_usuario == CIOEST_USER_TYPE:
                usuario.prefeituras_cioest = cioest_prefeituras
            usuario.codigo_setor = codigo_setor
            usuario.tipo_usuario = tipo_usuario
            usuario.estagiario_dev = estagiario_dev
            if is_veiculos_supervisor(usuario):
                usuario.codigo_setor = None
            usuario.trabalha_oceano_azul = trabalha_oceano_azul
            usuario.trabalha_agro = trabalha_agro
            usuario.suporte_operacional = suporte_operacional
            usuario.suporte_tecnico = suporte_tecnico

            if senha:
                usuario.set_senha(senha)

            try:
                # ➔ ADICIONADO AQUI: Garante piloto na edição, caso um utilizador comum mude para supervisor
                garantir_piloto_para_supervisor(usuario)
                
                db.session.commit()
                flash("Usuario atualizado com sucesso!", "success")
                return redirect(url_for("main.admin_usuarios_listar"))
            except IntegrityError:
                db.session.rollback()
                errors["login"] = "Esse login ja esta em uso."
            except Exception:
                db.session.rollback()
                current_app.logger.exception("Erro ao atualizar usuario administrativo %s.", usuario.id)
                flash("Erro interno ao atualizar o usuario. Tente novamente.", "danger")

            return render_template(
                "admin_usuario_editar.html",
                usuario=usuario,
                errors=errors,
                form=form,
                prefeituras=prefeituras,
                can_assign_dev=can_assign_dev_role(current_user),
                can_assign_director=can_assign_director_role(current_user),
                can_manage_work_flags=can_manage_work_flags,
            )

        form = {
            "nome_uvis": usuario.nome_uvis or "",
            "login": usuario.login or "",
            "regiao": usuario.regiao or "",
            "prefeitura_id": usuario.prefeitura_id or "",
            "prefeituras_cioest": [str(p.id) for p in usuario.prefeituras_cioest] if usuario.tipo_usuario == CIOEST_USER_TYPE else [],
            "codigo_setor": usuario.codigo_setor or "",
            "trabalha_oceano_azul": "1" if usuario.trabalha_oceano_azul else "",
            "trabalha_agro": "1" if usuario.trabalha_agro else "",
            "suporte_operacional": "1" if usuario.suporte_operacional else "",
            "suporte_tecnico": "1" if usuario.suporte_tecnico else "",
            "tipo_usuario": get_admin_user_type_form_value(usuario) or "operario",
        }

        return render_template(
            "admin_usuario_editar.html",
            usuario=usuario,
            errors=errors,
            form=form,
            prefeituras=prefeituras,
            can_assign_dev=can_assign_dev_role(current_user),
            can_assign_director=can_assign_director_role(current_user),
            can_manage_work_flags=can_manage_user_work_flags(current_user),
        )

    @bp.route("/admin/usuarios/<int:id>/reset_senha", methods=["POST"], endpoint="admin_usuario_reset_senha")
    @login_required
    def admin_usuario_reset_senha(id):
        if not _admin_only():
            return redirect(url_for("main.dashboard"))

        user = Usuario.query.get_or_404(id)
        if not is_admin_managed_user(user):
            flash("Usuario invalido.", "warning")
            return redirect(url_for("main.admin_usuarios_listar"))
        if not can_manage_admin_user(current_user, user):
            abort(403)

        senha = password_input(request.form.get("senha"))
        senha2 = password_input(request.form.get("senha2"))
        reset_error = validate_password_reset(
            senha,
            senha2,
            user_inputs=(user.nome_uvis, user.login, user.regiao, user.tipo_usuario),
        )
        if reset_error:
            flash(reset_error, "warning")
            return redirect(url_for("main.admin_usuarios_listar"))

        try:
            user.set_senha(senha)
            db.session.commit()
            flash("Senha atualizada com sucesso!", "success")
        except Exception:
            db.session.rollback()
            current_app.logger.exception("Erro ao redefinir senha do usuario %s.", user.id)
            flash("Erro interno ao atualizar a senha. Tente novamente.", "danger")

        return redirect(url_for("main.admin_usuarios_listar"))

    @bp.route("/admin/usuarios/<int:id>/excluir", methods=["POST"], endpoint="admin_usuario_excluir")
    @login_required
    def admin_usuario_excluir(id):
        if not _admin_only():
            return redirect(url_for("main.dashboard"))

        user = Usuario.query.get_or_404(id)
        if not is_admin_managed_user(user):
            flash("Usuario invalido.", "warning")
            return redirect(url_for("main.admin_usuarios_listar"))
        if not can_manage_admin_user(current_user, user):
            abort(403)

        if user.id == current_user.id:
            flash("Voce nao pode excluir seu proprio usuario.", "warning")
            return redirect(url_for("main.admin_usuarios_listar"))

        try:
            delete_admin_user(user)
            db.session.commit()
            flash("Usuario excluido com sucesso!", "success")
        except IntegrityError:
            db.session.rollback()
            flash("Nao foi possivel excluir o usuario porque ainda existem registros vinculados a ele no sistema.", "danger")
        except Exception:
            db.session.rollback()
            current_app.logger.exception("Erro ao excluir usuario administrativo %s.", user.id)
            flash("Erro interno ao excluir o usuario. Tente novamente.", "danger")

        return redirect(url_for("main.admin_usuarios_listar"))
