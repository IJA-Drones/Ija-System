from flask import abort, current_app, redirect, render_template, url_for
from flask_login import current_user, login_required

from app.core.sidebar import sidebar_preferences
from app.shared.access import is_dev_user


def _dev_only():
    if not current_app.debug or not is_dev_user(current_user):
        abort(404)


def register_core_routes(bp):
    bp.add_url_rule("/api/sidebar/preferencias", view_func=sidebar_preferences, methods=["GET", "POST"])

    @bp.app_context_processor
    def sidebar_context():
        if current_user.is_authenticated:
            return {"sidebar_preferences_url": url_for("main.sidebar_preferences")}
        return {}

    @bp.get("/favicon.ico", endpoint="site_icon")
    @bp.get("/apple-touch-icon.png", endpoint="site_icon")
    @bp.get("/apple-touch-icon-precomposed.png", endpoint="site_icon")
    def site_icon():
        from flask import send_from_directory
        return send_from_directory(current_app.static_folder, "img/icon-192.png", mimetype="image/png")

    @bp.get("/politica-de-privacidade")
    def privacidade_uvis_prefeitura():
        return render_template("privacidade_uvis_prefeitura.html")

    @bp.get("/privacidade/uvis-prefeitura")
    def privacidade_uvis_prefeitura_anterior():
        return redirect(url_for("main.privacidade_uvis_prefeitura"), code=301)

    @bp.get("/sw.js", endpoint="service_worker")
    @bp.get("/service-worker.js", endpoint="service_worker")
    def service_worker():
        # Servido na raiz para que o escopo do service worker cubra todo o site (push em qualquer página).
        from flask import current_app, send_from_directory
        response = send_from_directory(current_app.static_folder, "sw.js", mimetype="application/javascript")
        response.headers["Cache-Control"] = "no-cache"
        response.headers["Service-Worker-Allowed"] = "/"
        return response

    @bp.route("/sw.js")
    def serve_sw():
        return bp.send_static_file("sw.js")

    @bp.route("/forcar_erro")
    @login_required
    def forcar_erro():
        _dev_only()
        1 / 0
        return "nunca vai chegar aqui"

    @bp.route("/__test/erro/<int:code>", methods=["GET"], endpoint="test_error_code")
    @login_required
    def test_error_code(code):
        _dev_only()

        if code == 500:
            raise RuntimeError("Erro 500 forcado para teste")
        abort(code)
