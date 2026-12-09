from datetime import datetime

from flask import current_app, g, request, url_for
from flask_login import current_user
from werkzeug.routing import BuildError

from app import db
from app.models import Notificacao
from app.modules.agenda_notificacoes.service import can_view_all_notifications
from app.modules.equipamentos.checklist_notificacoes import visible_checklist_notifications
from app.modules.equipamentos.checklist_recuperacao import missing_unread_count_expression
from app.modules.veiculos.service import count_limpeza_alertas_admin, count_limpeza_alertas_operacionais
from app.modules.feedback.service import (
    FEEDBACK_NOTIFICATIONS_ENABLED,
    build_support_notification_snapshot,
    can_access_feedback,
)
from app.modules.denuncias.service import can_access_denuncias, count_denuncias_alerta
from app.modules.agro.service import can_access_agro_panel
from app.shared.access import is_admin_global_user, is_agro_finance_user, is_covisa_user, is_dev_user, is_veiculos_supervisor, normalize_role
from app.shared.formatters import format_currency_br, format_phone_br
from app.shared.financeiro_navigation import is_financeiro_endpoint
from app.shared.solicitacao_focos import build_focus_catalog
from app.modules.solicitacoes.service import is_solicitacao_quadra
from app.modules.admin_dashboard.service import is_solicitacao_quadra as is_admin_solicitacao_quadra


