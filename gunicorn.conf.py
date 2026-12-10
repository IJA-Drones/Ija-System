from gunicorn.glogging import Logger


HEALTHCHECK_PATHS = {"/healthz", "/healthz/full"}


class HealthcheckFilterLogger(Logger):
    def access(self, resp, req, environ, request_time):
        if environ.get("PATH_INFO") in HEALTHCHECK_PATHS:
            return

        super().access(resp, req, environ, request_time)


logger_class = HealthcheckFilterLogger


def post_worker_init(worker):
    from app.modules.piloto_checklists.lembretes import agendar_lembretes_checklist
    from app.modules.piloto_os.routes import schedule_video_upload_recovery

    agendar_lembretes_checklist(worker.wsgi)
    schedule_video_upload_recovery(worker.wsgi)
