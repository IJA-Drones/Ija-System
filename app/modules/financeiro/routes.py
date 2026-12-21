from app.modules.gestao_ti.permissions import route_access
from app.modules.gestao_ti.permissions import active_configuration
from io import BytesIO
from uuid import uuid4
import warnings

from PIL import Image, UnidentifiedImageError
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from requests import RequestException
from app.shared.skybox import SkyboxError, stream_skybox_file
from app.modules.financeiro.logos import upload_company_logo, cleanup_company_logo
from app.extensions import db
from app.models import FinanceiroEmpresaPerfil, Prefeitura
from app.shared.formatters import only_digits
from app.shared.validators import validate_cnpj

from flask import flash, redirect, abort, current_app, g, render_template, request, url_for
from flask_login import current_user, login_required

from app.modules.financeiro.fiscal import FISCAL_FIELDS, REGIMES, UF_CODES, validate_fiscal_form, validate_municipio
from app.modules.financeiro.service import build_financeiro_empresas, build_financeiro_menu
from app.shared.access import can_access_financeiro_panel, can_manage_financeiro_settings, is_agro_finance_user
from app.shared.financeiro_navigation import is_financeiro_endpoint, is_financeiro_legacy_endpoint, is_financeiro_settings_endpoint


COMPANY_CONSULTATION_ENDPOINTS = {
    "relacionamentos": "main.agro_clientes_menu",
    "clientes": "main.agro_clientes_listar",
    "fornecedores": "main.agro_fornecedores_listar",
    "orcamentos": "main.agro_orcamentos_listar",
    "mapeamentos": "main.agro_orcamentos_template_mapeamento",
    "contratos": "main.agro_contratos_listar",
}
COMPANY_CLIENT_ENDPOINTS = {
    "main.agro_cliente_novo": "main.financeiro_empresa_cliente_novo",
    "main.agro_cliente_editar": "main.financeiro_empresa_cliente_editar",
    "main.agro_cliente_deletar": "main.financeiro_empresa_cliente_deletar",
}
SHARED_SUPPLIER_ENDPOINTS = {
    "main.agro_fornecedores_listar", "main.agro_fornecedor_novo",
    "main.agro_fornecedor_editar", "main.agro_fornecedor_deletar",
}
SHARED_FINANCE_ENDPOINTS = SHARED_SUPPLIER_ENDPOINTS | {
    "main.agro_contrato_comprovante_pagamento",
    "main.agro_contrato_comprovante_pagamento_upload",
    "main.agro_contrato_comprovante_pagamento_remover",
    "main.agro_contrato_pdf", "main.agro_orcamento_pdf", "main.agro_orcamento_anexo",
}
PREFEITURA_MAP_ENDPOINTS = {
    "main.mapa_relatorio", "main.heatmap_data", "main.consultar_endereco_geolocalizacao",
}


def _require_financeiro_access():
    if not route_access(current_user, can_access_financeiro_panel(current_user)):
        abort(403)


def _resolve_empresa(empresa_slug, *, existing_data=False):
    _require_financeiro_access()
    empresa = next((item for item in build_financeiro_empresas(current_user)
                    if item["slug"] == empresa_slug), None)
    if empresa is None:
        abort(404)
    if not empresa["disponivel"] or (existing_data and empresa["slug"] != "ija" and not empresa.get("prefeitura_id")):
        abort(403)
    return empresa


def _consulta_url(endpoint, **values):
    empresa = getattr(g, "financeiro_empresa", None)
    if empresa is None:
        return url_for(endpoint, **values)
    if endpoint == "main.admin_agro":
        return url_for("main.financeiro_empresa", empresa_slug=empresa["slug"])
    if endpoint in COMPANY_CLIENT_ENDPOINTS:
        return url_for(COMPANY_CLIENT_ENDPOINTS[endpoint], **{**values, "empresa_slug": empresa["slug"]})
    tipo = next((tipo for tipo, original in COMPANY_CONSULTATION_ENDPOINTS.items() if original == endpoint), None)
    if tipo is None:
        return url_for(endpoint, **values)
    params = {**values, "empresa_slug": empresa["slug"]}
    if tipo in {"relacionamentos", "clientes", "fornecedores"}:
        params.pop("aba", None)
        return url_for("main.financeiro_empresa_" + tipo, **params)
    params["aba"] = tipo
    return url_for("main.financeiro_empresa_comercial", **params)


