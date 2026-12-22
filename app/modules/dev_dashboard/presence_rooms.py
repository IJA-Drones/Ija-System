"""Present the last recorded page as a room, independently of access control."""
from urllib.parse import urlsplit

from flask import current_app, has_request_context, request
from werkzeug.exceptions import HTTPException

from app.modules.gestao_ti.permissions import route_options


# A profile supplies a destination only when no page can be identified.
_PROFILE_ROOMS = {
    "dev": "tech",
    "estagiario_dev": "tech",
    "gestor_ti": "tech",
    "diretor": "operations",
    "admin": "admin",
    "prefeitura_admin": "admin",
    "regional": "operations",
    "operario": "operations",
    "operador": "operations",
    "visualizar": "reports",
    "visualizador": "reports",
    "financeiro": "accounts",
    "financeiro_admin": "finance",
    "manutencao": "repair",
    "sup_veiculo": "fleet",
    "sup_veiculos": "fleet",
    "piloto": "orders",
    "piloto_agro": "agro_orders",
    "equipe_oceano": "team",
    "equipe_uvis": "team",
    "uvis": "orders",
    "agente_endemias": "surveillance",
    "covisa": "surveillance",
    "cioest": "surveillance",
    "ortomosaico": "operations",
}

_AVATARS = {
    "piloto": "pilot",
    "piloto_agro": "pilot",
    "manutencao": "technician",
    "sup_veiculo": "technician",
    "sup_veiculos": "technician",
    "equipe_oceano": "team",
    "equipe_uvis": "team",
}

# A costume is cosmetic. Keep the role separate for flight access and room placement.
_APPEARANCES = {
    "enzo.piloto": "country",
    "enzo.carvalho": "country",
    "admin.pedro": "woman",
    "dev.pedro": "hacker",
    "dev.ph": "hacker",
    "dev.joao": "hacker_violet",
    "deimar.faria": "airforce",
    "ronaldo.souza": "army",
}


_MODULE_ROOMS = {
    "prefeitura.solicitacoes": "orders",
    "prefeitura.os": "orders",
    "prefeitura.clientes": "clients",
    "prefeitura.prefeituras": "clients",
    "prefeitura.equipes": "team",
    "prefeitura.equipamentos": "repair",
    "prefeitura.veiculos": "fleet",
    "prefeitura.rastreamento_veiculos": "fleet",
    "prefeitura.limpezas_veiculos": "fleet",
    "prefeitura.alertas_limpeza_veiculos": "fleet",
    "prefeitura.logs_veiculos": "fleet",
    "prefeitura.checklists": "stock",
    "prefeitura.relatorios": "reports",
    "prefeitura.mapas": "operations",
    "prefeitura.voos": "flights",
    "prefeitura.documentos": "documents",
    "prefeitura.vigilancia": "surveillance",
    "prefeitura.relatos_saude": "health",
    "prefeitura.denuncias": "complaints",
    "prefeitura.acoes_publicas": "portal",
    "agro.clientes": "agro_sales",
    "agro.comercial": "agro_sales",
    "agro.contratos": "contracts",
    "agro.mapeamentos": "agro_maps",
    "agro.os": "agro_orders",
    "agro.voos": "flights",
    "agro.relatos_ia": "flights",
    "agro.equipes": "agro_team",
    "agro.talentos": "agro_team",
    "agro.equipamentos": "agro_fleet",
    "agro.checklists": "agro_fleet",
    "financeiro.contas": "accounts",
    "financeiro.caixa": "banking",
    "financeiro.bancos": "banking",
    "financeiro.comprovantes": "receipts",
    "financeiro.relacionamentos": "contracts",
    "financeiro.comercial": "contracts",
    "financeiro.relatorios": "finance",
    "financeiro.configuracoes": "finance",
    "sistema.usuarios": "admin",
    "sistema.perfis": "tech",
    "sistema.estoque": "stock",
    "sistema.operacional": "operations",
    "sistema.auditoria": "tech",
    "sistema.tecnico": "tech",
    "sistema.backups": "tech",
    "sistema.suporte": "support",
    "sistema.bugs": "support",
}

