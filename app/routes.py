from app.modules.auth.security_routes import register_routes as register_login_security_routes
from app.modules.acoes_publicas import register_routes as register_acoes_publicas_routes
from flask import Blueprint
from app.modules.gestao_ti.permissions import register_permission_security
from app.shared.access import register_prefeitura_write_security
from app.shared.interface_visibility import register_interface_visibility
from app.core.errors import register_error_handlers
from app.core.routes import register_core_routes
from app.core.templating import register_template_helpers
from app.modules.admin_checklists import register_routes as register_admin_checklists_routes
from app.modules.admin_dashboard import register_routes as register_admin_dashboard_routes
from app.modules.admin_uvis import register_routes as register_admin_uvis_routes
from app.modules.agro import register_routes as register_agro_routes
from app.modules.alertas import register_routes as register_alertas_routes
from app.modules.auditoria import register_routes as register_auditoria_routes
from app.modules.agenda_notificacoes import register_routes as register_agenda_notificacoes_routes
from app.modules.anexos import register_routes as register_anexos_routes
from app.modules.backup import register_routes as register_backup_routes
from app.modules.canceladas import register_routes as register_canceladas_routes
from app.modules.cep import register_routes as register_cep_routes
from app.modules.chatbot import register_routes as register_chatbot_routes
from app.modules.clientes import register_routes as register_clientes_routes
from app.modules.configuracoes import register_routes as register_configuracoes_routes
from app.modules.dashboard import register_routes as register_dashboard_routes
from app.modules.dev_dashboard import register_routes as register_dev_dashboard_routes
from app.modules.dji_flight_logs import register_routes as register_dji_flight_logs_routes
from app.modules.relatos_saude import register_routes as register_relatos_saude_routes
from app.modules.denuncias import register_routes as register_denuncias_routes
from app.modules.drones_import import register_routes as register_drones_import_routes
from app.modules.equipamentos import register_routes as register_equipamentos_routes
from app.modules.equipe_uvis_dashboard import register_routes as register_equipe_uvis_dashboard_routes
from app.modules.equipes import register_routes as register_equipes_routes
from app.modules.estoque import register_routes as register_estoque_routes
from app.modules.feedback import register_routes as register_feedback_routes
from app.modules.financeiro import register_routes as register_financeiro_routes
from app.modules.gestao_ti import register_routes as register_gestao_ti_routes
from app.modules.integracoes import register_routes as register_integracoes_routes
from app.modules.larvascan import register_routes as register_larvascan_routes
from app.modules.mapas import register_routes as register_mapas_routes
from app.modules.mobile import register_routes as register_mobile_routes
from app.modules.ortomosaicos import register_routes as register_ortomosaicos_routes
from app.modules.painel_operacional import register_routes as register_painel_operacional_routes
from app.modules.piloto_checklists import register_routes as register_piloto_checklists_routes
from app.modules.piloto_os import register_routes as register_piloto_os_routes
from app.modules.pilotos import register_routes as register_pilotos_routes
from app.modules.portal_cidadao import register_routes as register_portal_cidadao_routes
from app.modules.relatorios import register_routes as register_relatorios_routes
from app.modules.consultas import register_routes as register_consultas_routes
from app.modules.solicitacoes import register_routes as register_solicitacoes_routes
from app.modules.suporte_interno.routes import bp as suporte_interno_bp
from app.modules.uvis_equipes import register_routes as register_uvis_equipes_routes
from app.modules.usuarios import register_routes as register_usuarios_routes
from app.modules.veiculos import register_routes as register_veiculos_routes
from app.modules.vigilancia import register_routes as register_vigilancia_routes
from app.modules.treinamentos import register_routes as register_treinamentos_routes


print("--- ROTAS CARREGADAS COM SUCESSO ---")

bp = Blueprint("main", __name__)
register_interface_visibility(bp)
register_permission_security(bp)
register_prefeitura_write_security(bp)
register_core_routes(bp)
register_error_handlers(bp)
register_template_helpers(bp, shared_layout_blueprints=(suporte_interno_bp,))
register_acoes_publicas_routes(bp)
register_admin_checklists_routes(bp)
register_admin_dashboard_routes(bp)
register_admin_uvis_routes(bp)
register_agro_routes(bp)
register_alertas_routes(bp)
register_mobile_routes(bp)
register_auditoria_routes(bp)
register_agenda_notificacoes_routes(bp)
register_anexos_routes(bp)
register_backup_routes(bp)
register_canceladas_routes(bp)
register_cep_routes(bp)
register_chatbot_routes(bp)
register_clientes_routes(bp)
register_configuracoes_routes(bp)
register_login_security_routes(bp)
register_dashboard_routes(bp)
register_dev_dashboard_routes(bp)
register_dji_flight_logs_routes(bp)
register_denuncias_routes(bp)
register_relatos_saude_routes(bp)
register_drones_import_routes(bp)
register_equipamentos_routes(bp)
register_equipe_uvis_dashboard_routes(bp)
register_equipes_routes(bp)
register_estoque_routes(bp)
register_feedback_routes(bp)
register_financeiro_routes(bp)
register_gestao_ti_routes(bp)
register_mapas_routes(bp)
register_ortomosaicos_routes(bp)
register_painel_operacional_routes(bp)
register_piloto_checklists_routes(bp)
register_piloto_os_routes(bp)
register_pilotos_routes(bp)
register_portal_cidadao_routes(bp)
register_relatorios_routes(bp)
register_larvascan_routes(bp)
register_consultas_routes(bp)
register_solicitacoes_routes(bp)
register_uvis_equipes_routes(bp)
register_usuarios_routes(bp)
register_veiculos_routes(bp)
register_vigilancia_routes(bp)
register_integracoes_routes(bp)
register_treinamentos_routes(bp)


@bp.record_once
def validate_central_ti_routes(state):
    if state.app.config.get("CENTRAL_TI_ENABLED") and state.app.config.get("CENTRAL_TI_ENFORCE_PERMISSIONS"):
        from app.modules.gestao_ti.permissions import validate_route_policy
        validate_route_policy(state.app)
