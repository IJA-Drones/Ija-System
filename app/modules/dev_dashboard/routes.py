from app.modules.gestao_ti.permissions import route_access
import hmac
import os

from flask import abort, current_app, jsonify, make_response, render_template, request, session
from flask_login import current_user, login_required
from sqlalchemy.exc import SQLAlchemyError

from app.extensions import db
from app.modules.auditoria.releases import release_sha
from app.modules.dev_dashboard.service import (
    build_dev_dashboard_context,
    build_dev_dashboard_payload,
    build_presence_payload,
    get_dev_error_detail,
    record_watchdog_deploy_event,
    run_manual_check,
)
from app.shared.access import is_dev_user, is_admin_global_user


def _presence_3d_payload(presence):
    fields = ("user_id", "type", "avatar", "room", "appearance", "status")
    users = []
    for person in presence["users"]:
        if person["status"] != "online":
            continue
        # The dashboard uses the login as a fallback name. Keep it out of the scene.
        name = (person["name"] or "").strip()
        if not name or name.casefold() == (person.get("login") or "").strip().casefold():
            name = f"Conta {person['user_id']}"
        users.append({"name": name, **{field: person[field] for field in fields}})
    return {
        "observed_at": presence["observed_at"],
        "users": users,
        "online_count": len(users),
        "tracked_count": len(users),
        "away_count": 0,
        "offline_count": 0,
    }


def register_routes(bp):
    def require_dev_user():
        if not is_admin_global_user(current_user) or not route_access(current_user, is_dev_user(current_user)):
            abort(403)

    def require_watchdog_token():
        expected = current_app.config.get("WATCHDOG_EVENT_TOKEN") or os.getenv("WATCHDOG_EVENT_TOKEN")
        supplied = (
            request.headers.get("X-Watchdog-Token")
            or (request.headers.get("Authorization") or "").removeprefix("Bearer ").strip()
        )
        if not expected or not supplied or not hmac.compare_digest(str(expected), str(supplied)):
            abort(403)

    @bp.route("/api/watchdog/deploy-events", methods=["POST"], endpoint="watchdog_deploy_event")
    def watchdog_deploy_event():
        require_watchdog_token()
        payload = request.get_json(silent=True) or {}
        try:
            event, error = record_watchdog_deploy_event(payload)
        except (TypeError, ValueError):
            return jsonify({"success": False, "error": "Payload do watchdog invalido."}), 400
        except SQLAlchemyError:
            db.session.rollback()
            current_app.logger.exception("Falha ao registrar evento de deploy do watchdog.")
            return jsonify({"success": False, "error": "Falha ao registrar evento."}), 500
        if error:
            return jsonify({"success": False, "error": error}), 400
        return jsonify({"success": True, "event_id": event.event_id})

    @bp.route("/dev", methods=["GET"], endpoint="dev_dashboard")
    @login_required
    def dev_dashboard():
        require_dev_user()
        if request.args.get("aba") == "presenca" and request.args.get("casa") == "3d":
            response = make_response(render_template("dev_presence_3d.html"))
            response.headers["Cache-Control"] = "private, no-store"
            return response
        from app.modules.chatbot import dev_briefing, recordings
        context = build_dev_dashboard_context()
        context['azul_dev_priorities'] = dev_briefing.priorities(current_user)
        context['dev_briefing_enabled'] = dev_briefing.allowed(current_user)
        context['dev_briefing_invite'] = bool(session.pop('dev_briefing_pending', False) and context['dev_briefing_enabled'])
        recorded = recordings.find(dev_briefing.INVITATION) if context['dev_briefing_enabled'] else None
        context['dev_briefing_clip'] = recorded[1] if recorded else None
        return render_template("dev_dashboard.html", release_sha=release_sha(current_app), **context)

    @bp.get("/dev/briefing", endpoint="dev_dashboard_briefing")
    @login_required
    def dev_dashboard_briefing():
        require_dev_user()
        from app.modules.chatbot import dev_briefing
        try:
            payload = dev_briefing.build(current_user)
        except PermissionError:
            abort(403)
        except SQLAlchemyError:
            db.session.rollback()
            return jsonify(error="Não foi possível consultar as pendências agora. Tente novamente."), 503
        response = jsonify(payload)
        response.headers['Cache-Control'] = 'private, no-store'
        return response

    @bp.route("/dev/data", methods=["GET"], endpoint="dev_dashboard_data")
    @login_required
    def dev_dashboard_data():
        require_dev_user()
        if request.args.get("section") == "presence":
            try:
                presence = build_presence_payload()
                if request.args.get("view") == "3d":
                    presence = _presence_3d_payload(presence)
                response = jsonify(presence)
            except SQLAlchemyError:
                db.session.rollback()
                response = jsonify(error="Não foi possível atualizar as presenças.")
                response.status_code = 503
            response.headers["Cache-Control"] = "private, no-store"
            return response
        return jsonify(build_dev_dashboard_payload())

    @bp.route("/dev/errors/<int:log_id>", methods=["GET"], endpoint="dev_dashboard_error_detail")
    @login_required
    def dev_dashboard_error_detail(log_id):
        require_dev_user()
        detail = get_dev_error_detail(log_id)
        if detail is None:
            abort(404)
        return jsonify(detail)

    @bp.route("/dev/checks/<slug>", methods=["POST"], endpoint="dev_dashboard_manual_check")
    @login_required
    def dev_dashboard_manual_check(slug):
        require_dev_user()
        result = run_manual_check(slug)
        if result is None:
            abort(404)
        return jsonify(result)