# Public pages, role-specific home screens and pages sharing a permission.
_SCREEN_ROOMS = {
    "auth.login": "hall",
    "auth.login_piloto_agro": "hall",
    "auth.login_uvis_operacional": "hall",
    "auth.logout": "hall",
    "auth.renew_password": "admin",
    "main.inicio": "hall",
    "main.acessos_dashboard": "hall",
    "main.dashboard": "hall",
    "main.admin_dashboard": "hall",
    "main.dashboard_equipe_uvis": "hall",
    "main.agro_root": "agro_sales",
    "main.admin_agro": "agro_sales",
    "main.agro_piloto_dashboard": "agro_team",
    "main.piloto_os_formulario_redirect": "reports",
    "main.piloto_os_formulario_view": "reports",
    "main.admin_os_formulario_view": "reports",
    "main.uvis_os_formulario_view": "reports",
    "main.piloto_os_historico": "reports",
    "main.central_ti": "tech",
    "main.central_ti_usuario": "tech",
    "main.central_ti_usuarios": "tech",
    "main.dev_video_uploads": "tech",
    "main.dev_video_upload_resume": "tech",
    "main.azul_settings": "tech",
    "main.ortomosaicos": "operations",
    "main.azul_chat": "team",
    "main.notificacoes": "team",
    "main.ler_notificacao": "team",
    "main.agenda": "agenda",
    "main.vigilancia_planejamento": "agenda",
    "main.configuracoes_contatos": "admin",
    "main.configuracoes_email": "admin",
    "main.configuracoes_smtp": "admin",
    "main.privacidade": "documents",
    "main.privacidade_uvis_prefeitura": "documents",
    "main.privacidade_uvis_prefeitura_anterior": "documents",
    "main.azul_tutorial": "training",
    "main.treinamentos": "training",
    "main.treinamentos_videos": "training",
    "main.agro_treinamentos": "agro_team",
    "main.financeiro_treinamentos": "training",
    "main.larvascan_central": "lab",
    "main.larvascan_os": "lab",
    "main.portal_cidadao": "portal",
    "main.portal_cidadao_boletim_dengue": "portal",
    "main.portal_acoes": "portal",
    "main.portal_acao": "portal",
    "main.portal_contatos": "portal",
    "main.portal_relato_saude": "health",
    "main.portal_relato_saude_recibo": "health",
    "main.app_download": "portal",
    "main.app_movel": "portal",
    "main.financeiro_central": "finance",
    "main.financeiro_empresa": "finance",
    "main.financeiro_empresa_cliente_editar": "contracts",
    "suporte_interno.index": "support",
    "suporte_interno.novo": "support",
    "suporte_interno.detalhe": "support",
    "suporte_interno.fila": "support",
    "suporte_interno.quadro": "support",
    "suporte_interno.tarefa": "support",
    "suporte_interno.nova_tarefa": "support",
    "suporte_interno.nova_tarefa_vinculada": "support",
}

# Some GETs share a page's permission but return data or media instead of a screen.
_RESOURCES = {
    "acoes_midia", "admin_auditoria_arquivo", "agenda_rotas_dia", "agro_orcamento_anexo",
    "agro_contrato_comprovante_pagamento", "agro_financeiro_competencias_consultar",
    "agro_checklist_semanal_imagem", "agro_ia_ao_vivo", "agro_ia_imagem",
    "agro_parceiros_exportar", "agro_talento_pdf", "baixar_anexo", "baixar_anexo_admin",
    "configuracoes_documentos_imagem", "consultas_catalogo", "denuncia_anexo",
    "dev_dashboard_briefing", "dev_dashboard_error_detail", "equipamento_manutencao_imagem",
    "estoque_importar_modelo", "feedback_anexo", "financeiro_empresa_logo", "larvascan_asset",
    "os_imagem_complementar", "os_imagem_principal", "os_video", "piloto_api_drone",
    "veiculo_abastecimento_midia_skybox", "veiculo_log_midia_skybox", "veiculos_rastreamento_dados",
    "vigilancia_agentes_export", "vigilancia_import_levantamentos", "vigilancia_import_modelo",
    "vigilancia_migracao_arquivo", "vigilancia_migracao_exemplo", "vigilancia_modelo_csv",
    "vigilancia_pendentes_midia", "vigilancia_planejamento_modelo", "vigilancia_risco_modelo",
}


def presence_avatar(profile):
    return _AVATARS.get(profile, "default")


def presence_appearance(login):
    return _APPEARANCES.get((login or "").strip().casefold(), "")


def screen_room(endpoint, path):
    if not endpoint or path.startswith("/api/"):
        return None
    if endpoint in _SCREEN_ROOMS:
        return _SCREEN_ROOMS[endpoint]
    name = endpoint.removeprefix("main.")
    if (name.startswith("api_") or name in _RESOURCES
            or name.endswith(("_data", "_status"))):
        return None
    # Both supplier views share the same Flask endpoint.
    if name.startswith("agro_fornecedor") and path.startswith("/financeiro/"):
        return "contracts"
    options = route_options(endpoint)
    if not options or options[0].endswith(".exportar"):
        return None
    room = _MODULE_ROOMS.get(options[0].rsplit(".", 1)[0])
    # Several handlers serve both the farm and the standalone finance module.
    if path.startswith("/agro/") and room in {"accounts", "banking", "receipts", "contracts", "finance"}:
        return "agro_sales"
    return room


def _room_from_path(path):
    if not has_request_context() or not path.startswith("/"):
        return None
    adapter = current_app.url_map.bind_to_environ(request.environ)
    try:
        endpoint, _ = adapter.match(path_info=path, method="GET")
    except HTTPException:
        return None
    return screen_room(endpoint, path)


def _referring_room(referrer):
    if not referrer or not has_request_context():
        return None
    try:
        source = urlsplit(referrer)
    except ValueError:
        return None
    if source.scheme != request.scheme or source.netloc.lower() != request.host.lower():
        return None
    return _room_from_path(source.path)


def presence_room(endpoint, path, referrer, profile=None):
    """Prefer a recorded screen, then a local referring page, then the profile."""
    path = path or ""
    room = screen_room(endpoint, path) if endpoint else _room_from_path(path)
    return room or _referring_room(referrer) or _PROFILE_ROOMS.get(profile, "hall")
