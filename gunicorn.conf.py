import os
import shutil
import tempfile

from gunicorn.glogging import Logger


HEALTHCHECK_PATHS = {"/healthz", "/healthz/full"}
SHARED_MEMORY_DIR = "/dev/shm"


class HealthcheckFilterLogger(Logger):
    def access(self, resp, req, environ, request_time):
        path = environ.get("PATH_INFO", "")
        if (path in HEALTHCHECK_PATHS or path == "/api/mobile/agro/ao-vivo"
                or (path.startswith("/agro/relatos-ia/controles/") and path.endswith("/ao-vivo"))):
            return

        super().access(resp, req, environ, request_time)


logger_class = HealthcheckFilterLogger


def on_starting(server):
    # The master supplies an isolated tmpfs namespace inherited across worker
    # restarts. Never fall back to a directory on persistent storage.
    if os.path.isdir(SHARED_MEMORY_DIR):
        directory = tempfile.mkdtemp(prefix="ija-live-", dir=SHARED_MEMORY_DIR)
        if os.getuid() == 0:
            os.chown(directory, server.cfg.uid, server.cfg.gid)
        server.agro_preview_dir = directory


def pre_fork(server, worker):
    # The master survives a config reload, while its config object is replaced.
    worker.agro_preview_dir = getattr(server, "agro_preview_dir", None)


def on_exit(server):
    directory = getattr(server, "agro_preview_dir", None)
    if directory:
        shutil.rmtree(directory, ignore_errors=True)


def post_worker_init(worker):
    from app.modules.piloto_checklists.lembretes import agendar_lembretes_checklist
    from app.modules.piloto_os.routes import schedule_video_upload_recovery
    from app.modules.agro.relatos_ia import schedule_report_cleanup
    from app.modules.agro.ao_vivo import LivePreview
    from app.extensions import scheduler

    directory = getattr(worker, "agro_preview_dir", None)
    if directory:
        live = worker.wsgi.extensions["agro_live"] = LivePreview(directory)
        scheduler.add_job(live.sweep, "interval", seconds=0.5, id="agro_live_expire",
                          replace_existing=True, coalesce=True, max_instances=1)

    agendar_lembretes_checklist(worker.wsgi)
    schedule_video_upload_recovery(worker.wsgi)
    schedule_report_cleanup(worker.wsgi)