def register_routes(bp):
    @bp.app_template_filter("financeiro_tipo_saida")
    def financeiro_tipo_saida(tipo):
        return {
            "DESPESA": "Despesa",
            "IMPOSTO": "Imposto",
            "RETENCAO": "Retenção",
            "OUTRA_SAIDA": "Outra saída",
        }.get(tipo, tipo)

    @bp.url_value_preprocessor
    def read_shared_financial_route(_endpoint, values):
        if values is not None:
            g.financeiro_rota_compartilhada = values.pop("_financeiro", False)

    @bp.before_request
    def restrict_financial_users_to_finance():
        if not current_user.is_authenticated:
            return None
        endpoint = request.endpoint or ""
        if g.get("financeiro_rota_compartilhada"):
            g.financeiro_empresa = _resolve_empresa(request.args.get("empresa") or "ija", existing_data=True)
            return None
        if endpoint in SHARED_SUPPLIER_ENDPOINTS and "empresa" in request.args:
            # O formulário pertence à empresa da URL, mesmo em outra aba.
            g.financeiro_empresa = _resolve_empresa(request.args["empresa"], existing_data=True)
            return None
        if not is_agro_finance_user(current_user):
            return None
        if endpoint in SHARED_FINANCE_ENDPOINTS:
            # Shared files/suppliers are needed by the existing finance screens.
            if active_configuration(current_user) is None or can_access_financeiro_panel(current_user):
                g.financeiro_empresa = _resolve_empresa("ija", existing_data=True)
            return None
        if active_configuration(current_user) is None and (endpoint in PREFEITURA_MAP_ENDPOINTS or (endpoint.startswith("main.agro_") and not is_financeiro_legacy_endpoint(endpoint))):
            abort(403)

    @bp.before_request
    def authorize_existing_financial_views():
        if not is_financeiro_legacy_endpoint(request.endpoint):
            return None
        if not current_user.is_authenticated:
            return current_app.login_manager.unauthorized()
        _require_financeiro_access()
        empresa_slug = request.args.get("empresa") or "ija"
        empresa = next((item for item in build_financeiro_empresas(current_user) if item["slug"] == empresa_slug), None)
        if empresa is None or not empresa["disponivel"]:
            abort(403)
        if is_financeiro_settings_endpoint(request.endpoint) and not route_access(current_user, can_manage_financeiro_settings(current_user)):
            abort(403)
        if request.method in {"GET", "HEAD"} and request.url_rule.rule.startswith("/agro/"):
            location = url_for(request.endpoint, **request.view_args)
            if request.query_string:
                location += "?" + request.query_string.decode("latin-1")
            return redirect(location)
        g.financeiro_empresa = empresa

    @bp.url_defaults
    def preserve_financeiro_empresa_context(endpoint, values):
        empresa = getattr(g, "financeiro_empresa", None)
        if not empresa:
            return
        if endpoint in SHARED_FINANCE_ENDPOINTS:
            values.setdefault("_financeiro", True)
            if endpoint in SHARED_SUPPLIER_ENDPOINTS or empresa["slug"] != "ija":
                values.setdefault("empresa", empresa["slug"])
        elif is_financeiro_legacy_endpoint(endpoint) and empresa["slug"] != "ija":
            values.setdefault("empresa", empresa["slug"])

    @bp.app_context_processor
    def inject_financeiro_access():
        return {
            "can_access_financeiro_panel": can_access_financeiro_panel,
            "can_manage_financeiro_settings": can_manage_financeiro_settings,
            "is_financeiro_endpoint": lambda endpoint: is_financeiro_endpoint(endpoint) or getattr(g, "financeiro_empresa", None) is not None or (active_configuration(current_user) is None and is_agro_finance_user(current_user)),
            "financeiro_empresa_atual": getattr(g, "financeiro_empresa", None),
            "build_financeiro_menu": build_financeiro_menu,
            "financeiro_consulta_url": _consulta_url,
        }

    @bp.after_request
    def prevent_financeiro_cache(response):
        if is_financeiro_endpoint(request.endpoint) or getattr(g, "financeiro_empresa", None) is not None:
            response.headers["Cache-Control"] = "private, no-store"
        return response

    @bp.route("/financeiro", methods=["GET"], endpoint="financeiro_central")
    @login_required
    def financeiro_central():
        _require_financeiro_access()
        empresas = build_financeiro_empresas(current_user)
        return render_template(
            "financeiro_central.html",
            empresas=empresas,
            total_empresas_disponiveis=sum(empresa["disponivel"] for empresa in empresas),
        )

    @bp.route("/financeiro/empresas/cadastrar", methods=["GET", "POST"], endpoint="financeiro_empresa_cadastrar")
    @login_required
    def financeiro_empresa_cadastrar():
        _require_financeiro_access()
        if not route_access(current_user, can_manage_financeiro_settings(current_user)):
            abort(403)
        if request.method == "GET":
            return render_template("financeiro_empresa_cadastrar.html", valores={})
        try:
            nome = request.form.get("nome", "").strip()
            razao = request.form.get("razao_social", "").strip()
            cnpj = only_digits(request.form.get("cnpj", ""))
            if not nome or len(nome) > 120 or not razao or len(razao) > 180:
                raise ValueError("Preencha o nome (até 120 caracteres) e a razão social (até 180).")
            if not validate_cnpj(cnpj):
                raise ValueError("Informe um CNPJ válido.")
            empresa_slug = uuid4().hex
            prefeitura = Prefeitura(nome=f"Financeiro · {nome} · {empresa_slug[:8]}",
                                    slug=f"financeiro-{empresa_slug}", ativa=False)
            db.session.add(prefeitura)
            db.session.flush()
            perfil = FinanceiroEmpresaPerfil(empresa_slug=empresa_slug, prefeitura_id=prefeitura.id,
                                             nome=nome, razao_social=razao, cnpj=cnpj, cadastrada=True)
            db.session.add(perfil)
            db.session.commit()
        except (ValueError, SQLAlchemyError) as exc:
            db.session.rollback()
            if isinstance(exc, ValueError):
                message = str(exc)
            elif isinstance(exc, IntegrityError):
                message = "Este CNPJ já está cadastrado em outra empresa."
            else:
                current_app.logger.exception("Falha ao cadastrar empresa.")
                message = "Não foi possível cadastrar. Tente novamente."
            flash(message, "warning")
            return render_template("financeiro_empresa_cadastrar.html", valores=request.form), 422
        flash("Empresa cadastrada. O cadastro fiscal e a logo são opcionais e podem ser preenchidos depois.", "success")
        return redirect(url_for("main.financeiro_empresa", empresa_slug=perfil.empresa_slug))

    @bp.route("/financeiro/empresas/<empresa_slug>", methods=["GET"], endpoint="financeiro_empresa")
    @login_required
    def financeiro_empresa(empresa_slug):
        empresa = _resolve_empresa(empresa_slug)
        g.financeiro_empresa = empresa
        # The company is resolved on every request from the URL and permissions.
        # No shared selected-company cookie can change another tab's context.
        return render_template("financeiro_empresa.html", empresa=empresa)

    @bp.route("/financeiro/empresas/<empresa_slug>/logo", methods=["GET"], endpoint="financeiro_empresa_logo")
    @login_required
    def financeiro_empresa_logo(empresa_slug):
        _resolve_empresa(empresa_slug)
        perfil = db.session.get(FinanceiroEmpresaPerfil, empresa_slug)
        if not perfil or not perfil.logo_path:
            abort(404)
        try:
            response = stream_skybox_file(perfil.logo_path, request.headers.get("Range"), as_attachment=False)
        except (SkyboxError, RequestException):
            current_app.logger.exception("Falha ao carregar logo da empresa no Skybox.")
            abort(502)
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @bp.route("/financeiro/empresas/<empresa_slug>/configuracoes", methods=["GET"], endpoint="financeiro_empresa_configuracoes")
    @login_required
    def financeiro_empresa_configuracoes(empresa_slug):
        g.financeiro_empresa = _resolve_empresa(empresa_slug)
        if not route_access(current_user, can_manage_financeiro_settings(current_user)):
            abort(403)
        secao = request.args.get("secao", "dados")
        if secao == "competencias" and empresa_slug == "ija":
            return current_app.view_functions["main.agro_financeiro_configuracoes"]()
        if secao not in {"dados", "layout", "fiscal"}:
            secao = "dados"
        return render_template("agro_financeiro_configuracoes.html", secao=secao, competencias=[], competencias_configuradas=[], fiscal=db.session.get(FinanceiroEmpresaPerfil, empresa_slug), fiscal_fields=FISCAL_FIELDS, regimes=REGIMES, ufs=sorted(UF_CODES))

    @bp.route("/financeiro/empresas/<empresa_slug>/configuracoes", methods=["POST"], endpoint="financeiro_empresa_configuracoes_salvar")
    @login_required
    def financeiro_empresa_configuracoes_salvar(empresa_slug):
        _resolve_empresa(empresa_slug)
        if not route_access(current_user, can_manage_financeiro_settings(current_user)):
            abort(403)
        secao = request.form.get("secao")
        destino = url_for("main.financeiro_empresa_configuracoes", empresa_slug=empresa_slug, secao=secao)
        perfil = db.session.get(FinanceiroEmpresaPerfil, empresa_slug)
        novo = perfil is None
        if novo:
            perfil = FinanceiroEmpresaPerfil(empresa_slug=empresa_slug)
        old_logo_path = perfil.logo_path
        uploaded_path = None
        try:
            if secao == "dados":
                nome = request.form.get("nome", "").strip()
                razao = request.form.get("razao_social", "").strip()
                cnpj = only_digits(request.form.get("cnpj", ""))
                if not nome or len(nome) > 120 or not razao or len(razao) > 180:
                    raise ValueError("Preencha o nome (até 120 caracteres) e a razão social (até 180).")
                # Preserve the initial demonstration document until replaced.
                demo = cnpj == "11111111000111" and not perfil.cnpj and empresa_slug == "ija"
                if not demo and not validate_cnpj(cnpj):
                    raise ValueError("Informe um CNPJ válido.")
                perfil.nome, perfil.razao_social = nome, razao
                perfil.cnpj = None if demo else cnpj
            elif secao == "fiscal":
                values = validate_fiscal_form(request.form)
                validate_municipio(values, perfil)
                for campo, valor in values.items():
                    setattr(perfil, campo, valor)
            elif secao == "layout":
                arquivo = request.files.get("logo")
                if request.form.get("remover_logo") == "1":
                    perfil.logo_path, perfil.tem_logo = None, False
                elif arquivo and arquivo.filename:
                    data = arquivo.stream.read(2 * 1024 * 1024 + 1)
                    if len(data) > 2 * 1024 * 1024:
                        raise ValueError("A logo deve ter no máximo 2 MB.")
                    try:
                        with warnings.catch_warnings():
                            warnings.simplefilter("error", Image.DecompressionBombWarning)
                            with Image.open(BytesIO(data)) as img:
                                if img.format not in {"PNG", "JPEG", "WEBP"} or img.width * img.height > 16000000:
                                    raise ValueError("Use uma imagem PNG, JPG ou WebP de até 16 megapixels.")
                                img.thumbnail((512, 512))
                                out = BytesIO()
                                img.convert("RGBA").save(out, format="PNG")
                                uploaded_path = upload_company_logo(empresa_slug, out.getvalue())
                                perfil.logo_path, perfil.tem_logo = uploaded_path, True
                    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, Image.DecompressionBombWarning):
                        raise ValueError("Não foi possível ler a imagem. Use PNG, JPG ou WebP.")
                else:
                    raise ValueError("Selecione uma imagem para salvar a logo.")
            else:
                abort(400)
            if novo:
                db.session.add(perfil)
            db.session.commit()
        except (ValueError, SQLAlchemyError, SkyboxError) as exc:
            db.session.rollback()
            cleanup_company_logo(uploaded_path)
            if isinstance(exc, (ValueError, SkyboxError)):
                message = str(exc)
            elif isinstance(exc, IntegrityError):
                message = "Este CNPJ já está cadastrado em outra empresa."
            else:
                current_app.logger.exception("Falha ao salvar configurações da empresa.")
                message = "Não foi possível salvar. Tente novamente."
            flash(message, "warning")
            if secao == "fiscal" and isinstance(exc, ValueError):
                g.financeiro_empresa = _resolve_empresa(empresa_slug)
                return render_template("agro_financeiro_configuracoes.html", secao="fiscal", fiscal=request.form,
                                       fiscal_fields=FISCAL_FIELDS, regimes=REGIMES, ufs=sorted(UF_CODES)), 422
            return redirect(destino)
        if secao == "layout" and old_logo_path != perfil.logo_path:
            cleanup_company_logo(old_logo_path)
        flash("Configurações da empresa salvas.", "success")
        return redirect(destino)

    def render_company_consulta(empresa_slug, tipo):
        empresa = _resolve_empresa(empresa_slug, existing_data=True)
        g.financeiro_empresa = empresa
        # Reuse the original controllers/templates; only company navigation changes.
        return current_app.view_functions[COMPANY_CONSULTATION_ENDPOINTS[tipo]]()

    @bp.route("/financeiro/empresas/<empresa_slug>/clientes", methods=["GET"], endpoint="financeiro_empresa_clientes")
    @login_required
    def financeiro_empresa_clientes(empresa_slug):
        return render_company_consulta(empresa_slug, "clientes")

    @bp.route("/financeiro/empresas/<empresa_slug>/clientes/cadastrar", methods=["GET", "POST"], endpoint="financeiro_empresa_cliente_novo")
    @login_required
    def financeiro_empresa_cliente_novo(empresa_slug):
        g.financeiro_empresa = _resolve_empresa(empresa_slug, existing_data=True)
        return current_app.view_functions["main.agro_cliente_novo"]()

    @bp.route("/financeiro/empresas/<empresa_slug>/clientes/<int:cliente_id>/editar", methods=["GET", "POST"],
              endpoint="financeiro_empresa_cliente_editar")
    @login_required
    def financeiro_empresa_cliente_editar(empresa_slug, cliente_id):
        g.financeiro_empresa = _resolve_empresa(empresa_slug, existing_data=True)
        return current_app.view_functions["main.agro_cliente_editar"](cliente_id)

    @bp.route("/financeiro/empresas/<empresa_slug>/clientes/<int:cliente_id>/deletar", methods=["POST"],
              endpoint="financeiro_empresa_cliente_deletar")
    @login_required
    def financeiro_empresa_cliente_deletar(empresa_slug, cliente_id):
        g.financeiro_empresa = _resolve_empresa(empresa_slug, existing_data=True)
        return current_app.view_functions["main.agro_cliente_deletar"](cliente_id)

    @bp.route("/financeiro/empresas/<empresa_slug>/relacionamentos", methods=["GET"], endpoint="financeiro_empresa_relacionamentos")
    @login_required
    def financeiro_empresa_relacionamentos(empresa_slug):
        return render_company_consulta(empresa_slug, "relacionamentos")

    @bp.route("/financeiro/empresas/<empresa_slug>/fornecedores", methods=["GET"], endpoint="financeiro_empresa_fornecedores")
    @login_required
    def financeiro_empresa_fornecedores(empresa_slug):
        return render_company_consulta(empresa_slug, "fornecedores")

    @bp.route("/financeiro/empresas/<empresa_slug>/comercial", methods=["GET"], endpoint="financeiro_empresa_comercial")
    @login_required
    def financeiro_empresa_comercial(empresa_slug):
        tipo = request.args.get("aba", "orcamentos")
        if tipo not in {"orcamentos", "mapeamentos", "contratos"}:
            abort(404)
        return render_company_consulta(empresa_slug, tipo)
