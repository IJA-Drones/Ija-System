from app.modules.gestao_ti.permissions import active_configuration, can_access_endpoint, has_permission, require_permission, route_access
import os
import math
import re
import calendar
import uuid
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from unicodedata import combining, normalize

from flask import abort, current_app, flash, g, jsonify, redirect, render_template, request, send_file, send_from_directory, url_for
from flask_login import current_user, login_required
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload, lazyload, selectinload
from werkzeug.utils import secure_filename

from app.extensions import db
from app.shared.file_recovery import save_file, remove_file
from app.shared.password_policy import password_input, validate_password
from app.models import (
    BancoAgro,
    ClienteAgro,
    ContratoAgro,
    EquipamentoAgro,
    EquipeAgro,
    FinanceiroAgro,
    FinanceiroAgroCaixaDiario,
    FinanceiroAgroCaixaAjuste,
    FinanceiroAgroCategoria,
    FinanceiroAgroCompetenciaControle,
    FinanceiroAgroEntrada,
    FinanceiroAgroSaida,
    FinanceiroAgroSubcategoria,
    FornecedorAgro,
    OrcamentoAgro,
    OrdemServicoAgro,
    PilotoAgro,
    RdMapeamentoAgro,
    Usuario,
)
from app.modules.agro import weather as agro_weather
from app.modules.agro.exporters import (
    build_contrato_agro_pdf,
    build_orcamento_agro_pdf,
    build_ordem_servico_agro_pdf,
    build_agro_relatorio_contas_pdf_export,
    merge_orcamento_agro_with_attachment,
)
from app.modules.agro.excel_exporters import (
    build_agro_dre_gerencial_excel_export,
    build_agro_fluxo_caixa_excel_export,
    build_agro_relatorio_contas_excel_export,
)
from app.modules.agro.bank_catalog import get_banco_agro_catalog, get_banco_agro_options
from app.modules.agro.finance_tax_form import (
    impostos_do_formulario,
    impostos_para_formulario,
    impostos_por_parcela,
    preparar_impostos,
)
from app.shared.finance_values import IMPOSTOS, LIMITE_MONETARIO, calcular_baixa, decimal_br, total_retido, valor_monetario
from app.modules.agro.service import (
    AGRO_CONTRATO_FILTRO_APROVADO_SEM_OS,
    SaldoBancarioForaDoLimite,
    agro_bool_label,
    agro_finance_competencia_prefeitura_id,
    build_agro_caixa_diario_report,
    build_agro_finance_competencia_settings,
    build_bancos_agro_query,
    build_contrato_agro_defaults,
    build_contratos_agro_comprovantes_query,
    build_contratos_agro_query,
    build_contratos_agro_aprovados_query,
    build_clientes_agro_query,
    build_endereco_agro,
    build_financeiro_agro_defaults,
    build_financeiro_agro_caixa_diario_query,
    build_financeiro_agro_entrada_query,
    build_financeiro_agro_query,
    build_financeiro_agro_saida_query,
    build_fornecedores_agro_query,
    clientes_agro_scope,
    empresa_cadastro_agro_slug,
    fornecedores_agro_scope,
    can_manage_agro_finance_settings,
    build_ordens_servico_agro_query,
    build_orcamentos_agro_query,
    can_access_agro_panel,
    can_access_agro_finance_panel,
    can_edit_agro_fornecedores,
    can_edit_agro_panel,
    can_edit_agro_finance_panel,
    can_user_write_agro_finance_competencia,
    get_os_agro_attachment_folder,
    get_agro_dashboard_context,
    get_agro_equipamentos_context,
    get_agro_equipes_context,
    get_agro_finance_dashboard_context,
    get_agro_finance_competencia_controle,
    is_financeiro_agro_only_user,
    recalculate_bancos_agro,
    remove_contrato_payment_receipt,
    remove_orcamento_attachment,
    resolve_contrato_payment_receipt,
    resolve_orcamento_attachment,
    save_contrato_payment_receipt,
    save_orcamento_attachment,
    build_rd_mapeamento_agro_defaults,
    serialize_contrato_agro_form,
    serialize_cliente_agro,
    serialize_fornecedor_agro,
    serialize_banco_agro_form,
    serialize_financeiro_agro_form,
    serialize_rd_mapeamento_agro_form,
    update_orcamento_snapshot_from_cliente,
)
from app.modules.agro.flight_logs_service import (
    build_agro_logs_excel_export,
    build_agro_flight_logs_context,
    can_access_agro_flight_logs,
    can_access_agro_kml_route,
    can_import_agro_flight_logs,
    get_agro_route_payload,
    import_agro_log_excel,
    import_agro_kml_files,
    link_agro_kml_route_to_os,
    unlink_agro_kml_route_from_os,
)
from app.shared.access import apply_prefeitura_scope, is_admin_global_user
from app.shared.financeiro_navigation import is_financeiro_legacy_endpoint
from app.shared.formatters import format_cep, format_currency_br, format_documento, format_phone_br, only_digits, parse_currency_br
from app.shared.query_filters import id_search_clause
from app.shared.skybox import SkyboxError, stream_skybox_file
from app.shared.validators import validate_documento


AGRO_SERVICO_OPTIONS = (
    OrcamentoAgro.SERVICO_MAPEAMENTO,
    OrcamentoAgro.SERVICO_MAPEAMENTO_PULVERIZACAO,
    OrcamentoAgro.SERVICO_PULVERIZACAO,
)

AGRO_CONTRATO_STATUS_OPTIONS = ContratoAgro.STATUS_OPTIONS
AGRO_OS_STATUS_OPTIONS = OrdemServicoAgro.STATUS_OPTIONS
AGRO_OS_NUMERIC_FIELDS = (
    "altura_voo_m",
    "largura_faixa_m",
    "temperatura_min_c",
    "temperatura_max_c",
    "umidade_min_pct",
    "umidade_max_pct",
    "vento_min_kmh",
    "vento_max_kmh",
    "area_total_ha",
    "total_calda_l",
    "media_aplicada_l_ha",
    "taxa_aplicacao_l_ha",
)
AGRO_RD_MAPEAMENTO_STATUS_OPTIONS = RdMapeamentoAgro.STATUS_OPTIONS
AGRO_RD_MAPEAMENTO_RESPOSTA_OPTIONS = RdMapeamentoAgro.RESPOSTA_OPTIONS
AGRO_FINANCEIRO_STATUS_OPTIONS = FinanceiroAgro.STATUS_OPTIONS
AGRO_FINANCEIRO_ENTRADA_STATUS_OPTIONS = FinanceiroAgroEntrada.STATUS_OPTIONS
AGRO_FINANCEIRO_SAIDA_STATUS_OPTIONS = FinanceiroAgroSaida.STATUS_OPTIONS
AGRO_FINANCEIRO_SAIDA_TIPO_OPTIONS = FinanceiroAgroSaida.TIPO_OPTIONS
AGRO_BANCO_TIPO_OPTIONS = BancoAgro.TIPO_OPTIONS
AGRO_CONCILIACAO_STATUS_OPTIONS = ("REALIZADO", "PENDENTE", "ATRASADO", "CANCELADO")
AGRO_CONCILIACAO_MOVIMENTO_OPTIONS = ("ENTRADA", "SAIDA")
AGRO_CONTAS_RECEBER_ORIGEM_OPTIONS = (
    ("recebivel", "Recebíveis de contrato"),
    ("entrada", "Entradas manuais"),
)
AGRO_OS_MAP_IMAGE_EXTENSIONS = {"png", "jpg", "jpeg"}
AGRO_FINANCEIRO_MAX_PARCELAS = 120

AGRO_FINANCEIRO_ENTRADA_ESTRUTURA = {
    "Entradas - Caixa": (
        "Desconto de Duplicata (+)",
        "Servicos",
        "Venda - Produtos",
        "Venda de Manutencao",
        "Consorcio - Fundo Reserva",
        "Estorno de Tarifa",
        "Socios - Aporte",
        "Vendas de Bens do Imobilizado",
        "Outras Entradas de Caixa",
    ),
    "Emprestimos e Financiamentos": (
        "Emprestimo (Capital de Giro) (+)",
        "Fomento (+)",
        "Outras Entradas Financeiras",
    ),
}

AGRO_FINANCEIRO_SAIDA_ESTRUTURA = {
    "Fornecedores": (
        "Fornecedores",
        "Materias para Revenda",
    ),
    "Despesas Administrativas": (
        "Energia Eletrica",
        "Agua",
        "Alimentacao",
        "Aluguel de Imovel",
        "Seguro de Imovel",
        "Pesquisa de Restritivos",
        "Material de Escritorio",
        "Sindicatos / Associacoes",
        "Seguranca e Vigilancia",
        "Cartorio",
        "Condominio",
        "Brindes e Premiacao",
        "Estacionamentos",
        "Doacoes",
        "Marcas e Patentes",
        "Material de Limpeza",
        "Motoboy",
        "Frete Nacional",
        "Frete Internacional",
        "Copa e Consumo",
        "Farmacia",
        "Mobilizacao - Obra",
        "Viagens e Representacao",
        "Passagens Aereas",
        "Hospedagem",
        "Marketing",
        "Informatica",
        "Internet",
        "Eqpto. de Informatica",
        "Telefone",
        "Mensalidade Sistema",
    ),
    "Folha de Pagamento": (
        "Salarios",
        "Hora Extra",
        "13 Salario",
        "Ferias",
        "Rescisao",
        "Seguro de Vida",
        "Assistencia Medica",
        "Assistencia Odontologica",
        "Bonus/Gratificacao",
        "Pensao Alimenticia",
        "Refeicao Funcionarios",
        "Reembolso",
        "Medicina do Trabalho",
        "IRRF Salarios",
        "INSS Folha",
        "FGTS",
        "Formacao Profissional",
        "Material de Seguranca (EPI)",
        "Recrutamento e Selecao",
        "Treinamento - Drones",
        "Transporte de Funcionarios",
        "Lavanderia",
        "Acordo Trabalhista",
        "Uniformes",
        "Dissidio",
    ),
    "Comissoes": (
        "Comissao de Captacao de Negocios",
        "Comissao de Vendas",
        "Comissao de Recuperacao de Credito",
        "Comissao de Consorcio (Fundo Reserva)",
        "Outras Comissoes",
    ),
    "Servicos de Terceiros": (
        "CREA",
        "Limpeza",
        "Servicos de Terceiros",
        "Mapeamento",
        "Honorarios Contabil / Consultoria",
        "Patrimonial",
        "Honorarios Juridicos",
        "Consultoria",
    ),
    "Locacao e Equipamentos": (
        "Locacao de Geradores",
        "Locacao de Impressora",
        "Locacao de Equipamentos",
        "Locacao de Computadores",
        "Manutencao de Equipamentos",
        "Combustiveis e Lubrificantes Eq",
    ),
    "Impostos / Retencao": (
        "INSS",
        "IRRF",
        "CSLL",
        "COFINS",
        "PIS/PASEP",
        "ISS",
        "ICMS",
        "Retencao Contrato",
    ),
}

AGRO_FINANCEIRO_CATEGORIA_TIPO_LABELS = {
    FinanceiroAgroCategoria.TIPO_ENTRADA: "Entrada",
    FinanceiroAgroCategoria.TIPO_SAIDA: "Saída",
}


def _query_args_without_page():
    args = request.args.to_dict(flat=True)
    args.pop("page", None)
    return args


def _redirect_back_to_agro(default_endpoint: str, **values):
    return redirect(request.referrer or url_for(default_endpoint, **values))


def _require_agro_access():
    if getattr(g, "financeiro_empresa", None) is not None and can_access_agro_finance_panel(current_user):
        return
    if request.endpoint == "main.agro_contrato_comprovante_pagamento":
        # Receipt files are shared by Finance and the operational contract view.
        if not route_access(current_user, can_access_agro_finance_panel(current_user) or can_access_agro_panel(current_user)):
            abort(403)
        return
    allowed = (can_access_agro_finance_panel(current_user)
               if is_financeiro_legacy_endpoint(request.endpoint)
               else can_access_agro_panel(current_user))
    if not route_access(current_user, allowed):
        abort(403)


def _require_agro_edit():
    if not route_access(current_user, can_edit_agro_panel(current_user)):
        abort(403)


def _can_enviar_agro_os(method="GET"):
    return getattr(current_user, "tipo_usuario", None) != "piloto_agro" and can_access_endpoint(
        current_user, "main.agro_os_enviar", method, legacy=can_edit_agro_panel(current_user),
    )


def _require_agro_finance_edit():
    if not route_access(current_user, can_edit_agro_finance_panel(current_user)):
        abort(403)


def _can_adjust_agro_caixa_balance():
    return can_manage_agro_finance_settings(current_user) and has_permission(
        current_user, "financeiro.caixa.operar", legacy=can_edit_agro_finance_panel(current_user)
    )


def _require_agro_fornecedor_edit():
    if not route_access(current_user, can_edit_agro_fornecedores(current_user)):
        abort(403)


def _require_agro_payment_receipt_edit():
    if not route_access(current_user, can_edit_agro_panel(current_user) or can_edit_agro_finance_panel(current_user)):
        abort(403)


def _require_agro_admin():
    if request.endpoint == "main.financeiro_empresa_comercial" and request.args.get("aba") == "mapeamentos" and getattr(g, "financeiro_empresa", None) is not None:
        return
    if not route_access(current_user, is_admin_global_user(current_user)):
        abort(403)


def _agro_finance_lock_message(ano: int | None, mes: int | None) -> str:
    if ano and mes:
        return f"A competência {mes:02d}/{ano} está bloqueada para lançamentos neste perfil."
    return "Esta competência está bloqueada para lançamentos neste perfil."


def _add_agro_finance_lock_error(errors: dict, field_name: str, ano: int | None, mes: int | None):
    if field_name not in errors:
        errors[field_name] = _agro_finance_lock_message(ano, mes)


def _enforce_agro_finance_lock_or_redirect(ano: int | None, mes: int | None, fallback_endpoint: str, **values):
    if can_user_write_agro_finance_competencia(current_user, ano, mes):
        return None

    flash(_agro_finance_lock_message(ano, mes), "warning")
    return redirect(url_for(fallback_endpoint, **values))


def _enforce_agro_caixa_open_or_redirect(origem_label: str):
    hoje = datetime.now().date()
    report = build_agro_caixa_diario_report(current_user, data_caixa=hoje)
    if report.get("caixa_aberto"):
        return None

    caixa_status = "fechado" if report.get("caixa_fechado") else "nao_aberto"
    flash(
        f"{origem_label}: o caixa do dia precisa estar aberto antes de qualquer movimentação financeira.",
        "warning",
    )

    target_url = url_for(
        "main.agro_caixa_diario",
        data_caixa=hoje.isoformat(),
        caixa_required="1",
        caixa_status=caixa_status,
        origem=origem_label,
    )
    target_url = f"{target_url}#abrir-caixa-form"
    return redirect(target_url)


def _require_piloto_agro():
    if not route_access(current_user, getattr(current_user, 'tipo_usuario', None) == 'piloto_agro'):
        abort(403)


def _get_cliente_agro_or_404(cliente_id: int):
    return clientes_agro_scope(current_user).filter_by(id=cliente_id).first_or_404()


def _get_cliente_agro(cliente_id: int | None):
    if not cliente_id:
        return None
    return clientes_agro_scope(current_user).filter_by(id=cliente_id).first()


def _cliente_endpoint(acao):
    prefixo = "main.financeiro_empresa_cliente_" if getattr(g, "financeiro_empresa", None) else "main.agro_cliente_"
    return prefixo + acao


def _can_create_cliente_agro(method="GET"):
    allowed = can_edit_agro_panel(current_user)
    if getattr(g, "financeiro_empresa", None):
        allowed = allowed or can_edit_agro_finance_panel(current_user)
    return can_access_endpoint(current_user, _cliente_endpoint("novo"), method, legacy=allowed)


def _redirect_clientes_agro():
    empresa = getattr(g, "financeiro_empresa", None)
    if empresa:
        return redirect(url_for("main.financeiro_empresa_clientes", empresa_slug=empresa["slug"]))
    return redirect(url_for("main.agro_clientes_listar"))


def _get_fornecedor_agro_or_404(fornecedor_id: int):
    return fornecedores_agro_scope(current_user).filter_by(id=fornecedor_id).first_or_404()


def _get_fornecedor_agro(fornecedor_id: int | None):
    if not fornecedor_id:
        return None
    return fornecedores_agro_scope(current_user).filter_by(id=fornecedor_id).first()


def _get_banco_agro_or_404(banco_id: int):
    query = apply_prefeitura_scope(BancoAgro.query, current_user, BancoAgro.prefeitura_id)
    return query.filter(BancoAgro.id == banco_id).first_or_404()


def _get_banco_agro(banco_id: int | None):
    if not banco_id:
        return None
    query = apply_prefeitura_scope(BancoAgro.query, current_user, BancoAgro.prefeitura_id)
    return query.filter(BancoAgro.id == banco_id).first()


def _get_orcamento_agro_or_404(orcamento_id: int):
    query = apply_prefeitura_scope(OrcamentoAgro.query, current_user, OrcamentoAgro.prefeitura_id)
    return query.filter(OrcamentoAgro.id == orcamento_id).first_or_404()


def _get_contrato_agro_or_404(contrato_id: int, *, bloquear=False):
    query = apply_prefeitura_scope(ContratoAgro.query, current_user, ContratoAgro.prefeitura_id)
    if bloquear:
        query = query.with_for_update(of=ContratoAgro)
    return query.filter(ContratoAgro.id == contrato_id).first_or_404()


def _get_equipe_agro_or_404(equipe_id: int):
    query = apply_prefeitura_scope(EquipeAgro.query, current_user, EquipeAgro.prefeitura_id)
    return query.filter(EquipeAgro.id == equipe_id).first_or_404()


def _build_agro_equipes_ativas():
    return (
        apply_prefeitura_scope(EquipeAgro.query, current_user, EquipeAgro.prefeitura_id)
        .filter(EquipeAgro.ativa.is_(True))
        .order_by(EquipeAgro.nome.asc(), EquipeAgro.id.asc())
        .all()
    )


def _get_piloto_agro_or_404(piloto_id: int):
    query = apply_prefeitura_scope(PilotoAgro.query, current_user, PilotoAgro.prefeitura_id)
    return query.filter(PilotoAgro.id == piloto_id).first_or_404()


def _get_equipamento_agro_or_404(equipamento_id: int):
    query = apply_prefeitura_scope(EquipamentoAgro.query, current_user, EquipamentoAgro.prefeitura_id)
    return query.filter(EquipamentoAgro.id == equipamento_id).first_or_404()


def _get_os_agro_or_404(os_id: int):
    query = apply_prefeitura_scope(OrdemServicoAgro.query, current_user, OrdemServicoAgro.prefeitura_id)
    return query.filter(OrdemServicoAgro.id == os_id).first_or_404()


def _get_financeiro_agro_or_404(lancamento_id: int, *, bloquear=False):
    query = apply_prefeitura_scope(FinanceiroAgro.query.options(lazyload("*")), current_user, FinanceiroAgro.prefeitura_id)
    if bloquear:
        query = query.with_for_update(of=FinanceiroAgro).populate_existing()
    return query.filter(FinanceiroAgro.id == lancamento_id).first_or_404()


def _get_financeiro_agro_caixa_diario_or_404(caixa_id: int):
    query = apply_prefeitura_scope(FinanceiroAgroCaixaDiario.query, current_user, FinanceiroAgroCaixaDiario.prefeitura_id)
    return query.filter(FinanceiroAgroCaixaDiario.id == caixa_id).first_or_404()


def _current_user_display_name():
    for value in (
        getattr(current_user, "nome_uvis", None),
        getattr(current_user, "equipe_uvis_nome", None),
        getattr(current_user, "login", None),
    ):
        text = (value or "").strip()
        if text:
            return text
    return "Nao informado"


def _active_agro_prefeitura_id():
    """Use the selected workspace, preserving the municipal scope of legacy IJA records."""
    empresa = getattr(g, "financeiro_empresa", None)
    tenant_usuario = getattr(current_user, "prefeitura_id", None)
    if empresa and empresa["slug"] == "ija":
        return empresa.get("prefeitura_ija_do_usuario", tenant_usuario)
    return empresa["prefeitura_id"] if empresa and empresa.get("prefeitura_id") is not None else tenant_usuario


def _get_logged_piloto_agro():
    return getattr(current_user, "piloto_agro", None)


def _build_piloto_agro_contratos_query(piloto, q: str = ""):
    equipe_id = getattr(piloto, "equipe_agro_id", None)

    if not equipe_id:
        return ContratoAgro.query.filter(db.false())

    query = ContratoAgro.query.options(
        joinedload(ContratoAgro.orcamento),
        joinedload(ContratoAgro.equipe),
        selectinload(ContratoAgro.ordens_servico),
    ).filter(
        ContratoAgro.status == ContratoAgro.STATUS_APROVADO,
        ContratoAgro.equipe_agro_id == equipe_id,
    )

    if q:
        like = f"%{q}%"
        query = query.join(ContratoAgro.orcamento).filter(
            or_(
                id_search_clause(ContratoAgro.id, q),
                id_search_clause(OrcamentoAgro.id, q),
                ContratoAgro.contratante_nome.ilike(like),
                ContratoAgro.propriedade_nome.ilike(like),
                OrcamentoAgro.cliente_nome.ilike(like),
                OrcamentoAgro.nome_fazenda.ilike(like),
                OrcamentoAgro.protocolo.ilike(like),
            )
        )

    return query.order_by(ContratoAgro.atualizado_em.desc(), ContratoAgro.id.desc())


def _get_contrato_agro_for_piloto_or_404(contrato_id: int, piloto, *, bloquear=False):
    query = _build_piloto_agro_contratos_query(piloto)
    if bloquear:
        query = query.with_for_update(of=ContratoAgro)
    return query.filter(ContratoAgro.id == contrato_id).first_or_404()


def _build_piloto_agro_ordens_servico_query(piloto, q: str = "", status: str = ""):
    equipe_id = getattr(piloto, "equipe_agro_id", None)

    if not equipe_id:
        return OrdemServicoAgro.query.filter(db.false())

    query = OrdemServicoAgro.query.options(
        joinedload(OrdemServicoAgro.contrato).joinedload(ContratoAgro.orcamento),
        joinedload(OrdemServicoAgro.equipe).joinedload(EquipeAgro.pilotos),
        joinedload(OrdemServicoAgro.piloto),
        joinedload(OrdemServicoAgro.drone_pulverizacao),
        joinedload(OrdemServicoAgro.drone_mapeamento),
    ).filter(OrdemServicoAgro.equipe_agro_id == equipe_id)

    if q:
        like = f"%{q}%"
        query = query.filter(
            or_(
                id_search_clause(OrdemServicoAgro.id, q),
                id_search_clause(OrdemServicoAgro.contrato_agro_id, q),
                OrdemServicoAgro.identificador_os.ilike(like),
                OrdemServicoAgro.cliente_nome.ilike(like),
                OrdemServicoAgro.propriedade_nome.ilike(like),
                OrdemServicoAgro.protocolo.ilike(like),
            )
        )

    if status:
        query = query.filter(OrdemServicoAgro.status == status)

    return query.order_by(
        OrdemServicoAgro.data_aplicacao.desc().nullslast(),
        OrdemServicoAgro.atualizado_em.desc(),
        OrdemServicoAgro.id.desc(),
    )


def _get_os_agro_for_piloto_or_404(os_id: int, piloto):
    return _build_piloto_agro_ordens_servico_query(piloto).filter(OrdemServicoAgro.id == os_id).first_or_404()


def _build_latest_os_by_contrato(contratos):
    latest_os = {}
    for contrato in contratos:
        if contrato.ordens_servico:
            latest_os[contrato.id] = max(
                contrato.ordens_servico,
                key=lambda item: (item.criado_em or datetime.min, item.id),
            )
    return latest_os


def _build_os_agro_form_options(*, piloto_logado=None):
    if piloto_logado is not None:
        equipe = piloto_logado.equipe
        equipes = [equipe] if equipe is not None else []
        pilotos = [piloto_logado]
        if equipe is None:
            return equipes, pilotos, []

        equipamentos = (
            apply_prefeitura_scope(EquipamentoAgro.query, current_user, EquipamentoAgro.prefeitura_id)
            .filter(EquipamentoAgro.equipe_agro_id == equipe.id)
            .order_by(EquipamentoAgro.identificacao.asc(), EquipamentoAgro.id.asc())
            .all()
        )
        return equipes, pilotos, equipamentos

    equipes = _build_agro_equipes_ativas()
    pilotos = (
        apply_prefeitura_scope(PilotoAgro.query, current_user, PilotoAgro.prefeitura_id)
        .filter(PilotoAgro.ativo.is_(True))
        .order_by(PilotoAgro.nome.asc())
        .all()
    )
    equipamentos = (
        apply_prefeitura_scope(EquipamentoAgro.query, current_user, EquipamentoAgro.prefeitura_id)
        .order_by(EquipamentoAgro.identificacao.asc(), EquipamentoAgro.id.asc())
        .all()
    )
    return equipes, pilotos, equipamentos


def _equipamento_agro_pode_ser_drone(equipamento, *, funcao_operacional=None):
    if equipamento is None:
        return False

    tipo = (equipamento.tipo or "").strip().lower()
    funcao = (equipamento.funcao_operacional or "").strip().lower()
    if "bateria" in tipo:
        return False
    if funcao_operacional is not None and funcao != funcao_operacional.strip().lower():
        return False
    return "drone" in tipo or funcao in {"pulverizacao", "mapeamento", "apoio"}


def _build_orcamento_agro_drone_options(*, funcao_operacional=None):
    equipamentos = (
        apply_prefeitura_scope(EquipamentoAgro.query, current_user, EquipamentoAgro.prefeitura_id)
        .order_by(EquipamentoAgro.identificacao.asc(), EquipamentoAgro.id.asc())
        .all()
    )
    drones = [item for item in equipamentos if _equipamento_agro_pode_ser_drone(item)]
    if funcao_operacional:
        filtro = funcao_operacional.strip().lower()
        drones = [
            item for item in drones
            if (item.funcao_operacional or "").strip().lower() == filtro
        ]
    return drones


def _build_orcamento_agro_form_context(
    *,
    modo,
    form,
    errors,
    clientes,
    drones_agro,
    drones_mapeamento_agro,
    orcamento=None,
):
    return {
        "modo": modo,
        "form": form,
        "errors": errors,
        "clientes": clientes,
        "servico_options": AGRO_SERVICO_OPTIONS,
        "drones_agro": drones_agro,
        "drones_mapeamento_agro": drones_mapeamento_agro,
        "drones_agro_meta": {item.id: _build_equipamento_agro_meta(item) for item in drones_agro},
        "drones_mapeamento_agro_meta": {item.id: _build_equipamento_agro_meta(item) for item in drones_mapeamento_agro},
        "orcamento": orcamento,
    }


def _build_os_agro_form_context(
    *,
    modo,
    contrato,
    form,
    errors,
    equipes,
    pilotos,
    equipamentos,
    ordem_servico=None,
    pilot_form_mode=False,
    piloto_logado=None,
):
    return {
        "modo": modo,
        "contrato": contrato,
        "ordem_servico": ordem_servico,
        "area_os": _build_agro_os_area_summary(contrato, excluir_os=ordem_servico),
        "form": form,
        "errors": errors,
        "equipes": equipes,
        "pilotos": pilotos,
        "equipamentos": equipamentos,
        "equipamentos_pulverizacao": [
            item for item in equipamentos
            if _equipamento_agro_pode_ser_drone(item, funcao_operacional="pulverizacao")
        ],
        "equipamentos_mapeamento": [
            item for item in equipamentos
            if _equipamento_agro_pode_ser_drone(item, funcao_operacional="mapeamento")
        ],
        "equipamentos_meta": {item.id: _build_equipamento_agro_meta(item) for item in equipamentos},
        "status_options": AGRO_OS_STATUS_OPTIONS,
        "pilot_form_mode": pilot_form_mode,
        "piloto_logado": piloto_logado,
    }


def _build_financeiro_agro_form_context(*, modo, form, errors, contratos, bancos, lancamento=None):
    contratos_defaults = {str(contrato.id): build_financeiro_agro_defaults(contrato) for contrato in contratos}
    return {
        "modo": modo,
        "form": form,
        "errors": errors,
        "contratos": contratos,
        "bancos": bancos,
        "contratos_defaults": contratos_defaults,
        "impostos_opcoes": IMPOSTOS,
        "status_options": AGRO_FINANCEIRO_STATUS_OPTIONS,
        "lancamento": lancamento,
    }


def _get_financeiro_agro_received_contract_ids(user, *, exclude_lancamento_id=None):
    query = db.session.query(FinanceiroAgro.contrato_agro_id).distinct()
    query = apply_prefeitura_scope(query, user, FinanceiroAgro.prefeitura_id)
    query = query.filter(
        db.or_(
            FinanceiroAgro.status == FinanceiroAgro.STATUS_RECEBIDO,
            FinanceiroAgro.data_recebimento.isnot(None),
        )
    )
    if exclude_lancamento_id is not None:
        query = query.filter(FinanceiroAgro.id != exclude_lancamento_id)
    return {contrato_id for contrato_id, in query.all() if contrato_id is not None}


def _get_latest_agro_ordem_servico(contrato):
    if not contrato or not getattr(contrato, "ordens_servico", None):
        return None
    return max(
        contrato.ordens_servico,
        key=lambda item: (item.data_aplicacao or datetime.min.date(), item.id),
    )


def _build_financeiro_agro_contratos_disponiveis(
    user,
    *,
    include_contrato_id=None,
    exclude_lancamento_id=None,
):
    contratos = build_contratos_agro_query(user).all()
    contratos_recebidos_ids = _get_financeiro_agro_received_contract_ids(
        user,
        exclude_lancamento_id=exclude_lancamento_id,
    )
    contratos_disponiveis = [
        contrato
        for contrato in contratos
        if contrato.id == include_contrato_id or contrato.id not in contratos_recebidos_ids
    ]
    return contratos_disponiveis, contratos_recebidos_ids


def _mapping_to_choice_list(mapping):
    return [{"categoria": categoria, "subcategorias": list(subcategorias)} for categoria, subcategorias in mapping.items()]


def _get_agro_categoria_tipo_mapping(tipo_movimento):
    if tipo_movimento == FinanceiroAgroCategoria.TIPO_ENTRADA:
        return AGRO_FINANCEIRO_ENTRADA_ESTRUTURA
    if tipo_movimento == FinanceiroAgroCategoria.TIPO_SAIDA:
        return AGRO_FINANCEIRO_SAIDA_ESTRUTURA
    return {}


def _agro_categoria_scope_filter(model):
    prefeitura_id = _active_agro_prefeitura_id()
    empresa = getattr(g, "financeiro_empresa", None)
    if prefeitura_id is None or (is_admin_global_user(current_user) and not empresa):
        return True
    return or_(model.prefeitura_id.is_(None), model.prefeitura_id == prefeitura_id)


def _build_financeiro_agro_categoria_base_query(tipo_movimento="", *, include_inactive=False):
    query = FinanceiroAgroCategoria.query
    scope_filter = _agro_categoria_scope_filter(FinanceiroAgroCategoria)
    if scope_filter is not True:
        query = query.filter(scope_filter)

    tipo_movimento = (tipo_movimento or "").strip().upper()
    if tipo_movimento in FinanceiroAgroCategoria.TIPO_OPTIONS:
        query = query.filter(FinanceiroAgroCategoria.tipo_movimento == tipo_movimento)

    if not include_inactive:
        query = query.filter(FinanceiroAgroCategoria.ativo.is_(True))

    return query


def _find_financeiro_agro_categoria(tipo_movimento, nome, *, prefeitura_id=None):
    nome = (nome or "").strip()
    tipo_movimento = (tipo_movimento or "").strip().upper()
    if not nome or tipo_movimento not in FinanceiroAgroCategoria.TIPO_OPTIONS:
        return None

    return (
        FinanceiroAgroCategoria.query
        .filter(
            FinanceiroAgroCategoria.prefeitura_id == prefeitura_id,
            FinanceiroAgroCategoria.tipo_movimento == tipo_movimento,
            db.func.lower(FinanceiroAgroCategoria.nome) == nome.lower(),
        )
        .first()
    )


def _find_financeiro_agro_subcategoria(categoria, nome):
    nome = (nome or "").strip()
    if categoria is None or not nome:
        return None

    return (
        FinanceiroAgroSubcategoria.query
        .filter(
            FinanceiroAgroSubcategoria.categoria_id == categoria.id,
            db.func.lower(FinanceiroAgroSubcategoria.nome) == nome.lower(),
        )
        .first()
    )


def _ensure_financeiro_agro_categoria_subcategoria(tipo_movimento, categoria_nome, subcategoria_nome, *, commit=False):
    categoria_nome = (categoria_nome or "").strip()
    subcategoria_nome = (subcategoria_nome or "").strip()
    tipo_movimento = (tipo_movimento or "").strip().upper()
    if not categoria_nome or not subcategoria_nome or tipo_movimento not in FinanceiroAgroCategoria.TIPO_OPTIONS:
        return None, None

    prefeitura_id = _active_agro_prefeitura_id()
    categoria = _find_financeiro_agro_categoria(tipo_movimento, categoria_nome, prefeitura_id=prefeitura_id)
    if categoria is None:
        categoria = _find_financeiro_agro_categoria(tipo_movimento, categoria_nome, prefeitura_id=None)

    if categoria is None or (categoria.prefeitura_id is None and prefeitura_id is not None):
        categoria = FinanceiroAgroCategoria(
            prefeitura_id=prefeitura_id,
            tipo_movimento=tipo_movimento,
            nome=categoria_nome,
            ativo=True,
        )
        db.session.add(categoria)
        db.session.flush()
    elif not categoria.ativo:
        categoria.ativo = True

    subcategoria = _find_financeiro_agro_subcategoria(categoria, subcategoria_nome)
    if subcategoria is None:
        subcategoria = FinanceiroAgroSubcategoria(
            categoria_id=categoria.id,
            nome=subcategoria_nome,
            ativo=True,
        )
        db.session.add(subcategoria)
    elif not subcategoria.ativo:
        subcategoria.ativo = True

    if commit:
        db.session.commit()

    return categoria, subcategoria


def _resolve_categoria_for_subcategoria(tipo_movimento, subcategoria):
    subcategoria = (subcategoria or "").strip()
    if not subcategoria:
        return ""

    mapping = _get_agro_categoria_tipo_mapping(tipo_movimento)
    for mapped_categoria, mapped_subcategorias in mapping.items():
        if subcategoria in mapped_subcategorias:
            return mapped_categoria

    query = (
        FinanceiroAgroSubcategoria.query
        .join(FinanceiroAgroCategoria)
        .filter(
            FinanceiroAgroCategoria.tipo_movimento == tipo_movimento,
            FinanceiroAgroCategoria.ativo.is_(True),
            FinanceiroAgroSubcategoria.ativo.is_(True),
            db.func.lower(FinanceiroAgroSubcategoria.nome) == subcategoria.lower(),
        )
        .order_by(FinanceiroAgroCategoria.prefeitura_id.desc(), FinanceiroAgroCategoria.nome.asc())
    )
    scope_filter = _agro_categoria_scope_filter(FinanceiroAgroCategoria)
    if scope_filter is not True:
        query = query.filter(scope_filter)

    item = query.first()
    return item.categoria.nome if item and item.categoria else ""


def _build_categoria_subcategoria_choices(mapping, model, *, tipo_movimento, current_categoria="", current_subcategoria=""):
    categoria_options = []
    subcategoria_options = []
    seen_categorias = set()
    seen_subcategorias = set()

    def add_categoria(categoria):
        categoria = (categoria or "").strip()
        if not categoria:
            return
        key = categoria.casefold()
        if key not in seen_categorias:
            seen_categorias.add(key)
            categoria_options.append(categoria)

    def add_subcategoria(categoria, subcategoria):
        categoria = (categoria or "").strip()
        subcategoria = (subcategoria or "").strip()
        if not categoria or not subcategoria:
            return
        key = (subcategoria.casefold(), categoria.casefold())
        if key not in seen_subcategorias:
            seen_subcategorias.add(key)
            subcategoria_options.append({"subcategoria": subcategoria, "categoria": categoria})

    for categoria, subcategorias in mapping.items():
        add_categoria(categoria)
        for subcategoria in subcategorias:
            add_subcategoria(categoria, subcategoria)

    categorias_db = (
        _build_financeiro_agro_categoria_base_query(tipo_movimento)
        .order_by(FinanceiroAgroCategoria.nome.asc())
        .all()
    )
    for categoria_db in categorias_db:
        add_categoria(categoria_db.nome)
        for subcategoria_db in categoria_db.subcategorias:
            if subcategoria_db.ativo:
                add_subcategoria(categoria_db.nome, subcategoria_db.nome)

    rows = (
        apply_prefeitura_scope(model.query, current_user, model.prefeitura_id)
        .with_entities(model.categoria, model.subcategoria)
        .filter(model.categoria.isnot(None))
        .order_by(model.categoria.asc(), model.subcategoria.asc())
        .distinct()
        .all()
    )
    for categoria, subcategoria in rows:
        add_categoria(categoria)
        add_subcategoria(categoria, subcategoria)

    add_categoria(current_categoria)
    add_subcategoria(current_categoria, current_subcategoria)

    return {
        "categoria_options": categoria_options,
        "subcategoria_options": subcategoria_options,
        "categoria_map": _mapping_to_choice_list(mapping),
    }


def _build_financeiro_agro_entrada_form_context(*, modo, form, errors, clientes, bancos, lancamento=None):
    choices = _build_categoria_subcategoria_choices(
        AGRO_FINANCEIRO_ENTRADA_ESTRUTURA,
        FinanceiroAgroEntrada,
        tipo_movimento=FinanceiroAgroCategoria.TIPO_ENTRADA,
        current_categoria=form.get("categoria"),
        current_subcategoria=form.get("subcategoria"),
    )
    return {
        "modo": modo,
        "form": form,
        "errors": errors,
        "clientes": clientes,
        "bancos": bancos,
        "clientes_json": [serialize_cliente_agro(cliente) for cliente in clientes],
        **choices,
        "impostos_opcoes": IMPOSTOS,
        "status_options": AGRO_FINANCEIRO_ENTRADA_STATUS_OPTIONS,
        "lancamento": lancamento,
    }


def _build_financeiro_agro_saida_form_context(*, modo, form, errors, fornecedores, bancos, lancamento=None):
    choices = _build_categoria_subcategoria_choices(
        AGRO_FINANCEIRO_SAIDA_ESTRUTURA,
        FinanceiroAgroSaida,
        tipo_movimento=FinanceiroAgroCategoria.TIPO_SAIDA,
        current_categoria=form.get("categoria"),
        current_subcategoria=form.get("subcategoria"),
    )
    return {
        "modo": modo,
        "form": form,
        "errors": errors,
        "fornecedores": fornecedores,
        "bancos": bancos,
        "fornecedores_json": [serialize_fornecedor_agro(fornecedor) for fornecedor in fornecedores],
        **choices,
        "impostos_opcoes": IMPOSTOS,
        "status_options": AGRO_FINANCEIRO_SAIDA_STATUS_OPTIONS,
        "tipo_options": AGRO_FINANCEIRO_SAIDA_TIPO_OPTIONS,
        "lancamento": lancamento,
    }


def _parse_positive_int(raw_value):
    raw_value = (raw_value or "").strip()
    if not raw_value:
        return None
    try:
        value = int(raw_value)
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


def _add_months_preserving_day(base_date: date, months: int) -> date:
    month_index = (base_date.month - 1) + months
    year = base_date.year + (month_index // 12)
    month = (month_index % 12) + 1
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, min(base_date.day, last_day))


def _build_agro_installment_schedule(first_due_date: date | None, quantidade_parcelas: int, errors: dict) -> list[date]:
    if first_due_date is None or "quantidade_parcelas" in errors:
        return []
    try:
        return [_add_months_preserving_day(first_due_date, offset) for offset in range(quantidade_parcelas)]
    except ValueError:
        errors["data_vencimento"] = "O vencimento da última parcela ultrapassa o ano 9999. Revise a data ou a quantidade."
        return []


def _split_agro_installment_values(total: Decimal, quantidade_parcelas: int, modo: str = "dividir") -> list[Decimal]:
    total_value = FinanceiroAgro._decimal_or_zero(total).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    quantidade = max(int(quantidade_parcelas or 1), 1)
    if modo == "repetir":
        return [total_value] * quantidade
    if modo != "dividir":
        raise ValueError("Modo de parcelamento inválido")
    total_cents = int((total_value * 100).to_integral_value(rounding=ROUND_HALF_UP))
    base_cents, remainder = divmod(total_cents, quantidade)
    values = []
    for index in range(quantidade):
        cents = base_cents + (1 if index < remainder else 0)
        values.append((Decimal(cents) / Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
    return values


def _check_agro_installment_dates_permissions(user, due_dates, *, field_name: str):
    allowed_retroactive_dates = []
    blocked_dates = []
    today = datetime.now().date()

    for due_date in due_dates or []:
        if not can_user_write_agro_finance_competencia(user, due_date.year, due_date.month):
            blocked_dates.append(due_date)
        elif due_date < today:
            allowed_retroactive_dates.append(due_date)

    return allowed_retroactive_dates, blocked_dates


def _rebalance_agro_installment_group(model, group_id):
    if not group_id:
        return

    siblings = (
        model.query
        .filter(model.grupo_lancamento == group_id)
        .order_by(model.parcela_numero.asc(), model.id.asc())
        .all()
    )
    total = len(siblings)
    if not total:
        return

    for index, item in enumerate(siblings, start=1):
        item.parcela_numero = index
        item.parcela_total = total


def _build_banco_agro_form_context(*, modo, form, errors, banco=None):
    banco_catalog = get_banco_agro_catalog()
    current_label = (form.get("banco_nome") or getattr(banco, "banco_nome", "")).strip()
    return {
        "modo": modo,
        "form": form,
        "errors": errors,
        "tipo_options": AGRO_BANCO_TIPO_OPTIONS,
        "banco_options": get_banco_agro_options(current_label=current_label),
        "banco_catalog": banco_catalog,
        "banco": banco,
    }


def _normalize_cliente_form(form_source):
    return {
        "nome": (form_source.get("nome") or "").strip(),
        "documento": (form_source.get("documento") or "").strip(),
        "cep": format_cep(form_source.get("cep") or ""),
        "logradouro": (form_source.get("logradouro") or "").strip(),
        "numero": (form_source.get("numero") or "").strip(),
        "complemento": (form_source.get("complemento") or "").strip(),
        "bairro": (form_source.get("bairro") or "").strip(),
        "cidade": (form_source.get("cidade") or "").strip(),
        "uf": (form_source.get("uf") or "").strip().upper(),
    }


def _normalize_fornecedor_form(form_source):
    return {
        "nome": (form_source.get("nome") or "").strip(),
        "documento": (form_source.get("documento") or "").strip(),
        "cep": format_cep(form_source.get("cep") or ""),
        "logradouro": (form_source.get("logradouro") or "").strip(),
        "numero": (form_source.get("numero") or "").strip(),
        "complemento": (form_source.get("complemento") or "").strip(),
        "bairro": (form_source.get("bairro") or "").strip(),
        "cidade": (form_source.get("cidade") or "").strip(),
        "uf": (form_source.get("uf") or "").strip().upper(),
    }


def _normalize_financeiro_agro_form(form_source, lancamento=None):
    return {
        "impostos": impostos_do_formulario(form_source, getattr(lancamento, "impostos", None)),
        **{campo: form_source.get(campo, format_currency_br(getattr(lancamento, campo, None)))
           for campo in ("desconto", "juros", "multa")},
        "contrato_agro_id": (form_source.get("contrato_agro_id") or "").strip(),
        "banco_agro_id": (form_source.get("banco_agro_id") or "").strip(),
        "cliente_nome": (form_source.get("cliente_nome") or "").strip(),
        "cultura": (form_source.get("cultura") or "").strip(),
        "data_elaboracao_contrato": (form_source.get("data_elaboracao_contrato") or "").strip(),
        "data_servico_executado": (form_source.get("data_servico_executado") or "").strip(),
        "data_vencimento": (form_source.get("data_vencimento") or "").strip(),
        "data_recebimento": (form_source.get("data_recebimento") or "").strip(),
        "valor_recebido": (form_source.get("valor_recebido") or "").strip(),
        "area_mapeamento_ha": (form_source.get("area_mapeamento_ha") or "").strip(),
        "valor_mapeamento_ha": (form_source.get("valor_mapeamento_ha") or "").strip(),
        "total_mapeamento": (form_source.get("total_mapeamento") or "").strip(),
        "area_pulverizacao_ha": (form_source.get("area_pulverizacao_ha") or "").strip(),
        "area_pulverizada_real_ha": (form_source.get("area_pulverizada_real_ha") or "").strip(),
        "valor_pulverizacao_ha": (form_source.get("valor_pulverizacao_ha") or "").strip(),
        "total_pulverizacao": (form_source.get("total_pulverizacao") or "").strip(),
        "valor_total_contrato": (form_source.get("valor_total_contrato") or "").strip(),
        "comissao_por_ha": (form_source.get("comissao_por_ha") or "").strip(),
        "valor_comissao": (form_source.get("valor_comissao") or "").strip(),
        "comissao_cooperativa_por_ha": (form_source.get("comissao_cooperativa_por_ha") or "").strip(),
        "valor_comissao_cooperativa": (form_source.get("valor_comissao_cooperativa") or "").strip(),
        "forma_recebimento": (form_source.get("forma_recebimento") or "").strip(),
        "status": (form_source.get("status") or FinanceiroAgro.STATUS_PENDENTE).strip().upper(),
        "observacoes": (form_source.get("observacoes") or "").strip(),
    }


def _normalize_financeiro_agro_entrada_form(form_source, impostos_atuais=None):
    return {
        "impostos": impostos_do_formulario(form_source, impostos_atuais),
        "versao_lancamento": form_source.get("versao_lancamento"),
        "cliente_agro_id": (form_source.get("cliente_agro_id") or "").strip(),
        "banco_agro_id": (form_source.get("banco_agro_id") or "").strip(),
        "motivo_caixinha": (form_source.get("motivo_caixinha") or "").strip(),
        "cliente_nome": (form_source.get("cliente_nome") or "").strip(),
        "categoria": (form_source.get("categoria") or "").strip(),
        "subcategoria": (form_source.get("subcategoria") or "").strip(),
        "descricao": (form_source.get("descricao") or "").strip(),
        "documento_referencia": (form_source.get("documento_referencia") or "").strip(),
        "forma_recebimento": (form_source.get("forma_recebimento") or "").strip(),
        "data_lancamento": (form_source.get("data_lancamento") or "").strip(),
        "data_emissao": (form_source.get("data_emissao") or "").strip(),
        "data_vencimento": (form_source.get("data_vencimento") or "").strip(),
        "data_recebimento": (form_source.get("data_recebimento") or "").strip(),
        "valor": (form_source.get("valor") or "").strip(),
        "quantidade_parcelas": (form_source.get("quantidade_parcelas") or "1").strip(),
        "modo_parcelamento": (form_source.get("modo_parcelamento") or "dividir").strip(),
        "status": (form_source.get("status") or FinanceiroAgroEntrada.STATUS_PENDENTE).strip().upper(),
        "observacoes": (form_source.get("observacoes") or "").strip(),
        "confirmar_lancamento_retroativo": (form_source.get("confirmar_lancamento_retroativo") or "").strip(),
    }


def _normalize_financeiro_agro_saida_form(form_source, impostos_atuais=None):
    return {
        "impostos": impostos_do_formulario(form_source, impostos_atuais),
        "versao_lancamento": form_source.get("versao_lancamento"),
        "fornecedor_agro_id": (form_source.get("fornecedor_agro_id") or "").strip(),
        "banco_agro_id": (form_source.get("banco_agro_id") or "").strip(),
        "motivo_caixinha": (form_source.get("motivo_caixinha") or "").strip(),
        "tipo_saida": (form_source.get("tipo_saida") or FinanceiroAgroSaida.TIPO_DESPESA).strip().upper(),
        "categoria": (form_source.get("categoria") or "").strip(),
        "subcategoria": (form_source.get("subcategoria") or "").strip(),
        "descricao": (form_source.get("descricao") or "").strip(),
        "documento_referencia": (form_source.get("documento_referencia") or "").strip(),
        "detalhamento_imposto": (form_source.get("detalhamento_imposto") or "").strip(),
        "forma_pagamento": (form_source.get("forma_pagamento") or "").strip(),
        "data_lancamento": (form_source.get("data_lancamento") or "").strip(),
        "data_emissao": (form_source.get("data_emissao") or "").strip(),
        "data_vencimento": (form_source.get("data_vencimento") or "").strip(),
        "data_pagamento": (form_source.get("data_pagamento") or "").strip(),
        "valor": (form_source.get("valor") or "").strip(),
        "quantidade_parcelas": (form_source.get("quantidade_parcelas") or "1").strip(),
        "modo_parcelamento": (form_source.get("modo_parcelamento") or "dividir").strip(),
        "status": (form_source.get("status") or FinanceiroAgroSaida.STATUS_PENDENTE).strip().upper(),
        "observacoes": (form_source.get("observacoes") or "").strip(),
        "confirmar_lancamento_retroativo": (form_source.get("confirmar_lancamento_retroativo") or "").strip(),
    }


def _normalize_banco_agro_form(form_source):
    return {
        "nome": (form_source.get("nome") or "").strip(),
        "banco_nome": (form_source.get("banco_nome") or "").strip(),
        "agencia": (form_source.get("agencia") or "").strip(),
        "conta": (form_source.get("conta") or "").strip(),
        "tipo_conta": (form_source.get("tipo_conta") or BancoAgro.TIPO_CORRENTE).strip().upper(),
        "saldo_inicial": (form_source.get("saldo_inicial") or "").strip(),
        "ativo": (form_source.get("ativo") or "SIM").strip().upper(),
        "observacoes": (form_source.get("observacoes") or "").strip(),
    }


def _normalize_financeiro_agro_categoria_form(form_source):
    return {
        "tipo_movimento": (form_source.get("tipo_movimento") or FinanceiroAgroCategoria.TIPO_SAIDA).strip().upper(),
        "categoria": (form_source.get("categoria") or "").strip(),
        "subcategoria": (form_source.get("subcategoria") or "").strip(),
        "ativo": (form_source.get("ativo") or "SIM").strip().upper(),
    }


def _validate_financeiro_agro_categoria_form(form):
    errors = {}

    if form["tipo_movimento"] not in FinanceiroAgroCategoria.TIPO_OPTIONS:
        errors["tipo_movimento"] = "Selecione um tipo válido."
    if not form["categoria"]:
        errors["categoria"] = "Informe a categoria."
    if not form["subcategoria"]:
        errors["subcategoria"] = "Informe a subcategoria."
    if form["ativo"] not in {"SIM", "NAO"}:
        errors["ativo"] = "Selecione se o cadastro está ativo."

    return errors


def _build_financeiro_agro_categoria_form_context(*, modo, form, errors, subcategoria=None):
    return {
        "modo": modo,
        "form": form,
        "errors": errors,
        "subcategoria": subcategoria,
        "tipo_options": FinanceiroAgroCategoria.TIPO_OPTIONS,
        "tipo_labels": AGRO_FINANCEIRO_CATEGORIA_TIPO_LABELS,
        "categoria_options": sorted({
            categoria.nome
            for categoria in (
                _build_financeiro_agro_categoria_base_query(form.get("tipo_movimento"), include_inactive=True)
                .order_by(FinanceiroAgroCategoria.nome.asc())
                .all()
            )
        }, key=lambda value: value.casefold()),
    }


def _validate_cliente_agro_form(form, *, cliente_atual=None):
    errors = {}

    if not form["nome"]:
        errors["nome"] = "Informe o nome do cliente."

    if not form["documento"]:
        errors["documento"] = "Informe o documento do cliente."

    doc_ok = False
    doc_digits = ""
    doc_fmt = ""
    if form["documento"]:
        doc_ok, _doc_tipo, doc_digits, doc_fmt, doc_error = validate_documento(form["documento"])
        if not doc_ok:
            errors["documento"] = doc_error

    cep_digits = only_digits(form["cep"])
    if len(cep_digits) != 8:
        errors["cep"] = "Informe um CEP válido com 8 dígitos."

    for field, label in (
        ("logradouro", "logradouro"),
        ("numero", "número"),
        ("bairro", "bairro"),
        ("cidade", "cidade"),
        ("uf", "UF"),
    ):
        if not form[field]:
            errors[field] = f"Informe {label}."

    if form["uf"] and len(form["uf"]) != 2:
        errors["uf"] = "UF deve ter 2 letras."

    if doc_ok:
        empresa_slug = cliente_atual.empresa_slug if cliente_atual is not None else empresa_cadastro_agro_slug()
        query = ClienteAgro.query.filter_by(empresa_slug=empresa_slug, documento=doc_digits)
        if cliente_atual is not None:
            query = query.filter(ClienteAgro.id != cliente_atual.id)
        if query.first():
            errors["documento"] = "Já existe um cliente com esse documento nesta empresa."

    return errors, doc_digits, doc_fmt, cep_digits


def _validate_fornecedor_agro_form(form, *, fornecedor_atual=None):
    errors = {}

    if not form["nome"]:
        errors["nome"] = "Informe o nome do fornecedor."

    if not form["documento"]:
        errors["documento"] = "Informe o documento do fornecedor."

    doc_ok = False
    doc_digits = ""
    doc_fmt = ""
    if form["documento"]:
        doc_ok, _doc_tipo, doc_digits, doc_fmt, doc_error = validate_documento(form["documento"])
        if not doc_ok:
            errors["documento"] = doc_error

    cep_digits = only_digits(form["cep"])
    if form["cep"] and len(cep_digits) != 8:
        errors["cep"] = "Informe um CEP válido com 8 dígitos."

    if form["uf"] and len(form["uf"]) != 2:
        errors["uf"] = "UF deve ter 2 letras."

    if doc_ok:
        empresa_slug = fornecedor_atual.empresa_slug if fornecedor_atual is not None else empresa_cadastro_agro_slug()
        query = FornecedorAgro.query.filter_by(empresa_slug=empresa_slug, documento=doc_digits)
        if fornecedor_atual is not None:
            query = query.filter(FornecedorAgro.id != fornecedor_atual.id)
        if query.first():
            errors["documento"] = "Já existe um fornecedor com esse documento nesta empresa."

    return errors, doc_digits, doc_fmt, cep_digits


def _save_cadastro_agro(cadastro, errors, *, tipo):
    db.session.add(cadastro)
    try:
        db.session.commit()
    except IntegrityError as exc:
        db.session.rollback()
        tabela = cadastro.__tablename__
        constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
        if constraint != f"uq_{tabela}_empresa_documento" and (
            str(exc.orig) != f"UNIQUE constraint failed: {tabela}.empresa_slug, {tabela}.documento"
        ):
            raise
        errors["documento"] = f"Já existe um {tipo} com esse documento nesta empresa."


def _validate_banco_agro_form(form, *, banco_atual=None):
    errors = {}
    saldo_inicial = parse_currency_br(form["saldo_inicial"])
    allowed_bank_labels = {
        item["label"]
        for item in get_banco_agro_options(
            current_label=getattr(banco_atual, "banco_nome", None),
        )
    }

    if not form["nome"]:
        errors["nome"] = "Informe o nome interno do banco."

    if not form["banco_nome"]:
        errors["banco_nome"] = "Informe o nome do banco."
    elif form["banco_nome"] not in allowed_bank_labels:
        errors["banco_nome"] = "Selecione um banco válido na lista oficial."

    if form["tipo_conta"] not in AGRO_BANCO_TIPO_OPTIONS:
        errors["tipo_conta"] = "Selecione um tipo de conta válido."

    if form["saldo_inicial"] and saldo_inicial is None:
        errors["saldo_inicial"] = "Informe um saldo inicial válido."

    if form["nome"]:
        query = apply_prefeitura_scope(
            BancoAgro.query.filter(db.func.lower(BancoAgro.nome) == form["nome"].lower()),
            current_user,
            BancoAgro.prefeitura_id,
        )
        if banco_atual is not None:
            query = query.filter(BancoAgro.id != banco_atual.id)
        if query.first():
            errors["nome"] = "Já existe um banco com esse nome."

    return {
        "errors": errors,
        "saldo_inicial": saldo_inicial or Decimal("0"),
        "ativo": _normalize_bool_form(form["ativo"], default=True),
    }


def _normalize_orcamento_form(form_source):
    return {
        "cliente_agro_id": (form_source.get("cliente_agro_id") or "").strip(),
        "cliente_nome": (form_source.get("cliente_nome") or "").strip(),
        "cliente_documento": (form_source.get("cliente_documento") or "").strip(),
        "elaborado_por_nome": (form_source.get("elaborado_por_nome") or "").strip(),
        "nome_fazenda": (form_source.get("nome_fazenda") or "").strip(),
        "servico": (form_source.get("servico") or OrcamentoAgro.SERVICO_MAPEAMENTO).strip(),
        "mapeamento": (form_source.get("mapeamento") or "NAO").strip().upper(),
        "drone_agro_id": (form_source.get("drone_agro_id") or "").strip(),
        "drone_mapeamento_agro_id": (form_source.get("drone_mapeamento_agro_id") or "").strip(),
        "possui_produto_aplicado": (form_source.get("possui_produto_aplicado") or "NAO").strip().upper(),
        "produto_aplicado_receituario": (form_source.get("produto_aplicado_receituario") or "").strip(),
        "inicio_aplicacao_prevista": (form_source.get("inicio_aplicacao_prevista") or "").strip(),
        "fim_aplicacao_prevista": (form_source.get("fim_aplicacao_prevista") or "").strip(),
        "estimativa_aplicacao_dias": (form_source.get("estimativa_aplicacao_dias") or "").strip(),
        "risco_operacional": (form_source.get("risco_operacional") or "").strip(),
        "cultura": (form_source.get("cultura") or "").strip(),
        "cultura_alternativa": (form_source.get("cultura_alternativa") or "").strip(),
        "protocolo": (form_source.get("protocolo") or "").strip(),
        "area_ha": (form_source.get("area_ha") or "").strip(),
        "preco_mapeamento": (form_source.get("preco_mapeamento") or "").strip(),
        "preco_pulverizacao": (form_source.get("preco_pulverizacao") or "").strip(),
        "preco_pulverizacao_adicional": (form_source.get("preco_pulverizacao_adicional") or "").strip(),
        "deslocamento_habilitado": (form_source.get("deslocamento_habilitado") or "NAO").strip().upper(),
        "deslocamento_valor_km": (form_source.get("deslocamento_valor_km") or "").strip(),
        "deslocamento_km": (form_source.get("deslocamento_km") or "").strip(),
        "deslocamento_total": format_currency_br(0),
        "valor_total_calculado": (form_source.get("valor_total_calculado") or "").strip(),
        "cep": format_cep(form_source.get("cep") or ""),
        "logradouro": (form_source.get("logradouro") or "").strip(),
        "numero": (form_source.get("numero") or "").strip(),
        "complemento": (form_source.get("complemento") or "").strip(),
        "bairro": (form_source.get("bairro") or "").strip(),
        "cidade": (form_source.get("cidade") or "").strip(),
        "uf": (form_source.get("uf") or "").strip().upper(),
    }


def _normalize_bool_form(value, default=True):
    raw = (value or "").strip().upper()
    if not raw:
        return default
    return raw in {"1", "SIM", "TRUE", "ATIVO"}


def _normalize_optional_int(value):
    raw = (value or "").strip()
    if not raw:
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def _parse_area_contratada_decimal(value):
    text = str(value or "").strip().lower()
    if not text:
        return None

    normalized = text.replace("ha", "").replace("hectares", "").replace("hectare", "").strip()
    normalized = "".join(ch for ch in normalized if ch.isdigit() or ch in ",.")
    if not normalized:
        return None

    if "," in normalized and "." in normalized:
        normalized = normalized.replace(".", "").replace(",", ".")
    elif "," in normalized:
        normalized = normalized.replace(",", ".")

    try:
        return Decimal(normalized)
    except (InvalidOperation, ValueError):
        return None


def _parse_decimal_input(value):
    text = str(value or "").strip().lower()
    if not text:
        return None

    normalized = "".join(ch for ch in text if ch.isdigit() or ch in ",.")
    if not normalized:
        return None

    if "," in normalized and "." in normalized:
        normalized = normalized.replace(".", "").replace(",", ".")
    elif "," in normalized:
        normalized = normalized.replace(",", ".")

    try:
        return Decimal(normalized)
    except (InvalidOperation, ValueError):
        return None


def _format_decimal_br_value(value):
    if value is None:
        return ""
    return f"{Decimal(value):.2f}".replace(".", ",")


def _parse_iso_date(value):
    text = (value or "").strip()
    if not text:
        return None
    try:
        return datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError:
        return None


def _parse_agro_baixa_ajustes(form, valor_liquido, errors, lancamento=None):
    ajustes = {}
    for campo in ("desconto", "juros", "multa"):
        texto = (form.get(campo) or "").strip()
        valor = valor_monetario(texto) if texto else Decimal("0")
        if valor is None or valor > LIMITE_MONETARIO:
            errors[campo] = "Informe um valor entre zero e R$ 9.999.999.999,99 com até duas casas decimais."
            valor = Decimal("0")
        ajustes[campo] = valor
    total = calcular_baixa(valor_liquido, **ajustes)
    if total < 0:
        errors["valor_baixa"] = "O desconto supera o saldo da conta somado aos juros e à multa."
    elif total > LIMITE_MONETARIO:
        errors["valor_baixa"] = "O total da baixa ultrapassa o limite do lançamento."
    if "saldo_conferido" in form and form["saldo_conferido"] != f"{valor_liquido:.2f}":
        errors["valor_baixa"] = "O saldo mudou desde a abertura da tela. Confira o novo total antes de confirmar."
    elif (
        lancamento is not None and "versao_lancamento" in form
        and form["versao_lancamento"] != lancamento.atualizado_em.isoformat()
    ):
        errors["valor_baixa"] = "Esta conta foi alterada desde a abertura da tela. Confira o banco e os valores antes de confirmar."
    return ajustes, total


def _resolve_agro_caixa_date_from_request():
    data_caixa = _parse_iso_date(request.values.get("data_caixa"))
    return data_caixa or datetime.now().date()


def _calculate_application_days(start_date, end_date):
    if not start_date or not end_date or end_date < start_date:
        return None
    return (end_date - start_date).days + 1


def _resolve_financeiro_agro_status(status, data_vencimento, data_recebimento, valor_total_contrato=None, valor_recebido=None):
    if status == FinanceiroAgro.STATUS_CANCELADO:
        return FinanceiroAgro.STATUS_CANCELADO
    total_contrato = FinanceiroAgro._decimal_or_zero(valor_total_contrato)
    total_recebido = FinanceiroAgro._decimal_or_zero(valor_recebido)
    if total_recebido > 0:
        if total_contrato > 0 and total_recebido < total_contrato:
            return FinanceiroAgro.STATUS_PARCIAL
        return FinanceiroAgro.STATUS_RECEBIDO
    if data_recebimento and total_contrato <= 0:
        return FinanceiroAgro.STATUS_RECEBIDO
    if data_vencimento and data_vencimento < datetime.now().date():
        return FinanceiroAgro.STATUS_VENCIDO
    return FinanceiroAgro.STATUS_PENDENTE


def _resolve_financeiro_agro_entrada_status(status, data_vencimento, data_recebimento):
    if status == FinanceiroAgroEntrada.STATUS_CANCELADO:
        return FinanceiroAgroEntrada.STATUS_CANCELADO
    if data_recebimento:
        return FinanceiroAgroEntrada.STATUS_RECEBIDO
    if data_vencimento and data_vencimento < datetime.now().date():
        return FinanceiroAgroEntrada.STATUS_VENCIDO
    return FinanceiroAgroEntrada.STATUS_PENDENTE


def _resolve_financeiro_agro_saida_status(status, data_vencimento, data_pagamento):
    if status == FinanceiroAgroSaida.STATUS_CANCELADO:
        return FinanceiroAgroSaida.STATUS_CANCELADO
    if data_pagamento:
        return FinanceiroAgroSaida.STATUS_PAGO
    if data_vencimento and data_vencimento < datetime.now().date():
        return FinanceiroAgroSaida.STATUS_VENCIDO
    return FinanceiroAgroSaida.STATUS_PENDENTE


def _get_financeiro_agro_saida_display_status(status, data_vencimento, data_pagamento):
    resolved_status = _resolve_financeiro_agro_saida_status(status, data_vencimento, data_pagamento)
    if resolved_status == FinanceiroAgroSaida.STATUS_VENCIDO:
        return "ATRASADO"
    return resolved_status


def _get_financeiro_agro_receber_display_status(
    status,
    data_vencimento,
    data_recebimento,
    valor_total_contrato=None,
    valor_recebido=None,
):
    if status in {FinanceiroAgro.STATUS_CANCELADO, FinanceiroAgroEntrada.STATUS_CANCELADO}:
        return "CANCELADO"
    total_contrato = FinanceiroAgro._decimal_or_zero(valor_total_contrato)
    total_recebido = FinanceiroAgro._decimal_or_zero(valor_recebido)
    if total_recebido > 0 and total_contrato > 0 and total_recebido < total_contrato:
        return "PARCIAL"
    if data_recebimento or status in {FinanceiroAgro.STATUS_RECEBIDO, FinanceiroAgroEntrada.STATUS_RECEBIDO}:
        return "RECEBIDO"
    if data_vencimento and data_vencimento < datetime.now().date():
        return "ATRASADO"
    return "PENDENTE"


def _build_financeiro_agro_summary(lancamentos):
    total_receber = Decimal("0")
    total_comissoes = Decimal("0")
    total_liquido = Decimal("0")
    total_recebido = Decimal("0")

    for item in lancamentos:
        if item.status != FinanceiroAgro.STATUS_CANCELADO:
            total_receber += FinanceiroAgro._decimal_or_zero(getattr(item, "saldo_receber", None))
            total_comissoes += FinanceiroAgro._decimal_or_zero(item.total_comissoes)
            total_liquido += FinanceiroAgro._decimal_or_zero(item.valor_liquido_previsto)
            total_recebido += FinanceiroAgro._decimal_or_zero(getattr(item, "valor_recebido", None))

    return {
        "total_receber": total_receber,
        "total_comissoes": total_comissoes,
        "total_liquido": total_liquido,
        "total_recebido": total_recebido,
    }


def _build_financeiro_agro_entrada_summary(lancamentos):
    total_previsto = Decimal("0")
    total_recebido = Decimal("0")

    for item in lancamentos:
        if item.motivo_caixinha is not None or item.status == FinanceiroAgroEntrada.STATUS_CANCELADO:
            continue
        if item.status == FinanceiroAgroEntrada.STATUS_RECEBIDO:
            total_recebido += item.valor_baixa
        else:
            total_previsto += item.valor_liquido

    return {
        "total_previsto": total_previsto,
        "total_recebido": total_recebido,
    }


def _build_financeiro_agro_saida_summary(lancamentos):
    total_previsto = Decimal("0")
    total_pago = Decimal("0")
    total_impostos = Decimal("0")
    total_retencoes = Decimal("0")

    for item in lancamentos:
        if item.motivo_caixinha is not None or item.status == FinanceiroAgroSaida.STATUS_CANCELADO:
            continue
        if item.status == FinanceiroAgroSaida.STATUS_PAGO:
            total_pago += item.valor_baixa
        else:
            total_previsto += item.valor_liquido
        if item.tipo_saida == FinanceiroAgroSaida.TIPO_IMPOSTO:
            total_impostos += item.valor_liquido
        if item.tipo_saida == FinanceiroAgroSaida.TIPO_RETENCAO:
            total_retencoes += item.valor_liquido

    return {
        "total_previsto": total_previsto,
        "total_pago": total_pago,
        "total_impostos": total_impostos,
        "total_retencoes": total_retencoes,
    }


def _agro_finance_items_in_period(items, mes=None, ano=None, data_inicio=None, data_fim=None):
    if not any((mes, ano, data_inicio, data_fim)):
        return list(items)

    def matches(dia):
        return (dia is not None and (not mes or dia.month == mes) and (not ano or dia.year == ano)
                and (not data_inicio or dia >= data_inicio) and (not data_fim or dia <= data_fim))

    filtered = []
    for item in items:
        previsto = matches(item.get("previsto_em"))
        movimentos = item.get("recebimentos_por_data", {})
        if not movimentos and item["realizado"] and not item["cancelado"]:
            data_baixa = item.get("realizado_em") or item.get("previsto_em")
            movimentos = {data_baixa: item["valor_realizado"]}
        no_periodo = {dia: valor for dia, valor in movimentos.items() if matches(dia)}
        if not previsto and not no_periodo:
            continue
        valor_realizado = sum(no_periodo.values(), Decimal("0"))
        data_realizada = max(no_periodo, default=None)
        valor_previsto = item["valor_previsto"] if previsto else Decimal("0")
        pendente = item["valor_pendente"] if previsto else Decimal("0")
        filtered.append({
            **item,
            "valor": pendente or (valor_realizado if no_periodo else valor_previsto),
            "valor_previsto": valor_previsto,
            "valor_pendente": pendente,
            "valor_realizado": valor_realizado,
            "valor_recebido": valor_realizado,
            "realizado_em": data_realizada,
            "referencia_em": data_realizada or item["previsto_em"],
        })
    return filtered


def _build_agro_conciliacao_item(item):
    if isinstance(item, FinanceiroAgroSaida):
        realizado_em = item.data_pagamento
        previsto_em = item.data_vencimento or item.data_lancamento or item.data_emissao
        status = _resolve_financeiro_agro_saida_status(item.status, item.data_vencimento, item.data_pagamento)
        display_status = _get_financeiro_agro_saida_display_status(item.status, item.data_vencimento, item.data_pagamento)
        cancelado = status == FinanceiroAgroSaida.STATUS_CANCELADO
        realizado = bool(realizado_em) or status == FinanceiroAgroSaida.STATUS_PAGO
        atrasado = status == FinanceiroAgroSaida.STATUS_VENCIDO
        parcela_label = f" | Parcela {item.parcela_numero}/{item.parcela_total}" if (item.parcela_total or 1) > 1 else ""
        fornecedor_nome = item.fornecedor.nome if item.fornecedor else (item.favorecido or "")
        return {
            "id": item.id,
            "prefeitura_id": item.prefeitura_id,
            "origem": "Saída manual",
            "origem_slug": "saida",
            "movimento": "SAIDA",
            "banco_agro_id": item.banco_agro_id,
            "motivo_caixinha": item.motivo_caixinha,
            "titulo": fornecedor_nome or "Sem fornecedor",
            "descricao": f"{item.descricao or ''}{parcela_label}".strip(),
            "detalhe": item.categoria or "",
            "documento": item.documento_referencia or "",
            "status": status,
            "display_status": display_status,
            "valor": item.valor_baixa if realizado else item.valor_liquido,
            "valor_bruto": item.valor_decimal,
            "valor_retido": item.valor_retido,
            "valor_previsto": item.valor_liquido,
            "valor_realizado": item.valor_baixa if realizado and not cancelado else Decimal("0"),
            "valor_pendente": item.valor_liquido if not realizado and not cancelado else Decimal("0"),
            "previsto_em": previsto_em,
            "realizado_em": realizado_em,
            "referencia_em": realizado_em or previsto_em,
            "realizado": realizado,
            "cancelado": cancelado,
            "atrasado": atrasado,
            "edit_url": url_for("main.agro_financeiro_saida_editar", lancamento_id=item.id),
        }

    if isinstance(item, FinanceiroAgroEntrada):
        realizado_em = item.data_recebimento
        previsto_em = item.data_vencimento or item.data_lancamento or item.data_emissao
        status = _resolve_financeiro_agro_entrada_status(item.status, item.data_vencimento, item.data_recebimento)
        display_status = _get_financeiro_agro_receber_display_status(status, item.data_vencimento, item.data_recebimento)
        cancelado = status == FinanceiroAgroEntrada.STATUS_CANCELADO
        realizado = bool(realizado_em) or status == FinanceiroAgroEntrada.STATUS_RECEBIDO
        atrasado = status == FinanceiroAgroEntrada.STATUS_VENCIDO
        parcela_label = f" | Parcela {item.parcela_numero}/{item.parcela_total}" if (item.parcela_total or 1) > 1 else ""
        return {
            "id": item.id,
            "prefeitura_id": item.prefeitura_id,
            "origem": "Entrada manual",
            "origem_slug": "entrada",
            "movimento": "ENTRADA",
            "banco_agro_id": item.banco_agro_id,
            "motivo_caixinha": item.motivo_caixinha,
            "titulo": item.cliente_nome or "Sem cliente",
            "descricao": f"{item.descricao or ''}{parcela_label}".strip(),
            "detalhe": item.categoria or "",
            "documento": item.documento_referencia or "",
            "status": status,
            "display_status": display_status,
            "valor": item.valor_baixa if realizado else item.valor_liquido,
            "valor_bruto": item.valor_decimal,
            "valor_retido": item.valor_retido,
            "valor_previsto": item.valor_liquido,
            "valor_realizado": item.valor_baixa if realizado and not cancelado else Decimal("0"),
            "valor_pendente": item.valor_liquido if not realizado and not cancelado else Decimal("0"),
            "previsto_em": previsto_em,
            "realizado_em": realizado_em,
            "referencia_em": realizado_em or previsto_em,
            "realizado": realizado,
            "cancelado": cancelado,
            "atrasado": atrasado,
            "edit_url": url_for("main.agro_financeiro_entrada_editar", lancamento_id=item.id),
        }

    valor_total = FinanceiroAgro._decimal_or_zero(item.valor_total_contrato)
    valor_recebido = FinanceiroAgro._decimal_or_zero(getattr(item, "valor_recebido", None))
    valor_pendente = FinanceiroAgro._decimal_or_zero(getattr(item, "saldo_receber", None))
    realizado_em = item.data_recebimento
    previsto_em = item.data_vencimento or item.data_servico_executado or item.data_elaboracao_contrato
    status = _resolve_financeiro_agro_status(
        item.status,
        item.data_vencimento,
        item.data_recebimento,
        item.valor_baixa,
        valor_recebido,
    )
    display_status = _get_financeiro_agro_receber_display_status(
        status,
        item.data_vencimento,
        item.data_recebimento,
        item.valor_baixa,
        valor_recebido,
    )
    cancelado = status == FinanceiroAgro.STATUS_CANCELADO
    realizado = status == FinanceiroAgro.STATUS_RECEBIDO
    atrasado = status == FinanceiroAgro.STATUS_VENCIDO
    contrato_label = f"Contrato #{item.contrato_agro_id}" if item.contrato_agro_id else "Contrato sem vínculo"
    ordem_servico = item.ordem_servico or _get_latest_agro_ordem_servico(item.contrato)
    os_concluida = bool(ordem_servico and ordem_servico.status == OrdemServicoAgro.STATUS_CONCLUIDA)
    return {
        "id": item.id,
        "prefeitura_id": item.prefeitura_id,
        "origem": "Recebível",
        "origem_slug": "recebivel",
        "movimento": "ENTRADA",
        "banco_agro_id": item.banco_agro_id,
        "titulo": item.cliente_nome or "Sem cliente",
        "descricao": contrato_label,
        "detalhe": item.cultura or "",
        "documento": contrato_label,
        "status": status,
        "display_status": display_status,
        "valor": valor_recebido if realizado else valor_pendente,
        "valor_previsto": item.valor_liquido,
        "valor_retido": item.valor_retido,
        "valor_realizado": Decimal("0") if cancelado else valor_recebido,
        "valor_pendente": Decimal("0") if cancelado else valor_pendente,
        "valor_total_contrato": valor_total,
        "recebimentos_por_data": {} if cancelado else item.recebimentos_por_data,
        "valor_recebido": valor_recebido,
        "previsto_em": previsto_em,
        "realizado_em": realizado_em,
        "referencia_em": realizado_em or previsto_em,
        "realizado": realizado,
        "cancelado": cancelado,
        "atrasado": atrasado,
        "parcial": status == FinanceiroAgro.STATUS_PARCIAL,
        "edit_url": url_for("main.agro_financeiro_editar", lancamento_id=item.id),
        "can_quick_receive": os_concluida and not cancelado and status != FinanceiroAgro.STATUS_RECEBIDO,
        "quick_receive_url": url_for("main.agro_financeiro_receber_os_concluida", lancamento_id=item.id),
        "ordem_servico_label": getattr(ordem_servico, "identificador_os", None) or "",
    }


def _build_agro_conciliacao_summary(lancamentos, bancos, banco_selecionado=None):
    saldo_inicial = Decimal("0")
    total_entradas_realizadas = Decimal("0")
    total_saidas_realizadas = Decimal("0")
    pendente_entrar = Decimal("0")
    pendente_sair = Decimal("0")
    total_cancelado = Decimal("0")

    if banco_selecionado is not None:
        saldo_inicial = FinanceiroAgro._decimal_or_zero(banco_selecionado.saldo_inicial)
        saldo_atual_cadastrado = FinanceiroAgro._decimal_or_zero(banco_selecionado.saldo_atual)
        saldo_previsto_cadastrado = FinanceiroAgro._decimal_or_zero(banco_selecionado.saldo_previsto)
    else:
        saldo_atual_cadastrado = Decimal("0")
        saldo_previsto_cadastrado = Decimal("0")
        for banco in bancos:
            saldo_inicial += FinanceiroAgro._decimal_or_zero(banco.saldo_inicial)
            saldo_atual_cadastrado += FinanceiroAgro._decimal_or_zero(banco.saldo_atual)
            saldo_previsto_cadastrado += FinanceiroAgro._decimal_or_zero(banco.saldo_previsto)

    itens_com_saldo = [item for item in lancamentos if item.get("motivo_caixinha") is None]
    for item in itens_com_saldo:
        if item["cancelado"]:
            total_cancelado += item["valor"]
            continue
        if item["movimento"] == "ENTRADA":
            total_entradas_realizadas += item["valor_realizado"]
            pendente_entrar += item["valor_pendente"]
        else:
            total_saidas_realizadas += item["valor_realizado"]
            pendente_sair += item["valor_pendente"]

    saldo_realizado = saldo_inicial + total_entradas_realizadas - total_saidas_realizadas
    saldo_previsto = saldo_realizado + pendente_entrar - pendente_sair

    return {
        "saldo_inicial": saldo_inicial,
        "entradas_realizadas": total_entradas_realizadas,
        "saidas_realizadas": total_saidas_realizadas,
        "pendente_entrar": pendente_entrar,
        "pendente_sair": pendente_sair,
        "saldo_realizado": saldo_realizado,
        "saldo_previsto": saldo_previsto,
        "saldo_atual_cadastrado": saldo_atual_cadastrado,
        "saldo_previsto_cadastrado": saldo_previsto_cadastrado,
        "diferenca_previsto_realizado": saldo_previsto - saldo_realizado,
        "total_cancelado": total_cancelado,
        "total_itens": len(lancamentos),
        "total_realizados": sum(1 for item in itens_com_saldo if item["realizado"] and not item["cancelado"]),
        "total_pendentes": sum(1 for item in itens_com_saldo if not item["realizado"] and not item["cancelado"]),
    }


def _financeiro_search_key(value):
    return "".join(char for char in normalize("NFD", value.casefold()) if not combining(char))


def _apply_agro_finance_items_filters(items, *, q="", mes=None, ano=None, situacao="", origem_slug="",
                                      data_inicio=None, data_fim=None):
    filtered = _agro_finance_items_in_period(items or [], mes, ano, data_inicio, data_fim)

    if situacao:
        if situacao == "REALIZADO":
            filtered = [item for item in filtered if item["realizado"] and not item["cancelado"]]
        elif situacao == "PENDENTE":
            filtered = [item for item in filtered if not item["realizado"] and not item["cancelado"] and not item.get("atrasado")]
        elif situacao == "ATRASADO":
            filtered = [item for item in filtered if item.get("atrasado") and not item["cancelado"]]
        elif situacao == "CANCELADO":
            filtered = [item for item in filtered if item["cancelado"]]

    if origem_slug:
        filtered = [item for item in filtered if item.get("origem_slug") == origem_slug]

    if q:
        chave_busca = _financeiro_search_key(q)
        filtered = [
            item
            for item in filtered
            if chave_busca in _financeiro_search_key(" ".join(
                value
                for value in (
                    item.get("origem"),
                    item.get("titulo"),
                    item.get("descricao"),
                    item.get("detalhe"),
                    item.get("documento"),
                    item.get("status"),
                    str(item.get("id") or ""),
                )
                if value
            ))
        ]

    def _sort_key(item):
        if item.get("cancelado"):
            reference_date = item.get("previsto_em") or item.get("referencia_em")
            return (
                3,
                -(reference_date.toordinal() if reference_date else 0),
                item.get("titulo", "").casefold(),
                item.get("id") or 0,
            )

        if item.get("realizado"):
            reference_date = item.get("realizado_em") or item.get("referencia_em")
            return (
                2,
                -(reference_date.toordinal() if reference_date else 0),
                item.get("titulo", "").casefold(),
                item.get("id") or 0,
            )

        due_date = item.get("previsto_em") or item.get("referencia_em") or date.max
        return (
            0 if item.get("atrasado") else 1,
            due_date.toordinal(),
            item.get("titulo", "").casefold(),
            item.get("id") or 0,
        )

    filtered.sort(key=_sort_key)
    return filtered


def _parse_agro_report_date(value):
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def _get_agro_relatorio_contas_filters(args):
    q = (args.get("q") or "").strip()
    movimento = (args.get("movimento") or "").strip().upper()
    situacao = (args.get("situacao") or "").strip().upper()
    origem = (args.get("origem") or "").strip().lower()
    tipo_saida = (args.get("tipo_saida") or "").strip().upper()
    mes = args.get("mes", type=int)
    ano = args.get("ano", type=int)
    data_inicio_raw = (args.get("data_inicio") or "").strip()
    data_fim_raw = (args.get("data_fim") or "").strip()

    if movimento not in {"", "ENTRADA", "SAIDA"}:
        movimento = ""
    if situacao not in {"", *AGRO_CONCILIACAO_STATUS_OPTIONS}:
        situacao = ""
    if origem not in {"", "recebivel", "entrada", "saida"}:
        origem = ""
    if tipo_saida and tipo_saida not in AGRO_FINANCEIRO_SAIDA_TIPO_OPTIONS:
        tipo_saida = ""
    if mes is not None and not 1 <= mes <= 12:
        mes = None
    if ano is not None and not 2024 <= ano <= 2100:
        ano = None

    data_inicio = _parse_agro_report_date(data_inicio_raw)
    data_fim = _parse_agro_report_date(data_fim_raw)
    if data_inicio and data_fim and data_inicio > data_fim:
        data_inicio, data_fim = data_fim, data_inicio
        data_inicio_raw, data_fim_raw = data_fim_raw, data_inicio_raw

    return {
        "q": q,
        "movimento": movimento,
        "situacao": situacao,
        "origem": origem,
        "tipo_saida": tipo_saida,
        "mes": mes,
        "ano": ano,
        "data_inicio": data_inicio,
        "data_fim": data_fim,
        "data_inicio_raw": data_inicio.isoformat() if data_inicio else "",
        "data_fim_raw": data_fim.isoformat() if data_fim else "",
    }


def _build_agro_relatorio_contas_items(user, filters):
    lancamentos = []

    if not filters["tipo_saida"] and filters["movimento"] != "SAIDA" and filters["origem"] not in {"saida"}:
        if filters["origem"] in {"", "recebivel"}:
            lancamentos.extend(_build_agro_conciliacao_item(item) for item in build_financeiro_agro_query(user).all())
        if filters["origem"] in {"", "entrada"}:
            entradas = build_financeiro_agro_entrada_query(user).filter(FinanceiroAgroEntrada.motivo_caixinha.is_(None))
            lancamentos.extend(_build_agro_conciliacao_item(item) for item in entradas)

    if filters["movimento"] != "ENTRADA" and filters["origem"] in {"", "saida"}:
        saidas = build_financeiro_agro_saida_query(user, tipo_saida=filters["tipo_saida"]).filter(FinanceiroAgroSaida.motivo_caixinha.is_(None))
        lancamentos.extend(_build_agro_conciliacao_item(item) for item in saidas)

    return _apply_agro_finance_items_filters(
        lancamentos,
        q=filters["q"], mes=filters["mes"], ano=filters["ano"], situacao=filters["situacao"],
        data_inicio=filters["data_inicio"], data_fim=filters["data_fim"],
    )


def _build_agro_relatorio_contas_summary(items):
    entradas = [item for item in items if item.get("movimento") == "ENTRADA"]
    saidas = [item for item in items if item.get("movimento") == "SAIDA"]
    resumo_entradas = _build_agro_contas_summary(entradas)
    resumo_saidas = _build_agro_contas_summary(saidas)
    entradas_em_aberto = resumo_entradas["total_pendente"] + resumo_entradas["total_atrasado"]
    saidas_em_aberto = resumo_saidas["total_pendente"] + resumo_saidas["total_atrasado"]
    saldo_realizado = resumo_entradas["total_realizado"] - resumo_saidas["total_realizado"]
    saldo_pendente = entradas_em_aberto - saidas_em_aberto

    return {
        "entradas": resumo_entradas,
        "saidas": resumo_saidas,
        "saldo_previsto": saldo_realizado + saldo_pendente,
        "saldo_realizado": saldo_realizado,
        "saldo_pendente": saldo_pendente,
        "total_itens": len(items),
        "total_atrasado": resumo_entradas["total_atrasado"] + resumo_saidas["total_atrasado"],
        "total_atrasados": resumo_entradas["total_atrasados"] + resumo_saidas["total_atrasados"],
        "total_cancelado": resumo_entradas["total_cancelado"] + resumo_saidas["total_cancelado"],
    }


def _build_agro_contas_summary(items):
    total_previsto = Decimal("0")
    total_realizado = Decimal("0")
    total_pendente = Decimal("0")
    total_atrasado = Decimal("0")
    total_cancelado = Decimal("0")

    itens_com_saldo = [item for item in items if item.get("motivo_caixinha") is None]
    for item in itens_com_saldo:
        valor = FinanceiroAgro._decimal_or_zero(item["valor"])
        valor_previsto = FinanceiroAgro._decimal_or_zero(item.get("valor_previsto", valor))
        valor_realizado = FinanceiroAgro._decimal_or_zero(
            item.get("valor_realizado", valor if item.get("realizado") else Decimal("0"))
        )
        valor_pendente = FinanceiroAgro._decimal_or_zero(
            item.get("valor_pendente", Decimal("0") if item.get("realizado") else valor)
        )
        if item["cancelado"]:
            total_cancelado += valor_previsto
            continue
        total_realizado += valor_realizado
        total_previsto += valor_pendente
        if item.get("atrasado"):
            total_atrasado += valor_pendente
        else:
            total_pendente += valor_pendente

    return {
        "total_previsto": total_previsto,
        "total_realizado": total_realizado,
        "total_pendente": total_pendente,
        "total_atrasado": total_atrasado,
        "total_cancelado": total_cancelado,
        "total_itens": len(items),
        "total_realizados": sum(1 for item in itens_com_saldo if item["realizado"] and not item["cancelado"]),
        "total_pendentes": sum(1 for item in itens_com_saldo if not item["realizado"] and not item["cancelado"] and not item.get("atrasado")),
        "total_atrasados": sum(1 for item in itens_com_saldo if item.get("atrasado") and not item["cancelado"]),
        "total_cancelados": sum(1 for item in itens_com_saldo if item["cancelado"]),
    }


def _map_agro_entry_status_to_contas_situacao(status):
    normalized = (status or "").strip().upper()
    if normalized == FinanceiroAgroEntrada.STATUS_RECEBIDO:
        return "REALIZADO"
    if normalized == FinanceiroAgroEntrada.STATUS_CANCELADO:
        return "CANCELADO"
    if normalized == FinanceiroAgroEntrada.STATUS_VENCIDO:
        return "ATRASADO"
    if normalized == FinanceiroAgroEntrada.STATUS_PENDENTE:
        return "PENDENTE"
    return ""


def _map_agro_saida_status_to_contas_situacao(status):
    normalized = (status or "").strip().upper()
    if normalized == FinanceiroAgroSaida.STATUS_PAGO:
        return "REALIZADO"
    if normalized == FinanceiroAgroSaida.STATUS_CANCELADO:
        return "CANCELADO"
    if normalized == FinanceiroAgroSaida.STATUS_VENCIDO:
        return "ATRASADO"
    if normalized == FinanceiroAgroSaida.STATUS_PENDENTE:
        return "PENDENTE"
    return ""


def _validate_categoria_subcategoria(form, tipo_movimento, errors):
    categoria = (form.get("categoria") or "").strip()
    subcategoria = (form.get("subcategoria") or "").strip()

    if not subcategoria:
        errors["subcategoria"] = "Informe ou selecione a subcategoria."

    if not categoria:
        categoria = _resolve_categoria_for_subcategoria(tipo_movimento, subcategoria)
        if categoria:
            form["categoria"] = categoria

    if not categoria:
        errors["categoria"] = "Informe a categoria."


def _validar_edicao_baixa_manual(lancamento, payload):
    errors = payload["errors"]
    versao = request.form.get("versao_lancamento")
    if versao and lancamento.atualizado_em and versao != lancamento.atualizado_em.isoformat():
        errors["versao_lancamento"] = "Outra pessoa atualizou este lançamento. Recarregue a página para conferir os valores."
    if payload["status"] in {"PAGO", "RECEBIDO"} and not errors:
        liquido = payload["valor"] - total_retido(payload["impostos"])
        total = calcular_baixa(liquido, lancamento.desconto, lancamento.juros, lancamento.multa)
        if total < 0 or total > LIMITE_MONETARIO:
            errors["valor"] = "O valor com os impostos e os ajustes da baixa precisa estar entre zero e R$ 9.999.999.999,99."


def _validate_agro_banco_manual(form, errors, banco_obrigatorio):
    if form["banco_agro_id"] == "caixinha":
        motivo = form.get("motivo_caixinha")
        if not motivo:
            errors["motivo_caixinha"] = "Informe o motivo do uso da CAIXINHA."
        elif len(motivo) > 1000 or "\x00" in motivo:
            errors["motivo_caixinha"] = "Informe um motivo em texto de até 1.000 caracteres."
        return None, motivo

    banco = _get_banco_agro(_normalize_optional_int(form["banco_agro_id"]))
    if banco is None:
        errors["banco_agro_id"] = banco_obrigatorio
    return banco, None


def _validate_financeiro_agro_entrada_form(form):
    errors = {}
    cliente = _get_cliente_agro(_normalize_optional_int(form["cliente_agro_id"]))
    banco, motivo_caixinha = _validate_agro_banco_manual(form, errors, "Selecione o banco em que a entrada será recebida.")
    cliente_nome = (form["cliente_nome"] or getattr(cliente, "nome", "") or "").strip()
    data_lancamento = _parse_iso_date(form["data_lancamento"])
    data_emissao = _parse_iso_date(form["data_emissao"])
    data_vencimento = _parse_iso_date(form["data_vencimento"])
    data_recebimento = _parse_iso_date(form["data_recebimento"])
    valor = valor_monetario(form["valor"])
    quantidade_parcelas = _parse_positive_int(form.get("quantidade_parcelas"))

    if not cliente_nome:
        errors["cliente_nome"] = "Informe o cliente ou a referência da entrada."

    _validate_categoria_subcategoria(form, FinanceiroAgroCategoria.TIPO_ENTRADA, errors)

    if not form["descricao"]:
        errors["descricao"] = "Informe a descrição do lançamento."

    if form["data_lancamento"] and data_lancamento is None:
        errors["data_lancamento"] = "Informe uma data válida."

    if form["data_emissao"] and data_emissao is None:
        errors["data_emissao"] = "Informe uma data válida."

    if not form["data_vencimento"]:
        errors["data_vencimento"] = "Informe a data prevista da entrada."
    elif data_vencimento is None:
        errors["data_vencimento"] = "Informe uma data válida."

    if form["data_recebimento"] and data_recebimento is None:
        errors["data_recebimento"] = "Informe uma data válida."

    if valor is None or not valor.is_finite() or valor <= 0 or valor > LIMITE_MONETARIO:
        errors["valor"] = "Informe um valor monetário válido maior que zero."

    if form.get("modo_parcelamento", "dividir") not in {"dividir", "repetir"}:
        errors["modo_parcelamento"] = "Escolha como gerar as parcelas."

    if quantidade_parcelas is None:
        errors["quantidade_parcelas"] = "Informe uma quantidade de parcelas válida."
    elif quantidade_parcelas > AGRO_FINANCEIRO_MAX_PARCELAS:
        errors["quantidade_parcelas"] = f"O limite atual e de {AGRO_FINANCEIRO_MAX_PARCELAS} parcelas."

    if form["status"] not in AGRO_FINANCEIRO_ENTRADA_STATUS_OPTIONS:
        errors["status"] = "Selecione um status válido."

    if quantidade_parcelas and quantidade_parcelas > 1:
        if data_recebimento is not None:
            errors["data_recebimento"] = "Lançamentos parcelados devem ser criados sem data de recebimento."
        if form["status"] != FinanceiroAgroEntrada.STATUS_PENDENTE:
            errors["status"] = "Lançamentos parcelados devem ser criados como pendentes."

    resolved_status = _resolve_financeiro_agro_entrada_status(form["status"], data_vencimento, data_recebimento)
    competencia = data_recebimento or data_vencimento or data_lancamento or datetime.now().date()

    return {
        "errors": errors,
        "cliente": cliente,
        "banco": banco,
        "motivo_caixinha": motivo_caixinha,
        "cliente_nome": cliente_nome,
        "data_lancamento": data_lancamento,
        "data_emissao": data_emissao,
        "data_vencimento": data_vencimento,
        "data_recebimento": data_recebimento,
        "valor": valor or Decimal("0"),
        "impostos": preparar_impostos(form.get("impostos"), valor, errors),
        "quantidade_parcelas": quantidade_parcelas or 1,
        "modo_parcelamento": form.get("modo_parcelamento", "dividir"),
        "status": resolved_status,
        "competencia": competencia,
    }


def _validate_financeiro_agro_saida_form(form):
    errors = {}
    fornecedor = _get_fornecedor_agro(_normalize_optional_int(form["fornecedor_agro_id"]))
    banco, motivo_caixinha = _validate_agro_banco_manual(form, errors, "Selecione o banco pelo qual a saída será paga.")
    data_lancamento = _parse_iso_date(form["data_lancamento"])
    data_emissao = _parse_iso_date(form["data_emissao"])
    data_vencimento = _parse_iso_date(form["data_vencimento"])
    data_pagamento = _parse_iso_date(form["data_pagamento"])
    valor = valor_monetario(form["valor"])
    quantidade_parcelas = _parse_positive_int(form.get("quantidade_parcelas"))

    if fornecedor is None:
        errors["fornecedor_agro_id"] = "Selecione o fornecedor da conta a pagar."

    if form["tipo_saida"] not in AGRO_FINANCEIRO_SAIDA_TIPO_OPTIONS:
        errors["tipo_saida"] = "Selecione um tipo de saída válido."

    _validate_categoria_subcategoria(form, FinanceiroAgroCategoria.TIPO_SAIDA, errors)

    if not form["descricao"]:
        errors["descricao"] = "Informe a descrição do lançamento."

    if form["data_lancamento"] and data_lancamento is None:
        errors["data_lancamento"] = "Informe uma data válida."

    if form["data_emissao"] and data_emissao is None:
        errors["data_emissao"] = "Informe uma data válida."

    if not form["data_vencimento"]:
        errors["data_vencimento"] = "Informe a data prevista da saída."
    elif data_vencimento is None:
        errors["data_vencimento"] = "Informe uma data válida."

    if form["data_pagamento"] and data_pagamento is None:
        errors["data_pagamento"] = "Informe uma data válida."

    if valor is None or not valor.is_finite() or valor <= 0 or valor > LIMITE_MONETARIO:
        errors["valor"] = "Informe um valor monetário válido maior que zero."

    if form.get("modo_parcelamento", "dividir") not in {"dividir", "repetir"}:
        errors["modo_parcelamento"] = "Escolha como gerar as parcelas."

    if quantidade_parcelas is None:
        errors["quantidade_parcelas"] = "Informe uma quantidade de parcelas válida."
    elif quantidade_parcelas > AGRO_FINANCEIRO_MAX_PARCELAS:
        errors["quantidade_parcelas"] = f"O limite atual e de {AGRO_FINANCEIRO_MAX_PARCELAS} parcelas."

    if form["status"] not in AGRO_FINANCEIRO_SAIDA_STATUS_OPTIONS:
        errors["status"] = "Selecione um status válido."

    if form["tipo_saida"] in {FinanceiroAgroSaida.TIPO_IMPOSTO, FinanceiroAgroSaida.TIPO_RETENCAO} and not form["detalhamento_imposto"]:
        errors["detalhamento_imposto"] = "Explique a que se refere esse imposto ou retenção."

    if quantidade_parcelas and quantidade_parcelas > 1:
        if data_pagamento is not None:
            errors["data_pagamento"] = "Lançamentos parcelados devem ser criados sem data de pagamento."
        if form["status"] != FinanceiroAgroSaida.STATUS_PENDENTE:
            errors["status"] = "Lançamentos parcelados devem ser criados como pendentes."

    resolved_status = _resolve_financeiro_agro_saida_status(form["status"], data_vencimento, data_pagamento)
    competencia = data_pagamento or data_vencimento or data_lancamento or datetime.now().date()

    return {
        "errors": errors,
        "fornecedor": fornecedor,
        "banco": banco,
        "motivo_caixinha": motivo_caixinha,
        "data_lancamento": data_lancamento,
        "data_emissao": data_emissao,
        "data_vencimento": data_vencimento,
        "data_pagamento": data_pagamento,
        "valor": valor or Decimal("0"),
        "impostos": preparar_impostos(form.get("impostos"), valor, errors),
        "quantidade_parcelas": quantidade_parcelas or 1,
        "modo_parcelamento": form.get("modo_parcelamento", "dividir"),
        "status": resolved_status,
        "competencia": competencia,
    }


def _collect_agro_retroactive_dates(date_values):
    today = datetime.now().date()
    retroactive = {}
    for field_name, field_value in (date_values or {}).items():
        if field_value and field_value < today:
            retroactive[field_name] = field_value
    return retroactive


def _split_agro_retroactive_dates_by_permission(user, date_values):
    allowed = {}
    blocked = {}

    for field_name, field_value in _collect_agro_retroactive_dates(date_values).items():
        if can_user_write_agro_finance_competencia(user, field_value.year, field_value.month):
            allowed[field_name] = field_value
        else:
            blocked[field_name] = field_value

    return allowed, blocked


def _add_agro_retroactive_blocked_errors(errors: dict, blocked_dates: dict):
    for field_name, field_value in (blocked_dates or {}).items():
        _add_agro_finance_lock_error(errors, field_name, field_value.year, field_value.month)


def _validate_agro_retroactive_edit(errors, lancamento, dates, confirmation):
    allowed, blocked = _split_agro_retroactive_dates_by_permission(current_user, dates)
    _add_agro_retroactive_blocked_errors(errors, blocked)
    if confirmation != "1":
        for field_name, value in allowed.items():
            if value != getattr(lancamento, field_name):
                errors.setdefault(field_name, "Confirme o aviso de lançamento retroativo para continuar.")
                break


def _resolve_financeiro_agro_competencia(data_servico_executado, data_vencimento, data_recebimento):
    for field_name, field_value in (
        ("data_recebimento", data_recebimento),
        ("data_servico_executado", data_servico_executado),
        ("data_vencimento", data_vencimento),
    ):
        if field_value is not None:
            return field_name, field_value

    return "data_vencimento", datetime.now().date()


def _validate_financeiro_agro_form(form, contratos, blocked_contrato_ids=None):
    errors = {}
    contrato = None
    ordem_servico = None
    banco = _get_banco_agro(_normalize_optional_int(form["banco_agro_id"]))
    blocked_contrato_ids = blocked_contrato_ids or set()

    contrato_id = _normalize_optional_int(form["contrato_agro_id"])
    if contrato_id is None:
        errors["contrato_agro_id"] = "Selecione um contrato."
    elif contrato_id in blocked_contrato_ids:
        errors["contrato_agro_id"] = "Este contrato já possui um lançamento recebido. Selecione outro contrato."
    else:
        contrato = next((item for item in contratos if item.id == contrato_id), None)
        if contrato is None:
            errors["contrato_agro_id"] = "O contrato selecionado não foi encontrado."

    if not form["cliente_nome"]:
        errors["cliente_nome"] = "Informe o nome do cliente."

    if banco is None:
        errors["banco_agro_id"] = "Selecione o banco em que o valor do contrato será recebido."

    data_elaboracao_contrato = _parse_iso_date(form["data_elaboracao_contrato"])
    if form["data_elaboracao_contrato"] and data_elaboracao_contrato is None:
        errors["data_elaboracao_contrato"] = "Informe uma data válida."

    data_servico_executado = _parse_iso_date(form["data_servico_executado"])
    if form["data_servico_executado"] and data_servico_executado is None:
        errors["data_servico_executado"] = "Informe uma data válida."

    data_vencimento = _parse_iso_date(form["data_vencimento"])
    if not form["data_vencimento"]:
        errors["data_vencimento"] = "Informe a data de vencimento."
    elif data_vencimento is None:
        errors["data_vencimento"] = "Informe uma data de vencimento válida."

    data_recebimento = _parse_iso_date(form["data_recebimento"])
    if form["data_recebimento"] and data_recebimento is None:
        errors["data_recebimento"] = "Informe uma data válida."

    area_mapeamento_ha = _parse_decimal_input(form["area_mapeamento_ha"]) or Decimal("0")
    valor_mapeamento_ha = parse_currency_br(form["valor_mapeamento_ha"]) or Decimal("0")
    total_mapeamento = parse_currency_br(form["total_mapeamento"])
    if form["total_mapeamento"] and total_mapeamento is None:
        errors["total_mapeamento"] = "Informe um valor monetário válido."
    if total_mapeamento is None:
        total_mapeamento = FinanceiroAgro.calcular_total_item(area_mapeamento_ha, valor_mapeamento_ha)

    area_pulverizacao_ha = _parse_decimal_input(form["area_pulverizacao_ha"]) or Decimal("0")
    area_pulverizada_real_ha = _parse_decimal_input(form["area_pulverizada_real_ha"]) or area_pulverizacao_ha
    valor_pulverizacao_ha = parse_currency_br(form["valor_pulverizacao_ha"]) or Decimal("0")
    total_pulverizacao = parse_currency_br(form["total_pulverizacao"])
    if form["total_pulverizacao"] and total_pulverizacao is None:
        errors["total_pulverizacao"] = "Informe um valor monetário válido."
    if total_pulverizacao is None:
        total_pulverizacao = FinanceiroAgro.calcular_total_item(area_pulverizada_real_ha, valor_pulverizacao_ha)

    valor_total_contrato = valor_monetario(form["valor_total_contrato"])
    if form["valor_total_contrato"] and valor_total_contrato is None:
        errors["valor_total_contrato"] = "Informe um valor monetário válido."
    if valor_total_contrato is None:
        valor_total_contrato = (total_mapeamento or Decimal("0")) + (total_pulverizacao or Decimal("0"))

    if not valor_total_contrato.is_finite() or not 0 <= valor_total_contrato <= LIMITE_MONETARIO:
        errors["valor_total_contrato"] = "Informe um valor bruto válido."
        valor_total_contrato = Decimal("0")
    impostos = preparar_impostos(form.get("impostos"), valor_total_contrato, errors)
    liquido = valor_total_contrato - total_retido(impostos)
    ajustes, total_ajustado = _parse_agro_baixa_ajustes(form, liquido, errors)
    if any(ajustes.values()) and not data_recebimento:
        errors["data_recebimento"] = "Informe a data do recebimento para registrar os ajustes."

    valor_recebido = valor_monetario(form["valor_recebido"])
    if form["valor_recebido"] and valor_recebido is None:
        errors["valor_recebido"] = "Informe um valor monetário válido."
    if valor_recebido is None:
        valor_recebido = Decimal("0")
    if valor_recebido > total_ajustado:
        errors["valor_recebido"] = "O valor recebido supera o total líquido com os ajustes."
    if valor_recebido > 0 and data_recebimento is None:
        errors["data_recebimento"] = "Informe a data do último recebimento parcial ou final."
    if data_recebimento and valor_recebido <= 0 and total_ajustado > 0 and form["status"] != FinanceiroAgro.STATUS_CANCELADO:
        errors["valor_recebido"] = "Informe um valor recebido maior que zero para registrar a data de recebimento."
    if form["status"] == FinanceiroAgro.STATUS_CANCELADO and valor_recebido > 0:
        errors["valor_recebido"] = "Zere o valor recebido antes de cancelar o recebível."

    comissao_por_ha = parse_currency_br(form["comissao_por_ha"]) or Decimal("0")
    valor_comissao = parse_currency_br(form["valor_comissao"])
    if form["valor_comissao"] and valor_comissao is None:
        errors["valor_comissao"] = "Informe um valor monetário válido."
    if valor_comissao is None:
        valor_comissao = FinanceiroAgro.calcular_total_comissao(
            area_pulverizada_real_ha,
            comissao_por_ha,
        )

    comissao_cooperativa_por_ha = parse_currency_br(form["comissao_cooperativa_por_ha"]) or Decimal("0")
    valor_comissao_cooperativa = parse_currency_br(form["valor_comissao_cooperativa"])
    if form["valor_comissao_cooperativa"] and valor_comissao_cooperativa is None:
        errors["valor_comissao_cooperativa"] = "Informe um valor monetário válido."
    if valor_comissao_cooperativa is None:
        valor_comissao_cooperativa = FinanceiroAgro.calcular_total_comissao(
            area_pulverizada_real_ha,
            comissao_cooperativa_por_ha,
        )

    if form["status"] not in AGRO_FINANCEIRO_STATUS_OPTIONS:
        errors["status"] = "Selecione um status válido."

    numeric_fields = {
        "impostos": impostos,
        **ajustes,
        "area_mapeamento_ha": area_mapeamento_ha,
        "valor_mapeamento_ha": valor_mapeamento_ha,
        "total_mapeamento": total_mapeamento,
        "area_pulverizacao_ha": area_pulverizacao_ha,
        "area_pulverizada_real_ha": area_pulverizada_real_ha,
        "valor_pulverizacao_ha": valor_pulverizacao_ha,
        "total_pulverizacao": total_pulverizacao,
        "valor_total_contrato": valor_total_contrato,
        "valor_recebido": valor_recebido,
        "comissao_por_ha": comissao_por_ha,
        "valor_comissao": valor_comissao,
        "comissao_cooperativa_por_ha": comissao_cooperativa_por_ha,
        "valor_comissao_cooperativa": valor_comissao_cooperativa,
    }

    if contrato:
        ordem_servico = _get_latest_agro_ordem_servico(contrato)

    resolved_status = _resolve_financeiro_agro_status(
        form["status"],
        data_vencimento,
        data_recebimento,
        total_ajustado,
        valor_recebido,
    )

    return (
        errors,
        contrato,
        banco,
        ordem_servico,
        data_elaboracao_contrato,
        data_servico_executado,
        data_vencimento,
        data_recebimento,
        numeric_fields,
        resolved_status,
    )


def _sync_financeiro_agro_form_numbers(form, numeric_fields, status):
    form["area_mapeamento_ha"] = _format_decimal_br_value(numeric_fields["area_mapeamento_ha"])
    form["valor_mapeamento_ha"] = format_currency_br(numeric_fields["valor_mapeamento_ha"])
    form["total_mapeamento"] = format_currency_br(numeric_fields["total_mapeamento"])
    form["area_pulverizacao_ha"] = _format_decimal_br_value(numeric_fields["area_pulverizacao_ha"])
    form["area_pulverizada_real_ha"] = _format_decimal_br_value(numeric_fields["area_pulverizada_real_ha"])
    form["valor_pulverizacao_ha"] = format_currency_br(numeric_fields["valor_pulverizacao_ha"])
    form["total_pulverizacao"] = format_currency_br(numeric_fields["total_pulverizacao"])
    form["valor_total_contrato"] = format_currency_br(numeric_fields["valor_total_contrato"])
    form["valor_recebido"] = format_currency_br(numeric_fields["valor_recebido"])
    form["comissao_por_ha"] = format_currency_br(numeric_fields["comissao_por_ha"])
    form["valor_comissao"] = format_currency_br(numeric_fields["valor_comissao"])
    form["comissao_cooperativa_por_ha"] = format_currency_br(numeric_fields["comissao_cooperativa_por_ha"])
    form["valor_comissao_cooperativa"] = format_currency_br(numeric_fields["valor_comissao_cooperativa"])
    form["status"] = status


def _orcamento_servico_inclui_mapeamento(servico):
    return servico in (
        OrcamentoAgro.SERVICO_MAPEAMENTO,
        OrcamentoAgro.SERVICO_MAPEAMENTO_PULVERIZACAO,
    )


def _orcamento_servico_inclui_pulverizacao(servico):
    return True


def _orcamento_mapeamento_ativo(form):
    preco_mapeamento = parse_currency_br(form.get("preco_mapeamento"))
    return (
        (form.get("mapeamento") or "").strip().upper() == "SIM"
        or _orcamento_servico_inclui_mapeamento(form.get("servico"))
        or (preco_mapeamento is not None and preco_mapeamento > 0)
    )


def _orcamento_pulverizacao_adicional_ativa(form):
    preco_pulverizacao_adicional = parse_currency_br(form.get("preco_pulverizacao_adicional"))
    return bool((form.get("cultura_alternativa") or "").strip()) or (
        preco_pulverizacao_adicional is not None and preco_pulverizacao_adicional > 0
    )


def _apply_orcamento_agro_drone_snapshot(orcamento, equipamento):
    orcamento.drone_agro_id = getattr(equipamento, "id", None) if equipamento else None
    orcamento.drone_tipo = getattr(equipamento, "tipo", None) if equipamento else None
    orcamento.drone_identificacao = getattr(equipamento, "identificacao", None) if equipamento else None
    orcamento.drone_modelo = getattr(equipamento, "modelo", None) if equipamento else None
    orcamento.drone_funcao_operacional = getattr(equipamento, "funcao_operacional", None) if equipamento else None
    orcamento.drone_registro_anatel = getattr(equipamento, "registro_anatel", None) if equipamento else None
    orcamento.drone_registro_anac = getattr(equipamento, "registro_anac", None) if equipamento else None
    orcamento.drone_capacidade_tanque_l = getattr(equipamento, "capacidade_tanque_l", None) if equipamento else None


def _apply_orcamento_agro_drone_mapeamento_snapshot(orcamento, equipamento):
    orcamento.drone_mapeamento_agro_id = getattr(equipamento, "id", None) if equipamento else None
    orcamento.drone_mapeamento_identificacao = getattr(equipamento, "identificacao", None) if equipamento else None
    orcamento.drone_mapeamento_modelo = getattr(equipamento, "modelo", None) if equipamento else None
    orcamento.drone_mapeamento_funcao_operacional = getattr(equipamento, "funcao_operacional", None) if equipamento else None
    orcamento.drone_mapeamento_registro_anatel = getattr(equipamento, "registro_anatel", None) if equipamento else None
    orcamento.drone_mapeamento_registro_anac = getattr(equipamento, "registro_anac", None) if equipamento else None


def _normalize_equipe_form(form_source):
    return {
        "nome": (form_source.get("nome") or "").strip(),
        "descricao": (form_source.get("descricao") or "").strip(),
        "ativa": (form_source.get("ativa") or "SIM").strip().upper(),
    }


def _validate_equipe_agro_form(form, *, equipe_atual=None):
    errors = {}
    if not form["nome"]:
        errors["nome"] = "Informe o nome da equipe."

    if form["nome"]:
        query = apply_prefeitura_scope(
            EquipeAgro.query.filter(db.func.lower(EquipeAgro.nome) == form["nome"].lower()),
            current_user,
            EquipeAgro.prefeitura_id,
        )
        if equipe_atual is not None:
            query = query.filter(EquipeAgro.id != equipe_atual.id)
        if query.first():
            errors["nome"] = "Já existe uma equipe agro com esse nome."

    return errors, _normalize_bool_form(form["ativa"], default=True)


def _normalize_piloto_form(form_source):
    return {
        "nome": (form_source.get("nome") or "").strip(),
        "telefone": (form_source.get("telefone") or "").strip(),
        "equipe_agro_id": (form_source.get("equipe_agro_id") or "").strip(),
        "login": (form_source.get("login") or "").strip(),
        "senha": password_input(form_source.get("senha")),
        "confirmar_senha": password_input(form_source.get("confirmar_senha")),
        "ativo": (form_source.get("ativo") or "SIM").strip().upper(),
    }


def _validate_piloto_agro_form(form, equipes, *, piloto_atual=None):
    errors = {}
    equipe = None
    if not form["nome"]:
        errors["nome"] = "Informe o nome do piloto."

    telefone_digits = only_digits(form["telefone"])
    if form["telefone"] and len(telefone_digits) not in (10, 11):
        errors["telefone"] = "Informe um telefone com DDD e 10 ou 11 dígitos."

    equipe_id = _normalize_optional_int(form["equipe_agro_id"])
    if form["equipe_agro_id"] and equipe_id is None:
        errors["equipe_agro_id"] = "Selecione uma equipe válida."
    elif equipe_id:
        equipe = next((item for item in equipes if item.id == equipe_id), None)
        if not equipe:
            errors["equipe_agro_id"] = "A equipe selecionada não foi encontrada."

    if not form["login"]:
        errors["login"] = "Informe o login de acesso do piloto agro."
    elif len(form["login"]) < 4:
        errors["login"] = "O login deve ter pelo menos 4 caracteres."
    else:
        query = Usuario.query.filter(db.func.lower(Usuario.login) == form["login"].lower())
        if piloto_atual is not None and piloto_atual.usuario is not None:
            query = query.filter(Usuario.id != piloto_atual.usuario.id)
        if query.first():
            errors["login"] = "Este login já está em uso por outro usuário."

    if (piloto_atual is None or piloto_atual.usuario is None) and not form["senha"]:
        errors["senha"] = "Informe uma senha inicial para o piloto agro."
    elif form["senha"] and len(form["senha"]) < 6:
        errors["senha"] = "A senha deve ter pelo menos 6 caracteres."

    if form["senha"] and (password_error := validate_password(form["senha"])):
        errors["senha"] = password_error

    if form["senha"] or form["confirmar_senha"]:
        if form["senha"] != form["confirmar_senha"]:
            errors["confirmar_senha"] = "A confirmação de senha não confere."

    return errors, telefone_digits, equipe_id, equipe, _normalize_bool_form(form["ativo"], default=True)


def _normalize_equipamento_form(form_source):
    return {
        "tipo": (form_source.get("tipo") or "").strip(),
        "modelo": (form_source.get("modelo") or "").strip(),
        "identificacao": (form_source.get("identificacao") or "").strip(),
        "numero_serie": (form_source.get("numero_serie") or "").strip(),
        "status": (form_source.get("status") or "Ativo").strip(),
        "funcao_operacional": (form_source.get("funcao_operacional") or "").strip(),
        "registro_anatel": (form_source.get("registro_anatel") or "").strip(),
        "registro_anac": (form_source.get("registro_anac") or "").strip(),
        "capacidade_tanque_l": (form_source.get("capacidade_tanque_l") or "").strip(),
        "largura_faixa_m": (form_source.get("largura_faixa_m") or "").strip(),
        "altura_voo_padrao_m": (form_source.get("altura_voo_padrao_m") or "").strip(),
        "ponta_pulverizacao": (form_source.get("ponta_pulverizacao") or "").strip(),
        "equipe_agro_id": (form_source.get("equipe_agro_id") or "").strip(),
    }


def _validate_equipamento_agro_form(form, equipes, *, equipamento_atual=None):
    errors = {}
    equipe = None

    for field, label in (
        ("tipo", "o tipo do equipamento"),
        ("modelo", "o modelo"),
        ("identificacao", "a identificação"),
        ("status", "o status"),
    ):
        if not form[field]:
            errors[field] = f"Informe {label}."

    equipe_id = _normalize_optional_int(form["equipe_agro_id"])
    if form["equipe_agro_id"] and equipe_id is None:
        errors["equipe_agro_id"] = "Selecione uma equipe válida."
    elif equipe_id:
        equipe = next((item for item in equipes if item.id == equipe_id), None)
        if not equipe:
            errors["equipe_agro_id"] = "A equipe selecionada não foi encontrada."

    numero_serie = (form["numero_serie"] or "").strip() or None
    if numero_serie:
        query = EquipamentoAgro.query.filter(EquipamentoAgro.numero_serie == numero_serie)
        query = apply_prefeitura_scope(query, current_user, EquipamentoAgro.prefeitura_id)
        if equipamento_atual is not None:
            query = query.filter(EquipamentoAgro.id != equipamento_atual.id)
        if query.first():
            errors["numero_serie"] = "Já existe um equipamento agro com esse número de série."

    capacidade_tanque_l = _parse_decimal_input(form["capacidade_tanque_l"])
    largura_faixa_m = _parse_decimal_input(form["largura_faixa_m"])
    altura_voo_padrao_m = _parse_decimal_input(form["altura_voo_padrao_m"])

    if form["capacidade_tanque_l"] and capacidade_tanque_l is None:
        errors["capacidade_tanque_l"] = "Informe uma capacidade valida em litros."
    elif capacidade_tanque_l is not None and capacidade_tanque_l < 0:
        errors["capacidade_tanque_l"] = "A capacidade nao pode ser negativa."

    if form["largura_faixa_m"] and largura_faixa_m is None:
        errors["largura_faixa_m"] = "Informe uma largura de faixa valida."
    elif largura_faixa_m is not None and largura_faixa_m < 0:
        errors["largura_faixa_m"] = "A largura de faixa nao pode ser negativa."

    if form["altura_voo_padrao_m"] and altura_voo_padrao_m is None:
        errors["altura_voo_padrao_m"] = "Informe uma altura de voo valida."
    elif altura_voo_padrao_m is not None and altura_voo_padrao_m < 0:
        errors["altura_voo_padrao_m"] = "A altura de voo nao pode ser negativa."

    return errors, numero_serie, equipe_id, equipe, capacidade_tanque_l, largura_faixa_m, altura_voo_padrao_m


def _validate_orcamento_form_legacy(form):
    errors = {}
    cliente = None
    area_ha = _parse_decimal_input(form.get("area_ha"))
    preco_mapeamento = parse_currency_br(form.get("preco_mapeamento"))
    preco_pulverizacao = parse_currency_br(form.get("preco_pulverizacao"))
    mapeamento_ativo = _orcamento_mapeamento_ativo(form)
    pulverizacao_ativa = _orcamento_servico_inclui_pulverizacao(form.get("servico"))

    try:
        cliente_id = int(form["cliente_agro_id"])
    except (TypeError, ValueError):
        cliente_id = None

    if not cliente_id:
        errors["cliente_agro_id"] = "Selecione o cliente."
    else:
        cliente = _get_cliente_agro_or_404(cliente_id)

    if not form["nome_fazenda"]:
        errors["nome_fazenda"] = "Informe o nome da fazenda."

    if form["servico"] not in AGRO_SERVICO_OPTIONS:
        errors["servico"] = "Selecione um serviço válido."

    if not form["area_ha"]:
        errors["preco_base"] = "Informe o preço base do orçamento."
    elif preco_base is None:
        errors["preco_base"] = "Informe um valor monetário válido. Ex.: 1500,00"
    elif preco_base < 0:
        errors["preco_base"] = "O preço base não pode ser negativo."

    mapeamento_ativo = form["mapeamento"] == "SIM"

    if mapeamento_ativo:
        if not form["preco_mapeamento"]:
            errors["preco_mapeamento"] = "Informe o preço do mapeamento."
        elif preco_mapeamento is None:
            errors["preco_mapeamento"] = "Informe um valor monetário válido. Ex.: 1500,00"
        elif preco_mapeamento < 0:
            errors["preco_mapeamento"] = "O preço do mapeamento não pode ser negativo."
    elif preco_mapeamento is None:
        preco_mapeamento = 0

    if not form["preco_pulverizacao"]:
        errors["preco_pulverizacao"] = "Informe o preço da pulverização."
    elif preco_pulverizacao is None:
        errors["preco_pulverizacao"] = "Informe um valor monetário válido. Ex.: 1500,00"
    elif preco_pulverizacao < 0:
        errors["preco_pulverizacao"] = "O preço da pulverização não pode ser negativo."

    if len(form["cultura"]) > 100:
        errors["cultura"] = "Cultura deve ter no máximo 100 caracteres."

    cep_digits = only_digits(form["cep"])
    if len(cep_digits) != 8:
        errors["cep"] = "Informe um CEP válido com 8 dígitos."

    for field, label in (
        ("logradouro", "logradouro"),
        ("numero", "numero"),
        ("bairro", "bairro"),
        ("cidade", "cidade"),
        ("uf", "UF"),
    ):
        if not form[field]:
            errors[field] = f"Informe {label}."

    if form["uf"] and len(form["uf"]) != 2:
        errors["uf"] = "UF deve ter 2 letras."

    return errors, cliente, cep_digits, preco_base, preco_mapeamento, preco_pulverizacao


def _validate_orcamento_form(form):
    errors = {}
    cliente = None
    drone_agro = None
    drone_mapeamento_agro = None
    area_ha = _parse_decimal_input(form.get("area_ha"))
    preco_mapeamento = parse_currency_br(form.get("preco_mapeamento"))
    preco_pulverizacao = parse_currency_br(form.get("preco_pulverizacao"))
    preco_pulverizacao_adicional = parse_currency_br(form.get("preco_pulverizacao_adicional"))
    mapeamento_ativo = _orcamento_mapeamento_ativo(form)
    pulverizacao_ativa = _orcamento_servico_inclui_pulverizacao(form.get("servico"))
    pulverizacao_adicional_ativa = _orcamento_pulverizacao_adicional_ativa(form)
    cliente_documento_digits = ""
    possui_produto_aplicado = (form.get("possui_produto_aplicado") or "NAO") == "SIM"
    inicio_aplicacao_prevista = _parse_iso_date(form.get("inicio_aplicacao_prevista"))
    fim_aplicacao_prevista = _parse_iso_date(form.get("fim_aplicacao_prevista"))

    try:
        cliente_id = int(form["cliente_agro_id"])
    except (TypeError, ValueError):
        cliente_id = None

    if cliente_id:
        cliente = _get_cliente_agro(cliente_id)
        if cliente is None:
            errors["cliente_agro_id"] = "Selecione um cliente valido."

    drone_agro_id = _normalize_optional_int(form.get("drone_agro_id"))
    if form.get("drone_agro_id") and drone_agro_id is None:
        errors["drone_agro_id"] = "Selecione um drone valido."
    elif drone_agro_id:
        drone_query = apply_prefeitura_scope(
            EquipamentoAgro.query,
            current_user,
            EquipamentoAgro.prefeitura_id,
        )
        drone_agro = drone_query.filter(EquipamentoAgro.id == drone_agro_id).first()
        if drone_agro is None or not _equipamento_agro_pode_ser_drone(drone_agro):
            errors["drone_agro_id"] = "O drone selecionado nao foi encontrado no cadastro do Agro."
            drone_agro = None

    drone_mapeamento_agro_id = _normalize_optional_int(form.get("drone_mapeamento_agro_id"))
    if form.get("drone_mapeamento_agro_id") and drone_mapeamento_agro_id is None:
        errors["drone_mapeamento_agro_id"] = "Selecione um drone de mapeamento valido."
    elif drone_mapeamento_agro_id:
        drone_map_query = apply_prefeitura_scope(
            EquipamentoAgro.query,
            current_user,
            EquipamentoAgro.prefeitura_id,
        )
        drone_mapeamento_agro = drone_map_query.filter(EquipamentoAgro.id == drone_mapeamento_agro_id).first()
        funcao_mapeamento = (getattr(drone_mapeamento_agro, "funcao_operacional", None) or "").strip().lower()
        if drone_mapeamento_agro is None or funcao_mapeamento != "mapeamento":
            errors["drone_mapeamento_agro_id"] = "Selecione um drone com funcao operacional de mapeamento."
            drone_mapeamento_agro = None

    if not form["cliente_nome"]:
        errors["cliente_nome"] = "Informe o nome do cliente."

    if form["cliente_documento"]:
        doc_ok, _doc_tipo, cliente_documento_digits, _doc_fmt, doc_error = validate_documento(form["cliente_documento"])
        if not doc_ok:
            errors["cliente_documento"] = doc_error
    elif cliente is not None:
        cliente_documento_digits = cliente.documento or ""

    if not form["nome_fazenda"]:
        errors["nome_fazenda"] = "Informe o nome da fazenda."

    if form["servico"] not in AGRO_SERVICO_OPTIONS:
        errors["servico"] = "Selecione um servico valido."

    if mapeamento_ativo and not form.get("drone_mapeamento_agro_id"):
        errors["drone_mapeamento_agro_id"] = "Selecione o drone de mapeamento."

    if not form["area_ha"]:
        errors["area_ha"] = "Informe a area em hectares."
    elif area_ha is None:
        errors["area_ha"] = "Informe uma area valida. Ex.: 59,27"
    elif area_ha <= 0:
        errors["area_ha"] = "A area em hectares deve ser maior que zero."

    if mapeamento_ativo:
        if not form["preco_mapeamento"]:
            errors["preco_mapeamento"] = "Informe o preco do mapeamento por ha."
        elif preco_mapeamento is None:
            errors["preco_mapeamento"] = "Informe um valor monetario valido. Ex.: 1500,00"
        elif preco_mapeamento < 0:
            errors["preco_mapeamento"] = "O preco do mapeamento nao pode ser negativo."
    elif form["preco_mapeamento"] and preco_mapeamento is None:
        errors["preco_mapeamento"] = "Informe um valor monetario valido. Ex.: 1500,00"

    if preco_mapeamento is None or not mapeamento_ativo:
        preco_mapeamento = Decimal("0")

    if pulverizacao_ativa:
        if not form["preco_pulverizacao"]:
            errors["preco_pulverizacao"] = "Informe o preco da pulverizacao por ha."
        elif preco_pulverizacao is None:
            errors["preco_pulverizacao"] = "Informe um valor monetario valido. Ex.: 1500,00"
        elif preco_pulverizacao < 0:
            errors["preco_pulverizacao"] = "O preco da pulverizacao nao pode ser negativo."
    elif form["preco_pulverizacao"] and preco_pulverizacao is None:
        errors["preco_pulverizacao"] = "Informe um valor monetario valido. Ex.: 1500,00"

    if preco_pulverizacao is None or not pulverizacao_ativa:
        preco_pulverizacao = Decimal("0")

    if len(form["cultura_alternativa"]) > 100:
        errors["cultura_alternativa"] = "Cultura adicional deve ter no maximo 100 caracteres."

    if possui_produto_aplicado:
        if not form["produto_aplicado_receituario"]:
            errors["produto_aplicado_receituario"] = "Informe o produto aplicado ou o receituario agronomico."
    elif form["produto_aplicado_receituario"]:
        form["produto_aplicado_receituario"] = ""

    if not form["inicio_aplicacao_prevista"]:
        errors["inicio_aplicacao_prevista"] = "Informe o inicio da aplicacao."
    elif inicio_aplicacao_prevista is None:
        errors["inicio_aplicacao_prevista"] = "Informe uma data valida para o inicio da aplicacao."

    if not form["fim_aplicacao_prevista"]:
        errors["fim_aplicacao_prevista"] = "Informe o fim da aplicacao."
    elif fim_aplicacao_prevista is None:
        errors["fim_aplicacao_prevista"] = "Informe uma data valida para o fim da aplicacao."

    if (
        inicio_aplicacao_prevista is not None
        and fim_aplicacao_prevista is not None
        and fim_aplicacao_prevista < inicio_aplicacao_prevista
    ):
        errors["fim_aplicacao_prevista"] = "O fim da aplicacao nao pode ser anterior ao inicio."

    if form["cultura_alternativa"]:
        if not form["preco_pulverizacao_adicional"]:
            errors["preco_pulverizacao_adicional"] = "Informe o preco da pulverizacao adicional por ha."
        elif preco_pulverizacao_adicional is None:
            errors["preco_pulverizacao_adicional"] = "Informe um valor monetario valido. Ex.: 1500,00"
        elif preco_pulverizacao_adicional < 0:
            errors["preco_pulverizacao_adicional"] = "O preco da pulverizacao adicional nao pode ser negativo."
    elif form["preco_pulverizacao_adicional"]:
        if preco_pulverizacao_adicional is None:
            errors["preco_pulverizacao_adicional"] = "Informe um valor monetario valido. Ex.: 1500,00"
        elif preco_pulverizacao_adicional < 0:
            errors["preco_pulverizacao_adicional"] = "O preco da pulverizacao adicional nao pode ser negativo."
        else:
            errors["cultura_alternativa"] = "Informe a cultura adicional para usar a pulverizacao adicional."

    if preco_pulverizacao_adicional is None or not pulverizacao_adicional_ativa:
        preco_pulverizacao_adicional = Decimal("0")

    deslocamento_habilitado = form["deslocamento_habilitado"] == "SIM"
    deslocamento_valor_km = deslocamento_km = Decimal("0")
    if deslocamento_habilitado:
        deslocamento_valor_km = valor_monetario(form["deslocamento_valor_km"])
        deslocamento_km = decimal_br(form["deslocamento_km"])
        if not deslocamento_valor_km or deslocamento_valor_km > LIMITE_MONETARIO:
            errors["deslocamento_valor_km"] = "Informe um valor por km maior que zero, com até duas casas decimais."
            deslocamento_valor_km = Decimal("0")
        if not deslocamento_km or deslocamento_km > LIMITE_MONETARIO:
            errors["deslocamento_km"] = "Informe a distância em km maior que zero, com até duas casas decimais."
            deslocamento_km = Decimal("0")
    deslocamento_total = OrcamentoAgro.calcular_valor_item(deslocamento_km, deslocamento_valor_km)
    form["deslocamento_total"] = format_currency_br(deslocamento_total)
    valor_total_calculado = OrcamentoAgro.calcular_valor_total(
        area_ha,
        preco_pulverizacao,
        preco_mapeamento,
        mapeamento_ativo=mapeamento_ativo,
        preco_pulverizacao_adicional=preco_pulverizacao_adicional,
        pulverizacao_adicional_ativa=pulverizacao_adicional_ativa,
        deslocamento_total=deslocamento_total,
    )

    if (
        area_ha is not None
        and area_ha > 0
        and "preco_mapeamento" not in errors
        and "preco_pulverizacao" not in errors
        and valor_total_calculado <= deslocamento_total
    ):
        errors["valor_total_calculado"] = "Informe valores por hectare maiores que zero para calcular o orcamento."
    elif valor_total_calculado > LIMITE_MONETARIO:
        errors["valor_total_calculado"] = "O valor total do orçamento ultrapassa R$ 9.999.999.999,99."

    if len(form["cultura"]) > 100:
        errors["cultura"] = "Cultura deve ter no maximo 100 caracteres."

    cep_digits = only_digits(form["cep"])
    if len(cep_digits) != 8:
        errors["cep"] = "Informe um CEP valido com 8 digitos."

    for field, label in (
        ("logradouro", "logradouro"),
        ("numero", "numero"),
        ("bairro", "bairro"),
        ("cidade", "cidade"),
        ("uf", "UF"),
    ):
        if not form[field]:
            errors[field] = f"Informe {label}."

    if form["uf"] and len(form["uf"]) != 2:
        errors["uf"] = "UF deve ter 2 letras."

    return (
        errors,
        cliente,
        drone_agro,
        drone_mapeamento_agro,
        cliente_documento_digits,
        cep_digits,
        area_ha,
        valor_total_calculado,
        preco_mapeamento,
        preco_pulverizacao,
        preco_pulverizacao_adicional,
        deslocamento_habilitado,
        deslocamento_valor_km,
        deslocamento_km,
        mapeamento_ativo,
        possui_produto_aplicado,
        inicio_aplicacao_prevista,
        fim_aplicacao_prevista,
    )


def _normalize_contrato_form(form_source):
    status = (form_source.get("status") or ContratoAgro.STATUS_EM_ELABORACAO).strip().upper()
    if status not in AGRO_CONTRATO_STATUS_OPTIONS:
        status = ContratoAgro.STATUS_EM_ELABORACAO

    return {
        "contratante_nome": (form_source.get("contratante_nome") or "").strip(),
        "contratante_documento": (form_source.get("contratante_documento") or "").strip(),
        "contratante_rg": (form_source.get("contratante_rg") or "").strip(),
        "contratante_cep": format_cep(form_source.get("contratante_cep") or ""),
        "contratante_logradouro": (form_source.get("contratante_logradouro") or "").strip(),
        "contratante_numero": (form_source.get("contratante_numero") or "").strip(),
        "contratante_complemento": (form_source.get("contratante_complemento") or "").strip(),
        "contratante_bairro": (form_source.get("contratante_bairro") or "").strip(),
        "contratante_cidade": (form_source.get("contratante_cidade") or "").strip(),
        "contratante_uf": (form_source.get("contratante_uf") or "").strip().upper(),
        "propriedade_nome": (form_source.get("propriedade_nome") or "").strip(),
        "propriedade_cep": format_cep(form_source.get("propriedade_cep") or ""),
        "propriedade_logradouro": (form_source.get("propriedade_logradouro") or "").strip(),
        "propriedade_numero": (form_source.get("propriedade_numero") or "").strip(),
        "propriedade_complemento": (form_source.get("propriedade_complemento") or "").strip(),
        "propriedade_bairro": (form_source.get("propriedade_bairro") or "").strip(),
        "propriedade_cidade": (form_source.get("propriedade_cidade") or "").strip(),
        "propriedade_uf": (form_source.get("propriedade_uf") or "").strip().upper(),
        "descricao_servico": (form_source.get("descricao_servico") or "").strip(),
        "cultura": (form_source.get("cultura") or "").strip(),
        "cultura_alternativa": (form_source.get("cultura_alternativa") or "").strip(),
        "area_contratada": (form_source.get("area_contratada") or "").strip(),
        "valor_total": (form_source.get("valor_total") or "").strip(),
        "valor_mapeamento_ha": (form_source.get("valor_mapeamento_ha") or "").strip(),
        "valor_pulverizacao_ha": (form_source.get("valor_pulverizacao_ha") or "").strip(),
        "valor_pulverizacao_adicional_ha": (form_source.get("valor_pulverizacao_adicional_ha") or "").strip(),
        "prazo_inicio_dias": (form_source.get("prazo_inicio_dias") or "").strip(),
        "prazo_pagamento_dias": (form_source.get("prazo_pagamento_dias") or "").strip(),
        "cidade_assinatura": (form_source.get("cidade_assinatura") or "").strip(),
        "foro_cidade": (form_source.get("foro_cidade") or "").strip(),
        "data_assinatura": (form_source.get("data_assinatura") or "").strip(),
        "observacoes_adicionais": (form_source.get("observacoes_adicionais") or "").strip(),
        "status": status,
    }


def _validate_contrato_form(form, *, deslocamento_total):
    errors = {}

    for field, label in (
        ("contratante_nome", "o nome do contratante"),
        ("contratante_documento", "o CPF/CNPJ do contratante"),
        ("contratante_logradouro", "o logradouro do contratante"),
        ("contratante_numero", "o numero do contratante"),
        ("contratante_bairro", "o bairro do contratante"),
        ("contratante_cidade", "a cidade do contratante"),
        ("contratante_uf", "a UF do contratante"),
        ("propriedade_nome", "o nome da propriedade"),
        ("propriedade_logradouro", "o logradouro da propriedade"),
        ("propriedade_numero", "o numero da propriedade"),
        ("propriedade_bairro", "o bairro da propriedade"),
        ("propriedade_cidade", "a cidade da propriedade"),
        ("propriedade_uf", "a UF da propriedade"),
        ("descricao_servico", "a descricao do servico"),
        ("prazo_inicio_dias", "o prazo de inicio"),
        ("prazo_pagamento_dias", "o prazo de pagamento"),
        ("cidade_assinatura", "a cidade da assinatura"),
        ("foro_cidade", "a cidade do foro"),
        ("data_assinatura", "a data da assinatura"),
    ):
        if not form[field]:
            errors[field] = f"Informe {label}."

    doc_digits = ""
    if form["contratante_documento"]:
        doc_ok, _doc_tipo, doc_digits, _doc_fmt, doc_error = validate_documento(form["contratante_documento"])
        if not doc_ok:
            errors["contratante_documento"] = doc_error

    contratante_cep_digits = only_digits(form["contratante_cep"])
    if len(contratante_cep_digits) != 8:
        errors["contratante_cep"] = "Informe um CEP valido com 8 digitos para o contratante."

    propriedade_cep_digits = only_digits(form["propriedade_cep"])
    if len(propriedade_cep_digits) != 8:
        errors["propriedade_cep"] = "Informe um CEP valido com 8 digitos para a propriedade."

    if form["contratante_uf"] and len(form["contratante_uf"]) != 2:
        errors["contratante_uf"] = "UF do contratante deve ter 2 letras."

    if form["propriedade_uf"] and len(form["propriedade_uf"]) != 2:
        errors["propriedade_uf"] = "UF da propriedade deve ter 2 letras."

    if form["status"] not in AGRO_CONTRATO_STATUS_OPTIONS:
        errors["status"] = "Selecione um status valido para o contrato."

    area_contratada_decimal = _parse_area_contratada_decimal(form["area_contratada"])
    valor_total = parse_currency_br(form["valor_total"])
    valor_mapeamento_ha = parse_currency_br(form["valor_mapeamento_ha"]) if form["valor_mapeamento_ha"] else 0
    valor_pulverizacao_ha = parse_currency_br(form["valor_pulverizacao_ha"]) if form["valor_pulverizacao_ha"] else 0
    valor_pulverizacao_adicional_ha = (
        parse_currency_br(form["valor_pulverizacao_adicional_ha"]) if form["valor_pulverizacao_adicional_ha"] else 0
    )

    if form["area_contratada"] and area_contratada_decimal is None:
        errors["area_contratada"] = "Informe uma area contratada valida. Ex.: 59,27 ha"

    valores_por_ha = (
        (valor_mapeamento_ha or 0)
        + (valor_pulverizacao_ha or 0)
        + (valor_pulverizacao_adicional_ha or 0)
    )
    if valor_total is None and area_contratada_decimal is not None and valores_por_ha > 0:
        valor_total = area_contratada_decimal * valores_por_ha + deslocamento_total

    if form["valor_total"] and valor_total is None:
        errors["valor_total"] = "Informe um valor monetario valido. Ex.: 1500,00"
    elif not form["valor_total"] and valor_total is None:
        errors["valor_total"] = "Informe o valor total ou preencha area contratada e os valores por ha para calcular automaticamente."
    elif valor_total is not None and valor_total < 0:
        errors["valor_total"] = "O valor total nao pode ser negativo."

    if form["valor_mapeamento_ha"] and valor_mapeamento_ha is None:
        errors["valor_mapeamento_ha"] = "Informe um valor monetario valido. Ex.: 1500,00"
    elif valor_mapeamento_ha is not None and valor_mapeamento_ha < 0:
        errors["valor_mapeamento_ha"] = "O valor do mapeamento nao pode ser negativo."

    if form["valor_pulverizacao_ha"] and valor_pulverizacao_ha is None:
        errors["valor_pulverizacao_ha"] = "Informe um valor monetario valido. Ex.: 1500,00"
    elif valor_pulverizacao_ha is not None and valor_pulverizacao_ha < 0:
        errors["valor_pulverizacao_ha"] = "O valor da pulverizacao nao pode ser negativo."

    if len(form["cultura"]) > 100:
        errors["cultura"] = "Cultura deve ter no maximo 100 caracteres."

    if len(form["cultura_alternativa"]) > 100:
        errors["cultura_alternativa"] = "Cultura adicional deve ter no maximo 100 caracteres."

    if form["cultura_alternativa"]:
        if not form["valor_pulverizacao_adicional_ha"]:
            errors["valor_pulverizacao_adicional_ha"] = "Informe o valor da pulverizacao adicional por ha."
        elif valor_pulverizacao_adicional_ha is None:
            errors["valor_pulverizacao_adicional_ha"] = "Informe um valor monetario valido. Ex.: 1500,00"
        elif valor_pulverizacao_adicional_ha < 0:
            errors["valor_pulverizacao_adicional_ha"] = "O valor da pulverizacao adicional nao pode ser negativo."
    elif form["valor_pulverizacao_adicional_ha"]:
        if valor_pulverizacao_adicional_ha is None:
            errors["valor_pulverizacao_adicional_ha"] = "Informe um valor monetario valido. Ex.: 1500,00"
        elif valor_pulverizacao_adicional_ha < 0:
            errors["valor_pulverizacao_adicional_ha"] = "O valor da pulverizacao adicional nao pode ser negativo."
        else:
            errors["cultura_alternativa"] = "Informe a cultura adicional para usar a pulverizacao adicional."

    try:
        prazo_inicio_dias = int(form["prazo_inicio_dias"])
        if prazo_inicio_dias <= 0:
            raise ValueError
    except (TypeError, ValueError):
        prazo_inicio_dias = None
        errors["prazo_inicio_dias"] = "Informe um prazo de inicio valido em dias."

    try:
        prazo_pagamento_dias = int(form["prazo_pagamento_dias"])
        if prazo_pagamento_dias <= 0:
            raise ValueError
    except (TypeError, ValueError):
        prazo_pagamento_dias = None
        errors["prazo_pagamento_dias"] = "Informe um prazo de pagamento valido em dias."

    data_assinatura = None
    if form["data_assinatura"]:
        try:
            data_assinatura = datetime.strptime(form["data_assinatura"], "%Y-%m-%d").date()
        except ValueError:
            errors["data_assinatura"] = "Informe uma data de assinatura valida."

    return (
        errors,
        doc_digits,
        contratante_cep_digits,
        propriedade_cep_digits,
        valor_total,
        valor_mapeamento_ha or 0,
        valor_pulverizacao_ha or 0,
        valor_pulverizacao_adicional_ha or 0,
        prazo_inicio_dias,
        prazo_pagamento_dias,
        data_assinatura,
    )


def _normalize_contrato_template_form(form_source):
    status = (form_source.get("status") or ContratoAgro.STATUS_APROVADO).strip().upper()
    return {
        "status": status if status in AGRO_CONTRATO_STATUS_OPTIONS else ContratoAgro.STATUS_APROVADO,
        "equipe_agro_id": (form_source.get("equipe_agro_id") or "").strip(),
    }


def _validate_contrato_template_form(form, equipes):
    errors = {}
    equipe = None

    if form["status"] not in AGRO_CONTRATO_STATUS_OPTIONS:
        errors["status"] = "Selecione um status valido."

    equipe_id = _normalize_optional_int(form["equipe_agro_id"])
    if form["equipe_agro_id"] and equipe_id is None:
        errors["equipe_agro_id"] = "Selecione uma equipe valida."
    elif equipe_id:
        equipe = next((item for item in equipes if item.id == equipe_id), None)
        if not equipe:
            errors["equipe_agro_id"] = "A equipe selecionada nao foi encontrada."

    if form["status"] == ContratoAgro.STATUS_APROVADO and equipe_id is None:
        errors["equipe_agro_id"] = "Para manter o contrato aprovado, selecione a equipe responsavel."

    return errors, equipe_id, equipe


def _build_contrato_agro_draft(orcamento):
    cliente = orcamento.cliente
    return ContratoAgro(
        prefeitura_id=orcamento.prefeitura_id,
        orcamento=orcamento,
        contratante_nome=(cliente.nome if cliente else orcamento.cliente_nome) or "",
        contratante_documento=(cliente.documento if cliente else orcamento.cliente_documento) or "",
        contratante_rg="",
        contratante_cep=(cliente.cep if cliente else "") or "",
        contratante_logradouro=(cliente.logradouro if cliente else "") or "",
        contratante_numero=(cliente.numero if cliente else "") or "",
        contratante_complemento=(cliente.complemento if cliente else "") or None,
        contratante_bairro=(cliente.bairro if cliente else "") or "",
        contratante_cidade=(cliente.cidade if cliente else "") or "",
        contratante_uf=(cliente.uf if cliente else "") or "",
        propriedade_nome=orcamento.nome_fazenda or "",
        propriedade_cep=orcamento.cep or "",
        propriedade_logradouro=orcamento.logradouro or "",
        propriedade_numero=orcamento.numero or "",
        propriedade_complemento=orcamento.complemento or None,
        propriedade_bairro=orcamento.bairro or "",
        propriedade_cidade=orcamento.cidade or "",
        propriedade_uf=orcamento.uf or "",
        descricao_servico=(
            f"{orcamento.servico} na cultura de {orcamento.culturas_formatadas}"
            if orcamento.culturas_formatadas
            else (orcamento.servico or "Prestacao de servicos agro")
        ),
        cultura=orcamento.cultura or None,
        cultura_alternativa=orcamento.cultura_alternativa or None,
        area_contratada=orcamento.area_ha_formatada or None,
        valor_total=orcamento.valor_total_calculado or 0,
        valor_mapeamento_ha=orcamento.preco_mapeamento or 0,
        valor_pulverizacao_ha=orcamento.preco_pulverizacao or 0,
        valor_pulverizacao_adicional_ha=orcamento.preco_pulverizacao_adicional or 0,
        prazo_inicio_dias=10,
        prazo_pagamento_dias=10,
        cidade_assinatura="São Paulo",
        foro_cidade="São Paulo",
        data_assinatura=datetime.now().date(),
        observacoes_adicionais=None,
        status=ContratoAgro.STATUS_EM_ELABORACAO,
    )


def _build_os_agro_identificador():
    return f"AGRO-{datetime.now():%Y%m%d%H%M%S}-{uuid.uuid4().hex[:24].upper()}"


def _build_agro_os_area_summary(contrato, *, excluir_os=None):
    contratada = _parse_area_contratada_decimal(contrato.area_contratada)
    concluida = sum(
        (
            ordem.area_total_ha
            for ordem in contrato.ordens_servico
            if ordem is not excluir_os
            and ordem.status == OrdemServicoAgro.STATUS_CONCLUIDA
            and ordem.area_total_ha is not None
        ),
        Decimal("0"),
    )
    saldo = None
    if contratada is not None:
        contratada = Decimal(f"{contratada:.2f}")
        saldo = max(contratada - concluida, Decimal("0"))
    return {
        "contratada": _format_decimal_br_value(contratada),
        "concluida": _format_decimal_br_value(concluida),
        "saldo": _format_decimal_br_value(saldo),
        "pode_enviar": (
            contrato.status == ContratoAgro.STATUS_APROVADO
            and contrato.equipe is not None
            and contrato.equipe.ativa
        ),
    }


def _build_equipamento_agro_meta(equipamento):
    if equipamento is None:
        return {}

    return {
        "id": equipamento.id,
        "identificacao": equipamento.identificacao or "",
        "modelo": equipamento.modelo or "",
        "tipo": equipamento.tipo or "",
        "registro_anatel": equipamento.registro_anatel or "",
        "registro_anac": equipamento.registro_anac or "",
        "capacidade_tanque_l": str(equipamento.capacidade_tanque_l or ""),
        "largura_faixa_m": str(equipamento.largura_faixa_m or ""),
        "altura_voo_padrao_m": str(equipamento.altura_voo_padrao_m or ""),
        "ponta_pulverizacao": equipamento.ponta_pulverizacao or "",
        "funcao_operacional": equipamento.funcao_operacional or "",
    }


def _apply_os_agro_drone_snapshot(ordem_servico, equipamento, *, prefix):
    setattr(ordem_servico, f"{prefix}_identificacao", getattr(equipamento, "identificacao", None) if equipamento else None)
    setattr(ordem_servico, f"{prefix}_modelo", getattr(equipamento, "modelo", None) if equipamento else None)
    setattr(ordem_servico, f"{prefix}_tipo", getattr(equipamento, "tipo", None) if equipamento else None)
    setattr(ordem_servico, f"{prefix}_registro_anatel", getattr(equipamento, "registro_anatel", None) if equipamento else None)
    setattr(ordem_servico, f"{prefix}_registro_anac", getattr(equipamento, "registro_anac", None) if equipamento else None)


def _build_os_agro_defaults(contrato):
    orcamento = contrato.orcamento
    return {
        "identificador_os": _build_os_agro_identificador(),
        "status": OrdemServicoAgro.STATUS_PLANEJADA,
        "data_aplicacao": "",
        "periodo_aplicacao": "",
        "equipe_agro_id": str(contrato.equipe_agro_id or ""),
        "drone_pulverizacao_id": "",
        "drone_mapeamento_id": "",
        "cliente_nome": (orcamento.cliente_nome or contrato.contratante_nome or "").strip(),
        "propriedade_nome": (contrato.propriedade_nome or orcamento.nome_fazenda or "").strip(),
        "cultura": (contrato.culturas_formatadas or orcamento.culturas_formatadas or "").strip(),
        "servico": (orcamento.servico or "").strip(),
        "protocolo": (orcamento.protocolo or "").strip(),
        "cidade_operacao": (contrato.propriedade_cidade or orcamento.cidade or "").strip(),
        "uf_operacao": (contrato.propriedade_uf or orcamento.uf or "").strip(),
        "altura_voo_m": "",
        "largura_faixa_m": "",
        "ponta_pulverizacao": "",
        "mapeamento_descricao": "",
        "temperatura_min_c": "",
        "temperatura_max_c": "",
        "umidade_min_pct": "",
        "umidade_max_pct": "",
        "vento_min_kmh": "",
        "vento_max_kmh": "",
        "area_total_ha": "",
        "total_calda_l": "",
        "media_aplicada_l_ha": "",
        "taxa_aplicacao_l_ha": "",
        "tipo_aplicacao": "Area Total",
        "produto_aplicado": "",
        "formulacao_produto": "",
        "dosagem": "",
        "classe_toxica": "",
        "observacoes": "",
    }


def _serialize_os_agro_form(ordem_servico):
    return {
        "identificador_os": ordem_servico.identificador_os or "",
        "status": ordem_servico.status or OrdemServicoAgro.STATUS_PLANEJADA,
        "data_aplicacao": ordem_servico.data_aplicacao.isoformat() if ordem_servico.data_aplicacao else "",
        "periodo_aplicacao": ordem_servico.periodo_aplicacao or "",
        "equipe_agro_id": str(ordem_servico.equipe_agro_id or ""),
        "drone_pulverizacao_id": str(ordem_servico.drone_pulverizacao_id or ""),
        "drone_mapeamento_id": str(ordem_servico.drone_mapeamento_id or ""),
        "cliente_nome": ordem_servico.cliente_nome or "",
        "propriedade_nome": ordem_servico.propriedade_nome or "",
        "cultura": ordem_servico.cultura or "",
        "servico": ordem_servico.servico or "",
        "protocolo": ordem_servico.protocolo or "",
        "cidade_operacao": ordem_servico.cidade_operacao or "",
        "uf_operacao": ordem_servico.uf_operacao or "",
        "altura_voo_m": _format_decimal_br_value(ordem_servico.altura_voo_m),
        "largura_faixa_m": _format_decimal_br_value(ordem_servico.largura_faixa_m),
        "ponta_pulverizacao": ordem_servico.ponta_pulverizacao or "",
        "mapeamento_descricao": ordem_servico.mapeamento_descricao or "",
        "temperatura_min_c": _format_decimal_br_value(ordem_servico.temperatura_min_c),
        "temperatura_max_c": _format_decimal_br_value(ordem_servico.temperatura_max_c),
        "umidade_min_pct": _format_decimal_br_value(ordem_servico.umidade_min_pct),
        "umidade_max_pct": _format_decimal_br_value(ordem_servico.umidade_max_pct),
        "vento_min_kmh": _format_decimal_br_value(ordem_servico.vento_min_kmh),
        "vento_max_kmh": _format_decimal_br_value(ordem_servico.vento_max_kmh),
        "area_total_ha": _format_decimal_br_value(ordem_servico.area_total_ha),
        "total_calda_l": _format_decimal_br_value(ordem_servico.total_calda_l),
        "media_aplicada_l_ha": _format_decimal_br_value(ordem_servico.media_aplicada_l_ha),
        "taxa_aplicacao_l_ha": _format_decimal_br_value(ordem_servico.taxa_aplicacao_l_ha),
        "tipo_aplicacao": ordem_servico.tipo_aplicacao or "",
        "produto_aplicado": ordem_servico.produto_aplicado or "",
        "formulacao_produto": ordem_servico.formulacao_produto or "",
        "dosagem": ordem_servico.dosagem or "",
        "classe_toxica": ordem_servico.classe_toxica or "",
        "observacoes": ordem_servico.observacoes or "",
    }


def _normalize_os_agro_form(form_source):
    status = (form_source.get("status") or OrdemServicoAgro.STATUS_PLANEJADA).strip().upper()
    if status not in AGRO_OS_STATUS_OPTIONS:
        status = OrdemServicoAgro.STATUS_PLANEJADA

    return {
        "identificador_os": (form_source.get("identificador_os") or "").strip(),
        "status": status,
        "data_aplicacao": (form_source.get("data_aplicacao") or "").strip(),
        "periodo_aplicacao": (form_source.get("periodo_aplicacao") or "").strip(),
        "equipe_agro_id": (form_source.get("equipe_agro_id") or "").strip(),
        "drone_pulverizacao_id": (form_source.get("drone_pulverizacao_id") or "").strip(),
        "drone_mapeamento_id": (form_source.get("drone_mapeamento_id") or "").strip(),
        "cliente_nome": (form_source.get("cliente_nome") or "").strip(),
        "propriedade_nome": (form_source.get("propriedade_nome") or "").strip(),
        "cultura": (form_source.get("cultura") or "").strip(),
        "servico": (form_source.get("servico") or "").strip(),
        "protocolo": (form_source.get("protocolo") or "").strip(),
        "cidade_operacao": (form_source.get("cidade_operacao") or "").strip(),
        "uf_operacao": (form_source.get("uf_operacao") or "").strip().upper(),
        "altura_voo_m": (form_source.get("altura_voo_m") or "").strip(),
        "largura_faixa_m": (form_source.get("largura_faixa_m") or "").strip(),
        "ponta_pulverizacao": (form_source.get("ponta_pulverizacao") or "").strip(),
        "mapeamento_descricao": (form_source.get("mapeamento_descricao") or "").strip(),
        "temperatura_min_c": (form_source.get("temperatura_min_c") or "").strip(),
        "temperatura_max_c": (form_source.get("temperatura_max_c") or "").strip(),
        "umidade_min_pct": (form_source.get("umidade_min_pct") or "").strip(),
        "umidade_max_pct": (form_source.get("umidade_max_pct") or "").strip(),
        "vento_min_kmh": (form_source.get("vento_min_kmh") or "").strip(),
        "vento_max_kmh": (form_source.get("vento_max_kmh") or "").strip(),
        "area_total_ha": (form_source.get("area_total_ha") or "").strip(),
        "total_calda_l": (form_source.get("total_calda_l") or "").strip(),
        "media_aplicada_l_ha": (form_source.get("media_aplicada_l_ha") or "").strip(),
        "taxa_aplicacao_l_ha": (form_source.get("taxa_aplicacao_l_ha") or "").strip(),
        "tipo_aplicacao": (form_source.get("tipo_aplicacao") or "").strip(),
        "produto_aplicado": (form_source.get("produto_aplicado") or "").strip(),
        "formulacao_produto": (form_source.get("formulacao_produto") or "").strip(),
        "dosagem": (form_source.get("dosagem") or "").strip(),
        "classe_toxica": (form_source.get("classe_toxica") or "").strip(),
        "observacoes": (form_source.get("observacoes") or "").strip(),
    }


def _validate_os_agro_form(form, equipes, equipamentos, *, ordem_atual=None):
    errors = {}

    if form["status"] not in AGRO_OS_STATUS_OPTIONS:
        errors["status"] = "Selecione um status valido."

    if not form["identificador_os"]:
        errors["identificador_os"] = "Informe o identificador da OS Agro."
    elif len(form["identificador_os"]) > 50:
        errors["identificador_os"] = "Informe um identificador com até 50 caracteres."
    else:
        query = OrdemServicoAgro.query.filter(db.func.lower(OrdemServicoAgro.identificador_os) == form["identificador_os"].lower())
        if ordem_atual is not None:
            query = query.filter(OrdemServicoAgro.id != ordem_atual.id)
        if query.with_entities(OrdemServicoAgro.id).first():
            errors["identificador_os"] = "Ja existe uma OS Agro com esse identificador."

    if not form["cliente_nome"]:
        errors["cliente_nome"] = "Informe o nome do cliente."
    if not form["propriedade_nome"]:
        errors["propriedade_nome"] = "Informe o nome da propriedade."
    if not form["data_aplicacao"]:
        errors["data_aplicacao"] = "Informe a data da aplicacao."

    data_aplicacao = None
    if form["data_aplicacao"]:
        try:
            data_aplicacao = datetime.strptime(form["data_aplicacao"], "%Y-%m-%d").date()
        except ValueError:
            errors["data_aplicacao"] = "Informe uma data valida."

    equipe_id = _normalize_optional_int(form["equipe_agro_id"])
    equipe = None
    if equipe_id is None:
        errors["equipe_agro_id"] = "Selecione a equipe responsavel."
    else:
        equipe = next((item for item in equipes if item.id == equipe_id), None)
        if not equipe:
            errors["equipe_agro_id"] = "A equipe selecionada nao foi encontrada."

    drone_pulverizacao_id = _normalize_optional_int(form["drone_pulverizacao_id"])
    drone_pulverizacao = None
    if drone_pulverizacao_id:
        drone_pulverizacao = next((item for item in equipamentos if item.id == drone_pulverizacao_id), None)
        if not drone_pulverizacao:
            errors["drone_pulverizacao_id"] = "Selecione um drone de pulverizacao valido."
        elif not _equipamento_agro_pode_ser_drone(drone_pulverizacao, funcao_operacional="pulverizacao"):
            errors["drone_pulverizacao_id"] = "Selecione um drone de pulverizacao, nao uma bateria ou outro equipamento."
        elif equipe_id and drone_pulverizacao.equipe_agro_id not in (None, equipe_id):
            errors["drone_pulverizacao_id"] = "O drone de pulverizacao precisa pertencer a equipe selecionada."

    drone_mapeamento_id = _normalize_optional_int(form["drone_mapeamento_id"])
    drone_mapeamento = None
    if drone_mapeamento_id:
        drone_mapeamento = next((item for item in equipamentos if item.id == drone_mapeamento_id), None)
        if not drone_mapeamento:
            errors["drone_mapeamento_id"] = "Selecione um drone de mapeamento valido."
        elif not _equipamento_agro_pode_ser_drone(drone_mapeamento, funcao_operacional="mapeamento"):
            errors["drone_mapeamento_id"] = "Selecione um drone de mapeamento, nao uma bateria ou outro equipamento."
        elif equipe_id and drone_mapeamento.equipe_agro_id not in (None, equipe_id):
            errors["drone_mapeamento_id"] = "O drone de mapeamento precisa pertencer a equipe selecionada."

    numeric_fields = {}
    for field_name in AGRO_OS_NUMERIC_FIELDS:
        value = _parse_decimal_input(form[field_name])
        if form[field_name] and value is None:
            errors[field_name] = "Informe um valor numerico valido."
        numeric_fields[field_name] = value

    area = numeric_fields["area_total_ha"]
    if form["area_total_ha"] and (
        not re.fullmatch(r"[0-9][0-9.,]*", form["area_total_ha"])
        or (area is not None and area >= Decimal("9999999999.995"))
    ):
        errors["area_total_ha"] = "Informe uma área aplicada válida em hectares."
    elif (
        form["status"] == OrdemServicoAgro.STATUS_CONCLUIDA
        and (area is None or area < Decimal("0.005"))
        and not (
            ordem_atual is not None
            and ordem_atual.status == OrdemServicoAgro.STATUS_CONCLUIDA
            and area == ordem_atual.area_total_ha
        )
    ):
        errors.setdefault("area_total_ha", "Informe a área aplicada para concluir a OS.")

    if form["uf_operacao"] and len(form["uf_operacao"]) != 2:
        errors["uf_operacao"] = "UF deve ter 2 letras."

    return errors, data_aplicacao, equipe_id, equipe, drone_pulverizacao_id, drone_pulverizacao, drone_mapeamento_id, drone_mapeamento, numeric_fields


def _save_os_agro_attachment(ordem_servico, uploaded_file):
    if not uploaded_file or not uploaded_file.filename:
        return None

    original_filename = secure_filename(uploaded_file.filename)
    if "." not in original_filename or original_filename.rsplit(".", 1)[1].lower() != "pdf":
        raise ValueError("O relatorio final da OS Agro deve ser um arquivo PDF.")

    folder = get_os_agro_attachment_folder()
    stored_filename = f"os_agro_{ordem_servico.id}_{datetime.now().strftime('%Y%m%d%H%M%S%f')}.pdf"
    absolute_path = os.path.join(folder, stored_filename)

    previous_relative_path = (ordem_servico.relatorio_pdf_path or "").strip()
    save_file(uploaded_file, absolute_path)

    ordem_servico.relatorio_pdf_path = os.path.join("agro", "os", stored_filename).replace("\\", "/")
    ordem_servico.relatorio_pdf_nome = original_filename
    _remove_os_agro_uploaded_file(previous_relative_path, keep_relative_path=ordem_servico.relatorio_pdf_path)
    return original_filename


def _remove_os_agro_uploaded_file(relative_path, *, keep_relative_path=None):
    relative_path = (relative_path or "").strip().replace("\\", "/")
    keep_relative_path = (keep_relative_path or "").strip().replace("\\", "/")
    if not relative_path or relative_path == keep_relative_path:
        return

    absolute_path = os.path.join(get_os_agro_attachment_folder(), os.path.basename(relative_path))
    if os.path.exists(absolute_path):
        try:
            remove_file(absolute_path)
        except OSError:
            pass


def _remove_os_agro_attachments(ordem_servico):
    _remove_os_agro_uploaded_file(getattr(ordem_servico, "relatorio_pdf_path", None))
    _remove_os_agro_uploaded_file(getattr(ordem_servico, "mapa_aplicacao_path", None))
    ordem_servico.relatorio_pdf_path = None
    ordem_servico.relatorio_pdf_nome = None
    ordem_servico.mapa_aplicacao_path = None
    ordem_servico.mapa_aplicacao_nome = None


def _save_os_agro_map_image(ordem_servico, uploaded_file):
    if not uploaded_file or not uploaded_file.filename:
        return None

    original_filename = secure_filename(uploaded_file.filename)
    if "." not in original_filename:
        raise ValueError("A imagem do mapa da OS Agro precisa ser PNG ou JPG.")

    extension = original_filename.rsplit(".", 1)[1].lower()
    if extension not in AGRO_OS_MAP_IMAGE_EXTENSIONS:
        raise ValueError("A imagem do mapa da OS Agro precisa ser PNG ou JPG.")

    folder = get_os_agro_attachment_folder()
    stored_filename = f"os_agro_mapa_{ordem_servico.id}_{datetime.now().strftime('%Y%m%d%H%M%S%f')}.{extension}"
    absolute_path = os.path.join(folder, stored_filename)

    previous_relative_path = (ordem_servico.mapa_aplicacao_path or "").strip()
    save_file(uploaded_file, absolute_path)

    ordem_servico.mapa_aplicacao_path = os.path.join("agro", "os", stored_filename).replace("\\", "/")
    ordem_servico.mapa_aplicacao_nome = original_filename
    _remove_os_agro_uploaded_file(previous_relative_path, keep_relative_path=ordem_servico.mapa_aplicacao_path)
    return original_filename


def _orcamento_exige_rd_mapeamento(orcamento):
    return bool(orcamento and orcamento.inclui_mapeamento)


def _rd_mapeamento_esta_preenchida(rd):
    return bool(rd and rd.status == RdMapeamentoAgro.STATUS_PREENCHIDO)


def _get_rd_mapeamento_agro_or_404(rd_id: int):
    if getattr(current_user, "tipo_usuario", None) == "piloto_agro":
        query = RdMapeamentoAgro.query
    else:
        query = apply_prefeitura_scope(RdMapeamentoAgro.query, current_user, RdMapeamentoAgro.prefeitura_id)
    return query.filter(RdMapeamentoAgro.id == rd_id).first_or_404()


def _normalize_rd_mapeamento_form(form_source):
    return {
        "equipe_agro_id": (form_source.get("equipe_agro_id") or "").strip(),
        "cliente_nome": (form_source.get("cliente_nome") or "").strip(),
        "numero_os": (form_source.get("numero_os") or "").strip(),
        "propriedade_nome": (form_source.get("propriedade_nome") or "").strip(),
        "municipio": (form_source.get("municipio") or "").strip(),
        "uf": (form_source.get("uf") or "").strip().upper(),
        "proprietario_ou_preposto": (form_source.get("proprietario_ou_preposto") or "").strip(),
        "tipo_servico": (form_source.get("tipo_servico") or "").strip(),
        "cultura": (form_source.get("cultura") or "").strip(),
        "equipamento": (form_source.get("equipamento") or "").strip(),
        "altura_voo_m": (form_source.get("altura_voo_m") or "").strip(),
        "area_ha": (form_source.get("area_ha") or "").strip(),
        "sobreposicao_frontal_pct": (form_source.get("sobreposicao_frontal_pct") or "").strip(),
        "sobreposicao_lateral_pct": (form_source.get("sobreposicao_lateral_pct") or "").strip(),
        "gsd": (form_source.get("gsd") or "").strip(),
        "outros": (form_source.get("outros") or "").strip(),
        "data_relatorio": (form_source.get("data_relatorio") or "").strip(),
        "rede_energia_baixa": (form_source.get("rede_energia_baixa") or "").strip().upper(),
        "rede_energia_alta_media": (form_source.get("rede_energia_alta_media") or "").strip().upper(),
        "poste": (form_source.get("poste") or "").strip().upper(),
        "poste_com_tirante": (form_source.get("poste_com_tirante") or "").strip().upper(),
        "acesso_area": (form_source.get("acesso_area") or "").strip().upper(),
        "arvores_secas": (form_source.get("arvores_secas") or "").strip().upper(),
        "outros_area": (form_source.get("outros_area") or "").strip(),
        "observacoes": (form_source.get("observacoes") or "").strip(),
        "responsavel_nome": (form_source.get("responsavel_nome") or "").strip(),
    }


def _validate_rd_mapeamento_form(form, equipes, *, require_full=False):
    errors = {}

    equipe_id = _normalize_optional_int(form["equipe_agro_id"])
    equipe = None
    if equipe_id is None:
        errors["equipe_agro_id"] = "Selecione a equipe responsavel pela RD."
    else:
        equipe = next((item for item in equipes if item.id == equipe_id), None)
        if equipe is None:
            errors["equipe_agro_id"] = "A equipe selecionada nao foi encontrada."

    for field_name, label in (
        ("cliente_nome", "cliente"),
        ("propriedade_nome", "propriedade"),
        ("municipio", "municipio"),
    ):
        if not form[field_name]:
            errors[field_name] = f"Informe o {label}."

    if form["uf"] and len(form["uf"]) != 2:
        errors["uf"] = "UF deve ter 2 letras."
    if require_full and not form["uf"]:
        errors["uf"] = "Informe a UF."

    data_relatorio = None
    if form["data_relatorio"]:
        try:
            data_relatorio = datetime.strptime(form["data_relatorio"], "%Y-%m-%d").date()
        except ValueError:
            errors["data_relatorio"] = "Informe uma data valida."
    elif require_full:
        errors["data_relatorio"] = "Informe a data da RD."

    numeric_fields = {}
    for field_name in (
        "altura_voo_m",
        "area_ha",
        "sobreposicao_frontal_pct",
        "sobreposicao_lateral_pct",
    ):
        value = _parse_decimal_input(form[field_name])
        if form[field_name] and value is None:
            errors[field_name] = "Informe um valor numerico valido."
        numeric_fields[field_name] = value

    for field_name in (
        "rede_energia_baixa",
        "rede_energia_alta_media",
        "poste",
        "poste_com_tirante",
        "acesso_area",
        "arvores_secas",
    ):
        raw = form[field_name]
        if raw and raw not in AGRO_RD_MAPEAMENTO_RESPOSTA_OPTIONS:
            errors[field_name] = "Selecione Sim ou Nao."
        elif require_full and not raw:
            errors[field_name] = "Responda este item."

    if require_full and not form["responsavel_nome"]:
        errors["responsavel_nome"] = "Informe o responsavel pela RD."

    return errors, equipe_id, equipe, data_relatorio, numeric_fields


def _apply_rd_mapeamento_form(
    rd,
    orcamento,
    form,
    *,
    equipe_id,
    equipe=None,
    data_relatorio,
    numeric_fields,
    piloto=None,
    mark_completed=False,
):
    rd.prefeitura_id = (
        getattr(equipe, "prefeitura_id", None)
        or getattr(piloto, "prefeitura_id", None)
        or orcamento.prefeitura_id
        or rd.prefeitura_id
    )
    rd.orcamento_agro_id = orcamento.id
    rd.equipe_agro_id = equipe_id
    rd.cliente_nome = form["cliente_nome"]
    rd.numero_os = form["numero_os"] or None
    rd.propriedade_nome = form["propriedade_nome"]
    rd.municipio = form["municipio"]
    rd.uf = form["uf"] or None
    rd.proprietario_ou_preposto = form["proprietario_ou_preposto"] or None
    rd.tipo_servico = form["tipo_servico"] or None
    rd.cultura = form["cultura"] or None
    rd.equipamento = form["equipamento"] or None
    rd.altura_voo_m = numeric_fields["altura_voo_m"]
    rd.area_ha = numeric_fields["area_ha"]
    rd.sobreposicao_frontal_pct = numeric_fields["sobreposicao_frontal_pct"]
    rd.sobreposicao_lateral_pct = numeric_fields["sobreposicao_lateral_pct"]
    rd.gsd = form["gsd"] or None
    rd.outros = form["outros"] or None
    rd.data_relatorio = data_relatorio
    rd.rede_energia_baixa = form["rede_energia_baixa"] or None
    rd.rede_energia_alta_media = form["rede_energia_alta_media"] or None
    rd.poste = form["poste"] or None
    rd.poste_com_tirante = form["poste_com_tirante"] or None
    rd.acesso_area = form["acesso_area"] or None
    rd.arvores_secas = form["arvores_secas"] or None
    rd.outros_area = form["outros_area"] or None
    rd.observacoes = form["observacoes"] or None
    rd.responsavel_nome = form["responsavel_nome"] or None

    if mark_completed:
        rd.status = RdMapeamentoAgro.STATUS_PREENCHIDO
        rd.piloto_agro_id = getattr(piloto, "id", None)
        rd.preenchido_em = datetime.now()
    elif rd.status != RdMapeamentoAgro.STATUS_PREENCHIDO:
        rd.status = RdMapeamentoAgro.STATUS_AGUARDANDO_PREENCHIMENTO

    if not rd.enviado_em:
        rd.enviado_em = datetime.now()


def _build_rd_mapeamento_form_context(*, orcamento, form, errors, equipes, rd=None, pilot_form_mode=False, piloto_logado=None):
    return {
        "orcamento": orcamento,
        "rd": rd,
        "form": form,
        "errors": errors,
        "equipes": equipes,
        "pilot_form_mode": pilot_form_mode,
        "piloto_logado": piloto_logado,
        "resposta_options": AGRO_RD_MAPEAMENTO_RESPOSTA_OPTIONS,
        "rd_status_options": AGRO_RD_MAPEAMENTO_STATUS_OPTIONS,
    }


def _apply_ordem_servico_agro_form(ordem_servico, contrato, form, *, data_aplicacao, equipe_id, drone_pulverizacao_id, drone_pulverizacao, drone_mapeamento_id, drone_mapeamento, numeric_fields, piloto=None):
    orcamento = contrato.orcamento

    ordem_servico.prefeitura_id = contrato.prefeitura_id
    ordem_servico.contrato_agro_id = contrato.id
    ordem_servico.orcamento_agro_id = orcamento.id
    ordem_servico.equipe_agro_id = equipe_id
    if piloto is not None:
        ordem_servico.piloto_agro_id = piloto.id
    ordem_servico.drone_pulverizacao_id = drone_pulverizacao_id
    ordem_servico.drone_mapeamento_id = drone_mapeamento_id
    ordem_servico.identificador_os = form["identificador_os"]
    ordem_servico.status = form["status"]
    ordem_servico.data_aplicacao = data_aplicacao
    ordem_servico.periodo_aplicacao = form["periodo_aplicacao"] or None
    ordem_servico.cliente_nome = form["cliente_nome"]
    ordem_servico.propriedade_nome = form["propriedade_nome"]
    ordem_servico.cultura = form["cultura"] or None
    ordem_servico.servico = form["servico"] or None
    ordem_servico.protocolo = form["protocolo"] or None
    ordem_servico.cidade_operacao = form["cidade_operacao"] or None
    ordem_servico.uf_operacao = form["uf_operacao"] or None
    ordem_servico.altura_voo_m = numeric_fields["altura_voo_m"]
    ordem_servico.largura_faixa_m = numeric_fields["largura_faixa_m"]
    ordem_servico.ponta_pulverizacao = form["ponta_pulverizacao"] or None
    ordem_servico.mapeamento_descricao = form["mapeamento_descricao"] or None
    ordem_servico.temperatura_min_c = numeric_fields["temperatura_min_c"]
    ordem_servico.temperatura_max_c = numeric_fields["temperatura_max_c"]
    ordem_servico.umidade_min_pct = numeric_fields["umidade_min_pct"]
    ordem_servico.umidade_max_pct = numeric_fields["umidade_max_pct"]
    ordem_servico.vento_min_kmh = numeric_fields["vento_min_kmh"]
    ordem_servico.vento_max_kmh = numeric_fields["vento_max_kmh"]
    ordem_servico.area_total_ha = numeric_fields["area_total_ha"]
    ordem_servico.total_calda_l = numeric_fields["total_calda_l"]
    ordem_servico.media_aplicada_l_ha = numeric_fields["media_aplicada_l_ha"]
    ordem_servico.taxa_aplicacao_l_ha = numeric_fields["taxa_aplicacao_l_ha"]
    ordem_servico.tipo_aplicacao = form["tipo_aplicacao"] or None
    ordem_servico.produto_aplicado = form["produto_aplicado"] or None
    ordem_servico.formulacao_produto = form["formulacao_produto"] or None
    ordem_servico.dosagem = form["dosagem"] or None
    ordem_servico.classe_toxica = form["classe_toxica"] or None
    ordem_servico.observacoes = form["observacoes"] or None
    ordem_servico.finalizado_em = datetime.now() if form["status"] == OrdemServicoAgro.STATUS_CONCLUIDA else None

    _apply_os_agro_drone_snapshot(ordem_servico, drone_pulverizacao, prefix="drone_pulverizacao")
    _apply_os_agro_drone_snapshot(ordem_servico, drone_mapeamento, prefix="drone_mapeamento")


def register_routes(bp):
    @bp.errorhandler(SaldoBancarioForaDoLimite)
    def saldo_bancario_fora_do_limite(error):
        db.session.rollback()
        flash(str(error), "warning")
        if "GET" in request.url_rule.methods:
            return redirect(request.full_path.rstrip("?"))
        return redirect(url_for("main.agro_financeiro_listar"))

    @bp.route("/agro", endpoint="agro_root")
    @login_required
    def agro_root():
        if getattr(current_user, "tipo_usuario", None) == "piloto_agro":
            return redirect(url_for("main.agro_piloto_dashboard"))

        _require_agro_access()
        return redirect(url_for("main.admin_agro"))

    @bp.route("/agro/piloto", endpoint="agro_piloto_dashboard")
    @login_required
    def agro_piloto_dashboard():
        _require_piloto_agro()
        if active_configuration(current_user) is not None and not all(
            has_permission(current_user, f"agro.{module}.consultar")
            for module in ("equipamentos", "contratos", "mapeamentos", "os")
        ):
            from app.modules.gestao_ti.navigation import first_allowed_screen_endpoint
            return redirect(url_for(first_allowed_screen_endpoint(current_user, "agro") or "main.inicio"))

        piloto = _get_logged_piloto_agro()
        if piloto is None:
            flash("Seu usuario nao esta vinculado a um piloto agro.", "danger")
            return redirect(url_for("auth.logout"))

        equipe = piloto.equipe
        equipamentos = []
        contratos = []
        rds_mapeamento = []
        ordens_servico = []
        if equipe is not None:
            equipamentos = (
                apply_prefeitura_scope(EquipamentoAgro.query, current_user, EquipamentoAgro.prefeitura_id)
                .filter(EquipamentoAgro.equipe_agro_id == equipe.id)
                .order_by(EquipamentoAgro.identificacao.asc(), EquipamentoAgro.id.asc())
                .all()
            )
            rds_mapeamento = (
                RdMapeamentoAgro.query
                .filter(RdMapeamentoAgro.equipe_agro_id == equipe.id)
                .order_by(RdMapeamentoAgro.atualizado_em.desc(), RdMapeamentoAgro.id.desc())
                .all()
            )
            contratos = _build_piloto_agro_contratos_query(piloto).all()
            ordens_servico = _build_piloto_agro_ordens_servico_query(piloto).all()

        rds_pendentes = [
            item
            for item in rds_mapeamento
            if item.status != RdMapeamentoAgro.STATUS_PREENCHIDO
        ]
        contratos_sem_os = [contrato for contrato in contratos if not contrato.ordens_servico]
        ordens_ativas = [
            item
            for item in ordens_servico
            if item.status in (OrdemServicoAgro.STATUS_PLANEJADA, OrdemServicoAgro.STATUS_EM_EXECUCAO)
        ]
        ordens_concluidas = [
            item
            for item in ordens_servico
            if item.status == OrdemServicoAgro.STATUS_CONCLUIDA
        ]

        return render_template(
            "piloto_agro_dashboard.html",
            piloto=piloto,
            equipe=equipe,
            equipamentos=equipamentos,
            rds_mapeamento=rds_mapeamento,
            rds_pendentes=rds_pendentes,
            contratos=contratos,
            contratos_sem_os=contratos_sem_os,
            latest_os_por_contrato=_build_latest_os_by_contrato(contratos),
            ordens_servico=ordens_servico,
            ordens_ativas=ordens_ativas,
            ordens_concluidas=ordens_concluidas,
            total_demandas_prioritarias=len(rds_pendentes) + len(contratos_sem_os) + len(ordens_ativas),
        )

    @bp.route("/agro/piloto/os", methods=["GET"], endpoint="agro_piloto_os_listar")
    @login_required
    def agro_piloto_os_listar():
        _require_piloto_agro()

        piloto = _get_logged_piloto_agro()
        if piloto is None:
            flash("Seu usuario nao esta vinculado a um piloto agro.", "danger")
            return redirect(url_for("auth.logout"))

        equipe = piloto.equipe
        q = (request.args.get("q") or "").strip()
        status = (request.args.get("status") or "").strip().upper()

        ordens_servico = []
        contratos_sem_os = []
        if equipe is not None:
            include_contratos_sem_os = not status or status == "AGUARDANDO_OS"
            if include_contratos_sem_os:
                contratos = _build_piloto_agro_contratos_query(piloto, q=q).all()
                contratos_sem_os = [contrato for contrato in contratos if not contrato.ordens_servico]

            ordens_servico = _build_piloto_agro_ordens_servico_query(
                piloto,
                q=q,
                status=status if status in AGRO_OS_STATUS_OPTIONS and status != "AGUARDANDO_OS" else "",
            ).all() if status != "AGUARDANDO_OS" else []

        return render_template(
            "piloto_agro_os_listar.html",
            piloto=piloto,
            equipe=equipe,
            ordens_servico=ordens_servico,
            contratos_sem_os=contratos_sem_os,
            status_options=AGRO_OS_STATUS_OPTIONS,
            filters={"q": q, "status": status, "total": len(ordens_servico) + len(contratos_sem_os)},
        )

    @bp.route("/agro/piloto/mapeamentos", methods=["GET"], endpoint="agro_piloto_mapeamentos_listar")
    @login_required
    def agro_piloto_mapeamentos_listar():
        _require_piloto_agro()

        piloto = _get_logged_piloto_agro()
        if piloto is None:
            flash("Seu usuario nao esta vinculado a um piloto agro.", "danger")
            return redirect(url_for("auth.logout"))

        equipe = piloto.equipe
        q = (request.args.get("q") or "").strip()
        status = (request.args.get("status") or "").strip().upper()

        rds_mapeamento = []
        if equipe is not None:
            from app.modules.agro.service import build_piloto_mapeamentos_query
            rds_mapeamento = build_piloto_mapeamentos_query(piloto, q, status).all()

        return render_template(
            "piloto_agro_mapeamentos_listar.html",
            piloto=piloto,
            equipe=equipe,
            rds_mapeamento=rds_mapeamento,
            status_options=AGRO_RD_MAPEAMENTO_STATUS_OPTIONS,
            filters={"q": q, "status": status, "total": len(rds_mapeamento)},
        )

    @bp.route("/agro/admin", endpoint="admin_agro")
    @login_required
    def admin_agro():
        _require_agro_access()
        if active_configuration(current_user) is not None and not all(
            has_permission(current_user, f"agro.{module}.consultar")
            for module in ("clientes", "comercial", "contratos", "talentos", "equipes", "equipamentos", "os")
        ):
            from app.modules.gestao_ti.navigation import first_allowed_screen_endpoint
            return redirect(url_for(first_allowed_screen_endpoint(current_user, "agro") or "main.inicio"))
        if is_financeiro_agro_only_user(current_user):
            return redirect(url_for("main.financeiro_empresa", empresa_slug="ija"))
        if request.args.get("painel") == "previsao":
            return agro_weather.forecast_response(current_user)
        context = get_agro_dashboard_context(current_user)
        return render_template(
            "admin_agro.html",
            **context,
            usuario_painel=_current_user_display_name(),
            cidades_previsao=agro_weather.forecast_cities(current_user),
        )

    @bp.route("/agro/financeiro", endpoint="agro_financeiro_dashboard")
    @bp.route("/financeiro/painel", endpoint="agro_financeiro_dashboard")
    @login_required
    def agro_financeiro_dashboard():
        _require_agro_access()
        context = get_agro_finance_dashboard_context(current_user)
        return render_template("agro_financeiro_dashboard.html", **context)

    @bp.route("/agro/financeiro/categorias", methods=["GET"], endpoint="agro_financeiro_categorias_listar")
    @bp.route("/financeiro/categorias", methods=["GET"], endpoint="agro_financeiro_categorias_listar")
    @login_required
    def agro_financeiro_categorias_listar():
        _require_agro_access()
        if not route_access(current_user, can_manage_agro_finance_settings(current_user)):
            abort(403)

        q = (request.args.get("q") or "").strip()
        tipo_movimento = (request.args.get("tipo_movimento") or "").strip().upper()
        ativo = (request.args.get("ativo") or "").strip().upper()
        if tipo_movimento not in {"", *FinanceiroAgroCategoria.TIPO_OPTIONS}:
            tipo_movimento = ""
        if ativo not in {"", "ATIVO", "INATIVO"}:
            ativo = ""

        query = FinanceiroAgroSubcategoria.query.join(FinanceiroAgroCategoria)
        scope_filter = _agro_categoria_scope_filter(FinanceiroAgroCategoria)
        if scope_filter is not True:
            query = query.filter(scope_filter)
        if tipo_movimento:
            query = query.filter(FinanceiroAgroCategoria.tipo_movimento == tipo_movimento)
        if ativo == "ATIVO":
            query = query.filter(FinanceiroAgroCategoria.ativo.is_(True), FinanceiroAgroSubcategoria.ativo.is_(True))
        elif ativo == "INATIVO":
            query = query.filter(or_(FinanceiroAgroCategoria.ativo.is_(False), FinanceiroAgroSubcategoria.ativo.is_(False)))
        if q:
            like = f"%{q}%"
            query = query.filter(
                or_(
                    id_search_clause(FinanceiroAgroCategoria.id, q),
                    id_search_clause(FinanceiroAgroSubcategoria.id, q),
                    FinanceiroAgroCategoria.nome.ilike(like),
                    FinanceiroAgroSubcategoria.nome.ilike(like),
                )
            )

        subcategorias = (
            query
            .order_by(
                FinanceiroAgroCategoria.tipo_movimento.asc(),
                FinanceiroAgroCategoria.nome.asc(),
                FinanceiroAgroSubcategoria.nome.asc(),
            )
            .all()
        )

        return render_template(
            "agro_financeiro_categorias_listar.html",
            subcategorias=subcategorias,
            filters={"q": q, "tipo_movimento": tipo_movimento, "ativo": ativo, "total": len(subcategorias)},
            tipo_options=FinanceiroAgroCategoria.TIPO_OPTIONS,
            tipo_labels=AGRO_FINANCEIRO_CATEGORIA_TIPO_LABELS,
        )

    @bp.route("/agro/financeiro/categorias/cadastrar", methods=["GET", "POST"], endpoint="agro_financeiro_categoria_nova")
    @bp.route("/financeiro/categorias/cadastrar", methods=["GET", "POST"], endpoint="agro_financeiro_categoria_nova")
    @login_required
    def agro_financeiro_categoria_nova():
        _require_agro_access()
        if not route_access(current_user, can_manage_agro_finance_settings(current_user)):
            abort(403)

        errors = {}
        if request.method == "POST":
            form = _normalize_financeiro_agro_categoria_form(request.form)
            errors = _validate_financeiro_agro_categoria_form(form)

            if not errors:
                categoria, subcategoria = _ensure_financeiro_agro_categoria_subcategoria(
                    form["tipo_movimento"],
                    form["categoria"],
                    form["subcategoria"],
                )
                if categoria and subcategoria:
                    categoria.ativo = form["ativo"] == "SIM"
                    subcategoria.ativo = form["ativo"] == "SIM"
                    db.session.commit()
                    flash("Categoria e subcategoria cadastradas com sucesso.", "success")
                    return redirect(url_for("main.agro_financeiro_categorias_listar"))
                errors["subcategoria"] = "Não foi possível cadastrar a subcategoria."

            flash("Corrija os campos destacados da categoria.", "warning")
            return render_template(
                "agro_financeiro_categoria_form.html",
                **_build_financeiro_agro_categoria_form_context(modo="novo", form=form, errors=errors),
            )

        form = _normalize_financeiro_agro_categoria_form(request.args)
        return render_template(
            "agro_financeiro_categoria_form.html",
            **_build_financeiro_agro_categoria_form_context(modo="novo", form=form, errors=errors),
        )

    @bp.route("/agro/financeiro/categorias/<int:subcategoria_id>/editar", methods=["GET", "POST"], endpoint="agro_financeiro_categoria_editar")
    @bp.route("/financeiro/categorias/<int:subcategoria_id>/editar", methods=["GET", "POST"], endpoint="agro_financeiro_categoria_editar")
    @login_required
    def agro_financeiro_categoria_editar(subcategoria_id):
        _require_agro_access()
        if not route_access(current_user, can_manage_agro_finance_settings(current_user)):
            abort(403)

        query = FinanceiroAgroSubcategoria.query.join(FinanceiroAgroCategoria)
        scope_filter = _agro_categoria_scope_filter(FinanceiroAgroCategoria)
        if scope_filter is not True:
            query = query.filter(scope_filter)
        subcategoria = query.filter(FinanceiroAgroSubcategoria.id == subcategoria_id).first_or_404()
        if subcategoria.categoria.prefeitura_id is None and not is_admin_global_user(current_user):
            abort(403)

        errors = {}
        if request.method == "POST":
            form = _normalize_financeiro_agro_categoria_form(request.form)
            errors = _validate_financeiro_agro_categoria_form(form)

            if not errors:
                prefeitura_id = getattr(current_user, "prefeitura_id", None)
                categoria = _find_financeiro_agro_categoria(form["tipo_movimento"], form["categoria"], prefeitura_id=prefeitura_id)
                if categoria is None:
                    categoria = _find_financeiro_agro_categoria(form["tipo_movimento"], form["categoria"], prefeitura_id=None)
                if categoria is None or (categoria.prefeitura_id is None and prefeitura_id is not None):
                    categoria = FinanceiroAgroCategoria(
                        prefeitura_id=prefeitura_id,
                        tipo_movimento=form["tipo_movimento"],
                        nome=form["categoria"],
                        ativo=True,
                    )
                    db.session.add(categoria)
                    db.session.flush()

                existing_subcategoria = _find_financeiro_agro_subcategoria(categoria, form["subcategoria"])
                if existing_subcategoria is not None and existing_subcategoria.id != subcategoria.id:
                    errors["subcategoria"] = "Já existe uma subcategoria com esse nome nessa categoria."
                elif categoria is not None:
                    subcategoria.categoria_id = categoria.id
                    subcategoria.nome = form["subcategoria"]
                    subcategoria.ativo = form["ativo"] == "SIM"
                    categoria.ativo = True
                    db.session.commit()
                    flash("Categoria e subcategoria atualizadas com sucesso.", "success")
                    return redirect(url_for("main.agro_financeiro_categorias_listar"))
                else:
                    errors["subcategoria"] = "Não foi possível atualizar a subcategoria."

            flash("Corrija os campos destacados da categoria.", "warning")
            return render_template(
                "agro_financeiro_categoria_form.html",
                **_build_financeiro_agro_categoria_form_context(modo="editar", form=form, errors=errors, subcategoria=subcategoria),
            )

        form = {
            "tipo_movimento": subcategoria.categoria.tipo_movimento,
            "categoria": subcategoria.categoria.nome,
            "subcategoria": subcategoria.nome,
            "ativo": "SIM" if subcategoria.ativo and subcategoria.categoria.ativo else "NAO",
        }
        return render_template(
            "agro_financeiro_categoria_form.html",
            **_build_financeiro_agro_categoria_form_context(modo="editar", form=form, errors=errors, subcategoria=subcategoria),
        )

    @bp.route("/agro/financeiro/categorias/<int:subcategoria_id>/alternar", methods=["POST"], endpoint="agro_financeiro_categoria_alternar")
    @bp.route("/financeiro/categorias/<int:subcategoria_id>/alternar", methods=["POST"], endpoint="agro_financeiro_categoria_alternar")
    @login_required
    def agro_financeiro_categoria_alternar(subcategoria_id):
        _require_agro_access()
        if not route_access(current_user, can_manage_agro_finance_settings(current_user)):
            abort(403)

        query = FinanceiroAgroSubcategoria.query.join(FinanceiroAgroCategoria)
        scope_filter = _agro_categoria_scope_filter(FinanceiroAgroCategoria)
        if scope_filter is not True:
            query = query.filter(scope_filter)
        subcategoria = query.filter(FinanceiroAgroSubcategoria.id == subcategoria_id).first_or_404()
        if subcategoria.categoria.prefeitura_id is None and not is_admin_global_user(current_user):
            abort(403)

        subcategoria.ativo = not subcategoria.ativo
        db.session.commit()
        flash("Status da subcategoria atualizado.", "success")
        return _redirect_back_to_agro("main.agro_financeiro_categorias_listar")

    @bp.route("/agro/bancos", methods=["GET"], endpoint="agro_bancos_listar")
    @bp.route("/financeiro/bancos", methods=["GET"], endpoint="agro_bancos_listar")
    @login_required
    def agro_bancos_listar():
        _require_agro_access()

        q = (request.args.get("q") or "").strip()
        ativo = (request.args.get("ativo") or "").strip().upper()
        if ativo not in {"", "ATIVO", "INATIVO"}:
            ativo = ""

        bancos = build_bancos_agro_query(current_user, q=q, ativo=ativo).all()
        return render_template(
            "agro_bancos_listar.html",
            bancos=bancos,
            filters={"q": q, "ativo": ativo, "total": len(bancos)},
            is_editable=can_edit_agro_finance_panel(current_user),
        )

    @bp.route("/agro/bancos/conciliacao", methods=["GET"], endpoint="agro_bancos_conciliacao")
    @bp.route("/financeiro/bancos/conciliacao", methods=["GET"], endpoint="agro_bancos_conciliacao")
    @login_required
    def agro_bancos_conciliacao():
        _require_agro_access()

        q = (request.args.get("q") or "").strip()
        caixinha = request.args.get("banco_agro_id") == "caixinha"
        banco_agro_id = request.args.get("banco_agro_id", type=int)
        mes = request.args.get("mes", type=int)
        ano = request.args.get("ano", type=int)
        conciliacao_status = (request.args.get("conciliacao_status") or "").strip().upper()
        movimento = (request.args.get("movimento") or "").strip().upper()

        if conciliacao_status not in {"", *AGRO_CONCILIACAO_STATUS_OPTIONS}:
            conciliacao_status = ""
        if movimento not in {"", *AGRO_CONCILIACAO_MOVIMENTO_OPTIONS}:
            movimento = ""
        if mes is not None and (mes < 1 or mes > 12):
            mes = None
        if ano is not None and (ano < 2024 or ano > 2100):
            ano = None

        bancos = build_bancos_agro_query(current_user).all()
        banco_selecionado = next((item for item in bancos if item.id == banco_agro_id), None) if banco_agro_id else None
        if banco_agro_id and banco_selecionado is None:
            banco_agro_id = None

        recebiveis_query = apply_prefeitura_scope(FinanceiroAgro.query, current_user, FinanceiroAgro.prefeitura_id)
        entradas_query = apply_prefeitura_scope(FinanceiroAgroEntrada.query, current_user, FinanceiroAgroEntrada.prefeitura_id)
        saidas_query = apply_prefeitura_scope(FinanceiroAgroSaida.query, current_user, FinanceiroAgroSaida.prefeitura_id)

        if banco_agro_id:
            recebiveis_query = recebiveis_query.filter(FinanceiroAgro.banco_agro_id == banco_agro_id)
            entradas_query = entradas_query.filter(FinanceiroAgroEntrada.banco_agro_id == banco_agro_id)
            saidas_query = saidas_query.filter(FinanceiroAgroSaida.banco_agro_id == banco_agro_id)
        elif caixinha:
            entradas_query = entradas_query.filter(FinanceiroAgroEntrada.motivo_caixinha.isnot(None))
            saidas_query = saidas_query.filter(FinanceiroAgroSaida.motivo_caixinha.isnot(None))

        lancamentos = []
        if movimento in {"", "ENTRADA"}:
            if not caixinha:
                lancamentos.extend(_build_agro_conciliacao_item(item) for item in recebiveis_query.all())
            lancamentos.extend(_build_agro_conciliacao_item(item) for item in entradas_query.all())
        if movimento in {"", "SAIDA"}:
            lancamentos.extend(_build_agro_conciliacao_item(item) for item in saidas_query.all())

        lancamentos = _agro_finance_items_in_period(lancamentos, mes, ano)

        if conciliacao_status:
            if conciliacao_status == "REALIZADO":
                lancamentos = [item for item in lancamentos if item["realizado"] and not item["cancelado"]]
            elif conciliacao_status == "PENDENTE":
                lancamentos = [item for item in lancamentos if not item["realizado"] and not item["cancelado"] and not item.get("atrasado")]
            elif conciliacao_status == "ATRASADO":
                lancamentos = [item for item in lancamentos if item.get("atrasado") and not item["cancelado"]]
            elif conciliacao_status == "CANCELADO":
                lancamentos = [item for item in lancamentos if item["cancelado"]]

        if q:
            chave_busca = _financeiro_search_key(q)
            lancamentos = [
                item
                for item in lancamentos
                if chave_busca in _financeiro_search_key(" ".join(
                    value
                    for value in (
                        item["origem"],
                        item["movimento"],
                        item["titulo"],
                        item["descricao"],
                        item["detalhe"],
                        item["documento"],
                        item["status"],
                        str(item.get("id") or ""),
                    )
                    if value
                ))
            ]

        lancamentos.sort(
            key=lambda item: (
                -(item["referencia_em"].toordinal() if item["referencia_em"] else 0),
                item["movimento"] != "ENTRADA",
                item["titulo"].casefold(),
            ),
        )

        resumo = _build_agro_conciliacao_summary(lancamentos, [] if caixinha else bancos, banco_selecionado=banco_selecionado)

        return render_template(
            "agro_bancos_conciliacao.html",
            lancamentos=lancamentos,
            bancos=bancos,
            banco_selecionado=banco_selecionado,
            caixinha=caixinha,
            resumo=resumo,
            filters={
                "q": q,
                "banco_agro_id": "caixinha" if caixinha else banco_agro_id,
                "mes": mes,
                "ano": ano,
                "conciliacao_status": conciliacao_status,
                "movimento": movimento,
                "total": len(lancamentos),
            },
            conciliacao_status_options=AGRO_CONCILIACAO_STATUS_OPTIONS,
            movimento_options=AGRO_CONCILIACAO_MOVIMENTO_OPTIONS,
            is_editable=can_edit_agro_finance_panel(current_user),
        )

    @bp.route("/agro/bancos/cadastrar", methods=["GET", "POST"], endpoint="agro_banco_novo")
    @bp.route("/financeiro/bancos/cadastrar", methods=["GET", "POST"], endpoint="agro_banco_novo")
    @login_required
    def agro_banco_novo():
        _require_agro_finance_edit()

        errors = {}
        if request.method == "POST":
            form = _normalize_banco_agro_form(request.form)
            payload = _validate_banco_agro_form(form)
            errors = payload["errors"]

            if errors:
                flash("Corrija os campos destacados do banco.", "warning")
                return render_template(
                    "agro_banco_agro_form.html",
                    **_build_banco_agro_form_context(modo="novo", form=form, errors=errors),
                )

            banco = BancoAgro(
                prefeitura_id=_active_agro_prefeitura_id(),
                nome=form["nome"],
                banco_nome=form["banco_nome"],
                agencia=form["agencia"] or None,
                conta=form["conta"] or None,
                tipo_conta=form["tipo_conta"],
                saldo_inicial=payload["saldo_inicial"],
                saldo_previsto=payload["saldo_inicial"],
                saldo_atual=payload["saldo_inicial"],
                ativo=payload["ativo"],
                observacoes=form["observacoes"] or None,
            )
            db.session.add(banco)
            db.session.flush()
            recalculate_bancos_agro([banco.id])
            db.session.commit()

            flash("Banco cadastrado com sucesso.", "success")
            return redirect(url_for("main.agro_bancos_listar"))

        form = _normalize_banco_agro_form({})
        form["ativo"] = "SIM"
        form["tipo_conta"] = BancoAgro.TIPO_CORRENTE
        return render_template(
            "agro_banco_agro_form.html",
            **_build_banco_agro_form_context(modo="novo", form=form, errors=errors),
        )

    @bp.route("/agro/bancos/<int:banco_id>/editar", methods=["GET", "POST"], endpoint="agro_banco_editar")
    @bp.route("/financeiro/bancos/<int:banco_id>/editar", methods=["GET", "POST"], endpoint="agro_banco_editar")
    @login_required
    def agro_banco_editar(banco_id):
        _require_agro_finance_edit()

        banco = _get_banco_agro_or_404(banco_id)
        errors = {}

        if request.method == "POST":
            form = _normalize_banco_agro_form(request.form)
            payload = _validate_banco_agro_form(form, banco_atual=banco)
            errors = payload["errors"]

            if errors:
                flash("Corrija os campos destacados do banco.", "warning")
                return render_template(
                    "agro_banco_agro_form.html",
                    **_build_banco_agro_form_context(modo="editar", form=form, errors=errors, banco=banco),
                )

            banco.nome = form["nome"]
            banco.banco_nome = form["banco_nome"]
            banco.agencia = form["agencia"] or None
            banco.conta = form["conta"] or None
            banco.tipo_conta = form["tipo_conta"]
            banco.saldo_inicial = payload["saldo_inicial"]
            banco.ativo = payload["ativo"]
            banco.observacoes = form["observacoes"] or None
            db.session.flush()
            recalculate_bancos_agro([banco.id])
            db.session.commit()

            flash("Banco atualizado com sucesso.", "success")
            return redirect(url_for("main.agro_bancos_listar"))

        form = serialize_banco_agro_form(banco)
        return render_template(
            "agro_banco_agro_form.html",
            **_build_banco_agro_form_context(modo="editar", form=form, errors=errors, banco=banco),
        )

    @bp.route("/agro/bancos/<int:banco_id>/deletar", methods=["POST"], endpoint="agro_banco_deletar")
    @bp.route("/financeiro/bancos/<int:banco_id>/deletar", methods=["POST"], endpoint="agro_banco_deletar")
    @login_required
    def agro_banco_deletar(banco_id):
        _require_agro_finance_edit()

        banco = _get_banco_agro_or_404(banco_id)
        if banco.financeiros_agro or banco.financeiros_agro_entradas or banco.financeiros_agro_saidas:
            flash("Esse banco possui lançamentos vinculados e não pode ser excluído.", "warning")
            return _redirect_back_to_agro("main.agro_bancos_listar")

        db.session.delete(banco)
        db.session.commit()
        flash("Banco removido com sucesso.", "success")
        return _redirect_back_to_agro("main.agro_bancos_listar")

    @bp.route("/agro/relatorios/fluxo-caixa/excel", methods=["GET"], endpoint="agro_fluxo_caixa_exportar_excel")
    @bp.route("/financeiro/relatorios/fluxo-caixa/excel", methods=["GET"], endpoint="agro_fluxo_caixa_exportar_excel")
    @login_required
    def agro_fluxo_caixa_exportar_excel():
        _require_agro_access()
        ano = request.args.get("ano", type=int)
        output, filename = build_agro_fluxo_caixa_excel_export(current_user, ano=ano)
        return send_file(
            output,
            mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            as_attachment=True,
            download_name=filename,
        )

    @bp.route("/agro/relatorios/dre-gerencial/excel", methods=["GET"], endpoint="agro_dre_gerencial_exportar_excel")
    @login_required
    def agro_dre_gerencial_exportar_excel():
        _require_agro_access()
        ano = request.args.get("ano", type=int)
        output, filename = build_agro_dre_gerencial_excel_export(current_user, ano=ano)
        return send_file(
            output,
            mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            as_attachment=True,
            download_name=filename,
        )

    @bp.route("/agro/clientes", methods=["GET"], endpoint="agro_clientes_listar")
    @login_required
    def agro_clientes_listar():
        _require_agro_access()

        q = (request.args.get("q") or "").strip()
        page = request.args.get("page", 1, type=int)
        per_page = 12

        query = build_clientes_agro_query(current_user, q=q)
        total = query.count()
        total_pages = max(1, math.ceil(total / per_page))
        page = min(max(1, page), total_pages)

        clientes = query.offset((page - 1) * per_page).limit(per_page).all()

        return render_template(
            "agro_clientes_listar.html",
            clientes=clientes,
            clientes_serializados=[serialize_cliente_agro(cliente) for cliente in clientes],
            filters={"q": q, "page": page, "total": total, "total_pages": total_pages},
            pagination_args=_query_args_without_page(),
            can_create_cliente=_can_create_cliente_agro(),
            can_edit_cliente=can_access_endpoint(current_user, _cliente_endpoint("editar"),
                                                 legacy=can_edit_agro_panel(current_user)),
            can_delete_cliente=can_access_endpoint(current_user, _cliente_endpoint("deletar"), "POST",
                                                   legacy=can_edit_agro_panel(current_user)),
        )

    @bp.route("/agro/clientes-fornecedores", methods=["GET"], endpoint="agro_clientes_menu")
    @login_required
    def agro_clientes_menu():
        _require_agro_access()

        clientes_query = clientes_agro_scope(current_user)
        fornecedores_query = fornecedores_agro_scope(current_user)

        return render_template(
            "agro_clientes_menu.html",
            total_clientes=clientes_query.count(),
            total_fornecedores=fornecedores_query.count(),
            can_create_cliente=_can_create_cliente_agro(),
            can_edit_fornecedores=can_edit_agro_fornecedores(current_user),
        )

    @bp.route("/agro/clientes/cadastrar", methods=["GET", "POST"], endpoint="agro_cliente_novo")
    @login_required
    def agro_cliente_novo():
        if not _can_create_cliente_agro(request.method):
            abort(403)

        errors = {}
        form = _normalize_cliente_form(request.form if request.method == "POST" else {})

        if request.method == "POST":
            errors, doc_digits, doc_fmt, cep_digits = _validate_cliente_agro_form(form)
            if not errors:
                cliente = ClienteAgro(
                    prefeitura_id=_active_agro_prefeitura_id(),
                    empresa_slug=empresa_cadastro_agro_slug(),
                    documento=doc_digits,
                    nome=form["nome"],
                    cep=cep_digits,
                    logradouro=form["logradouro"],
                    numero=form["numero"],
                    complemento=form["complemento"] or None,
                    bairro=form["bairro"],
                    cidade=form["cidade"],
                    uf=form["uf"],
                )
                _save_cadastro_agro(cliente, errors, tipo="cliente")
            if errors:
                flash("Corrija os campos destacados do cliente.", "warning")
                return render_template("agro_cliente_form.html", form=form, errors=errors, modo="novo")

            flash(f"Cliente cadastrado com sucesso. Documento salvo como {doc_fmt}.", "success")
            return _redirect_clientes_agro()

        return render_template("agro_cliente_form.html", form=form, errors=errors, modo="novo")

    @bp.route("/agro/clientes/<int:cliente_id>/editar", methods=["GET", "POST"], endpoint="agro_cliente_editar")
    @login_required
    def agro_cliente_editar(cliente_id):
        _require_agro_edit()
        cliente = _get_cliente_agro_or_404(cliente_id)

        errors = {}
        if request.method == "POST":
            form = _normalize_cliente_form(request.form)
            errors, doc_digits, doc_fmt, cep_digits = _validate_cliente_agro_form(form, cliente_atual=cliente)
            if not errors:
                cliente.documento = doc_digits
                cliente.nome = form["nome"]
                cliente.cep = cep_digits
                cliente.logradouro = form["logradouro"]
                cliente.numero = form["numero"]
                cliente.complemento = form["complemento"] or None
                cliente.bairro = form["bairro"]
                cliente.cidade = form["cidade"]
                cliente.uf = form["uf"]
                _save_cadastro_agro(cliente, errors, tipo="cliente")
            if errors:
                flash("Corrija os campos destacados do cliente.", "warning")
                return render_template(
                    "agro_cliente_form.html",
                    form=form,
                    errors=errors,
                    modo="editar",
                    cliente=cliente,
                )

            flash(f"Cliente atualizado com sucesso. Documento: {doc_fmt}", "success")
            return _redirect_clientes_agro()

        form = {
            "nome": cliente.nome,
            "documento": format_documento(cliente.documento),
            "cep": format_cep(cliente.cep or ""),
            "logradouro": cliente.logradouro or "",
            "numero": cliente.numero or "",
            "complemento": cliente.complemento or "",
            "bairro": cliente.bairro or "",
            "cidade": cliente.cidade or "",
            "uf": cliente.uf or "",
        }
        return render_template("agro_cliente_form.html", form=form, errors=errors, modo="editar", cliente=cliente)

    @bp.route("/agro/clientes/<int:cliente_id>/deletar", methods=["POST"], endpoint="agro_cliente_deletar")
    @login_required
    def agro_cliente_deletar(cliente_id):
        _require_agro_edit()
        cliente = _get_cliente_agro_or_404(cliente_id)

        if cliente.orcamentos:
            flash("Não é possível excluir este cliente porque ele já possui orçamentos vinculados.", "warning")
            return _redirect_clientes_agro()

        db.session.delete(cliente)
        db.session.commit()
        flash("Cliente removido com sucesso.", "success")
        return _redirect_clientes_agro()

    @bp.route("/financeiro/fornecedores", methods=["GET"], defaults={"_financeiro": True}, endpoint="agro_fornecedores_listar")
    @bp.route("/agro/fornecedores", methods=["GET"], defaults={"_financeiro": False}, endpoint="agro_fornecedores_listar")
    @login_required
    def agro_fornecedores_listar():
        _require_agro_access()

        q = (request.args.get("q") or "").strip()
        page = request.args.get("page", 1, type=int)
        per_page = 12

        query = build_fornecedores_agro_query(current_user, q=q)
        total = query.count()
        total_pages = max(1, math.ceil(total / per_page))
        page = min(max(1, page), total_pages)

        fornecedores = query.offset((page - 1) * per_page).limit(per_page).all()

        return render_template(
            "agro_fornecedores_listar.html",
            fornecedores=fornecedores,
            fornecedores_serializados=[serialize_fornecedor_agro(fornecedor) for fornecedor in fornecedores],
            filters={"q": q, "page": page, "total": total, "total_pages": total_pages},
            pagination_args=_query_args_without_page(),
            is_editable=can_edit_agro_fornecedores(current_user),
        )

    @bp.route("/financeiro/fornecedores/cadastrar", methods=["GET", "POST"], defaults={"_financeiro": True}, endpoint="agro_fornecedor_novo")
    @bp.route("/agro/fornecedores/cadastrar", methods=["GET", "POST"], defaults={"_financeiro": False}, endpoint="agro_fornecedor_novo")
    @login_required
    def agro_fornecedor_novo():
        _require_agro_fornecedor_edit()

        errors = {}
        form = _normalize_fornecedor_form(request.form if request.method == "POST" else {})

        if request.method == "POST":
            errors, doc_digits, doc_fmt, cep_digits = _validate_fornecedor_agro_form(form)
            if not errors:
                fornecedor = FornecedorAgro(
                    prefeitura_id=_active_agro_prefeitura_id(),
                    empresa_slug=empresa_cadastro_agro_slug(),
                    documento=doc_digits or None,
                    nome=form["nome"],
                    cep=cep_digits or None,
                    logradouro=form["logradouro"] or None,
                    numero=form["numero"] or None,
                    complemento=form["complemento"] or None,
                    bairro=form["bairro"] or None,
                    cidade=form["cidade"] or None,
                    uf=form["uf"] or None,
                )
                _save_cadastro_agro(fornecedor, errors, tipo="fornecedor")
            if errors:
                flash("Corrija os campos destacados do fornecedor.", "warning")
                return render_template("agro_fornecedor_form.html", form=form, errors=errors, modo="novo")

            documento_msg = f" Documento salvo como {doc_fmt}." if doc_fmt else ""
            flash(f"Fornecedor cadastrado com sucesso.{documento_msg}", "success")
            return redirect(url_for("main.agro_fornecedores_listar"))

        return render_template("agro_fornecedor_form.html", form=form, errors=errors, modo="novo")

    @bp.route("/financeiro/fornecedores/<int:fornecedor_id>/editar", methods=["GET", "POST"], defaults={"_financeiro": True}, endpoint="agro_fornecedor_editar")
    @bp.route("/agro/fornecedores/<int:fornecedor_id>/editar", methods=["GET", "POST"], defaults={"_financeiro": False}, endpoint="agro_fornecedor_editar")
    @login_required
    def agro_fornecedor_editar(fornecedor_id):
        _require_agro_fornecedor_edit()
        fornecedor = _get_fornecedor_agro_or_404(fornecedor_id)

        errors = {}
        if request.method == "POST":
            form = _normalize_fornecedor_form(request.form)
            errors, doc_digits, doc_fmt, cep_digits = _validate_fornecedor_agro_form(
                form,
                fornecedor_atual=fornecedor,
            )
            if not errors:
                fornecedor.documento = doc_digits or None
                fornecedor.nome = form["nome"]
                fornecedor.cep = cep_digits or None
                fornecedor.logradouro = form["logradouro"] or None
                fornecedor.numero = form["numero"] or None
                fornecedor.complemento = form["complemento"] or None
                fornecedor.bairro = form["bairro"] or None
                fornecedor.cidade = form["cidade"] or None
                fornecedor.uf = form["uf"] or None
                _save_cadastro_agro(fornecedor, errors, tipo="fornecedor")
            if errors:
                flash("Corrija os campos destacados do fornecedor.", "warning")
                return render_template(
                    "agro_fornecedor_form.html",
                    form=form,
                    errors=errors,
                    modo="editar",
                    fornecedor=fornecedor,
                )

            documento_msg = f" Documento: {doc_fmt}" if doc_fmt else ""
            flash(f"Fornecedor atualizado com sucesso.{documento_msg}", "success")
            return redirect(url_for("main.agro_fornecedores_listar"))

        form = {
            "nome": fornecedor.nome,
            "documento": format_documento(fornecedor.documento),
            "cep": format_cep(fornecedor.cep or ""),
            "logradouro": fornecedor.logradouro or "",
            "numero": fornecedor.numero or "",
            "complemento": fornecedor.complemento or "",
            "bairro": fornecedor.bairro or "",
            "cidade": fornecedor.cidade or "",
            "uf": fornecedor.uf or "",
        }
        return render_template("agro_fornecedor_form.html", form=form, errors=errors, modo="editar", fornecedor=fornecedor)

    @bp.route("/financeiro/fornecedores/<int:fornecedor_id>/deletar", methods=["POST"], defaults={"_financeiro": True}, endpoint="agro_fornecedor_deletar")
    @bp.route("/agro/fornecedores/<int:fornecedor_id>/deletar", methods=["POST"], defaults={"_financeiro": False}, endpoint="agro_fornecedor_deletar")
    @login_required
    def agro_fornecedor_deletar(fornecedor_id):
        _require_agro_fornecedor_edit()
        fornecedor = _get_fornecedor_agro_or_404(fornecedor_id)

        if fornecedor.financeiros_saidas:
            flash("Não é possível excluir este fornecedor porque ele possui contas a pagar vinculadas.", "warning")
            return redirect(url_for("main.agro_fornecedores_listar"))

        db.session.delete(fornecedor)
        db.session.commit()
        flash("Fornecedor removido com sucesso.", "success")
        return redirect(url_for("main.agro_fornecedores_listar"))

    @bp.route("/agro/orcamentos", methods=["GET"], endpoint="agro_orcamentos_listar")
    @login_required
    def agro_orcamentos_listar():
        _require_agro_access()

        q = (request.args.get("q") or "").strip()
        cliente_id = request.args.get("cliente_id", type=int)
        referencia_manual = request.args.get("referencia_manual", type=int)
        if request.args.get("referencia_manual") and not (referencia_manual and 0 < referencia_manual <= 2**31 - 1):
            abort(400, description="Referência de orçamento inválida.")
        mapeamento = (request.args.get("mapeamento") or "").strip().upper()
        criacao_inicio = _parse_agro_report_date(request.args.get("criacao_inicio"))
        criacao_fim = _parse_agro_report_date(request.args.get("criacao_fim"))
        if criacao_inicio and criacao_fim and criacao_inicio > criacao_fim:
            criacao_inicio, criacao_fim = criacao_fim, criacao_inicio
        page = request.args.get("page", 1, type=int)
        per_page = 12

        query = build_orcamentos_agro_query(
            current_user, q=q, cliente_id=cliente_id, mapeamento=mapeamento,
            criacao_inicio=criacao_inicio, criacao_fim=criacao_fim, referencia_manual=referencia_manual,
        )
        total = query.count()
        total_pages = max(1, math.ceil(total / per_page))
        page = min(max(1, page), total_pages)
        orcamentos = query.offset((page - 1) * per_page).limit(per_page).all()

        clientes = build_clientes_agro_query(current_user).all()
        return render_template(
            "agro_orcamentos_listar.html",
            orcamentos=orcamentos,
            clientes=clientes,
            agro_bool_label=agro_bool_label,
            filters={
                "q": q,
                "cliente_id": cliente_id,
                "referencia_manual": referencia_manual,
                "mapeamento": mapeamento,
                "criacao_inicio": criacao_inicio.isoformat() if criacao_inicio else "",
                "criacao_fim": criacao_fim.isoformat() if criacao_fim else "",
                "page": page,
                "total": total,
                "total_pages": total_pages,
            },
            pagination_args=_query_args_without_page(),
            is_editable=can_edit_agro_panel(current_user),
            is_admin_agro=is_admin_global_user(current_user) and can_access_agro_panel(current_user),
        )

    @bp.route("/agro/orcamentos/cadastrar", methods=["GET", "POST"], endpoint="agro_orcamento_novo")
    @login_required
    def agro_orcamento_novo():
        _require_agro_edit()
        clientes = build_clientes_agro_query(current_user).all()
        drones_agro = _build_orcamento_agro_drone_options()
        drones_mapeamento_agro = _build_orcamento_agro_drone_options(funcao_operacional="Mapeamento")
        errors = {}
        form = _normalize_orcamento_form(request.form if request.method == "POST" else {})

        if request.method == "POST":
            (
                errors,
                cliente,
                drone_agro,
                drone_mapeamento_agro,
                cliente_documento_digits,
                cep_digits,
                area_ha,
                valor_total_calculado,
                preco_mapeamento,
                preco_pulverizacao,
                preco_pulverizacao_adicional,
                deslocamento_habilitado,
                deslocamento_valor_km,
                deslocamento_km,
                mapeamento_ativo,
                possui_produto_aplicado,
                inicio_aplicacao_prevista,
                fim_aplicacao_prevista,
            ) = _validate_orcamento_form(form)
            form["elaborado_por_nome"] = form.get("elaborado_por_nome") or _current_user_display_name()
            form["valor_total_calculado"] = format_currency_br(valor_total_calculado)
            estimativa_dias = _calculate_application_days(inicio_aplicacao_prevista, fim_aplicacao_prevista)
            form["estimativa_aplicacao_dias"] = str(estimativa_dias or "")
            if errors:
                flash("Corrija os campos destacados do orçamento agro.", "warning")
                return render_template(
                    "agro_orcamento_form.html",
                    **_build_orcamento_agro_form_context(
                        modo="novo",
                        form=form,
                        errors=errors,
                        clientes=clientes,
                        drones_agro=drones_agro,
                        drones_mapeamento_agro=drones_mapeamento_agro,
                    ),
                )

            orcamento = OrcamentoAgro(
                prefeitura_id=_active_agro_prefeitura_id(),
                cliente_agro_id=cliente.id if cliente else None,
                cliente_nome=form["cliente_nome"],
                cliente_documento=cliente_documento_digits or None,
                elaborado_por_nome=_current_user_display_name(),
                nome_fazenda=form["nome_fazenda"],
                servico=form["servico"],
                mapeamento=mapeamento_ativo,
                risco_operacional=form["risco_operacional"] or None,
                cultura=form["cultura"] or None,
                cultura_alternativa=form["cultura_alternativa"] or None,
                protocolo=form["protocolo"] or None,
                area_ha=area_ha,
                preco_base=valor_total_calculado,
                preco_mapeamento=preco_mapeamento,
                preco_pulverizacao=preco_pulverizacao,
                preco_pulverizacao_adicional=preco_pulverizacao_adicional,
                deslocamento_habilitado=deslocamento_habilitado,
                deslocamento_valor_km=deslocamento_valor_km,
                deslocamento_km=deslocamento_km,
                possui_produto_aplicado=possui_produto_aplicado,
                produto_aplicado_receituario=form["produto_aplicado_receituario"] or None,
                inicio_aplicacao_prevista=inicio_aplicacao_prevista,
                fim_aplicacao_prevista=fim_aplicacao_prevista,
            )
            orcamento.cep = cep_digits
            orcamento.logradouro = form["logradouro"]
            orcamento.numero = form["numero"]
            orcamento.complemento = form["complemento"] or None
            orcamento.bairro = form["bairro"]
            orcamento.cidade = form["cidade"]
            orcamento.uf = form["uf"]
            _apply_orcamento_agro_drone_snapshot(orcamento, drone_agro)
            _apply_orcamento_agro_drone_mapeamento_snapshot(orcamento, drone_mapeamento_agro)

            db.session.add(orcamento)
            db.session.flush()

            uploaded_file = request.files.get("anexo")
            if uploaded_file and uploaded_file.filename:
                try:
                    save_orcamento_attachment(orcamento, uploaded_file)
                except ValueError as exc:
                    db.session.rollback()
                    errors["anexo"] = str(exc)
                    flash(str(exc), "warning")
                    return render_template(
                        "agro_orcamento_form.html",
                        **_build_orcamento_agro_form_context(
                            modo="novo",
                            form=form,
                            errors=errors,
                            clientes=clientes,
                            drones_agro=drones_agro,
                            drones_mapeamento_agro=drones_mapeamento_agro,
                        ),
                    )

            db.session.commit()
            flash("Orçamento agro cadastrado com sucesso.", "success")
            return redirect(url_for("main.agro_orcamentos_listar"))

        form["elaborado_por_nome"] = form.get("elaborado_por_nome") or _current_user_display_name()
        form["estimativa_aplicacao_dias"] = form.get("estimativa_aplicacao_dias") or ""
        return render_template(
            "agro_orcamento_form.html",
            **_build_orcamento_agro_form_context(
                modo="novo",
                form=form,
                errors=errors,
                clientes=clientes,
                drones_agro=drones_agro,
                drones_mapeamento_agro=drones_mapeamento_agro,
            ),
        )

    @bp.route("/agro/orcamentos/<int:orcamento_id>/editar", methods=["GET", "POST"], endpoint="agro_orcamento_editar")
    @login_required
    def agro_orcamento_editar(orcamento_id):
        _require_agro_edit()
        orcamento = _get_orcamento_agro_or_404(orcamento_id)
        clientes = build_clientes_agro_query(current_user).all()
        drones_agro = _build_orcamento_agro_drone_options()
        drones_mapeamento_agro = _build_orcamento_agro_drone_options(funcao_operacional="Mapeamento")
        errors = {}

        if request.method == "POST":
            form = _normalize_orcamento_form(request.form)
            (
                errors,
                cliente,
                drone_agro,
                drone_mapeamento_agro,
                cliente_documento_digits,
                cep_digits,
                area_ha,
                valor_total_calculado,
                preco_mapeamento,
                preco_pulverizacao,
                preco_pulverizacao_adicional,
                deslocamento_habilitado,
                deslocamento_valor_km,
                deslocamento_km,
                mapeamento_ativo,
                possui_produto_aplicado,
                inicio_aplicacao_prevista,
                fim_aplicacao_prevista,
            ) = _validate_orcamento_form(form)
            form["elaborado_por_nome"] = (
                (orcamento.elaborado_por_nome or "").strip() or _current_user_display_name()
            )
            form["valor_total_calculado"] = format_currency_br(valor_total_calculado)
            estimativa_dias = _calculate_application_days(inicio_aplicacao_prevista, fim_aplicacao_prevista)
            form["estimativa_aplicacao_dias"] = str(estimativa_dias or "")
            if errors:
                flash("Corrija os campos destacados do orçamento agro.", "warning")
                return render_template(
                    "agro_orcamento_form.html",
                    **_build_orcamento_agro_form_context(
                        modo="editar",
                        form=form,
                        errors=errors,
                        clientes=clientes,
                        drones_agro=drones_agro,
                        drones_mapeamento_agro=drones_mapeamento_agro,
                        orcamento=orcamento,
                    ),
                )

            orcamento.cliente_agro_id = cliente.id if cliente else None
            orcamento.cliente_nome = form["cliente_nome"]
            orcamento.cliente_documento = cliente_documento_digits or None
            if not (orcamento.elaborado_por_nome or "").strip():
                orcamento.elaborado_por_nome = _current_user_display_name()
            orcamento.nome_fazenda = form["nome_fazenda"]
            orcamento.servico = form["servico"]
            orcamento.mapeamento = mapeamento_ativo
            orcamento.risco_operacional = form["risco_operacional"] or None
            orcamento.cultura = form["cultura"] or None
            orcamento.cultura_alternativa = form["cultura_alternativa"] or None
            orcamento.protocolo = form["protocolo"] or None
            orcamento.area_ha = area_ha
            orcamento.preco_base = valor_total_calculado
            orcamento.preco_mapeamento = preco_mapeamento
            orcamento.preco_pulverizacao = preco_pulverizacao
            orcamento.preco_pulverizacao_adicional = preco_pulverizacao_adicional
            orcamento.deslocamento_habilitado = deslocamento_habilitado
            orcamento.deslocamento_valor_km = deslocamento_valor_km
            orcamento.deslocamento_km = deslocamento_km
            orcamento.possui_produto_aplicado = possui_produto_aplicado
            orcamento.produto_aplicado_receituario = form["produto_aplicado_receituario"] or None
            orcamento.inicio_aplicacao_prevista = inicio_aplicacao_prevista
            orcamento.fim_aplicacao_prevista = fim_aplicacao_prevista
            orcamento.cep = cep_digits
            orcamento.logradouro = form["logradouro"]
            orcamento.numero = form["numero"]
            orcamento.complemento = form["complemento"] or None
            orcamento.bairro = form["bairro"]
            orcamento.cidade = form["cidade"]
            orcamento.uf = form["uf"]
            _apply_orcamento_agro_drone_snapshot(orcamento, drone_agro)
            _apply_orcamento_agro_drone_mapeamento_snapshot(orcamento, drone_mapeamento_agro)

            uploaded_file = request.files.get("anexo")
            if uploaded_file and uploaded_file.filename:
                try:
                    save_orcamento_attachment(orcamento, uploaded_file)
                except ValueError as exc:
                    db.session.rollback()
                    errors["anexo"] = str(exc)
                    flash(str(exc), "warning")
                    return render_template(
                        "agro_orcamento_form.html",
                        **_build_orcamento_agro_form_context(
                            modo="editar",
                            form=form,
                            errors=errors,
                            clientes=clientes,
                            drones_agro=drones_agro,
                            drones_mapeamento_agro=drones_mapeamento_agro,
                            orcamento=orcamento,
                        ),
                    )

            db.session.commit()
            flash("Orçamento agro atualizado com sucesso.", "success")
            return redirect(url_for("main.agro_orcamentos_listar"))

        form = {
            "cliente_agro_id": str(orcamento.cliente_agro_id or ""),
            "cliente_nome": orcamento.cliente_nome or "",
            "cliente_documento": format_documento(orcamento.cliente_documento or ""),
            "elaborado_por_nome": orcamento.elaborado_por_nome or _current_user_display_name(),
            "nome_fazenda": orcamento.nome_fazenda or "",
            "servico": orcamento.servico or OrcamentoAgro.SERVICO_MAPEAMENTO,
            "mapeamento": "SIM" if orcamento.inclui_mapeamento else "NAO",
            "drone_agro_id": str(orcamento.drone_agro_id or ""),
            "drone_mapeamento_agro_id": str(orcamento.drone_mapeamento_agro_id or ""),
            "possui_produto_aplicado": "SIM" if orcamento.possui_produto_aplicado else "NAO",
            "produto_aplicado_receituario": orcamento.produto_aplicado_receituario or "",
            "inicio_aplicacao_prevista": orcamento.inicio_aplicacao_prevista.isoformat() if orcamento.inicio_aplicacao_prevista else "",
            "fim_aplicacao_prevista": orcamento.fim_aplicacao_prevista.isoformat() if orcamento.fim_aplicacao_prevista else "",
            "estimativa_aplicacao_dias": str(orcamento.estimativa_aplicacao_dias or ""),
            "risco_operacional": orcamento.risco_operacional or "",
            "cultura": orcamento.cultura or "",
            "cultura_alternativa": orcamento.cultura_alternativa or "",
            "protocolo": orcamento.protocolo or "",
            "area_ha": orcamento.area_ha_formatada,
            "preco_mapeamento": format_currency_br(orcamento.preco_mapeamento),
            "preco_pulverizacao": format_currency_br(orcamento.preco_pulverizacao),
            "preco_pulverizacao_adicional": format_currency_br(orcamento.preco_pulverizacao_adicional),
            "deslocamento_habilitado": "SIM" if orcamento.deslocamento_habilitado else "NAO",
            "deslocamento_valor_km": format_currency_br(orcamento.deslocamento_valor_km) if orcamento.deslocamento_habilitado else "",
            "deslocamento_km": _format_decimal_br_value(orcamento.deslocamento_km) if orcamento.deslocamento_habilitado else "",
            "deslocamento_total": format_currency_br(orcamento.deslocamento_total),
            "valor_total_calculado": format_currency_br(orcamento.valor_total_calculado),
            "cep": format_cep(orcamento.cep or ""),
            "logradouro": orcamento.logradouro or "",
            "numero": orcamento.numero or "",
            "complemento": orcamento.complemento or "",
            "bairro": orcamento.bairro or "",
            "cidade": orcamento.cidade or "",
            "uf": orcamento.uf or "",
        }
        form["elaborado_por_nome"] = form.get("elaborado_por_nome") or _current_user_display_name()
        return render_template(
            "agro_orcamento_form.html",
            **_build_orcamento_agro_form_context(
                modo="editar",
                form=form,
                errors=errors,
                clientes=clientes,
                drones_agro=drones_agro,
                drones_mapeamento_agro=drones_mapeamento_agro,
                orcamento=orcamento,
            ),
        )

    @bp.route("/agro/orcamentos/<int:orcamento_id>/rd-mapeamento", methods=["GET", "POST"], endpoint="agro_rd_mapeamento_editar")
    @login_required
    def agro_rd_mapeamento_editar(orcamento_id):
        _require_agro_edit()
        orcamento = _get_orcamento_agro_or_404(orcamento_id)
        if not _orcamento_exige_rd_mapeamento(orcamento):
            flash("Este orcamento nao exige RD de mapeamento.", "info")
            return redirect(url_for("main.agro_orcamentos_listar"))

        equipes = _build_agro_equipes_ativas()
        rd = orcamento.rd_mapeamento
        errors = {}

        if request.method == "POST":
            form = _normalize_rd_mapeamento_form(request.form)
            errors, equipe_id, _equipe, data_relatorio, numeric_fields = _validate_rd_mapeamento_form(
                form,
                equipes,
                require_full=False,
            )
            if errors:
                flash("Corrija os campos destacados da RD de mapeamento.", "warning")
                return render_template(
                    "agro_rd_mapeamento_form.html",
                    **_build_rd_mapeamento_form_context(
                        orcamento=orcamento,
                        rd=rd,
                        form=form,
                        errors=errors,
                        equipes=equipes,
                    ),
                )

            if rd is None:
                rd = RdMapeamentoAgro(orcamento=orcamento, prefeitura_id=orcamento.prefeitura_id)
                db.session.add(rd)

            _apply_rd_mapeamento_form(
                rd,
                orcamento,
                form,
                equipe_id=equipe_id,
                equipe=_equipe,
                data_relatorio=data_relatorio,
                numeric_fields=numeric_fields,
            )
            db.session.commit()
            flash("RD de mapeamento enviada/atualizada com sucesso.", "success")
            return redirect(url_for("main.agro_rd_mapeamento_editar", orcamento_id=orcamento.id))

        form = serialize_rd_mapeamento_agro_form(rd) if rd else build_rd_mapeamento_agro_defaults(orcamento)
        return render_template(
            "agro_rd_mapeamento_form.html",
            **_build_rd_mapeamento_form_context(
                orcamento=orcamento,
                rd=rd,
                form=form,
                errors=errors,
                equipes=equipes,
            ),
        )

    @bp.route("/agro/orcamentos/template-mapeamento", methods=["GET"], endpoint="agro_orcamentos_template_mapeamento")
    @login_required
    def agro_orcamentos_template_mapeamento():
        _require_agro_admin()

        q = (request.args.get("q") or "").strip()
        equipe_id = request.args.get("equipe_id", type=int)
        orcamentos = (
            build_orcamentos_agro_query(current_user, q=q, mapeamento="SIM")
            .filter(~OrcamentoAgro.contrato.has())
            .all()
        )
        equipes_ativas = _build_agro_equipes_ativas()
        if equipe_id:
            orcamentos = [
                item for item in orcamentos
                if getattr(getattr(item, "rd_mapeamento", None), "equipe_agro_id", None) == equipe_id
            ]

        return render_template(
            "agro_orcamentos_template_mapeamento.html",
            orcamentos=orcamentos,
            equipes_ativas=equipes_ativas,
            is_editable=is_admin_global_user(current_user) and can_edit_agro_panel(current_user),
            filters={"q": q, "equipe_id": equipe_id, "total": len(orcamentos)},
        )

    @bp.route("/agro/orcamentos/<int:orcamento_id>/template-mapeamento", methods=["POST"], endpoint="agro_orcamento_template_mapeamento_salvar")
    @login_required
    def agro_orcamento_template_mapeamento_salvar(orcamento_id):
        _require_agro_admin()

        orcamento = _get_orcamento_agro_or_404(orcamento_id)
        if not _orcamento_exige_rd_mapeamento(orcamento):
            flash("Este orcamento nao exige template de mapeamento.", "warning")
            return _redirect_back_to_agro("main.agro_orcamentos_template_mapeamento")

        equipes_ativas = _build_agro_equipes_ativas()
        equipe_id = _normalize_optional_int(request.form.get("equipe_agro_id"))
        equipe = next((item for item in equipes_ativas if item.id == equipe_id), None)
        if equipe is None:
            flash("Selecione a equipe responsavel pelo mapeamento.", "warning")
            return _redirect_back_to_agro("main.agro_orcamentos_template_mapeamento")

        rd = orcamento.rd_mapeamento
        form = serialize_rd_mapeamento_agro_form(rd) if rd else build_rd_mapeamento_agro_defaults(orcamento)
        form["equipe_agro_id"] = str(equipe.id)
        errors, equipe_id, _equipe, data_relatorio, numeric_fields = _validate_rd_mapeamento_form(
            form,
            equipes_ativas,
            require_full=False,
        )
        if errors:
            flash("Nao foi possivel preparar a RD de mapeamento deste orcamento.", "warning")
            return _redirect_back_to_agro("main.agro_orcamentos_template_mapeamento")

        if rd is None:
            rd = RdMapeamentoAgro(orcamento=orcamento, prefeitura_id=orcamento.prefeitura_id)
            db.session.add(rd)

        _apply_rd_mapeamento_form(
            rd,
            orcamento,
            form,
            equipe_id=equipe_id,
            equipe=_equipe,
            data_relatorio=data_relatorio,
            numeric_fields=numeric_fields,
        )
        db.session.commit()
        flash("Template de mapeamento atualizado com sucesso.", "success")
        return _redirect_back_to_agro("main.agro_orcamentos_template_mapeamento")

    @bp.route("/agro/piloto/rd-mapeamento/<int:rd_id>", methods=["GET", "POST"], endpoint="agro_piloto_rd_mapeamento")
    @login_required
    def agro_piloto_rd_mapeamento(rd_id):
        _require_piloto_agro()
        piloto = _get_logged_piloto_agro()
        if piloto is None:
            flash("Seu usuario nao esta vinculado a um piloto agro.", "danger")
            return redirect(url_for("auth.logout"))

        rd = _get_rd_mapeamento_agro_or_404(rd_id)
        if rd.equipe_agro_id is None or piloto.equipe_agro_id != rd.equipe_agro_id:
            flash("Esta RD de mapeamento esta vinculada a outra equipe.", "warning")
            return redirect(url_for("main.agro_piloto_dashboard"))

        orcamento = rd.orcamento
        equipes = [piloto.equipe] if piloto.equipe else []
        errors = {}

        if request.method == "POST":
            form = _normalize_rd_mapeamento_form(request.form)
            form["equipe_agro_id"] = str(rd.equipe_agro_id or piloto.equipe_agro_id or "")
            errors, equipe_id, _equipe, data_relatorio, numeric_fields = _validate_rd_mapeamento_form(
                form,
                equipes,
                require_full=True,
            )
            if errors:
                flash("Corrija os campos destacados da RD de mapeamento.", "warning")
                return render_template(
                    "agro_rd_mapeamento_form.html",
                    **_build_rd_mapeamento_form_context(
                        orcamento=orcamento,
                        rd=rd,
                        form=form,
                        errors=errors,
                        equipes=equipes,
                        pilot_form_mode=True,
                        piloto_logado=piloto,
                    ),
                )

            _apply_rd_mapeamento_form(
                rd,
                orcamento,
                form,
                equipe_id=equipe_id,
                equipe=_equipe,
                data_relatorio=data_relatorio,
                numeric_fields=numeric_fields,
                piloto=piloto,
                mark_completed=True,
            )
            db.session.commit()
            flash("RD de mapeamento preenchida com sucesso.", "success")
            return redirect(url_for("main.agro_piloto_dashboard"))

        form = serialize_rd_mapeamento_agro_form(rd)
        form["equipe_agro_id"] = str(rd.equipe_agro_id or piloto.equipe_agro_id or "")
        if not form.get("responsavel_nome"):
            form["responsavel_nome"] = piloto.nome or ""
        if not form.get("data_relatorio"):
            form["data_relatorio"] = datetime.now().date().isoformat()

        return render_template(
            "agro_rd_mapeamento_form.html",
            **_build_rd_mapeamento_form_context(
                orcamento=orcamento,
                rd=rd,
                form=form,
                errors=errors,
                equipes=equipes,
                pilot_form_mode=True,
                piloto_logado=piloto,
            ),
        )

    @bp.route("/agro/orcamentos/<int:orcamento_id>/contrato", methods=["GET", "POST"], endpoint="agro_contrato_editar")
    @login_required
    def agro_contrato_editar(orcamento_id):
        _require_agro_edit()
        orcamento = _get_orcamento_agro_or_404(orcamento_id)
        if (
            orcamento.contrato is None
            and _orcamento_exige_rd_mapeamento(orcamento)
            and not _rd_mapeamento_esta_preenchida(orcamento.rd_mapeamento)
        ):
            flash(
                "Antes de montar o contrato, defina a equipe no template de mapeamento, envie a RD para o piloto e aguarde o preenchimento.",
                "warning",
            )
            return redirect(url_for("main.agro_orcamentos_template_mapeamento"))

        contrato = orcamento.contrato
        equipes_ativas = _build_agro_equipes_ativas()
        errors = {}

        if request.method == "POST":
            form = _normalize_contrato_form(request.form)
            (
                errors,
                doc_digits,
                contratante_cep_digits,
                propriedade_cep_digits,
                valor_total,
                valor_mapeamento_ha,
                valor_pulverizacao_ha,
                valor_pulverizacao_adicional_ha,
                prazo_inicio_dias,
                prazo_pagamento_dias,
                data_assinatura,
            ) = _validate_contrato_form(form, deslocamento_total=orcamento.deslocamento_total)

            if errors:
                flash("Corrija os campos destacados do contrato agro.", "warning")
                return render_template(
                    "agro_contrato_form.html",
                    form=form,
                    errors=errors,
                    orcamento=orcamento,
                    contrato=contrato,
                    equipes_ativas=equipes_ativas,
                    status_options=AGRO_CONTRATO_STATUS_OPTIONS,
                )

            if contrato is None:
                contrato = ContratoAgro(
                    prefeitura_id=_active_agro_prefeitura_id(),
                    orcamento_agro_id=orcamento.id,
                )

            if contrato.equipe_agro_id is None:
                rd_mapeamento = orcamento.rd_mapeamento
                if rd_mapeamento is not None:
                    contrato.equipe_agro_id = rd_mapeamento.equipe_agro_id

            contrato.contratante_nome = form["contratante_nome"]
            contrato.contratante_documento = doc_digits
            contrato.contratante_rg = form["contratante_rg"] or None
            contrato.contratante_cep = contratante_cep_digits
            contrato.contratante_logradouro = form["contratante_logradouro"]
            contrato.contratante_numero = form["contratante_numero"]
            contrato.contratante_complemento = form["contratante_complemento"] or None
            contrato.contratante_bairro = form["contratante_bairro"]
            contrato.contratante_cidade = form["contratante_cidade"]
            contrato.contratante_uf = form["contratante_uf"]
            contrato.propriedade_nome = form["propriedade_nome"]
            contrato.propriedade_cep = propriedade_cep_digits
            contrato.propriedade_logradouro = form["propriedade_logradouro"]
            contrato.propriedade_numero = form["propriedade_numero"]
            contrato.propriedade_complemento = form["propriedade_complemento"] or None
            contrato.propriedade_bairro = form["propriedade_bairro"]
            contrato.propriedade_cidade = form["propriedade_cidade"]
            contrato.propriedade_uf = form["propriedade_uf"]
            contrato.descricao_servico = form["descricao_servico"]
            contrato.cultura = form["cultura"] or None
            contrato.cultura_alternativa = form["cultura_alternativa"] or None
            contrato.area_contratada = form["area_contratada"] or None
            contrato.valor_total = valor_total
            contrato.valor_mapeamento_ha = valor_mapeamento_ha
            contrato.valor_pulverizacao_ha = valor_pulverizacao_ha
            contrato.valor_pulverizacao_adicional_ha = valor_pulverizacao_adicional_ha
            contrato.prazo_inicio_dias = prazo_inicio_dias
            contrato.prazo_pagamento_dias = prazo_pagamento_dias
            contrato.cidade_assinatura = form["cidade_assinatura"]
            contrato.foro_cidade = form["foro_cidade"]
            contrato.data_assinatura = data_assinatura
            contrato.observacoes_adicionais = form["observacoes_adicionais"] or None
            contrato.status = form["status"]

            db.session.add(contrato)
            db.session.commit()
            if contrato.status == ContratoAgro.STATUS_APROVADO:
                if is_admin_global_user(current_user):
                    flash(
                        "Contrato agro aprovado e enviado para o template operacional. Agora defina a equipe responsavel.",
                        "success",
                    )
                    return redirect(url_for("main.agro_contratos_template"))

                flash(
                    "Contrato agro aprovado com sucesso. A definicao do template operacional fica disponivel apenas para o admin Agro.",
                    "success",
                )
                return redirect(url_for("main.admin_agro"))

            flash("Contrato agro salvo com sucesso.", "success")
            return redirect(url_for("main.agro_contrato_editar", orcamento_id=orcamento.id))

        form = serialize_contrato_agro_form(contrato) if contrato else build_contrato_agro_defaults(orcamento)
        return render_template(
            "agro_contrato_form.html",
            form=form,
            errors=errors,
            orcamento=orcamento,
            contrato=contrato,
            equipes_ativas=equipes_ativas,
            status_options=AGRO_CONTRATO_STATUS_OPTIONS,
        )

    @bp.route("/agro/contratos", methods=["GET"], endpoint="agro_contratos_listar")
    @login_required
    def agro_contratos_listar():
        _require_agro_access()

        q = (request.args.get("q") or "").strip()
        status = (request.args.get("status") or "").strip().upper()
        status_options = (*AGRO_CONTRATO_STATUS_OPTIONS, AGRO_CONTRATO_FILTRO_APROVADO_SEM_OS)
        if status not in status_options:
            status = ""

        equipe_id = request.args.get("equipe_id", type=int)
        page = request.args.get("page", 1, type=int)
        per_page = 12

        query = build_contratos_agro_query(current_user, q=q, status=status, equipe_id=equipe_id)
        total = query.count()
        total_pages = max(1, math.ceil(total / per_page))
        page = min(max(1, page), total_pages)
        contratos = query.offset((page - 1) * per_page).limit(per_page).all()
        equipes_ativas = _build_agro_equipes_ativas()

        return render_template(
            "agro_contratos_listar.html",
            contratos=contratos,
            equipes_ativas=equipes_ativas,
            latest_os_by_contrato=_build_latest_os_by_contrato(contratos),
            filters={
                "q": q,
                "status": status,
                "equipe_id": equipe_id,
                "page": page,
                "total": total,
                "total_pages": total_pages,
            },
            pagination_args=_query_args_without_page(),
            status_options=status_options,
            filtro_contratos_aprovados_sem_os=AGRO_CONTRATO_FILTRO_APROVADO_SEM_OS,
            is_editable=can_edit_agro_panel(current_user),
            can_edit_payment_receipts=can_edit_agro_panel(current_user) or can_edit_agro_finance_panel(current_user),
            is_admin_agro=is_admin_global_user(current_user) and can_access_agro_panel(current_user),
            build_endereco_agro=build_endereco_agro,
        )

    @bp.route("/agro/contratos/comprovantes", methods=["GET"], endpoint="agro_contratos_comprovantes")
    @bp.route("/financeiro/contratos/comprovantes", methods=["GET"], endpoint="agro_contratos_comprovantes")
    @login_required
    def agro_contratos_comprovantes():
        _require_agro_access()

        q = (request.args.get("q") or "").strip()
        equipe_id = request.args.get("equipe_id", type=int)
        page = request.args.get("page", 1, type=int)
        per_page = 12

        query = build_contratos_agro_comprovantes_query(current_user, q=q, equipe_id=equipe_id)
        total = query.count()
        total_pages = max(1, math.ceil(total / per_page))
        page = min(max(1, page), total_pages)
        contratos = query.offset((page - 1) * per_page).limit(per_page).all()

        return render_template(
            "agro_contratos_comprovantes.html",
            contratos=contratos,
            equipes_ativas=_build_agro_equipes_ativas(),
            filters={
                "q": q,
                "equipe_id": equipe_id,
                "page": page,
                "total": total,
                "total_pages": total_pages,
            },
            pagination_args=_query_args_without_page(),
            can_edit_payment_receipts=can_edit_agro_panel(current_user) or can_edit_agro_finance_panel(current_user),
        )

    @bp.route("/agro/financeiro/contas", methods=["GET"], endpoint="agro_financeiro_contas")
    @bp.route("/financeiro/contas", methods=["GET"], endpoint="agro_financeiro_contas")
    @login_required
    def agro_financeiro_contas():
        _require_agro_access()

        contas_receber = []
        contas_receber.extend(_build_agro_conciliacao_item(item) for item in build_financeiro_agro_query(current_user).all())
        contas_receber.extend(_build_agro_conciliacao_item(item) for item in build_financeiro_agro_entrada_query(current_user).all())
        contas_pagar = [_build_agro_conciliacao_item(item) for item in build_financeiro_agro_saida_query(current_user).all()]

        return render_template(
            "agro_financeiro_contas.html",
            resumo_receber=_build_agro_contas_summary(contas_receber),
            resumo_pagar=_build_agro_contas_summary(contas_pagar),
            is_editable=can_edit_agro_finance_panel(current_user),
            can_manage_competencias=can_manage_agro_finance_settings(current_user),
        )

    @bp.route("/agro/financeiro/relatorio-geral", methods=["GET"], endpoint="agro_relatorio_contas_geral")
    @bp.route("/financeiro/relatorio-geral", methods=["GET"], endpoint="agro_relatorio_contas_geral")
    @login_required
    def agro_relatorio_contas_geral():
        _require_agro_access()

        filters = _get_agro_relatorio_contas_filters(request.args)
        lancamentos = _build_agro_relatorio_contas_items(current_user, filters)
        filters["total"] = len(lancamentos)

        return render_template(
            "agro_relatorio_contas_geral.html",
            lancamentos=lancamentos,
            resumo=_build_agro_relatorio_contas_summary(lancamentos),
            filters=filters,
            situacao_options=AGRO_CONCILIACAO_STATUS_OPTIONS,
            origem_options=(
                ("recebivel", "Recebíveis de contrato"),
                ("entrada", "Entradas manuais"),
                ("saida", "Contas a pagar"),
            ),
            tipo_options=AGRO_FINANCEIRO_SAIDA_TIPO_OPTIONS,
            is_editable=can_edit_agro_finance_panel(current_user),
        )

    @bp.route("/agro/financeiro/relatorio-geral/excel", methods=["GET"], endpoint="agro_relatorio_contas_geral_excel")
    @bp.route("/financeiro/relatorio-geral/excel", methods=["GET"], endpoint="agro_relatorio_contas_geral_excel")
    @login_required
    def agro_relatorio_contas_geral_excel():
        _require_agro_access()

        filters = _get_agro_relatorio_contas_filters(request.args)
        lancamentos = _build_agro_relatorio_contas_items(current_user, filters)
        output, filename = build_agro_relatorio_contas_excel_export(
            lancamentos,
            _build_agro_relatorio_contas_summary(lancamentos),
            filters,
        )
        return send_file(
            output,
            as_attachment=True,
            download_name=filename,
            mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

    @bp.route("/agro/financeiro/relatorio-geral/pdf", methods=["GET"], endpoint="agro_relatorio_contas_geral_pdf")
    @bp.route("/financeiro/relatorio-geral/pdf", methods=["GET"], endpoint="agro_relatorio_contas_geral_pdf")
    @login_required
    def agro_relatorio_contas_geral_pdf():
        _require_agro_access()

        filters = _get_agro_relatorio_contas_filters(request.args)
        lancamentos = _build_agro_relatorio_contas_items(current_user, filters)
        output, filename = build_agro_relatorio_contas_pdf_export(
            lancamentos,
            _build_agro_relatorio_contas_summary(lancamentos),
            filters,
        )
        return send_file(
            output,
            as_attachment=True,
            download_name=filename,
            mimetype="application/pdf",
        )

    @bp.route("/agro/financeiro/contas-receber", methods=["GET"], endpoint="agro_contas_receber_listar")
    @bp.route("/financeiro/contas-receber", methods=["GET"], endpoint="agro_contas_receber_listar")
    @login_required
    def agro_contas_receber_listar():
        _require_agro_access()

        q = (request.args.get("q") or "").strip()
        situacao = (request.args.get("situacao") or "").strip().upper()
        origem = (request.args.get("origem") or "").strip().lower()
        mes = request.args.get("mes", type=int)
        ano = request.args.get("ano", type=int)

        if situacao not in {"", *AGRO_CONCILIACAO_STATUS_OPTIONS}:
            situacao = ""
        if origem not in {"", *(value for value, _label in AGRO_CONTAS_RECEBER_ORIGEM_OPTIONS)}:
            origem = ""

        lancamentos = []
        lancamentos.extend(_build_agro_conciliacao_item(item) for item in build_financeiro_agro_query(current_user).all())
        lancamentos.extend(_build_agro_conciliacao_item(item) for item in build_financeiro_agro_entrada_query(current_user).all())
        lancamentos = _apply_agro_finance_items_filters(
            lancamentos,
            q=q,
            mes=mes,
            ano=ano,
            situacao=situacao,
            origem_slug=origem,
        )

        return render_template(
            "agro_contas_receber_listar.html",
            lancamentos=lancamentos,
            resumo=_build_agro_contas_summary(lancamentos),
            filters={
                "q": q,
                "situacao": situacao,
                "origem": origem,
                "mes": mes,
                "ano": ano,
                "total": len(lancamentos),
            },
            situacao_options=AGRO_CONCILIACAO_STATUS_OPTIONS,
            origem_options=AGRO_CONTAS_RECEBER_ORIGEM_OPTIONS,
            is_editable=can_edit_agro_finance_panel(current_user),
            can_manage_competencias=can_manage_agro_finance_settings(current_user),
        )

    @bp.route("/agro/financeiro/contas-pagar", methods=["GET"], endpoint="agro_contas_pagar_listar")
    @bp.route("/financeiro/contas-pagar", methods=["GET"], endpoint="agro_contas_pagar_listar")
    @login_required
    def agro_contas_pagar_listar():
        _require_agro_access()

        q = (request.args.get("q") or "").strip()
        situacao = (request.args.get("situacao") or "").strip().upper()
        tipo_saida = (request.args.get("tipo_saida") or "").strip().upper()
        mes = request.args.get("mes", type=int)
        ano = request.args.get("ano", type=int)

        if situacao not in {"", *AGRO_CONCILIACAO_STATUS_OPTIONS}:
            situacao = ""
        if tipo_saida and tipo_saida not in AGRO_FINANCEIRO_SAIDA_TIPO_OPTIONS:
            tipo_saida = ""

        saidas = build_financeiro_agro_saida_query(current_user, tipo_saida=tipo_saida).all()
        lancamentos = [_build_agro_conciliacao_item(item) for item in saidas]
        lancamentos = _apply_agro_finance_items_filters(
            lancamentos,
            q=q,
            mes=mes,
            ano=ano,
            situacao=situacao,
        )

        return render_template(
            "agro_contas_pagar_listar.html",
            lancamentos=lancamentos,
            resumo=_build_agro_contas_summary(lancamentos),
            filters={
                "q": q,
                "situacao": situacao,
                "tipo_saida": tipo_saida,
                "mes": mes,
                "ano": ano,
                "total": len(lancamentos),
            },
            situacao_options=AGRO_CONCILIACAO_STATUS_OPTIONS,
            tipo_options=AGRO_FINANCEIRO_SAIDA_TIPO_OPTIONS,
            is_editable=can_edit_agro_finance_panel(current_user),
            can_manage_competencias=can_manage_agro_finance_settings(current_user),
        )

    @bp.route("/financeiro/lancamentos", methods=["GET"], endpoint="agro_financeiro_listar")
    @login_required
    def agro_financeiro_listar():
        _require_agro_access()

        q = (request.args.get("q") or "").strip()
        status = (request.args.get("status") or "").strip().upper()
        mes = request.args.get("mes", type=int)
        ano = request.args.get("ano", type=int)
        contrato_id = request.args.get("contrato_id", type=int)

        if status and status not in AGRO_FINANCEIRO_STATUS_OPTIONS:
            status = ""

        lancamentos = build_financeiro_agro_query(
            current_user,
            q=q,
            status=status,
            mes=mes,
            ano=ano,
            contrato_id=contrato_id,
        ).all()
        contratos = build_contratos_agro_query(current_user).all()
        resumo = _build_financeiro_agro_summary(lancamentos)

        return render_template(
            "agro_financeiro_listar.html",
            lancamentos=lancamentos,
            contratos=contratos,
            resumo=resumo,
            filters={
                "q": q,
                "status": status,
                "mes": mes,
                "ano": ano,
                "contrato_id": contrato_id,
                "total": len(lancamentos),
            },
            status_options=AGRO_FINANCEIRO_STATUS_OPTIONS,
            is_editable=can_edit_agro_finance_panel(current_user),
            can_manage_competencias=can_manage_agro_finance_settings(current_user),
        )

    @bp.get("/agro/financeiro/competencias/consultar", endpoint="agro_financeiro_competencias_consultar")
    @bp.get("/financeiro/competencias/consultar", endpoint="agro_financeiro_competencias_consultar")
    @login_required
    def agro_financeiro_competencias_consultar():
        _require_agro_finance_edit()
        meses = request.args.getlist("mes")
        if not 1 <= len(meses) <= 12:
            abort(400)
        liberadas = {}
        for mes in set(meses):
            try:
                primeiro_dia = date.fromisoformat(f"{mes}-01")
            except ValueError:
                abort(400)
            if primeiro_dia.isoformat()[:7] != mes:
                abort(400)
            liberadas[mes] = can_user_write_agro_finance_competencia(current_user, primeiro_dia.year, primeiro_dia.month)
        return jsonify(hoje=date.today().isoformat(), competencias=liberadas)

    @bp.route("/agro/financeiro/configuracoes", methods=["GET"], endpoint="agro_financeiro_configuracoes")
    @bp.route("/financeiro/configuracoes", methods=["GET"], endpoint="agro_financeiro_configuracoes")
    @login_required
    def agro_financeiro_configuracoes():
        _require_agro_access()
        if not route_access(current_user, can_manage_agro_finance_settings(current_user)):
            abort(403)

        secao = request.args.get("secao", "dados")
        if secao not in {"dados", "layout", "competencias"}:
            secao = "dados"
        competencias = build_agro_finance_competencia_settings(24, 12) if secao == "competencias" else []
        return render_template(
            "agro_financeiro_configuracoes.html",
            secao=secao,
            competencias=competencias,
            competencias_configuradas=[item for item in competencias if item["controle"] is not None],
        )

    @bp.route("/agro/financeiro/configuracoes", methods=["POST"], endpoint="agro_financeiro_configuracoes_salvar")
    @bp.route("/financeiro/configuracoes", methods=["POST"], endpoint="agro_financeiro_configuracoes_salvar")
    @login_required
    def agro_financeiro_configuracoes_salvar():
        _require_agro_access()
        if not route_access(current_user, can_manage_agro_finance_settings(current_user)):
            abort(403)

        ano = request.form.get("ano", type=int)
        mes = request.form.get("mes", type=int)
        acao = (request.form.get("acao") or "").strip().lower()
        if ano not in range(1, date.max.year + 1) or mes not in range(1, 13) or acao not in {"liberar", "bloquear"}:
            flash("Informe uma competência e uma ação válidas.", "warning")
            return redirect(url_for("main.agro_financeiro_configuracoes", secao="competencias"))

        controle = get_agro_finance_competencia_controle(ano, mes)
        if controle is None:
            controle = FinanceiroAgroCompetenciaControle(
                prefeitura_id=agro_finance_competencia_prefeitura_id(),
                competencia_ano=ano,
                competencia_mes=mes,
            )
            db.session.add(controle)

        controle.liberado = acao == "liberar"
        controle.atualizado_por_nome = _current_user_display_name()
        db.session.commit()

        if controle.liberado:
            flash(f"Competência {mes:02d}/{ano} liberada para lançamentos.", "success")
        else:
            flash(f"Competência {mes:02d}/{ano} bloqueada novamente para o perfil financeiro.", "success")

        return redirect(url_for("main.agro_financeiro_configuracoes", secao="competencias"))

    @bp.route("/agro/financeiro/cadastrar", methods=["GET", "POST"], endpoint="agro_financeiro_novo")
    @bp.route("/financeiro/cadastrar", methods=["GET", "POST"], endpoint="agro_financeiro_novo")
    @login_required
    def agro_financeiro_novo():
        _require_agro_finance_edit()
        redirect_response = _enforce_agro_caixa_open_or_redirect("Novo lançamento financeiro")
        if redirect_response is not None:
            return redirect_response

        contratos, contratos_recebidos_ids = _build_financeiro_agro_contratos_disponiveis(current_user)
        bancos = build_bancos_agro_query(current_user).all()
        errors = {}

        if request.method == "POST":
            form = _normalize_financeiro_agro_form(request.form)
            (
                errors,
                contrato,
                banco,
                ordem_servico,
                data_elaboracao_contrato,
                data_servico_executado,
                data_vencimento,
                data_recebimento,
                numeric_fields,
                resolved_status,
            ) = _validate_financeiro_agro_form(
                form,
                contratos,
                blocked_contrato_ids=contratos_recebidos_ids,
            )
            _sync_financeiro_agro_form_numbers(form, numeric_fields, resolved_status)
            competencia_field, competencia = _resolve_financeiro_agro_competencia(
                data_servico_executado,
                data_vencimento,
                data_recebimento,
            )
            competencia_ano = getattr(competencia, "year", None)
            competencia_mes = getattr(competencia, "month", None)
            if not can_user_write_agro_finance_competencia(current_user, competencia_ano, competencia_mes):
                _add_agro_finance_lock_error(errors, competencia_field, competencia_ano, competencia_mes)

            if errors:
                flash("Corrija os campos destacados do lançamento financeiro.", "warning")
                return render_template(
                    "agro_financeiro_form.html",
                    **_build_financeiro_agro_form_context(
                        modo="novo",
                        form=form,
                        errors=errors,
                        contratos=contratos,
                        bancos=bancos,
                    ),
                )

            orcamento = contrato.orcamento if contrato else None
            lancamento = FinanceiroAgro(
                prefeitura_id=_active_agro_prefeitura_id(),
                cliente_agro_id=getattr(orcamento, "cliente_agro_id", None),
                orcamento_agro_id=getattr(orcamento, "id", None),
                contrato_agro_id=contrato.id,
                ordem_servico_agro_id=getattr(ordem_servico, "id", None),
                banco_agro_id=banco.id,
                cliente_nome=form["cliente_nome"],
                cultura=form["cultura"] or None,
                forma_recebimento=form["forma_recebimento"] or None,
                status=resolved_status,
                observacoes=form["observacoes"] or None,
                competencia_mes=competencia_mes,
                competencia_ano=competencia_ano,
                data_elaboracao_contrato=data_elaboracao_contrato,
                data_servico_executado=data_servico_executado,
                data_vencimento=data_vencimento,
                data_recebimento=data_recebimento,
                area_mapeamento_ha=numeric_fields["area_mapeamento_ha"],
                valor_mapeamento_ha=numeric_fields["valor_mapeamento_ha"],
                total_mapeamento=numeric_fields["total_mapeamento"],
                area_pulverizacao_ha=numeric_fields["area_pulverizacao_ha"],
                area_pulverizada_real_ha=numeric_fields["area_pulverizada_real_ha"],
                valor_pulverizacao_ha=numeric_fields["valor_pulverizacao_ha"],
                total_pulverizacao=numeric_fields["total_pulverizacao"],
                valor_total_contrato=numeric_fields["valor_total_contrato"],
                valor_recebido=numeric_fields["valor_recebido"],
                impostos=numeric_fields["impostos"],
                desconto=numeric_fields["desconto"],
                juros=numeric_fields["juros"],
                multa=numeric_fields["multa"],
                comissao_por_ha=numeric_fields["comissao_por_ha"],
                valor_comissao=numeric_fields["valor_comissao"],
                comissao_cooperativa_por_ha=numeric_fields["comissao_cooperativa_por_ha"],
                valor_comissao_cooperativa=numeric_fields["valor_comissao_cooperativa"],
            )
            db.session.add(lancamento)
            db.session.flush()
            recalculate_bancos_agro([banco.id])
            db.session.commit()

            flash("Lançamento financeiro cadastrado com sucesso.", "success")
            return redirect(url_for("main.agro_financeiro_listar"))

        contrato_id = request.args.get("contrato_id", type=int)
        contrato = next((item for item in contratos if item.id == contrato_id), None) if contrato_id else None
        if contrato is not None:
            form = build_financeiro_agro_defaults(contrato)
        else:
            form = _normalize_financeiro_agro_form({})
            if bancos:
                form["banco_agro_id"] = str(bancos[0].id)
            form["comissao_por_ha"] = format_currency_br(8)
            form["comissao_cooperativa_por_ha"] = format_currency_br(10)
            form["status"] = FinanceiroAgro.STATUS_PENDENTE

        return render_template(
            "agro_financeiro_form.html",
            **_build_financeiro_agro_form_context(
                modo="novo",
                form=form,
                errors=errors,
                contratos=contratos,
                bancos=bancos,
            ),
        )

    @bp.route("/agro/financeiro/<int:lancamento_id>/editar", methods=["GET", "POST"], endpoint="agro_financeiro_editar")
    @bp.route("/financeiro/<int:lancamento_id>/editar", methods=["GET", "POST"], endpoint="agro_financeiro_editar")
    @login_required
    def agro_financeiro_editar(lancamento_id):
        _require_agro_finance_edit()
        redirect_response = _enforce_agro_caixa_open_or_redirect("Edição de lançamento financeiro")
        if redirect_response is not None:
            return redirect_response

        lancamento = _get_financeiro_agro_or_404(lancamento_id, bloquear=request.method == "POST")
        redirect_response = _enforce_agro_finance_lock_or_redirect(
            lancamento.competencia_ano,
            lancamento.competencia_mes,
            "main.agro_financeiro_listar",
        )
        if redirect_response is not None:
            return redirect_response
        contratos, contratos_recebidos_ids = _build_financeiro_agro_contratos_disponiveis(
            current_user,
            include_contrato_id=lancamento.contrato_agro_id,
            exclude_lancamento_id=lancamento.id,
        )
        bancos = build_bancos_agro_query(current_user).all()
        errors = {}

        if request.method == "POST":
            form = _normalize_financeiro_agro_form(request.form, lancamento)
            (
                errors,
                contrato,
                banco,
                ordem_servico,
                data_elaboracao_contrato,
                data_servico_executado,
                data_vencimento,
                data_recebimento,
                numeric_fields,
                resolved_status,
            ) = _validate_financeiro_agro_form(
                form,
                contratos,
                blocked_contrato_ids=contratos_recebidos_ids,
            )
            if (data_recebimento and lancamento.data_recebimento and data_recebimento < lancamento.data_recebimento
                    and numeric_fields["valor_recebido"] > lancamento.valor_recebido_decimal):
                errors["data_recebimento"] = "Um novo recebimento precisa ocorrer a partir da data do último recebimento."
            versao = request.form.get("versao_lancamento")
            if versao and versao != lancamento.atualizado_em.isoformat():
                errors["versao_lancamento"] = "O contrato foi atualizado. Reabra o lançamento antes de editar os valores."
            _sync_financeiro_agro_form_numbers(form, numeric_fields, resolved_status)
            competencia_field, competencia = _resolve_financeiro_agro_competencia(
                data_servico_executado,
                data_vencimento,
                data_recebimento,
            )
            competencia_ano = getattr(competencia, "year", None)
            competencia_mes = getattr(competencia, "month", None)
            if not can_user_write_agro_finance_competencia(current_user, competencia_ano, competencia_mes):
                _add_agro_finance_lock_error(errors, competencia_field, competencia_ano, competencia_mes)

            if errors:
                flash("Corrija os campos destacados do lançamento financeiro.", "warning")
                return render_template(
                    "agro_financeiro_form.html",
                    **_build_financeiro_agro_form_context(
                        modo="editar",
                        form=form,
                        errors=errors,
                        contratos=contratos,
                        bancos=bancos,
                        lancamento=lancamento,
                    ),
                )

            orcamento = contrato.orcamento if contrato else None
            lancamento.cliente_agro_id = getattr(orcamento, "cliente_agro_id", None)
            lancamento.orcamento_agro_id = getattr(orcamento, "id", None)
            lancamento.contrato_agro_id = contrato.id
            lancamento.ordem_servico_agro_id = getattr(ordem_servico, "id", None)
            banco_ids = {lancamento.banco_agro_id, banco.id}
            lancamento.banco_agro_id = banco.id
            lancamento.cliente_nome = form["cliente_nome"]
            lancamento.cultura = form["cultura"] or None
            lancamento.forma_recebimento = form["forma_recebimento"] or None
            lancamento.status = resolved_status
            lancamento.observacoes = form["observacoes"] or None
            lancamento.competencia_mes = competencia_mes
            lancamento.competencia_ano = competencia_ano
            lancamento.data_elaboracao_contrato = data_elaboracao_contrato
            lancamento.data_servico_executado = data_servico_executado
            lancamento.data_vencimento = data_vencimento
            lancamento.area_mapeamento_ha = numeric_fields["area_mapeamento_ha"]
            lancamento.valor_mapeamento_ha = numeric_fields["valor_mapeamento_ha"]
            lancamento.total_mapeamento = numeric_fields["total_mapeamento"]
            lancamento.area_pulverizacao_ha = numeric_fields["area_pulverizacao_ha"]
            lancamento.area_pulverizada_real_ha = numeric_fields["area_pulverizada_real_ha"]
            lancamento.valor_pulverizacao_ha = numeric_fields["valor_pulverizacao_ha"]
            lancamento.total_pulverizacao = numeric_fields["total_pulverizacao"]
            lancamento.valor_total_contrato = numeric_fields["valor_total_contrato"]
            lancamento.registrar_total_recebido(numeric_fields["valor_recebido"], data_recebimento)
            lancamento.impostos = numeric_fields["impostos"]
            lancamento.desconto = numeric_fields["desconto"]
            lancamento.juros = numeric_fields["juros"]
            lancamento.multa = numeric_fields["multa"]
            lancamento.comissao_por_ha = numeric_fields["comissao_por_ha"]
            lancamento.valor_comissao = numeric_fields["valor_comissao"]
            lancamento.comissao_cooperativa_por_ha = numeric_fields["comissao_cooperativa_por_ha"]
            lancamento.valor_comissao_cooperativa = numeric_fields["valor_comissao_cooperativa"]
            db.session.flush()
            recalculate_bancos_agro(banco_ids)
            db.session.commit()

            flash("Lançamento financeiro atualizado com sucesso.", "success")
            return redirect(url_for("main.agro_financeiro_listar"))

        form = serialize_financeiro_agro_form(lancamento)
        form["impostos"] = impostos_para_formulario(lancamento.impostos)
        for campo in ("desconto", "juros", "multa"):
            form[campo] = format_currency_br(getattr(lancamento, campo))
        return render_template(
            "agro_financeiro_form.html",
            **_build_financeiro_agro_form_context(
                modo="editar",
                form=form,
                errors=errors,
                contratos=contratos,
                bancos=bancos,
                lancamento=lancamento,
            ),
        )

    @bp.route("/agro/financeiro/<int:lancamento_id>/receber", methods=["GET", "POST"], endpoint="agro_financeiro_receber_os_concluida")
    @bp.route("/financeiro/<int:lancamento_id>/receber", methods=["GET", "POST"], endpoint="agro_financeiro_receber_os_concluida")
    @login_required
    def agro_financeiro_receber_os_concluida(lancamento_id):
        if request.method == "POST":
            _require_agro_finance_edit()
        else:
            _require_agro_access()
        lista = url_for("main.agro_contas_receber_listar")
        lancamento = _get_financeiro_agro_or_404(lancamento_id, bloquear=request.method == "POST")
        concluida = lancamento.status == FinanceiroAgro.STATUS_RECEBIDO
        if lancamento.status == FinanceiroAgro.STATUS_CANCELADO or (concluida and request.method == "POST"):
            flash("Esta conta já foi recebida ou cancelada.", "info")
            return redirect(lista)
        ordem_servico = lancamento.ordem_servico or _get_latest_agro_ordem_servico(lancamento.contrato)
        if not concluida and (ordem_servico is None or ordem_servico.status != OrdemServicoAgro.STATUS_CONCLUIDA):
            flash("A OS vinculada precisa estar concluída para usar este atalho.", "warning")
            return redirect(lista)

        saldo = lancamento.saldo_receber
        form = {"data_baixa": date.today().isoformat()}
        errors = {}
        valor_baixa = saldo
        if request.method == "POST":
            bloqueio = _enforce_agro_caixa_open_or_redirect("Recebimento de OS concluída")
            if bloqueio is not None:
                return bloqueio
            bloqueio = _enforce_agro_finance_lock_or_redirect(
                lancamento.competencia_ano, lancamento.competencia_mes, "main.agro_contas_receber_listar"
            )
            if bloqueio is not None:
                return bloqueio
            form.update(request.form)
            data_baixa = _parse_iso_date(form["data_baixa"])
            if not data_baixa:
                errors["data_baixa"] = "Informe uma data válida para o recebimento."
            elif lancamento.data_recebimento and data_baixa < lancamento.data_recebimento:
                errors["data_baixa"] = "A baixa final precisa ocorrer a partir da data do último recebimento."
            elif not can_user_write_agro_finance_competencia(current_user, data_baixa.year, data_baixa.month):
                _add_agro_finance_lock_error(errors, "data_baixa", data_baixa.year, data_baixa.month)
            ajustes, valor_baixa = _parse_agro_baixa_ajustes(form, saldo, errors, lancamento)
            acumulados = {
                campo: (getattr(lancamento, campo) or 0) + valor for campo, valor in ajustes.items()
            }
            recebido = lancamento.valor_recebido_decimal + valor_baixa
            if max(recebido, *acumulados.values()) > LIMITE_MONETARIO:
                errors["valor_baixa"] = "O total acumulado ultrapassa o limite do lançamento."
            if not errors:
                lancamento.desconto = acumulados["desconto"]
                lancamento.juros = acumulados["juros"]
                lancamento.multa = acumulados["multa"]
                lancamento.registrar_total_recebido(recebido, data_baixa, quitacao=True)
                lancamento.competencia_ano = data_baixa.year
                lancamento.competencia_mes = data_baixa.month
                lancamento.status = FinanceiroAgro.STATUS_RECEBIDO
                lancamento.ordem_servico_agro_id = ordem_servico.id
                if not lancamento.data_servico_executado:
                    lancamento.data_servico_executado = ordem_servico.data_aplicacao
                db.session.flush()
                recalculate_bancos_agro([lancamento.banco_agro_id])
                db.session.commit()
                flash("Recebimento do contrato registrado.", "success")
                return redirect(lista)

        return render_template(
            "agro_financeiro_baixa.html", lancamento=lancamento, entrada=True, titulo="Receber contrato",
            favorecido=lancamento.cliente_nome, lista_url=lista, concluida=concluida,
            data_efetiva=lancamento.data_recebimento if concluida else None,
            pode_baixar=has_permission(current_user, "financeiro.contas.operar", legacy=can_edit_agro_finance_panel(current_user)),
            valor_original=lancamento.valor_decimal, valor_retido=lancamento.valor_retido,
            valor_anterior=0 if concluida else lancamento.valor_recebido_decimal,
            ajustes_anteriores=0 if concluida else calcular_baixa(Decimal("0"), lancamento.desconto, lancamento.juros, lancamento.multa),
            valor_liquido=lancamento.valor_liquido if concluida else saldo,
            valor_baixa=lancamento.valor_recebido_decimal if concluida else valor_baixa,
            form=form, errors=errors,
        )

    @bp.route("/agro/financeiro/<int:lancamento_id>/deletar", methods=["POST"], endpoint="agro_financeiro_deletar")
    @bp.route("/financeiro/<int:lancamento_id>/deletar", methods=["POST"], endpoint="agro_financeiro_deletar")
    @login_required
    def agro_financeiro_deletar(lancamento_id):
        _require_agro_finance_edit()
        redirect_response = _enforce_agro_caixa_open_or_redirect("Exclusão de lançamento financeiro")
        if redirect_response is not None:
            return redirect_response

        lancamento = _get_financeiro_agro_or_404(lancamento_id)
        redirect_response = _enforce_agro_finance_lock_or_redirect(
            lancamento.competencia_ano,
            lancamento.competencia_mes,
            "main.agro_financeiro_listar",
        )
        if redirect_response is not None:
            return redirect_response
        banco_id = lancamento.banco_agro_id
        db.session.delete(lancamento)
        db.session.flush()
        recalculate_bancos_agro([banco_id])
        db.session.commit()

        flash("Lançamento financeiro excluído com sucesso.", "success")
        return _redirect_back_to_agro("main.agro_financeiro_listar")

    @bp.route("/agro/financeiro/entradas/<int:lancamento_id>/receber", methods=["GET", "POST"],
              endpoint="agro_financeiro_entrada_receber")
    @bp.route("/financeiro/entradas/<int:lancamento_id>/receber", methods=["GET", "POST"],
              endpoint="agro_financeiro_entrada_receber")
    @bp.route("/agro/financeiro/saidas/<int:lancamento_id>/pagar", methods=["GET", "POST"],
              endpoint="agro_financeiro_saida_pagar")
    @bp.route("/financeiro/saidas/<int:lancamento_id>/pagar", methods=["GET", "POST"],
              endpoint="agro_financeiro_saida_pagar")
    @login_required
    def agro_financeiro_baixar_manual(lancamento_id):
        entrada = request.endpoint == "main.agro_financeiro_entrada_receber"
        if request.method == "POST":
            _require_agro_finance_edit()
        else:
            _require_agro_access()
        model = FinanceiroAgroEntrada if entrada else FinanceiroAgroSaida
        lista = "main.agro_contas_receber_listar" if entrada else "main.agro_contas_pagar_listar"
        query = apply_prefeitura_scope(model.query, current_user, model.prefeitura_id).filter_by(id=lancamento_id)
        if request.method == "POST":
            query = query.populate_existing().with_for_update(of=model)
        lancamento = query.first_or_404()
        data_efetiva = lancamento.data_recebimento if entrada else lancamento.data_pagamento
        if lancamento.status == model.STATUS_CANCELADO:
            flash("Esta conta foi cancelada.", "warning")
            return redirect(url_for(lista))
        status_baixado = model.STATUS_RECEBIDO if entrada else model.STATUS_PAGO
        concluida = data_efetiva is not None or lancamento.status == status_baixado
        errors = {}
        valor_baixa = lancamento.valor_baixa
        form = {
            campo: format_currency_br(getattr(lancamento, campo) or Decimal("0")).removeprefix("R$ ")
            for campo in ("desconto", "juros", "multa")
        }
        form["data_baixa"] = (data_efetiva or date.today()).isoformat()
        if request.method == "POST":
            if concluida:
                flash("A baixa desta conta já foi registrada.", "info")
                return redirect(url_for(lista))
            bloqueio = _enforce_agro_caixa_open_or_redirect("Recebimento" if entrada else "Pagamento")
            if bloqueio is not None:
                return bloqueio
            bloqueio = _enforce_agro_finance_lock_or_redirect(lancamento.competencia_ano, lancamento.competencia_mes, lista)
            if bloqueio is not None:
                return bloqueio
            form = request.form
            data_baixa = _parse_iso_date(form.get("data_baixa"))
            if data_baixa is None:
                errors["data_baixa"] = "Informe uma data válida para a baixa."
            elif not can_user_write_agro_finance_competencia(current_user, data_baixa.year, data_baixa.month):
                _add_agro_finance_lock_error(errors, "data_baixa", data_baixa.year, data_baixa.month)
            ajustes, valor_baixa = _parse_agro_baixa_ajustes(form, lancamento.valor_liquido, errors, lancamento)
            if not errors:
                lancamento.desconto = ajustes["desconto"]
                lancamento.juros = ajustes["juros"]
                lancamento.multa = ajustes["multa"]
                if entrada:
                    lancamento.data_recebimento = data_baixa
                else:
                    lancamento.data_pagamento = data_baixa
                lancamento.status = status_baixado
                lancamento.competencia_mes = data_baixa.month
                lancamento.competencia_ano = data_baixa.year
                db.session.flush()
                recalculate_bancos_agro([lancamento.banco_agro_id])
                db.session.commit()
                flash("Recebimento registrado." if entrada else "Pagamento registrado.", "success")
                return redirect(url_for(lista))

        favorecido = lancamento.cliente_nome if entrada else (getattr(lancamento.fornecedor, "nome", None) or lancamento.favorecido)
        return render_template(
            "agro_financeiro_baixa.html", lancamento=lancamento,
            titulo="Receber conta" if entrada else "Pagar conta", entrada=entrada, favorecido=favorecido,
            lista_url=url_for(lista), data_efetiva=data_efetiva, concluida=concluida,
            pode_baixar=has_permission(current_user, "financeiro.contas.operar", legacy=can_edit_agro_finance_panel(current_user)),
            valor_original=lancamento.valor, valor_retido=lancamento.valor_retido, valor_liquido=lancamento.valor_liquido,
            valor_baixa=valor_baixa, form=form, errors=errors,
        )

    @bp.route("/agro/financeiro/entradas", methods=["GET"], endpoint="agro_financeiro_entrada_listar")
    @bp.route("/financeiro/entradas", methods=["GET"], endpoint="agro_financeiro_entrada_listar")
    @login_required
    def agro_financeiro_entrada_listar():
        _require_agro_access()

        q = (request.args.get("q") or "").strip()
        status = (request.args.get("status") or "").strip().upper()
        mes = request.args.get("mes", type=int)
        ano = request.args.get("ano", type=int)
        if status not in {"", *AGRO_FINANCEIRO_ENTRADA_STATUS_OPTIONS}:
            status = ""

        redirect_args = {
            "origem": "entrada",
        }
        if q:
            redirect_args["q"] = q
        if mes:
            redirect_args["mes"] = mes
        if ano:
            redirect_args["ano"] = ano
        situacao = _map_agro_entry_status_to_contas_situacao(status)
        if situacao:
            redirect_args["situacao"] = situacao

        return redirect(url_for("main.agro_contas_receber_listar", **redirect_args))

    @bp.route("/agro/financeiro/entradas/cadastrar", methods=["GET", "POST"], endpoint="agro_financeiro_entrada_novo")
    @bp.route("/financeiro/entradas/cadastrar", methods=["GET", "POST"], endpoint="agro_financeiro_entrada_novo")
    @login_required
    def agro_financeiro_entrada_novo():
        _require_agro_finance_edit()
        redirect_response = _enforce_agro_caixa_open_or_redirect("Nova entrada manual")
        if redirect_response is not None:
            return redirect_response

        clientes = build_clientes_agro_query(current_user).all()
        bancos = build_bancos_agro_query(current_user).all()
        errors = {}
        hoje = datetime.now().date()

        if request.method == "POST":
            form = _normalize_financeiro_agro_entrada_form(request.form)
            payload = _validate_financeiro_agro_entrada_form(form)
            errors = payload["errors"]
            quantidade_parcelas = payload["quantidade_parcelas"]
            vencimentos = _build_agro_installment_schedule(payload["data_vencimento"], quantidade_parcelas, errors)
            if quantidade_parcelas == 1 and not can_user_write_agro_finance_competencia(current_user, payload["competencia"].year, payload["competencia"].month):
                _add_agro_finance_lock_error(
                    errors,
                    "data_vencimento",
                    payload["competencia"].year,
                    payload["competencia"].month,
                )
            elif quantidade_parcelas > 1:
                _allowed_due_dates, blocked_due_dates = _check_agro_installment_dates_permissions(
                    current_user,
                    vencimentos,
                    field_name="data_vencimento",
                )
                if blocked_due_dates:
                    first_blocked = blocked_due_dates[0]
                    _add_agro_finance_lock_error(errors, "data_vencimento", first_blocked.year, first_blocked.month)

            allowed_retroactive_dates, blocked_retroactive_dates = _split_agro_retroactive_dates_by_permission(
                current_user,
                {
                    "data_lancamento": payload["data_lancamento"],
                    "data_emissao": payload["data_emissao"],
                    "data_vencimento": payload["data_vencimento"] if quantidade_parcelas == 1 else None,
                    "data_recebimento": payload["data_recebimento"] if quantidade_parcelas == 1 else None,
                }
            )
            _add_agro_retroactive_blocked_errors(errors, blocked_retroactive_dates)
            allowed_retroactive_due_dates = []
            if quantidade_parcelas > 1:
                allowed_retroactive_due_dates, _blocked_due_dates = _check_agro_installment_dates_permissions(
                    current_user,
                    vencimentos,
                    field_name="data_vencimento",
                )

            if allowed_retroactive_dates and form.get("confirmar_lancamento_retroativo") != "1":
                first_field = next(iter(allowed_retroactive_dates))
                errors.setdefault(first_field, "Confirme o aviso de lançamento retroativo para continuar.")
            elif allowed_retroactive_due_dates and form.get("confirmar_lancamento_retroativo") != "1":
                errors.setdefault("data_vencimento", "Confirme o aviso de lançamento retroativo para continuar.")

            if errors:
                flash("Corrija os campos destacados da entrada manual.", "warning")
                return render_template(
                    "agro_financeiro_entrada_form.html",
                    **_build_financeiro_agro_entrada_form_context(modo="novo", form=form, errors=errors, clientes=clientes, bancos=bancos),
                )

            _ensure_financeiro_agro_categoria_subcategoria(
                FinanceiroAgroCategoria.TIPO_ENTRADA,
                form["categoria"],
                form["subcategoria"],
            )
            valores_parcelas = _split_agro_installment_values(payload["valor"], quantidade_parcelas, payload["modo_parcelamento"])
            tributos_parcelas = impostos_por_parcela(payload["impostos"], quantidade_parcelas, payload["modo_parcelamento"])
            grupo_lancamento = str(uuid.uuid4()) if quantidade_parcelas > 1 else None

            for parcela_numero, (data_vencimento, valor_parcela) in enumerate(zip(vencimentos, valores_parcelas), start=1):
                competencia = payload["data_recebimento"] if quantidade_parcelas == 1 and payload["data_recebimento"] else data_vencimento
                lancamento = FinanceiroAgroEntrada(
                    prefeitura_id=_active_agro_prefeitura_id(),
                    cliente_agro_id=getattr(payload["cliente"], "id", None),
                    banco_agro_id=getattr(payload["banco"], "id", None),
                    motivo_caixinha=payload["motivo_caixinha"],
                    cliente_nome=payload["cliente_nome"],
                    categoria=form["categoria"],
                    subcategoria=form["subcategoria"],
                    descricao=form["descricao"],
                    documento_referencia=form["documento_referencia"] or None,
                    forma_recebimento=form["forma_recebimento"] or None,
                    status=payload["status"],
                    observacoes=form["observacoes"] or None,
                    competencia_mes=competencia.month,
                    competencia_ano=competencia.year,
                    data_lancamento=payload["data_lancamento"],
                    data_emissao=payload["data_emissao"],
                    data_vencimento=data_vencimento,
                    data_recebimento=payload["data_recebimento"] if quantidade_parcelas == 1 else None,
                    grupo_lancamento=grupo_lancamento,
                    parcela_numero=parcela_numero,
                    parcela_total=quantidade_parcelas,
                    valor=valor_parcela,
                    impostos=tributos_parcelas[parcela_numero - 1],
                )
                db.session.add(lancamento)
            db.session.flush()
            recalculate_bancos_agro([getattr(payload["banco"], "id", None)])
            db.session.commit()

            if quantidade_parcelas > 1:
                flash(f"{quantidade_parcelas} parcelas de entrada manual cadastradas com sucesso.", "success")
            else:
                flash("Entrada manual cadastrada com sucesso.", "success")
            return redirect(url_for("main.agro_contas_receber_listar", origem="entrada"))

        form = _normalize_financeiro_agro_entrada_form({})
        if bancos:
            form["banco_agro_id"] = str(bancos[0].id)
        form["data_lancamento"] = hoje.isoformat()
        form["data_emissao"] = hoje.isoformat()
        form["data_vencimento"] = hoje.isoformat()
        form["quantidade_parcelas"] = "1"
        return render_template(
            "agro_financeiro_entrada_form.html",
            **_build_financeiro_agro_entrada_form_context(modo="novo", form=form, errors=errors, clientes=clientes, bancos=bancos),
        )

    @bp.route("/agro/financeiro/entradas/<int:lancamento_id>/editar", methods=["GET", "POST"], endpoint="agro_financeiro_entrada_editar")
    @bp.route("/financeiro/entradas/<int:lancamento_id>/editar", methods=["GET", "POST"], endpoint="agro_financeiro_entrada_editar")
    @login_required
    def agro_financeiro_entrada_editar(lancamento_id):
        _require_agro_finance_edit()
        redirect_response = _enforce_agro_caixa_open_or_redirect("Edição de entrada manual")
        if redirect_response is not None:
            return redirect_response

        query = apply_prefeitura_scope(FinanceiroAgroEntrada.query, current_user, FinanceiroAgroEntrada.prefeitura_id).filter(
            FinanceiroAgroEntrada.id == lancamento_id
        )
        if request.method == "POST":
            query = query.with_for_update(of=FinanceiroAgroEntrada).populate_existing()
        lancamento = query.first_or_404()
        redirect_response = _enforce_agro_finance_lock_or_redirect(
            lancamento.competencia_ano,
            lancamento.competencia_mes,
            "main.agro_contas_receber_listar",
        )
        if redirect_response is not None:
            return redirect_response
        clientes = build_clientes_agro_query(current_user).all()
        bancos = build_bancos_agro_query(current_user).all()
        errors = {}

        if request.method == "POST":
            form = _normalize_financeiro_agro_entrada_form(request.form, lancamento.impostos)
            payload = _validate_financeiro_agro_entrada_form(form)
            errors = payload["errors"]
            _validar_edicao_baixa_manual(lancamento, payload)
            if not can_user_write_agro_finance_competencia(current_user, payload["competencia"].year, payload["competencia"].month):
                _add_agro_finance_lock_error(
                    errors,
                    "data_vencimento",
                    payload["competencia"].year,
                    payload["competencia"].month,
                )
            _validate_agro_retroactive_edit(
                errors, lancamento,
                {field: payload[field] for field in ("data_lancamento", "data_emissao", "data_vencimento", "data_recebimento")},
                form["confirmar_lancamento_retroativo"],
            )

            if errors:
                flash("Corrija os campos destacados da entrada manual.", "warning")
                return render_template(
                    "agro_financeiro_entrada_form.html",
                    **_build_financeiro_agro_entrada_form_context(modo="editar", form=form, errors=errors, clientes=clientes, bancos=bancos, lancamento=lancamento),
                )

            _ensure_financeiro_agro_categoria_subcategoria(
                FinanceiroAgroCategoria.TIPO_ENTRADA,
                form["categoria"],
                form["subcategoria"],
            )
            banco_ids = {lancamento.banco_agro_id, getattr(payload["banco"], "id", None)}
            lancamento.cliente_agro_id = getattr(payload["cliente"], "id", None)
            lancamento.banco_agro_id = getattr(payload["banco"], "id", None)
            lancamento.motivo_caixinha = payload["motivo_caixinha"]
            lancamento.cliente_nome = payload["cliente_nome"]
            lancamento.categoria = form["categoria"]
            lancamento.subcategoria = form["subcategoria"]
            lancamento.descricao = form["descricao"]
            lancamento.documento_referencia = form["documento_referencia"] or None
            lancamento.forma_recebimento = form["forma_recebimento"] or None
            lancamento.status = payload["status"]
            lancamento.observacoes = form["observacoes"] or None
            lancamento.competencia_mes = payload["competencia"].month
            lancamento.competencia_ano = payload["competencia"].year
            lancamento.data_lancamento = payload["data_lancamento"]
            lancamento.data_emissao = payload["data_emissao"]
            lancamento.data_vencimento = payload["data_vencimento"]
            lancamento.data_recebimento = payload["data_recebimento"]
            lancamento.valor = payload["valor"]
            lancamento.impostos = payload["impostos"]
            if payload["status"] not in {"PAGO", "RECEBIDO"}:
                lancamento.desconto = lancamento.juros = lancamento.multa = Decimal("0")
            db.session.flush()
            recalculate_bancos_agro(banco_ids)
            db.session.commit()

            flash("Entrada manual atualizada com sucesso.", "success")
            return redirect(url_for("main.agro_contas_receber_listar", origem="entrada"))

        form = {
            "cliente_agro_id": str(lancamento.cliente_agro_id or ""),
            "banco_agro_id": "caixinha" if lancamento.motivo_caixinha is not None else str(lancamento.banco_agro_id or ""),
            "motivo_caixinha": lancamento.motivo_caixinha or "",
            "cliente_nome": lancamento.cliente_nome or "",
            "categoria": lancamento.categoria or "",
            "subcategoria": lancamento.subcategoria or "",
            "descricao": lancamento.descricao or "",
            "documento_referencia": lancamento.documento_referencia or "",
            "forma_recebimento": lancamento.forma_recebimento or "",
            "data_lancamento": lancamento.data_lancamento.isoformat() if lancamento.data_lancamento else "",
            "data_emissao": lancamento.data_emissao.isoformat() if lancamento.data_emissao else "",
            "data_vencimento": lancamento.data_vencimento.isoformat() if lancamento.data_vencimento else "",
            "data_recebimento": lancamento.data_recebimento.isoformat() if lancamento.data_recebimento else "",
            "valor": format_currency_br(lancamento.valor),
            "impostos": impostos_para_formulario(lancamento.impostos),
            "quantidade_parcelas": str(lancamento.parcela_total or 1),
            "status": lancamento.status or FinanceiroAgroEntrada.STATUS_PENDENTE,
            "observacoes": lancamento.observacoes or "",
        }
        return render_template(
            "agro_financeiro_entrada_form.html",
            **_build_financeiro_agro_entrada_form_context(modo="editar", form=form, errors=errors, clientes=clientes, bancos=bancos, lancamento=lancamento),
        )

    @bp.route("/agro/financeiro/entradas/<int:lancamento_id>/deletar", methods=["POST"], endpoint="agro_financeiro_entrada_deletar")
    @bp.route("/financeiro/entradas/<int:lancamento_id>/deletar", methods=["POST"], endpoint="agro_financeiro_entrada_deletar")
    @login_required
    def agro_financeiro_entrada_deletar(lancamento_id):
        _require_agro_finance_edit()
        redirect_response = _enforce_agro_caixa_open_or_redirect("Exclusão de entrada manual")
        if redirect_response is not None:
            return redirect_response

        lancamento = apply_prefeitura_scope(FinanceiroAgroEntrada.query, current_user, FinanceiroAgroEntrada.prefeitura_id).filter(
            FinanceiroAgroEntrada.id == lancamento_id
        ).first_or_404()
        redirect_response = _enforce_agro_finance_lock_or_redirect(
            lancamento.competencia_ano,
            lancamento.competencia_mes,
            "main.agro_contas_receber_listar",
        )
        if redirect_response is not None:
            return redirect_response
        banco_id = lancamento.banco_agro_id
        grupo_lancamento = lancamento.grupo_lancamento
        db.session.delete(lancamento)
        db.session.flush()
        _rebalance_agro_installment_group(FinanceiroAgroEntrada, grupo_lancamento)
        recalculate_bancos_agro([banco_id])
        db.session.commit()
        flash("Entrada manual removida com sucesso.", "success")
        return _redirect_back_to_agro("main.agro_contas_receber_listar")

    @bp.route("/agro/financeiro/saidas", methods=["GET"], endpoint="agro_financeiro_saida_listar")
    @bp.route("/financeiro/saidas", methods=["GET"], endpoint="agro_financeiro_saida_listar")
    @login_required
    def agro_financeiro_saida_listar():
        _require_agro_access()

        q = (request.args.get("q") or "").strip()
        status = (request.args.get("status") or "").strip().upper()
        tipo_saida = (request.args.get("tipo_saida") or "").strip().upper()
        mes = request.args.get("mes", type=int)
        ano = request.args.get("ano", type=int)
        if status not in {"", *AGRO_FINANCEIRO_SAIDA_STATUS_OPTIONS}:
            status = ""
        if tipo_saida and tipo_saida not in AGRO_FINANCEIRO_SAIDA_TIPO_OPTIONS:
            tipo_saida = ""

        redirect_args = {}
        if q:
            redirect_args["q"] = q
        if mes:
            redirect_args["mes"] = mes
        if ano:
            redirect_args["ano"] = ano
        if tipo_saida:
            redirect_args["tipo_saida"] = tipo_saida
        situacao = _map_agro_saida_status_to_contas_situacao(status)
        if situacao:
            redirect_args["situacao"] = situacao

        return redirect(url_for("main.agro_contas_pagar_listar", **redirect_args))

    @bp.route("/agro/financeiro/saidas/cadastrar", methods=["GET", "POST"], endpoint="agro_financeiro_saida_novo")
    @bp.route("/financeiro/saidas/cadastrar", methods=["GET", "POST"], endpoint="agro_financeiro_saida_novo")
    @login_required
    def agro_financeiro_saida_novo():
        _require_agro_finance_edit()
        redirect_response = _enforce_agro_caixa_open_or_redirect("Nova saída manual")
        if redirect_response is not None:
            return redirect_response

        fornecedores = build_fornecedores_agro_query(current_user).all()
        bancos = build_bancos_agro_query(current_user).all()
        errors = {}
        hoje = datetime.now().date()

        if request.method == "POST":
            form = _normalize_financeiro_agro_saida_form(request.form)
            payload = _validate_financeiro_agro_saida_form(form)
            errors = payload["errors"]
            quantidade_parcelas = payload["quantidade_parcelas"]
            vencimentos = _build_agro_installment_schedule(payload["data_vencimento"], quantidade_parcelas, errors)
            if quantidade_parcelas == 1 and not can_user_write_agro_finance_competencia(current_user, payload["competencia"].year, payload["competencia"].month):
                _add_agro_finance_lock_error(
                    errors,
                    "data_vencimento",
                    payload["competencia"].year,
                    payload["competencia"].month,
                )
            elif quantidade_parcelas > 1:
                _allowed_due_dates, blocked_due_dates = _check_agro_installment_dates_permissions(
                    current_user,
                    vencimentos,
                    field_name="data_vencimento",
                )
                if blocked_due_dates:
                    first_blocked = blocked_due_dates[0]
                    _add_agro_finance_lock_error(errors, "data_vencimento", first_blocked.year, first_blocked.month)

            allowed_retroactive_dates, blocked_retroactive_dates = _split_agro_retroactive_dates_by_permission(
                current_user,
                {
                    "data_lancamento": payload["data_lancamento"],
                    "data_emissao": payload["data_emissao"],
                    "data_vencimento": payload["data_vencimento"] if quantidade_parcelas == 1 else None,
                    "data_pagamento": payload["data_pagamento"] if quantidade_parcelas == 1 else None,
                }
            )
            _add_agro_retroactive_blocked_errors(errors, blocked_retroactive_dates)
            allowed_retroactive_due_dates = []
            if quantidade_parcelas > 1:
                allowed_retroactive_due_dates, _blocked_due_dates = _check_agro_installment_dates_permissions(
                    current_user,
                    vencimentos,
                    field_name="data_vencimento",
                )

            if allowed_retroactive_dates and form.get("confirmar_lancamento_retroativo") != "1":
                first_field = next(iter(allowed_retroactive_dates))
                errors.setdefault(first_field, "Confirme o aviso de lançamento retroativo para continuar.")
            elif allowed_retroactive_due_dates and form.get("confirmar_lancamento_retroativo") != "1":
                errors.setdefault("data_vencimento", "Confirme o aviso de lançamento retroativo para continuar.")

            if errors:
                flash("Corrija os campos destacados da saída manual.", "warning")
                return render_template(
                    "agro_financeiro_saida_form.html",
                    **_build_financeiro_agro_saida_form_context(modo="novo", form=form, errors=errors, fornecedores=fornecedores, bancos=bancos),
                )

            _ensure_financeiro_agro_categoria_subcategoria(
                FinanceiroAgroCategoria.TIPO_SAIDA,
                form["categoria"],
                form["subcategoria"],
            )
            valores_parcelas = _split_agro_installment_values(payload["valor"], quantidade_parcelas, payload["modo_parcelamento"])
            tributos_parcelas = impostos_por_parcela(payload["impostos"], quantidade_parcelas, payload["modo_parcelamento"])
            grupo_lancamento = str(uuid.uuid4()) if quantidade_parcelas > 1 else None

            for parcela_numero, (data_vencimento, valor_parcela) in enumerate(zip(vencimentos, valores_parcelas), start=1):
                competencia = payload["data_pagamento"] if quantidade_parcelas == 1 and payload["data_pagamento"] else data_vencimento
                fornecedor = payload["fornecedor"]
                lancamento = FinanceiroAgroSaida(
                    prefeitura_id=_active_agro_prefeitura_id(),
                    fornecedor_agro_id=getattr(fornecedor, "id", None),
                    cliente_agro_id=None,
                    banco_agro_id=getattr(payload["banco"], "id", None),
                    motivo_caixinha=payload["motivo_caixinha"],
                    favorecido=getattr(fornecedor, "nome", None),
                    cep=getattr(fornecedor, "cep", None),
                    logradouro=getattr(fornecedor, "logradouro", None),
                    numero=getattr(fornecedor, "numero", None),
                    complemento=getattr(fornecedor, "complemento", None),
                    bairro=getattr(fornecedor, "bairro", None),
                    cidade=getattr(fornecedor, "cidade", None),
                    uf=getattr(fornecedor, "uf", None),
                    tipo_saida=form["tipo_saida"],
                    categoria=form["categoria"],
                    subcategoria=form["subcategoria"],
                    descricao=form["descricao"],
                    documento_referencia=form["documento_referencia"] or None,
                    detalhamento_imposto=form["detalhamento_imposto"] or None,
                    forma_pagamento=form["forma_pagamento"] or None,
                    status=payload["status"],
                    observacoes=form["observacoes"] or None,
                    competencia_mes=competencia.month,
                    competencia_ano=competencia.year,
                    data_lancamento=payload["data_lancamento"],
                    data_emissao=payload["data_emissao"],
                    data_vencimento=data_vencimento,
                    data_pagamento=payload["data_pagamento"] if quantidade_parcelas == 1 else None,
                    grupo_lancamento=grupo_lancamento,
                    parcela_numero=parcela_numero,
                    parcela_total=quantidade_parcelas,
                    valor=valor_parcela,
                    impostos=tributos_parcelas[parcela_numero - 1],
                )
                db.session.add(lancamento)
            db.session.flush()
            recalculate_bancos_agro([getattr(payload["banco"], "id", None)])
            db.session.commit()

            if quantidade_parcelas > 1:
                flash(f"{quantidade_parcelas} parcelas de saída manual cadastradas com sucesso.", "success")
            else:
                flash("Saída manual cadastrada com sucesso.", "success")
            return redirect(url_for("main.agro_contas_pagar_listar"))

        form = _normalize_financeiro_agro_saida_form({})
        if bancos:
            form["banco_agro_id"] = str(bancos[0].id)
        form["data_lancamento"] = hoje.isoformat()
        form["data_emissao"] = hoje.isoformat()
        form["data_vencimento"] = hoje.isoformat()
        form["quantidade_parcelas"] = "1"
        return render_template(
            "agro_financeiro_saida_form.html",
            **_build_financeiro_agro_saida_form_context(modo="novo", form=form, errors=errors, fornecedores=fornecedores, bancos=bancos),
        )

    @bp.route("/agro/financeiro/saidas/<int:lancamento_id>/editar", methods=["GET", "POST"], endpoint="agro_financeiro_saida_editar")
    @bp.route("/financeiro/saidas/<int:lancamento_id>/editar", methods=["GET", "POST"], endpoint="agro_financeiro_saida_editar")
    @login_required
    def agro_financeiro_saida_editar(lancamento_id):
        _require_agro_finance_edit()
        redirect_response = _enforce_agro_caixa_open_or_redirect("Edição de saída manual")
        if redirect_response is not None:
            return redirect_response

        query = apply_prefeitura_scope(FinanceiroAgroSaida.query, current_user, FinanceiroAgroSaida.prefeitura_id).filter(
            FinanceiroAgroSaida.id == lancamento_id
        )
        if request.method == "POST":
            query = query.with_for_update(of=FinanceiroAgroSaida).populate_existing()
        lancamento = query.first_or_404()
        redirect_response = _enforce_agro_finance_lock_or_redirect(
            lancamento.competencia_ano,
            lancamento.competencia_mes,
            "main.agro_contas_pagar_listar",
        )
        if redirect_response is not None:
            return redirect_response
        fornecedores = build_fornecedores_agro_query(current_user).all()
        bancos = build_bancos_agro_query(current_user).all()
        errors = {}

        if request.method == "POST":
            form = _normalize_financeiro_agro_saida_form(request.form, lancamento.impostos)
            payload = _validate_financeiro_agro_saida_form(form)
            errors = payload["errors"]
            _validar_edicao_baixa_manual(lancamento, payload)
            if not can_user_write_agro_finance_competencia(current_user, payload["competencia"].year, payload["competencia"].month):
                _add_agro_finance_lock_error(
                    errors,
                    "data_vencimento",
                    payload["competencia"].year,
                    payload["competencia"].month,
                )
            _validate_agro_retroactive_edit(
                errors, lancamento,
                {field: payload[field] for field in ("data_lancamento", "data_emissao", "data_vencimento", "data_pagamento")},
                form["confirmar_lancamento_retroativo"],
            )

            if errors:
                flash("Corrija os campos destacados da saída manual.", "warning")
                return render_template(
                    "agro_financeiro_saida_form.html",
                    **_build_financeiro_agro_saida_form_context(modo="editar", form=form, errors=errors, fornecedores=fornecedores, bancos=bancos, lancamento=lancamento),
                )

            _ensure_financeiro_agro_categoria_subcategoria(
                FinanceiroAgroCategoria.TIPO_SAIDA,
                form["categoria"],
                form["subcategoria"],
            )
            banco_ids = {lancamento.banco_agro_id, getattr(payload["banco"], "id", None)}
            fornecedor = payload["fornecedor"]
            lancamento.fornecedor_agro_id = getattr(fornecedor, "id", None)
            lancamento.cliente_agro_id = None
            lancamento.banco_agro_id = getattr(payload["banco"], "id", None)
            lancamento.motivo_caixinha = payload["motivo_caixinha"]
            lancamento.favorecido = getattr(fornecedor, "nome", None)
            lancamento.cep = getattr(fornecedor, "cep", None)
            lancamento.logradouro = getattr(fornecedor, "logradouro", None)
            lancamento.numero = getattr(fornecedor, "numero", None)
            lancamento.complemento = getattr(fornecedor, "complemento", None)
            lancamento.bairro = getattr(fornecedor, "bairro", None)
            lancamento.cidade = getattr(fornecedor, "cidade", None)
            lancamento.uf = getattr(fornecedor, "uf", None)
            lancamento.tipo_saida = form["tipo_saida"]
            lancamento.categoria = form["categoria"]
            lancamento.subcategoria = form["subcategoria"]
            lancamento.descricao = form["descricao"]
            lancamento.documento_referencia = form["documento_referencia"] or None
            lancamento.detalhamento_imposto = form["detalhamento_imposto"] or None
            lancamento.forma_pagamento = form["forma_pagamento"] or None
            lancamento.status = payload["status"]
            lancamento.observacoes = form["observacoes"] or None
            lancamento.competencia_mes = payload["competencia"].month
            lancamento.competencia_ano = payload["competencia"].year
            lancamento.data_lancamento = payload["data_lancamento"]
            lancamento.data_emissao = payload["data_emissao"]
            lancamento.data_vencimento = payload["data_vencimento"]
            lancamento.data_pagamento = payload["data_pagamento"]
            lancamento.valor = payload["valor"]
            lancamento.impostos = payload["impostos"]
            if payload["status"] not in {"PAGO", "RECEBIDO"}:
                lancamento.desconto = lancamento.juros = lancamento.multa = Decimal("0")
            db.session.flush()
            recalculate_bancos_agro(banco_ids)
            db.session.commit()

            flash("Saída manual atualizada com sucesso.", "success")
            return redirect(url_for("main.agro_contas_pagar_listar"))

        form = {
            "fornecedor_agro_id": str(lancamento.fornecedor_agro_id or ""),
            "banco_agro_id": "caixinha" if lancamento.motivo_caixinha is not None else str(lancamento.banco_agro_id or ""),
            "motivo_caixinha": lancamento.motivo_caixinha or "",
            "tipo_saida": lancamento.tipo_saida or FinanceiroAgroSaida.TIPO_DESPESA,
            "categoria": lancamento.categoria or "",
            "subcategoria": lancamento.subcategoria or "",
            "descricao": lancamento.descricao or "",
            "documento_referencia": lancamento.documento_referencia or "",
            "detalhamento_imposto": lancamento.detalhamento_imposto or "",
            "forma_pagamento": lancamento.forma_pagamento or "",
            "data_lancamento": lancamento.data_lancamento.isoformat() if lancamento.data_lancamento else "",
            "data_emissao": lancamento.data_emissao.isoformat() if lancamento.data_emissao else "",
            "data_vencimento": lancamento.data_vencimento.isoformat() if lancamento.data_vencimento else "",
            "data_pagamento": lancamento.data_pagamento.isoformat() if lancamento.data_pagamento else "",
            "valor": format_currency_br(lancamento.valor),
            "impostos": impostos_para_formulario(lancamento.impostos),
            "quantidade_parcelas": str(lancamento.parcela_total or 1),
            "status": _resolve_financeiro_agro_saida_status(lancamento.status, lancamento.data_vencimento, lancamento.data_pagamento),
            "observacoes": lancamento.observacoes or "",
        }
        return render_template(
            "agro_financeiro_saida_form.html",
            **_build_financeiro_agro_saida_form_context(modo="editar", form=form, errors=errors, fornecedores=fornecedores, bancos=bancos, lancamento=lancamento),
        )

    @bp.route("/agro/financeiro/saidas/<int:lancamento_id>/deletar", methods=["POST"], endpoint="agro_financeiro_saida_deletar")
    @bp.route("/financeiro/saidas/<int:lancamento_id>/deletar", methods=["POST"], endpoint="agro_financeiro_saida_deletar")
    @login_required
    def agro_financeiro_saida_deletar(lancamento_id):
        _require_agro_finance_edit()
        redirect_response = _enforce_agro_caixa_open_or_redirect("Exclusão de saída manual")
        if redirect_response is not None:
            return redirect_response

        lancamento = apply_prefeitura_scope(FinanceiroAgroSaida.query, current_user, FinanceiroAgroSaida.prefeitura_id).filter(
            FinanceiroAgroSaida.id == lancamento_id
        ).first_or_404()
        redirect_response = _enforce_agro_finance_lock_or_redirect(
            lancamento.competencia_ano,
            lancamento.competencia_mes,
            "main.agro_contas_pagar_listar",
        )
        if redirect_response is not None:
            return redirect_response
        banco_id = lancamento.banco_agro_id
        grupo_lancamento = lancamento.grupo_lancamento
        db.session.delete(lancamento)
        db.session.flush()
        _rebalance_agro_installment_group(FinanceiroAgroSaida, grupo_lancamento)
        recalculate_bancos_agro([banco_id])
        db.session.commit()
        flash("Saída manual removida com sucesso.", "success")
        return _redirect_back_to_agro("main.agro_contas_pagar_listar")

    @bp.route("/agro/caixa", methods=["GET"], endpoint="agro_caixa_diario")
    @bp.route("/financeiro/caixa", methods=["GET"], endpoint="agro_caixa_diario")
    @login_required
    def agro_caixa_diario():
        _require_agro_access()

        data_caixa = _resolve_agro_caixa_date_from_request()
        report = build_agro_caixa_diario_report(current_user, data_caixa=data_caixa)

        return render_template(
            "agro_caixa_diario.html",
            report=report,
            data_caixa_iso=data_caixa.isoformat(),
            can_adjust_balance=_can_adjust_agro_caixa_balance(),
            ajustes_saldo=(FinanceiroAgroCaixaAjuste.query.filter_by(caixa_id=report["caixa"].id)
                           .order_by(FinanceiroAgroCaixaAjuste.id.desc()).all() if report["caixa"] else []),
            is_editable=can_edit_agro_finance_panel(current_user),
        )

    @bp.route("/agro/caixa/abrir", methods=["POST"], endpoint="agro_caixa_abrir")
    @bp.route("/financeiro/caixa/abrir", methods=["POST"], endpoint="agro_caixa_abrir")
    @login_required
    def agro_caixa_abrir():
        _require_agro_finance_edit()

        data_caixa = _resolve_agro_caixa_date_from_request()
        report = build_agro_caixa_diario_report(current_user, data_caixa=data_caixa)
        caixa = report["caixa"]

        if caixa is not None and caixa.status == FinanceiroAgroCaixaDiario.STATUS_ABERTO:
            flash("Este caixa diário já está aberto.", "info")
            return redirect(url_for("main.agro_caixa_diario", data_caixa=data_caixa.isoformat()))

        reabertura = caixa is not None
        saldo_digitado = parse_currency_br(request.form.get("saldo_abertura"))
        saldo_sugerido = report["saldo_sugerido_abertura"]
        if reabertura:
            # Reutiliza o saldo inicial: os movimentos do dia ja entram no total.
            saldo_abertura = caixa.saldo_abertura_decimal
        elif report["possui_fechamento_anterior"]:
            saldo_abertura = saldo_sugerido
            if saldo_digitado is not None and saldo_digitado != saldo_sugerido:
                flash("O saldo de abertura corresponde ao fechamento do dia anterior.", "info")
        else:
            saldo_abertura = saldo_digitado if saldo_digitado is not None else saldo_sugerido

        if caixa is None:
            caixa = FinanceiroAgroCaixaDiario(
                prefeitura_id=_active_agro_prefeitura_id(),
                data_caixa=data_caixa,
            )
            db.session.add(caixa)

        caixa.status = FinanceiroAgroCaixaDiario.STATUS_ABERTO
        if not reabertura:
            caixa.saldo_anterior = report["saldo_anterior"]
        caixa.saldo_abertura = saldo_abertura
        caixa.total_entradas = report["total_entradas"]
        caixa.total_saidas = report["total_saidas"]
        caixa.saldo_fechamento = saldo_abertura + report["total_entradas"] - report["total_saidas"]
        caixa.aberto_por_nome = _current_user_display_name()
        caixa.observacoes_abertura = (request.form.get("observacoes_abertura") or "").strip() or None
        caixa.aberto_em = datetime.now()
        caixa.fechado_em = None
        caixa.fechado_por_nome = None
        caixa.observacoes_fechamento = None

        db.session.commit()
        flash("Caixa diário reaberto com sucesso." if reabertura else "Caixa diário aberto com sucesso.", "success")
        return redirect(url_for("main.agro_caixa_diario", data_caixa=data_caixa.isoformat()))

    @bp.route("/agro/caixa/<int:caixa_id>/ajustar-saldo", methods=["POST"], endpoint="agro_caixa_ajustar_saldo")
    @bp.route("/financeiro/caixa/<int:caixa_id>/ajustar-saldo", methods=["POST"], endpoint="agro_caixa_ajustar_saldo")
    @login_required
    def agro_caixa_ajustar_saldo(caixa_id):
        # Exige tanto administração financeira quanto operação do caixa.
        if not _can_adjust_agro_caixa_balance():
            abort(403)
        caixa = (build_financeiro_agro_caixa_diario_query(current_user)
                 .filter(FinanceiroAgroCaixaDiario.id == caixa_id)
                 .with_for_update(of=FinanceiroAgroCaixaDiario).first_or_404())
        destino = url_for("main.agro_caixa_diario", data_caixa=caixa.data_caixa.isoformat())
        motivo = (request.form.get("motivo") or "").strip()
        texto = (request.form.get("saldo_abertura") or "").strip()
        # Formato brasileiro explícito: evita interpretar 10.50 como 1050.
        if not re.fullmatch(r"(?:R\$\s*)?-?(?:\d+|\d{1,3}(?:\.\d{3})+)(?:,\d{1,2})?", texto):
            flash("Informe um saldo válido, por exemplo: 1.280,00.", "warning")
            return redirect(destino)
        novo = parse_currency_br(texto)
        if abs(novo) > LIMITE_MONETARIO or not motivo or len(motivo) > 1000:
            flash("Informe um saldo dentro do limite e um motivo com até 1.000 caracteres.", "warning")
            return redirect(destino)
        # Impede que uma tela antiga sobrescreva um ajuste feito por outra pessoa.
        if request.form.get("saldo_original") != str(caixa.saldo_abertura_decimal):
            flash("O saldo foi atualizado. Confira o valor atual e tente novamente.", "warning")
            return redirect(destino)
        if novo == caixa.saldo_abertura_decimal:
            flash("O saldo informado já é o saldo atual. Nenhum ajuste foi realizado.", "info")
            return redirect(destino)
        report = build_agro_caixa_diario_report(current_user, data_caixa=caixa.data_caixa)
        fechamento = novo + report["total_entradas"] - report["total_saidas"]
        if abs(fechamento) > LIMITE_MONETARIO:
            flash("O fechamento calculado ultrapassa o limite permitido. Confira o saldo informado.", "warning")
            return redirect(destino)
        db.session.add(FinanceiroAgroCaixaAjuste(
            caixa_id=caixa.id, saldo_anterior=caixa.saldo_abertura_decimal,
            saldo_novo=novo, motivo=motivo, usuario_id=current_user.id,
            usuario_nome=_current_user_display_name()[:120],
        ))
        caixa.saldo_abertura = novo
        caixa.total_entradas = report["total_entradas"]
        caixa.total_saidas = report["total_saidas"]
        caixa.saldo_fechamento = fechamento
        db.session.commit()
        flash("Saldo inicial ajustado e histórico registrado. Os demais dias não foram alterados.", "success")
        return redirect(destino)

    @bp.route("/agro/caixa/fechar", methods=["POST"], endpoint="agro_caixa_fechar")
    @bp.route("/financeiro/caixa/fechar", methods=["POST"], endpoint="agro_caixa_fechar")
    @login_required
    def agro_caixa_fechar():
        _require_agro_finance_edit()

        data_caixa = _resolve_agro_caixa_date_from_request()
        report = build_agro_caixa_diario_report(current_user, data_caixa=data_caixa)
        caixa = report["caixa"]

        if caixa is None:
            flash("Abra o caixa do dia antes de realizar o fechamento.", "warning")
            return redirect(url_for("main.agro_caixa_diario", data_caixa=data_caixa.isoformat()))

        if caixa.status == FinanceiroAgroCaixaDiario.STATUS_FECHADO:
            flash("Este caixa diário já está fechado.", "info")
            return redirect(url_for("main.agro_caixa_diario", data_caixa=data_caixa.isoformat()))

        caixa.saldo_anterior = report["saldo_anterior"]
        caixa.total_entradas = report["total_entradas"]
        caixa.total_saidas = report["total_saidas"]
        caixa.saldo_fechamento = report["saldo_fechamento_calculado"]
        caixa.status = FinanceiroAgroCaixaDiario.STATUS_FECHADO
        caixa.fechado_por_nome = _current_user_display_name()
        caixa.observacoes_fechamento = (request.form.get("observacoes_fechamento") or "").strip() or None
        caixa.fechado_em = datetime.now()

        db.session.commit()
        flash("Caixa diário fechado com sucesso.", "success")
        return redirect(url_for("main.agro_caixa_diario", data_caixa=data_caixa.isoformat()))

    @bp.route("/agro/contratos/template", methods=["GET"], endpoint="agro_contratos_template")
    @login_required
    def agro_contratos_template():
        _require_agro_admin()

        q = (request.args.get("q") or "").strip()
        equipe_id = request.args.get("equipe_id", type=int)
        contratos = build_contratos_agro_aprovados_query(current_user, q=q, equipe_id=equipe_id).all()
        equipes_ativas = _build_agro_equipes_ativas()

        return render_template(
            "agro_contratos_template.html",
            contratos=contratos,
            equipes_ativas=equipes_ativas,
            filters={"q": q, "equipe_id": equipe_id, "total": len(contratos)},
            status_options=AGRO_CONTRATO_STATUS_OPTIONS,
            can_edit_payment_receipts=can_edit_agro_panel(current_user) or can_edit_agro_finance_panel(current_user),
            areas_os={contrato.id: _build_agro_os_area_summary(contrato) for contrato in contratos},
            can_enviar_os=_can_enviar_agro_os(),
        )

    @bp.route("/agro/contratos/<int:contrato_id>/template", methods=["POST"], endpoint="agro_contrato_template_salvar")
    @login_required
    def agro_contrato_template_salvar(contrato_id):
        _require_agro_admin()

        contrato = _get_contrato_agro_or_404(contrato_id)
        equipes_ativas = _build_agro_equipes_ativas()
        form = _normalize_contrato_template_form(request.form)
        errors, equipe_id, _equipe = _validate_contrato_template_form(form, equipes_ativas)

        if errors:
            for message in errors.values():
                flash(message, "warning")
            return _redirect_back_to_agro("main.agro_contratos_template")

        contrato.status = form["status"]
        contrato.equipe_agro_id = equipe_id
        db.session.commit()

        flash("Template operacional do contrato atualizado com sucesso.", "success")
        return _redirect_back_to_agro("main.agro_contratos_template")

    @bp.route("/agro/contratos/<int:contrato_id>/deletar", methods=["POST"], endpoint="agro_contrato_deletar")
    @login_required
    def agro_contrato_deletar(contrato_id):
        _require_agro_admin()
        contrato = _get_contrato_agro_or_404(contrato_id)
        if contrato.ordens_servico:
            flash("Este contrato possui OS Agro vinculada(s). Exclua primeiro as OS para remover o contrato.", "warning")
            return _redirect_back_to_agro("main.agro_contratos_template")

        remove_contrato_payment_receipt(contrato, commit=False)
        db.session.delete(contrato)
        db.session.commit()
        flash("Contrato agro removido com sucesso.", "success")
        return _redirect_back_to_agro("main.agro_contratos_template")

    @bp.route("/financeiro/contratos/<int:contrato_id>/comprovante-pagamento", methods=["POST"], defaults={"_financeiro": True}, endpoint="agro_contrato_comprovante_pagamento_upload")
    @bp.route("/agro/contratos/<int:contrato_id>/comprovante-pagamento", methods=["POST"], defaults={"_financeiro": False}, endpoint="agro_contrato_comprovante_pagamento_upload")
    @login_required
    def agro_contrato_comprovante_pagamento_upload(contrato_id):
        _require_agro_payment_receipt_edit()
        contrato = _get_contrato_agro_or_404(contrato_id)
        uploaded_file = request.files.get("comprovante_pagamento")
        destino = ("main.agro_contratos_comprovantes" if g.get("financeiro_empresa")
                   else "main.agro_contratos_template")

        try:
            saved_name = save_contrato_payment_receipt(contrato, uploaded_file)
        except ValueError as exc:
            flash(str(exc), "warning")
            return _redirect_back_to_agro(destino)

        if not saved_name:
            flash("Selecione um comprovante de pagamento em PDF, JPG, JPEG ou JFIF.", "warning")
            return _redirect_back_to_agro(destino)

        db.session.commit()
        flash("Comprovante de pagamento enviado com sucesso.", "success")
        return _redirect_back_to_agro(destino)

    @bp.route("/financeiro/contratos/<int:contrato_id>/comprovante-pagamento", methods=["GET"], defaults={"_financeiro": True}, endpoint="agro_contrato_comprovante_pagamento")
    @bp.route("/agro/contratos/<int:contrato_id>/comprovante-pagamento", methods=["GET"], defaults={"_financeiro": False}, endpoint="agro_contrato_comprovante_pagamento")
    @login_required
    def agro_contrato_comprovante_pagamento(contrato_id):
        _require_agro_access()
        contrato = _get_contrato_agro_or_404(contrato_id)
        try:
            upload_folder, rel, download_name = resolve_contrato_payment_receipt(contrato)
        except FileNotFoundError:
            abort(404)
        if upload_folder is None:
            try:
                return stream_skybox_file(rel, request.headers.get("Range"), as_attachment=False)
            except SkyboxError:
                current_app.logger.exception("Erro ao servir comprovante do contrato Agro pelo Skybox.")
                abort(404)
        return send_from_directory(upload_folder, rel, as_attachment=False, download_name=download_name)

    @bp.route("/financeiro/contratos/<int:contrato_id>/comprovante-pagamento/remover", methods=["POST"], defaults={"_financeiro": True}, endpoint="agro_contrato_comprovante_pagamento_remover")
    @bp.route("/agro/contratos/<int:contrato_id>/comprovante-pagamento/remover", methods=["POST"], defaults={"_financeiro": False}, endpoint="agro_contrato_comprovante_pagamento_remover")
    @login_required
    def agro_contrato_comprovante_pagamento_remover(contrato_id):
        _require_agro_payment_receipt_edit()
        contrato = _get_contrato_agro_or_404(contrato_id)
        destino = ("main.agro_contratos_comprovantes" if g.get("financeiro_empresa")
                   else "main.agro_contratos_template")
        if not contrato.comprovante_pagamento_path:
            flash("Este contrato ainda não possui comprovante de pagamento.", "info")
            return _redirect_back_to_agro(destino)

        remove_contrato_payment_receipt(contrato, commit=True)
        flash("Comprovante de pagamento removido com sucesso.", "success")
        return _redirect_back_to_agro(destino)

    @bp.route("/financeiro/orcamentos/<int:orcamento_id>/anexo", defaults={"_financeiro": True}, endpoint="agro_orcamento_anexo")
    @bp.route("/agro/orcamentos/<int:orcamento_id>/anexo", defaults={"_financeiro": False}, endpoint="agro_orcamento_anexo")
    @login_required
    def agro_orcamento_anexo(orcamento_id):
        _require_agro_access()
        orcamento = _get_orcamento_agro_or_404(orcamento_id)
        try:
            upload_folder, rel, download_name = resolve_orcamento_attachment(orcamento)
        except FileNotFoundError:
            abort(404)
        return send_from_directory(upload_folder, rel, as_attachment=False, download_name=download_name)

    @bp.route("/financeiro/orcamentos/<int:orcamento_id>/pdf", defaults={"_financeiro": True}, endpoint="agro_orcamento_pdf")
    @bp.route("/agro/orcamentos/<int:orcamento_id>/pdf", defaults={"_financeiro": False}, endpoint="agro_orcamento_pdf")
    @login_required
    def agro_orcamento_pdf(orcamento_id):
        _require_agro_access()
        orcamento = _get_orcamento_agro_or_404(orcamento_id)
        pdf = build_orcamento_agro_pdf(orcamento)
        if orcamento.anexo_path:
            try:
                upload_folder, rel, _download_name = resolve_orcamento_attachment(orcamento)
                attachment_absolute_path = os.path.join(upload_folder, rel.replace("/", os.sep))
                pdf = merge_orcamento_agro_with_attachment(pdf, attachment_absolute_path)
            except FileNotFoundError:
                pass
        filename = f"orcamento_agro_{orcamento.id}.pdf"
        return send_file(pdf, mimetype="application/pdf", as_attachment=False, download_name=filename)

    @bp.route("/financeiro/orcamentos/<int:orcamento_id>/contrato/pdf", defaults={"_financeiro": True}, endpoint="agro_contrato_pdf")
    @bp.route("/agro/orcamentos/<int:orcamento_id>/contrato/pdf", defaults={"_financeiro": False}, endpoint="agro_contrato_pdf")
    @login_required
    def agro_contrato_pdf(orcamento_id):
        _require_agro_access()
        orcamento = _get_orcamento_agro_or_404(orcamento_id)
        contrato = orcamento.contrato or _build_contrato_agro_draft(orcamento)
        pdf = build_contrato_agro_pdf(contrato)
        filename = f"contrato_agro_{orcamento.id}.pdf"
        return send_file(pdf, mimetype="application/pdf", as_attachment=False, download_name=filename)

    @bp.route("/agro/os/<int:os_id>/relatorio/pdf", methods=["GET"], endpoint="agro_os_relatorio_pdf")
    @login_required
    def agro_os_relatorio_pdf(os_id):
        _require_agro_edit()
        ordem_servico = _get_os_agro_or_404(os_id)

        if ordem_servico.status != OrdemServicoAgro.STATUS_CONCLUIDA:
            flash("O relatorio da OS Agro so pode ser gerado quando a OS estiver concluida.", "warning")
            return redirect(url_for("main.agro_os_listar"))

        pdf = build_ordem_servico_agro_pdf(ordem_servico)
        filename = f"os_agro_{ordem_servico.identificador_os or ordem_servico.id}_relatorio.pdf"
        return send_file(pdf, mimetype="application/pdf", as_attachment=True, download_name=filename)

    @bp.route("/agro/os/<int:os_id>/deletar", methods=["POST"], endpoint="agro_os_deletar")
    @login_required
    def agro_os_deletar(os_id):
        _require_agro_admin()
        ordem_servico = _get_os_agro_or_404(os_id)
        _remove_os_agro_attachments(ordem_servico)
        db.session.delete(ordem_servico)
        db.session.commit()
        flash("OS Agro removida com sucesso.", "success")
        return redirect(url_for("main.agro_os_listar"))

    @bp.route("/agro/os", methods=["GET"], endpoint="agro_os_listar")
    @login_required
    def agro_os_listar():
        _require_agro_access()

        q = (request.args.get("q") or "").strip()
        status = (request.args.get("status") or "").strip().upper()
        equipe_id = request.args.get("equipe_id", type=int)

        ordens_servico = build_ordens_servico_agro_query(
            current_user,
            q=q,
            status=status if status in AGRO_OS_STATUS_OPTIONS else "",
            equipe_id=equipe_id,
        ).options(joinedload(OrdemServicoAgro.contrato).selectinload(ContratoAgro.ordens_servico)).all()
        contratos = {ordem.contrato_agro_id: ordem.contrato for ordem in ordens_servico}

        return render_template(
            "agro_os_listar.html",
            ordens_servico=ordens_servico,
            equipes_ativas=_build_agro_equipes_ativas(),
            status_options=AGRO_OS_STATUS_OPTIONS,
            filters={"q": q, "status": status, "equipe_id": equipe_id, "total": len(ordens_servico)},
            is_editable=can_edit_agro_panel(current_user),
            is_admin_agro=is_admin_global_user(current_user) and can_access_agro_panel(current_user),
            areas_os={contrato_id: _build_agro_os_area_summary(contrato) for contrato_id, contrato in contratos.items()},
            can_enviar_os=_can_enviar_agro_os(),
        )

    @bp.route("/agro/logs-voo", methods=["GET"], endpoint="agro_logs_voo")
    @login_required
    def agro_logs_voo():
        if not route_access(current_user, can_access_agro_flight_logs(current_user)):
            abort(403)

        try:
            context = build_agro_flight_logs_context(request.args)
            return render_template(
                "agro_logs_voo.html",
                can_import=can_import_agro_flight_logs(current_user),
                google_maps_key=(
                    current_app.config.get("Maps_KEY_FRONT")
                    or current_app.config.get("KEY_API_GOOGLE_MAPS")
                    or ""
                ),
                **context,
            )
        except Exception:
            db.session.rollback()
            current_app.logger.exception("Erro ao montar logs de voo Agro.")
            return render_template(
                "erro.html",
                codigo=500,
                titulo="Erro nos logs de voo Agro",
                mensagem="Nao foi possivel carregar os logs de voo do Agro.",
            ), 500

    @bp.route("/agro/logs-voo/exportar", methods=["GET"], endpoint="agro_logs_voo_exportar")
    @login_required
    def agro_logs_voo_exportar():
        if not route_access(current_user, can_access_agro_flight_logs(current_user)):
            abort(403)

        output, nome = build_agro_logs_excel_export(request.args)
        return send_file(
            output,
            download_name=nome,
            as_attachment=True,
            mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

    @bp.route("/agro/logs-voo/importar-excel", methods=["POST"], endpoint="agro_logs_voo_importar_excel")
    @login_required
    def agro_logs_voo_importar_excel():
        if not route_access(current_user, can_import_agro_flight_logs(current_user)):
            abort(403)

        try:
            import_batch = import_agro_log_excel(request.files.get("arquivo"), current_user)
            flash(
                (
                    "Importacao concluida: "
                    f"{import_batch.total_rows} linhas lidas, "
                    f"{import_batch.imported_rows} novas e "
                    f"{import_batch.skipped_rows} repetidas."
                ),
                "success",
            )
        except ValueError as exc:
            flash(str(exc), "warning")
        except Exception:
            db.session.rollback()
            current_app.logger.exception("Erro ao importar Excel de logs Agro.")
            flash("Erro interno ao importar o Excel de logs de voo.", "danger")

        return redirect(url_for("main.agro_logs_voo"))

    @bp.route("/agro/logs-voo/importar-kml", methods=["POST"], endpoint="agro_logs_voo_importar_kml")
    @login_required
    def agro_logs_voo_importar_kml():
        if not route_access(current_user, can_import_agro_flight_logs(current_user)):
            abort(403)

        try:
            result = import_agro_kml_files(request.files.getlist("arquivos"), current_user)
            flash(
                (
                    "Importacao de KML concluida: "
                    f"{result['imported']} novas, "
                    f"{result['linked']} vinculadas a voos, "
                    f"{result['os_linked']} vinculadas automaticamente a OS Agro, "
                    f"{result['existing_linked']} ja existentes vinculadas agora, "
                    f"{result['unlinked']} sem voo correspondente e "
                    f"{result['skipped']} ignoradas."
                ),
                "success",
            )
        except ValueError as exc:
            flash(str(exc), "warning")
        except Exception:
            db.session.rollback()
            current_app.logger.exception("Erro ao importar KML Agro.")
            flash("Erro interno ao importar os arquivos KML.", "danger")

        return redirect(url_for("main.agro_logs_voo", _anchor="rotas-kml"))

    @bp.route("/agro/logs-voo/rota/<int:route_id>/vincular-os", methods=["POST"], endpoint="agro_logs_voo_vincular_os")
    @login_required
    def agro_logs_voo_vincular_os(route_id):
        if not route_access(current_user, can_import_agro_flight_logs(current_user)):
            abort(403)

        try:
            ordem = link_agro_kml_route_to_os(route_id, request.form.get("os_ref"))
            flash(f"Rota KML vinculada a {ordem.identificador_os}.", "success")
        except ValueError as exc:
            db.session.rollback()
            flash(str(exc), "warning")
        except Exception:
            db.session.rollback()
            current_app.logger.exception("Erro ao vincular KML %s a OS Agro.", route_id)
            flash("Erro interno ao vincular a rota KML a OS Agro.", "danger")

        return redirect(url_for("main.agro_logs_voo", _anchor="rotas-kml"))

    @bp.route("/agro/logs-voo/rota/<int:route_id>/desvincular-os", methods=["POST"], endpoint="agro_logs_voo_desvincular_os")
    @login_required
    def agro_logs_voo_desvincular_os(route_id):
        if not route_access(current_user, can_import_agro_flight_logs(current_user)):
            abort(403)

        count = unlink_agro_kml_route_from_os(route_id)
        flash(f"Vinculo removido de {count} OS Agro.", "success")
        return redirect(url_for("main.agro_logs_voo", _anchor="rotas-kml"))

    @bp.route("/api/agro/kml-route/<int:route_id>", methods=["GET"], endpoint="api_agro_kml_route")
    @login_required
    def api_agro_kml_route(route_id):
        if not can_access_agro_kml_route(current_user, route_id):
            return jsonify({"ok": False, "message": "Acesso restrito."}), 403
        return jsonify({"ok": True, "route": get_agro_route_payload(route_id)}), 200

    @bp.route("/agro/logs-voo/rota/<int:route_id>/kml", methods=["GET"], endpoint="agro_logs_voo_baixar_kml")
    @login_required
    def agro_logs_voo_baixar_kml(route_id):
        if not can_access_agro_kml_route(current_user, route_id):
            abort(403)

        from app.models import AgroFlightKmlRoute
        from app.shared.uploads import get_upload_folder

        route = AgroFlightKmlRoute.query.get_or_404(route_id)
        absolute_path = os.path.join(get_upload_folder(), route.stored_path)
        if not os.path.exists(absolute_path):
            flash("Arquivo KML nao encontrado no servidor.", "warning")
            return redirect(url_for("main.agro_logs_voo"))

        return send_file(
            absolute_path,
            as_attachment=True,
            download_name=route.original_filename,
            mimetype="application/vnd.google-earth.kml+xml",
        )

    @bp.route("/agro/contratos/<int:contrato_id>/os/enviar", methods=["GET", "POST"], endpoint="agro_os_enviar")
    @login_required
    def agro_os_enviar(contrato_id):
        if not _can_enviar_agro_os(request.method):
            abort(403)
        contrato = _get_contrato_agro_or_404(contrato_id, bloquear=request.method == "POST")
        area_os = _build_agro_os_area_summary(contrato)
        lista_url = url_for("main.agro_os_listar", q=f"#{contrato.id}")
        identificador = _build_os_agro_identificador()
        data_informada = ""
        erro_data = None

        if request.method == "POST":
            identificador = request.form.get("identificador_os", "")
            if not re.fullmatch(r"AGRO-[0-9]{14}-[A-F0-9]{24}", identificador):
                abort(400)
            if any(ordem.identificador_os == identificador for ordem in contrato.ordens_servico):
                return redirect(lista_url)

        if not area_os["pode_enviar"]:
            flash("Aprove o contrato e defina uma equipe ativa para enviar uma OS.", "warning")
            return redirect(lista_url)

        if request.method == "POST":
            data_informada = request.form.get("data_aplicacao", "")
            data_aplicacao = _parse_iso_date(data_informada)
            if data_aplicacao is None:
                erro_data = "Informe a data prevista da aplicação."
            else:
                form = _build_os_agro_defaults(contrato)
                form["identificador_os"] = identificador
                ordem_servico = OrdemServicoAgro()
                _apply_ordem_servico_agro_form(
                    ordem_servico,
                    contrato,
                    form,
                    data_aplicacao=data_aplicacao,
                    equipe_id=contrato.equipe_agro_id,
                    drone_pulverizacao_id=None,
                    drone_pulverizacao=None,
                    drone_mapeamento_id=None,
                    drone_mapeamento=None,
                    numeric_fields=dict.fromkeys(AGRO_OS_NUMERIC_FIELDS),
                )
                db.session.add(ordem_servico)
                try:
                    db.session.commit()
                except IntegrityError:
                    db.session.rollback()
                    contrato = _get_contrato_agro_or_404(contrato_id)
                    if any(ordem.identificador_os == identificador for ordem in contrato.ordens_servico):
                        return redirect(lista_url)
                    raise
                flash("Nova OS disponível para os pilotos da equipe no painel Agro.", "success")
                return redirect(lista_url)

        return render_template(
            "agro_os_enviar.html",
            contrato=contrato,
            area_os=area_os,
            identificador=identificador,
            data_informada=data_informada,
            erro_data=erro_data,
            lista_url=lista_url,
        )

    @bp.route("/agro/contratos/<int:contrato_id>/os/cadastrar", methods=["GET", "POST"], endpoint="agro_os_nova")
    @login_required
    def agro_os_nova(contrato_id):
        if getattr(current_user, "tipo_usuario", None) != "piloto_agro":
            _require_agro_access()
            return redirect(url_for("main.agro_os_enviar", contrato_id=contrato_id))

        piloto_logado = _get_logged_piloto_agro()
        if piloto_logado is None:
            flash("Seu usuario nao esta vinculado a um piloto agro.", "danger")
            return redirect(url_for("auth.logout"))

        contrato = _get_contrato_agro_for_piloto_or_404(
            contrato_id, piloto_logado, bloquear=request.method == "POST",
        )
        if contrato.ordens_servico:
            flash("O contrato já tem OS cadastrada. Consulte as ordens da sua equipe.", "info")
            return redirect(url_for("main.agro_piloto_os_listar", q=f"#{contrato.id}"))

        equipes, pilotos, equipamentos = _build_os_agro_form_options(piloto_logado=piloto_logado)

        errors = {}
        form = _normalize_os_agro_form(request.form if request.method == "POST" else _build_os_agro_defaults(contrato))
        form["equipe_agro_id"] = str(contrato.equipe_agro_id)

        if request.method == "POST":
            if form["status"] == OrdemServicoAgro.STATUS_CONCLUIDA:
                require_permission(current_user, "agro.os.concluir")
            (
                errors,
                data_aplicacao,
                equipe_id,
                _equipe,
                drone_pulverizacao_id,
                drone_pulverizacao,
                drone_mapeamento_id,
                drone_mapeamento,
                numeric_fields,
            ) = _validate_os_agro_form(form, equipes, equipamentos)

            if equipe_id and contrato.equipe_agro_id and equipe_id != contrato.equipe_agro_id:
                errors["equipe_agro_id"] = "A equipe da OS precisa seguir a equipe definida no contrato aprovado."

            if errors:
                flash("Corrija os campos destacados da OS Agro.", "warning")
                return render_template(
                    "agro_os_form.html",
                    **_build_os_agro_form_context(
                        modo="novo",
                        contrato=contrato,
                        form=form,
                        errors=errors,
                        equipes=equipes,
                        pilotos=pilotos,
                        equipamentos=equipamentos,
                        pilot_form_mode=True,
                        piloto_logado=piloto_logado,
                    ),
                )

            ordem_servico = OrdemServicoAgro()
            _apply_ordem_servico_agro_form(
                ordem_servico,
                contrato,
                form,
                data_aplicacao=data_aplicacao,
                equipe_id=equipe_id,
                drone_pulverizacao_id=drone_pulverizacao_id,
                drone_pulverizacao=drone_pulverizacao,
                drone_mapeamento_id=drone_mapeamento_id,
                drone_mapeamento=drone_mapeamento,
                numeric_fields=numeric_fields,
                piloto=piloto_logado,
            )
            db.session.add(ordem_servico)
            db.session.flush()

            uploaded_report = request.files.get("relatorio_pdf")
            if uploaded_report and uploaded_report.filename:
                try:
                    _save_os_agro_attachment(ordem_servico, uploaded_report)
                except ValueError as exc:
                    db.session.rollback()
                    flash(str(exc), "warning")
                    return render_template(
                        "agro_os_form.html",
                        **_build_os_agro_form_context(
                            modo="novo",
                            contrato=contrato,
                            form=form,
                            errors=errors,
                            equipes=equipes,
                            pilotos=pilotos,
                            equipamentos=equipamentos,
                            pilot_form_mode=True,
                            piloto_logado=piloto_logado,
                        ),
                    )

            db.session.commit()
            flash("OS Agro criada com sucesso.", "success")
            return redirect(url_for("main.agro_piloto_os_listar"))

        return render_template(
            "agro_os_form.html",
            **_build_os_agro_form_context(
                modo="novo",
                contrato=contrato,
                form=form,
                errors=errors,
                equipes=equipes,
                pilotos=pilotos,
                equipamentos=equipamentos,
                pilot_form_mode=True,
                piloto_logado=piloto_logado,
            ),
        )

    @bp.route("/agro/os/<int:os_id>/editar", methods=["GET", "POST"], endpoint="agro_os_editar")
    @login_required
    def agro_os_editar(os_id):
        pilot_form_mode = getattr(current_user, "tipo_usuario", None) == "piloto_agro"
        piloto_logado = None
        if pilot_form_mode:
            piloto_logado = _get_logged_piloto_agro()
            if piloto_logado is None:
                flash("Seu usuario nao esta vinculado a um piloto agro.", "danger")
                return redirect(url_for("auth.logout"))
            ordem_servico = _get_os_agro_for_piloto_or_404(os_id, piloto_logado)
            if piloto_logado.equipe_agro_id != ordem_servico.equipe_agro_id:
                flash("Esta OS Agro pertence a outra equipe.", "warning")
                return redirect(url_for("main.agro_piloto_os_listar"))
        else:
            _require_agro_edit()
            ordem_servico = _get_os_agro_or_404(os_id)

        contrato = ordem_servico.contrato

        equipes, pilotos, equipamentos = _build_os_agro_form_options(piloto_logado=piloto_logado if pilot_form_mode else None)

        errors = {}
        if request.method == "POST":
            form = _normalize_os_agro_form(request.form)
            if form["status"] != ordem_servico.status and OrdemServicoAgro.STATUS_CONCLUIDA in {form["status"], ordem_servico.status}:
                require_permission(current_user, "agro.os.concluir")
            if pilot_form_mode:
                form["equipe_agro_id"] = str(ordem_servico.equipe_agro_id or "")
            (
                errors,
                data_aplicacao,
                equipe_id,
                _equipe,
                drone_pulverizacao_id,
                drone_pulverizacao,
                drone_mapeamento_id,
                drone_mapeamento,
                numeric_fields,
            ) = _validate_os_agro_form(form, equipes, equipamentos, ordem_atual=ordem_servico)

            if equipe_id and contrato.equipe_agro_id and equipe_id != contrato.equipe_agro_id:
                errors["equipe_agro_id"] = "A equipe da OS precisa seguir a equipe definida no contrato aprovado."

            if errors:
                flash("Corrija os campos destacados da OS Agro.", "warning")
                return render_template(
                    "agro_os_form.html",
                    **_build_os_agro_form_context(
                        modo="editar",
                        contrato=contrato,
                        ordem_servico=ordem_servico,
                        form=form,
                        errors=errors,
                        equipes=equipes,
                        pilotos=pilotos,
                        equipamentos=equipamentos,
                        pilot_form_mode=pilot_form_mode,
                        piloto_logado=piloto_logado,
                    ),
                )

            _apply_ordem_servico_agro_form(
                ordem_servico,
                contrato,
                form,
                data_aplicacao=data_aplicacao,
                equipe_id=equipe_id,
                drone_pulverizacao_id=drone_pulverizacao_id,
                drone_pulverizacao=drone_pulverizacao,
                drone_mapeamento_id=drone_mapeamento_id,
                drone_mapeamento=drone_mapeamento,
                numeric_fields=numeric_fields,
                piloto=piloto_logado if pilot_form_mode else None,
            )

            uploaded_report = request.files.get("relatorio_pdf")
            if uploaded_report and uploaded_report.filename:
                try:
                    _save_os_agro_attachment(ordem_servico, uploaded_report)
                except ValueError as exc:
                    db.session.rollback()
                    flash(str(exc), "warning")
                    return render_template(
                        "agro_os_form.html",
                        **_build_os_agro_form_context(
                            modo="editar",
                            contrato=contrato,
                            ordem_servico=ordem_servico,
                            form=form,
                            errors=errors,
                            equipes=equipes,
                            pilotos=pilotos,
                            equipamentos=equipamentos,
                            pilot_form_mode=pilot_form_mode,
                            piloto_logado=piloto_logado,
                        ),
                    )

            if not pilot_form_mode:
                uploaded_map = request.files.get("mapa_aplicacao")
                if uploaded_map and uploaded_map.filename:
                    try:
                        _save_os_agro_map_image(ordem_servico, uploaded_map)
                    except ValueError as exc:
                        db.session.rollback()
                        flash(str(exc), "warning")
                        return render_template(
                            "agro_os_form.html",
                            **_build_os_agro_form_context(
                                modo="editar",
                                contrato=contrato,
                                ordem_servico=ordem_servico,
                                form=form,
                                errors=errors,
                                equipes=equipes,
                                pilotos=pilotos,
                                equipamentos=equipamentos,
                                pilot_form_mode=pilot_form_mode,
                                piloto_logado=piloto_logado,
                            ),
                        )

            db.session.commit()
            flash("OS Agro atualizada com sucesso.", "success")
            return redirect(url_for("main.agro_piloto_os_listar" if pilot_form_mode else "main.agro_os_listar"))

        form = _serialize_os_agro_form(ordem_servico)
        if pilot_form_mode:
            form["equipe_agro_id"] = str(ordem_servico.equipe_agro_id or "")
        return render_template(
            "agro_os_form.html",
            **_build_os_agro_form_context(
                modo="editar",
                contrato=contrato,
                ordem_servico=ordem_servico,
                form=form,
                errors=errors,
                equipes=equipes,
                pilotos=pilotos,
                equipamentos=equipamentos,
                pilot_form_mode=pilot_form_mode,
                piloto_logado=piloto_logado,
            ),
        )

    @bp.route("/agro/orcamentos/<int:orcamento_id>/deletar", methods=["POST"], endpoint="agro_orcamento_deletar")
    @login_required
    def agro_orcamento_deletar(orcamento_id):
        _require_agro_edit()
        orcamento = _get_orcamento_agro_or_404(orcamento_id)
        if orcamento.ordens_servico:
            flash("Este orçamento possui OS Agro vinculada(s). Exclua primeiro as OS para remover o orçamento.", "warning")
            return redirect(url_for("main.agro_orcamentos_listar"))
        if orcamento.contrato is not None:
            flash("Este orçamento possui contrato vinculado. Exclua primeiro o contrato para remover o orçamento.", "warning")
            return redirect(url_for("main.agro_orcamentos_listar"))
        remove_orcamento_attachment(orcamento)
        db.session.delete(orcamento)
        db.session.commit()
        flash("Orçamento agro removido com sucesso.", "success")
        return redirect(url_for("main.agro_orcamentos_listar"))

    @bp.route("/agro/equipes", methods=["GET"], endpoint="agro_equipes_listar")
    @login_required
    def agro_equipes_listar():
        _require_agro_access()
        return render_template(
            "agro_equipes_listar.html",
            **get_agro_equipes_context(current_user, request.args),
            is_editable=can_edit_agro_panel(current_user),
        )

    @bp.route("/agro/equipes/cadastrar", methods=["GET", "POST"], endpoint="agro_equipe_nova")
    @login_required
    def agro_equipe_nova():
        _require_agro_edit()
        errors = {}
        form = _normalize_equipe_form(request.form if request.method == "POST" else {})
        if request.method == "POST":
            errors, ativa = _validate_equipe_agro_form(form)
            if errors:
                flash("Corrija os campos destacados da equipe agro.", "warning")
                return render_template("agro_equipe_form.html", form=form, errors=errors, modo="novo")

            equipe = EquipeAgro(
                prefeitura_id=_active_agro_prefeitura_id(),
                nome=form["nome"],
                descricao=form["descricao"] or None,
                ativa=ativa,
            )
            db.session.add(equipe)
            db.session.commit()
            flash("Equipe agro cadastrada com sucesso.", "success")
            return redirect(url_for("main.agro_equipes_listar"))

        return render_template("agro_equipe_form.html", form=form, errors=errors, modo="novo")

    @bp.route("/agro/equipes/<int:equipe_id>/editar", methods=["GET", "POST"], endpoint="agro_equipe_editar")
    @login_required
    def agro_equipe_editar(equipe_id):
        _require_agro_edit()
        equipe = _get_equipe_agro_or_404(equipe_id)
        errors = {}
        if request.method == "POST":
            form = _normalize_equipe_form(request.form)
            errors, ativa = _validate_equipe_agro_form(form, equipe_atual=equipe)
            if errors:
                flash("Corrija os campos destacados da equipe agro.", "warning")
                return render_template("agro_equipe_form.html", form=form, errors=errors, modo="editar", equipe=equipe)

            equipe.nome = form["nome"]
            equipe.descricao = form["descricao"] or None
            equipe.ativa = ativa
            db.session.commit()
            flash("Equipe agro atualizada com sucesso.", "success")
            return redirect(url_for("main.agro_equipes_listar"))

        form = {
            "nome": equipe.nome or "",
            "descricao": equipe.descricao or "",
            "ativa": "SIM" if equipe.ativa else "NAO",
        }
        return render_template("agro_equipe_form.html", form=form, errors=errors, modo="editar", equipe=equipe)

    @bp.route("/agro/equipes/<int:equipe_id>/deletar", methods=["POST"], endpoint="agro_equipe_deletar")
    @login_required
    def agro_equipe_deletar(equipe_id):
        _require_agro_edit()
        equipe = _get_equipe_agro_or_404(equipe_id)
        if equipe.pilotos or equipe.equipamentos:
            flash("Não é possível excluir a equipe porque ela possui pilotos ou equipamentos vinculados.", "warning")
            return redirect(url_for("main.agro_equipes_listar"))
        db.session.delete(equipe)
        db.session.commit()
        flash("Equipe agro removida com sucesso.", "success")
        return redirect(url_for("main.agro_equipes_listar"))

    @bp.route("/agro/pilotos", methods=["GET"], endpoint="agro_pilotos_listar")
    @login_required
    def agro_pilotos_listar():
        _require_agro_access()
        q = (request.args.get("q") or "").strip()
        query = apply_prefeitura_scope(PilotoAgro.query, current_user, PilotoAgro.prefeitura_id)
        if q:
            query = query.filter(
                db.or_(
                    id_search_clause(PilotoAgro.id, q),
                    id_search_clause(PilotoAgro.equipe_agro_id, q),
                    PilotoAgro.nome.ilike(f"%{q}%"),
                    PilotoAgro.telefone.ilike(f"%{only_digits(q)}%") if only_digits(q) else db.false(),
                    PilotoAgro.usuario.has(Usuario.login.ilike(f"%{q}%")),
                )
            )
        pilotos = query.order_by(PilotoAgro.nome.asc(), PilotoAgro.id.desc()).all()
        return render_template(
            "agro_pilotos_listar.html",
            pilotos=pilotos,
            filters={"q": q, "total": len(pilotos)},
            is_editable=can_edit_agro_panel(current_user),
        )

    @bp.route("/agro/pilotos/cadastrar", methods=["GET", "POST"], endpoint="agro_piloto_novo")
    @login_required
    def agro_piloto_novo():
        _require_agro_edit()
        equipes = apply_prefeitura_scope(EquipeAgro.query, current_user, EquipeAgro.prefeitura_id).order_by(EquipeAgro.nome.asc()).all()
        errors = {}
        form = _normalize_piloto_form(request.form if request.method == "POST" else {})
        if request.method == "POST":
            errors, telefone_digits, equipe_id, _equipe, ativo = _validate_piloto_agro_form(form, equipes)
            if errors:
                flash("Corrija os campos destacados do piloto agro.", "warning")
                return render_template("agro_piloto_form.html", form=form, errors=errors, modo="novo", equipes=equipes)

            piloto = PilotoAgro(
                prefeitura_id=_active_agro_prefeitura_id(),
                equipe_agro_id=equipe_id,
                nome=form["nome"],
                telefone=telefone_digits or None,
                ativo=ativo,
            )
            db.session.add(piloto)
            db.session.flush()

            usuario = Usuario(
                prefeitura_id=piloto.prefeitura_id,
                nome_uvis=piloto.nome,
                login=form["login"],
                tipo_usuario="piloto_agro",
                piloto_agro_id=piloto.id,
            )
            usuario.set_senha(form["senha"])
            db.session.add(usuario)
            db.session.commit()
            flash("Piloto agro cadastrado com sucesso.", "success")
            return redirect(url_for("main.agro_pilotos_listar"))

        return render_template("agro_piloto_form.html", form=form, errors=errors, modo="novo", equipes=equipes)

    @bp.route("/agro/pilotos/<int:piloto_id>/editar", methods=["GET", "POST"], endpoint="agro_piloto_editar")
    @login_required
    def agro_piloto_editar(piloto_id):
        _require_agro_edit()
        piloto = _get_piloto_agro_or_404(piloto_id)
        equipes = apply_prefeitura_scope(EquipeAgro.query, current_user, EquipeAgro.prefeitura_id).order_by(EquipeAgro.nome.asc()).all()
        errors = {}
        if request.method == "POST":
            form = _normalize_piloto_form(request.form)
            errors, telefone_digits, equipe_id, _equipe, ativo = _validate_piloto_agro_form(form, equipes, piloto_atual=piloto)
            if errors:
                flash("Corrija os campos destacados do piloto agro.", "warning")
                return render_template("agro_piloto_form.html", form=form, errors=errors, modo="editar", piloto=piloto, equipes=equipes)

            piloto.nome = form["nome"]
            piloto.telefone = telefone_digits or None
            piloto.equipe_agro_id = equipe_id
            piloto.ativo = ativo
            usuario = piloto.usuario
            if usuario is None:
                usuario = Usuario(
                    prefeitura_id=piloto.prefeitura_id,
                    nome_uvis=piloto.nome,
                    login=form["login"],
                    tipo_usuario="piloto_agro",
                    piloto_agro_id=piloto.id,
                )
                db.session.add(usuario)

            usuario.prefeitura_id = piloto.prefeitura_id
            usuario.nome_uvis = piloto.nome
            usuario.login = form["login"]
            usuario.tipo_usuario = "piloto_agro"
            usuario.piloto_agro_id = piloto.id
            if form["senha"]:
                usuario.set_senha(form["senha"])
            db.session.commit()
            flash("Piloto agro atualizado com sucesso.", "success")
            return redirect(url_for("main.agro_pilotos_listar"))

        form = {
            "nome": piloto.nome or "",
            "telefone": format_phone_br(piloto.telefone or ""),
            "equipe_agro_id": str(piloto.equipe_agro_id or ""),
            "login": piloto.usuario.login if piloto.usuario else "",
            "senha": "",
            "confirmar_senha": "",
            "ativo": "SIM" if piloto.ativo else "NAO",
        }
        return render_template("agro_piloto_form.html", form=form, errors=errors, modo="editar", piloto=piloto, equipes=equipes)

    @bp.route("/agro/pilotos/<int:piloto_id>/deletar", methods=["POST"], endpoint="agro_piloto_deletar")
    @login_required
    def agro_piloto_deletar(piloto_id):
        _require_agro_edit()
        piloto = _get_piloto_agro_or_404(piloto_id)
        if piloto.usuario is not None:
            db.session.delete(piloto.usuario)
        db.session.delete(piloto)
        db.session.commit()
        flash("Piloto agro removido com sucesso.", "success")
        return redirect(url_for("main.agro_pilotos_listar"))

    @bp.route("/agro/equipamentos", methods=["GET"], endpoint="agro_equipamentos_listar")
    @login_required
    def agro_equipamentos_listar():
        _require_agro_access()
        return render_template(
            "agro_equipamentos_listar.html",
            **get_agro_equipamentos_context(current_user, request.args),
            is_editable=can_edit_agro_panel(current_user),
        )

    @bp.route("/agro/equipamentos/cadastrar", methods=["GET", "POST"], endpoint="agro_equipamento_novo")
    @login_required
    def agro_equipamento_novo():
        _require_agro_edit()
        equipes = apply_prefeitura_scope(EquipeAgro.query, current_user, EquipeAgro.prefeitura_id).order_by(EquipeAgro.nome.asc()).all()
        errors = {}
        form = _normalize_equipamento_form(request.form if request.method == "POST" else {})
        if request.method == "POST":
            errors, numero_serie, equipe_id, _equipe, capacidade_tanque_l, largura_faixa_m, altura_voo_padrao_m = _validate_equipamento_agro_form(form, equipes)
            if errors:
                flash("Corrija os campos destacados do equipamento agro.", "warning")
                return render_template("agro_equipamento_form.html", form=form, errors=errors, modo="novo", equipes=equipes)

            equipamento = EquipamentoAgro(
                prefeitura_id=_active_agro_prefeitura_id(),
                equipe_agro_id=equipe_id,
                tipo=form["tipo"],
                modelo=form["modelo"],
                identificacao=form["identificacao"],
                numero_serie=numero_serie,
                status=form["status"],
                funcao_operacional=form["funcao_operacional"] or None,
                registro_anatel=form["registro_anatel"] or None,
                registro_anac=form["registro_anac"] or None,
                capacidade_tanque_l=capacidade_tanque_l,
                largura_faixa_m=largura_faixa_m,
                altura_voo_padrao_m=altura_voo_padrao_m,
                ponta_pulverizacao=form["ponta_pulverizacao"] or None,
            )
            db.session.add(equipamento)
            db.session.commit()
            flash("Equipamento agro cadastrado com sucesso.", "success")
            return redirect(url_for("main.agro_equipamentos_listar"))

        return render_template("agro_equipamento_form.html", form=form, errors=errors, modo="novo", equipes=equipes)

    @bp.route("/agro/equipamentos/<int:equipamento_id>/editar", methods=["GET", "POST"], endpoint="agro_equipamento_editar")
    @login_required
    def agro_equipamento_editar(equipamento_id):
        _require_agro_edit()
        equipamento = _get_equipamento_agro_or_404(equipamento_id)
        equipes = apply_prefeitura_scope(EquipeAgro.query, current_user, EquipeAgro.prefeitura_id).order_by(EquipeAgro.nome.asc()).all()
        errors = {}
        if request.method == "POST":
            form = _normalize_equipamento_form(request.form)
            errors, numero_serie, equipe_id, _equipe, capacidade_tanque_l, largura_faixa_m, altura_voo_padrao_m = _validate_equipamento_agro_form(form, equipes, equipamento_atual=equipamento)
            if errors:
                flash("Corrija os campos destacados do equipamento agro.", "warning")
                return render_template(
                    "agro_equipamento_form.html",
                    form=form,
                    errors=errors,
                    modo="editar",
                    equipamento=equipamento,
                    equipes=equipes,
                )

            equipamento.tipo = form["tipo"]
            equipamento.modelo = form["modelo"]
            equipamento.identificacao = form["identificacao"]
            equipamento.numero_serie = numero_serie
            equipamento.status = form["status"]
            equipamento.funcao_operacional = form["funcao_operacional"] or None
            equipamento.registro_anatel = form["registro_anatel"] or None
            equipamento.registro_anac = form["registro_anac"] or None
            equipamento.capacidade_tanque_l = capacidade_tanque_l
            equipamento.largura_faixa_m = largura_faixa_m
            equipamento.altura_voo_padrao_m = altura_voo_padrao_m
            equipamento.ponta_pulverizacao = form["ponta_pulverizacao"] or None
            equipamento.equipe_agro_id = equipe_id
            db.session.commit()
            flash("Equipamento agro atualizado com sucesso.", "success")
            return redirect(url_for("main.agro_equipamentos_listar"))

        form = {
            "tipo": equipamento.tipo or "",
            "modelo": equipamento.modelo or "",
            "identificacao": equipamento.identificacao or "",
            "numero_serie": equipamento.numero_serie or "",
            "status": equipamento.status or "Ativo",
            "funcao_operacional": equipamento.funcao_operacional or "",
            "registro_anatel": equipamento.registro_anatel or "",
            "registro_anac": equipamento.registro_anac or "",
            "capacidade_tanque_l": _format_decimal_br_value(equipamento.capacidade_tanque_l),
            "largura_faixa_m": _format_decimal_br_value(equipamento.largura_faixa_m),
            "altura_voo_padrao_m": _format_decimal_br_value(equipamento.altura_voo_padrao_m),
            "ponta_pulverizacao": equipamento.ponta_pulverizacao or "",
            "equipe_agro_id": str(equipamento.equipe_agro_id or ""),
        }
        return render_template(
            "agro_equipamento_form.html",
            form=form,
            errors=errors,
            modo="editar",
            equipamento=equipamento,
            equipes=equipes,
        )

    @bp.route("/agro/equipamentos/<int:equipamento_id>/deletar", methods=["POST"], endpoint="agro_equipamento_deletar")
    @login_required
    def agro_equipamento_deletar(equipamento_id):
        _require_agro_edit()
        equipamento = _get_equipamento_agro_or_404(equipamento_id)

        # O equipamento pode ser referenciado por orcamentos e ordens de
        # servico. Os dados descritivos usados nesses documentos sao
        # armazenados em snapshots; portanto, ao excluir o cadastro, apenas
        # removemos os vinculos para nao perder o historico nem violar as FKs.
        db.session.query(OrcamentoAgro).filter(
            or_(
                OrcamentoAgro.drone_agro_id == equipamento_id,
                OrcamentoAgro.drone_mapeamento_agro_id == equipamento_id,
            )
        ).update(
            {
                OrcamentoAgro.drone_agro_id: None,
                OrcamentoAgro.drone_mapeamento_agro_id: None,
            },
            synchronize_session=False,
        )
        db.session.query(OrdemServicoAgro).filter(
            or_(
                OrdemServicoAgro.drone_pulverizacao_id == equipamento_id,
                OrdemServicoAgro.drone_mapeamento_id == equipamento_id,
            )
        ).update(
            {
                OrdemServicoAgro.drone_pulverizacao_id: None,
                OrdemServicoAgro.drone_mapeamento_id: None,
            },
            synchronize_session=False,
        )
        db.session.delete(equipamento)
        db.session.commit()
        flash("Equipamento agro removido com sucesso.", "success")
        return redirect(url_for("main.agro_equipamentos_listar"))

    @bp.app_template_filter("agro_endereco")
    def agro_endereco_filter(obj):
        if obj is None:
            return ""
        return build_endereco_agro(
            getattr(obj, "cep", None),
            getattr(obj, "logradouro", None),
            getattr(obj, "numero", None),
            getattr(obj, "complemento", None),
            getattr(obj, "bairro", None),
            getattr(obj, "cidade", None),
            getattr(obj, "uf", None),
        )
