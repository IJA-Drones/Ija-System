import os

from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))


def _env_flag(name, default=False):
    default_value = "1" if default else "0"
    return os.getenv(name, default_value).strip().lower() in {"1", "true", "yes", "on"}


# Local debug sessions expire after eight hours of inactivity by default.
if __name__ == "__main__" and _env_flag("FLASK_DEBUG", default=True):
    os.environ.setdefault("FLASK_DEBUG", "1")
    os.environ.setdefault("SESSION_IDLE_TIMEOUT_MINUTES", "480")

os.environ.setdefault("CSS_BUNDLE_AUTO_BUILD", "1")

from scripts.build_css_bundle import build_css_bundle

build_css_bundle()

from app import create_app, db


app = create_app()


if __name__ == "__main__":
    from app.modules.piloto_checklists.lembretes import agendar_lembretes_checklist
    from app.modules.piloto_os.routes import schedule_video_upload_recovery
    from app.modules.agro.relatos_ia import schedule_report_cleanup

    if os.getenv("IJA_CREATE_ALL") == "1":
        with app.app_context():
            db.create_all()

    debug = _env_flag("FLASK_DEBUG", default=True)
    use_reloader = _env_flag("FLASK_USE_RELOADER", default=False)
    if not use_reloader or os.environ.get("WERKZEUG_RUN_MAIN") == "true":
        agendar_lembretes_checklist(app)
        schedule_video_upload_recovery(app)
        schedule_report_cleanup(app)
    app.run(host="0.0.0.0", port=5002, debug=debug, use_reloader=use_reloader)
