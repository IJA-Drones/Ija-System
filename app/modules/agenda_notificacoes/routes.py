import click

from app.modules.gestao_ti.permissions import can_access_endpoint, route_access
from flask import abort, current_app, jsonify, redirect, render_template, request, send_file, url_for
from flask_login import current_user, login_required

from app.modules.agenda_notificacoes.service import (
    build_agenda_context,
    build_agenda_export,
    build_agenda_rotas_payload,
    can_export_agenda,
    clear_notificacoes,
    get_notificacao_or_404,
    list_notificacoes,
    mark_notificacao_as_read,
    soft_delete_notificacao,
)


def register_routes(bp):
    @bp.record_once
    def register_preventive_notifications_command(state):
        @state.app.cli.command("sincronizar-preventivas")
        @click.option("--watch", is_flag=True, help="Atualiza os avisos a cada 30 minutos.")
        def sync_preventivas(watch):
            """Atualiza os avisos da agenda preventiva de todas as contas elegíveis."""
            from app.models import Usuario
            from app.modules.equipamentos.preventivas_notificacoes import sync_preventive_notifications, visible_preventive_plans

            def refresh():
                with state.app.app_context(), state.app.test_request_context():
                    users = Usuario.query.filter(Usuario.tipo_usuario.in_(("dev", "manutencao"))).all()
                    for user in users:
                        sync_preventive_notifications(user, visible_preventive_plans(user))
                    click.echo(f"Avisos de manutenção preventiva atualizados para {len(users)} conta(s).")

            refresh()
            if watch:
                from apscheduler.schedulers.blocking import BlockingScheduler

                scheduler = BlockingScheduler(timezone="America/Sao_Paulo")
                scheduler.add_job(refresh, "interval", minutes=30, max_instances=1, coalesce=True)
                scheduler.start()

    @bp.route("/agenda", endpoint="agenda")
    @login_required
    def agenda():
        try:
            return render_template("agenda.html", **build_agenda_context(current_user, request.args))
        except Exception:
            current_app.logger.exception("Erro na agenda.")
            return render_template(
                "erro.html",
                codigo=500,
                titulo="Erro na agenda",
                mensagem="Nao foi possivel carregar a agenda no momento. Tente novamente em instantes.",
            ), 500

    @bp.route("/agenda/rotas-dia", endpoint="agenda_rotas_dia")
    @login_required
    def agenda_rotas_dia():
        try:
            return jsonify(build_agenda_rotas_payload(current_user, request.args))
        except ValueError:
            return jsonify(ok=False, error="Dados invalidos para montar a rota."), 400
        except Exception:
            current_app.logger.exception("Erro ao montar rota do dia.")
            return jsonify(ok=False, error="Erro interno ao montar a rota do dia."), 500

    @bp.route("/agenda/exportar_excel", endpoint="agenda_exportar_excel")
    @login_required
    def agenda_exportar_excel():
        if not route_access(current_user, can_export_agenda(current_user)):
            abort(403)

        output, nome = build_agenda_export(current_user, request.args)
        return send_file(
            output,
            as_attachment=True,
            download_name=nome,
            mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

    @bp.route("/notificacoes/<int:notif_id>/ler", endpoint="ler_notificacao")
    @login_required
    def ler_notificacao(notif_id):
        notificacao = get_notificacao_or_404(current_user, notif_id)
        link = notificacao.link
        if notificacao.checklist_veiculo_id is not None:
            from app.modules.equipamentos.checklist_notificacoes import current_checklist_alert_link

            link = current_checklist_alert_link(current_user, notificacao.checklist_veiculo_id)
        elif notificacao.semana_lembrete_checklist is not None:
            endpoint = "main.piloto_checklist_semanal"
            link = url_for(endpoint) if can_access_endpoint(current_user, endpoint) else None
        mark_notificacao_as_read(notificacao)
        return redirect(link or url_for("main.notificacoes"))

    @bp.route("/notificacoes", endpoint="notificacoes")
    @login_required
    def notificacoes():
        return render_template("notificacoes.html", itens=list_notificacoes(current_user))

    @bp.route("/notificacoes/<int:notif_id>/excluir", methods=["POST"], endpoint="excluir_notificacao")
    @login_required
    def excluir_notificacao(notif_id):
        notificacao = get_notificacao_or_404(current_user, notif_id)
        soft_delete_notificacao(notificacao)
        return redirect(url_for("main.notificacoes"))

    @bp.route("/notificacoes/limpar", methods=["POST"], endpoint="limpar_notificacoes")
    @login_required
    def limpar_notificacoes():
        clear_notificacoes(current_user)
        return redirect(url_for("main.notificacoes"))