def register_template_helpers(bp, *, shared_layout_blueprints=()):
    from app.shared.maintenance_time import maintenance_datetime
    bp.add_app_template_filter(maintenance_datetime, 'maintenance_datetime')
    @bp.app_context_processor
    def inject_public_links():
        return {"telegram_bot_url": "https://t.me/" + (current_app.config.get("TELEGRAM_BOT_USERNAME") or "ija_vigilancia_bot")}

    @bp.context_processor
    def inject_globals():
        def safe_url_for(endpoint, fallback=None, **values):
            try:
                return url_for(endpoint, **values)
            except BuildError:
                if fallback is not None:
                    return fallback
                raise

        focus_catalog = build_focus_catalog()
        if current_user.is_authenticated and not (is_financeiro_endpoint(request.endpoint) or getattr(g, "financeiro_empresa", None) is not None or is_agro_finance_user(current_user)):
            try:
                query = db.session.query(
                    db.func.count(Notificacao.id) + missing_unread_count_expression(current_user)
                ).filter(
                    Notificacao.lida_em.is_(None),
                    Notificacao.apagada_em.is_(None),
                    Notificacao.checklist_veiculo_id.is_(None) | visible_checklist_notifications(current_user),
                )

                if not can_view_all_notifications(current_user):
                    query = query.filter(Notificacao.usuario_id == current_user.id)
                if normalize_role(current_user.tipo_usuario) != "piloto":
                    query = query.filter(Notificacao.semana_lembrete_checklist.is_(None))

                support_snapshot = {"count": 0, "latest_id": 0}
                if FEEDBACK_NOTIFICATIONS_ENABLED and can_access_feedback(current_user):
                    support_snapshot = build_support_notification_snapshot(current_user)

                return {
                    "notif_count": query.scalar() or 0,
                    "limpeza_alertas_operacionais_count": count_limpeza_alertas_operacionais(current_user),
                    "limpeza_alertas_admin_count": count_limpeza_alertas_admin(current_user),
                    "support_nav_count": support_snapshot["count"],
                    "denuncias_nav_count": count_denuncias_alerta(current_user),
                    "support_nav_latest_id": support_snapshot["latest_id"],
                    "feedback_notifications_enabled": FEEDBACK_NOTIFICATIONS_ENABLED,
                    "safe_url_for": safe_url_for,
                    "can_access_feedback": can_access_feedback,
                    "can_access_denuncias": can_access_denuncias,
                    "can_access_agro_panel": can_access_agro_panel,
                    "is_admin_global_user": is_admin_global_user,
                    "is_veiculos_supervisor": is_veiculos_supervisor,
                    "is_covisa_user": is_covisa_user,
                    "is_dev_user": is_dev_user,
                    "solicitacao_focus_catalog": focus_catalog,
                    "solicitacao_filter_foco_opcoes": focus_catalog["filtro_foco_opcoes"],
                    "solicitacao_tipo_visita_opcoes": focus_catalog["tipo_visita_opcoes"],
                    "is_solicitacao_quadra": is_solicitacao_quadra,
                    "is_admin_solicitacao_quadra": is_admin_solicitacao_quadra,
                    "solicitacao_tipo_imovel_opcoes": focus_catalog["tipo_imovel_opcoes"],
                }
            except Exception:
                db.session.rollback()
                return {
                    "notif_count": 0,
                    "limpeza_alertas_operacionais_count": 0,
                    "limpeza_alertas_admin_count": 0,
                    "support_nav_count": 0,
                    "denuncias_nav_count": 0,
                    "support_nav_latest_id": 0,
                    "feedback_notifications_enabled": FEEDBACK_NOTIFICATIONS_ENABLED,
                    "safe_url_for": safe_url_for,
                    "can_access_feedback": can_access_feedback,
                    "can_access_denuncias": can_access_denuncias,
                    "can_access_agro_panel": can_access_agro_panel,
                    "is_admin_global_user": is_admin_global_user,
                    "is_veiculos_supervisor": is_veiculos_supervisor,
                    "is_covisa_user": is_covisa_user,
                    "is_dev_user": is_dev_user,
                    "solicitacao_focus_catalog": focus_catalog,
                    "solicitacao_filter_foco_opcoes": focus_catalog["filtro_foco_opcoes"],
                    "solicitacao_tipo_visita_opcoes": focus_catalog["tipo_visita_opcoes"],
                    "solicitacao_tipo_imovel_opcoes": focus_catalog["tipo_imovel_opcoes"],
                }

        return {
            "notif_count": 0,
            "limpeza_alertas_operacionais_count": 0,
            "limpeza_alertas_admin_count": 0,
            "support_nav_count": 0,
            "denuncias_nav_count": 0,
            "support_nav_latest_id": 0,
            "feedback_notifications_enabled": FEEDBACK_NOTIFICATIONS_ENABLED,
            "safe_url_for": safe_url_for,
            "can_access_feedback": can_access_feedback,
            "can_access_denuncias": can_access_denuncias,
            "can_access_agro_panel": can_access_agro_panel,
            "is_admin_global_user": is_admin_global_user,
            "is_veiculos_supervisor": is_veiculos_supervisor,
            "is_covisa_user": is_covisa_user,
            "is_dev_user": is_dev_user,
            "solicitacao_focus_catalog": focus_catalog,
            "solicitacao_filter_foco_opcoes": focus_catalog["filtro_foco_opcoes"],
            "solicitacao_tipo_visita_opcoes": focus_catalog["tipo_visita_opcoes"],
            "solicitacao_tipo_imovel_opcoes": focus_catalog["tipo_imovel_opcoes"],
        }

    for layout_blueprint in shared_layout_blueprints:
        layout_blueprint.context_processor(inject_globals)

    @bp.app_template_filter("datetimeformat")
    def datetimeformat(value, format="%d-%m-%y"):
        if value is None:
            return ""

        try:
            if isinstance(value, str):
                return datetime.strptime(value, "%Y-%m-%d").strftime(format)
            return value.strftime(format)
        except Exception:
            return value

    @bp.app_template_filter("currencybr")
    def currencybr(value):
        return format_currency_br(value)

    @bp.app_template_filter("phonebr")
    def phonebr(value):
        return format_phone_br(value)

    @bp.app_template_filter("bugdetails")
    def bugdetails(value):
        details = []
        in_details = False
        for line in str(value or "").splitlines():
            clean_line = line.strip()
            clean_lower = clean_line.lower()
            if clean_lower.startswith("impacto:"):
                continue
            if clean_lower.startswith("página onde aconteceu:") or clean_lower.startswith("pagina onde aconteceu:"):
                continue
            if clean_lower.startswith("navegador/dispositivo:"):
                continue
            if clean_lower == "detalhes:":
                in_details = True
                continue
            if clean_line or in_details:
                details.append(line)
        return "\n".join(details).strip() or str(value or "").strip()
