from app.modules.gestao_ti.permissions import route_access
from flask import jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.modules.backup.service import (
    get_backup_state,
    list_backups,
    start_daily_backup_scheduler,
    trigger_backup_async,
)
from app.shared.access import is_dev_user, is_admin_global_user


def register_routes(bp):
    @bp.record_once
    def _on_bp_load(state):
        with state.app.app_context():
            start_daily_backup_scheduler()

    @bp.route("/backup", methods=["GET", "POST"], endpoint="backup_page")
    @login_required
    def backup_page():
        if not is_admin_global_user(current_user) or not route_access(current_user, is_dev_user(current_user)):
            return (
                render_template(
                    "backup_aguarde.html",
                    codigo=403,
                    titulo="Acesso negado",
                    mensagem="Apenas desenvolvedores podem gerar backup do banco.",
                    is_error=True,
                ),
                403,
            )

        if request.method == "POST":
            trigger_backup_async()
        elif not get_backup_state().get("started_at"):
            return redirect(url_for("main.backups_list_page"))

        return render_template(
            "backup_aguarde.html",
            codigo="Backup",
            titulo="Gerando backup do banco de dados",
            mensagem="Gerando ZIP com senha (AES-256) e enviando para Dropbox e Skybox. Aguarde a confirmação de cada destino.",
            is_error=False,
        )

    @bp.route("/backup/status", methods=["GET"], endpoint="backup_status")
    @login_required
    def backup_status():
        if not is_admin_global_user(current_user) or not route_access(current_user, is_dev_user(current_user)):
            return jsonify({"ok": False, "error": "forbidden"}), 403

        return jsonify(get_backup_state())

    @bp.route("/backups", methods=["GET"], endpoint="backups_list_page")
    @login_required
    def backups_list_page():
        if not is_admin_global_user(current_user) or not route_access(current_user, is_dev_user(current_user)):
            return (
                render_template(
                    "backup_lista.html",
                    codigo=403,
                    titulo="Acesso negado",
                    mensagem="Apenas desenvolvedores podem visualizar os backups.",
                    backups=[],
                    is_error=True,
                ),
                403,
            )

        backups = list_backups()
        return render_template(
            "backup_lista.html",
            codigo="Backups",
            titulo="Backups do Banco",
            mensagem="ZIP com senha (AES-256). Backups diários às 05:00 e geração manual, com cópias no Dropbox e Skybox.",
            backups=backups,
            is_error=False,
        )
