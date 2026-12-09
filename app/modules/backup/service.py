"""PostgreSQL snapshots with independent cloud copies and durable status."""
import errno
import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import threading
import tempfile
import uuid
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import dropbox
import pyzipper
from filelock import FileLock, Timeout
from flask import current_app, has_app_context
from psycopg2 import ProgrammingError
from psycopg2.extensions import parse_dsn
from werkzeug.datastructures import FileStorage

from app.extensions import scheduler
from app.shared import skybox

TIMEZONE = "America/Sao_Paulo"
TZ = ZoneInfo(TIMEZONE)
DROPBOX_UPLOAD_CHUNK_SIZE = 8 * 1024 * 1024
BACKUP_DIR = Path(os.getenv("BACKUP_DIR") or Path(__file__).resolve().parents[2] / "backup")
_scheduler_started = False
logger = logging.getLogger(__name__)


class BackupError(RuntimeError):
    """A diagnostic safe to show in the backup status and application logs."""


def _setting(name, default=""):
    return (current_app.config.get(name) if has_app_context() else None) or os.getenv(name, default)


def ensure_backup_dir():
    BACKUP_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)


def _write_json(path, value):
    temporary = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
    try:
        with temporary.open("x", encoding="utf-8") as handle:
            os.chmod(temporary, 0o600)
            json.dump(value, handle, ensure_ascii=False)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def _read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _dropbox_client():
    values = [_setting(key).strip() for key in ("DROPBOX_APP_KEY", "DROPBOX_APP_SECRET", "DROPBOX_REFRESH_TOKEN")]
    if not all(values):
        raise RuntimeError("Dropbox não configurado.")
    return dropbox.Dropbox(app_key=values[0], app_secret=values[1], oauth2_refresh_token=values[2], timeout=300)


def upload_to_dropbox(file_path):
    """Upload the already compressed snapshot without removing any local file."""
    with _dropbox_client() as dbx:
        dest_path = f"/backups/{file_path.name}"
        size = file_path.stat().st_size
        with file_path.open("rb") as handle:
            if size <= DROPBOX_UPLOAD_CHUNK_SIZE:
                meta = dbx.files_upload(handle.read(), dest_path, mode=dropbox.files.WriteMode.overwrite)
            else:
                session = dbx.files_upload_session_start(handle.read(DROPBOX_UPLOAD_CHUNK_SIZE))
                cursor = dropbox.files.UploadSessionCursor(session_id=session.session_id, offset=handle.tell())
                commit = dropbox.files.CommitInfo(path=dest_path, mode=dropbox.files.WriteMode.overwrite)
                while handle.tell() < size:
                    chunk = handle.read(DROPBOX_UPLOAD_CHUNK_SIZE)
                    if handle.tell() == size:
                        meta = dbx.files_upload_session_finish(chunk, cursor, commit)
                    else:
                        dbx.files_upload_session_append_v2(chunk, cursor)
                        cursor.offset = handle.tell()
        if meta.size != size:
            raise RuntimeError("Tamanho do arquivo Dropbox divergente.")
        return meta.path_display


def upload_to_skybox(file_path):
    remote_path = f"{_setting('BACKUP_SKYBOX_DIR', 'backups').strip('/')}/{file_path.name}"
    with file_path.open("rb") as handle:
        # Backups are standalone retained artifacts, not model-owned attachments.
        marker = skybox.upload_file_to_skybox(
            FileStorage(stream=handle, filename=file_path.name, content_type="application/zip"),
            remote_path, recoverable=False,
        )
    with skybox._request("HEAD", remote_path) as response:
        if response.status_code != 200 or response.headers.get("Content-Length") != str(file_path.stat().st_size):
            raise RuntimeError("Não foi possível confirmar o tamanho da cópia Skybox.")
    return marker


def backup_filename():
    def component(value):
        return re.sub(r"[^a-zA-Z0-9_-]+", "_", value)[:80] or "backup"
    stamp = datetime.now(TZ).strftime("%Y-%m-%d_%H-%M-%S_%f")
    return BACKUP_DIR / f"{component(_setting('PROJECT_NAME', 'backup'))}_{component(_setting('APP_ENV', 'prod'))}_{stamp}.zip"


def _dump_database(database_url, sql):
    try:
        settings = parse_dsn(database_url)
    except ProgrammingError:
        raise BackupError("DATABASE_URL inválida. Confira a URL de conexão do PostgreSQL.") from None

    env = os.environ.copy()
    env["LC_ALL"] = "C"
    if "password" in settings:
        env["PGPASSWORD"] = settings.pop("password")

    # PGDATABASE accepts a database name, not a connection URL. A private
    # libpq service file preserves all URL options without putting secrets in argv.
    with tempfile.TemporaryDirectory(prefix="pg-dump-", dir=BACKUP_DIR) as directory:
        service_file = Path(directory) / "pg_service.conf"
        if any("\r" in value or "\n" in value for value in settings.values()):
            raise BackupError("DATABASE_URL contém um parâmetro de conexão inválido.")
        with service_file.open("x", encoding="utf-8") as handle:
            os.chmod(service_file, 0o600)
            handle.write("[ija_backup]\n")
            for key, value in settings.items():
                handle.write(f"{key}={value}\n")
        env["PGSERVICEFILE"] = str(service_file)
        try:
            result = subprocess.run(
                ["pg_dump", "--no-owner", "--no-privileges", "--format=plain", "--no-password",
                 "--dbname=service=ija_backup"],
                stdout=sql, stderr=subprocess.PIPE, env=env, timeout=3600, check=False,
            )
        except FileNotFoundError:
            raise BackupError("pg_dump não está instalado ou não está no PATH do servidor.") from None
        except subprocess.TimeoutExpired:
            raise BackupError("pg_dump excedeu o tempo limite ao exportar o banco.") from None

    if result.returncode:
        # Match diagnostic categories without storing stderr, which can contain connection details.
        stderr = result.stderr.lower()
        if b"version mismatch" in stderr or b"server version:" in stderr:
            raise BackupError("A versão do pg_dump é incompatível com o PostgreSQL do banco.")
        if b"no space left on device" in stderr:
            raise BackupError("Sem espaço em disco para gravar o backup.")
        if b"password authentication failed" in stderr or b"no password supplied" in stderr:
            raise BackupError("O PostgreSQL rejeitou a autenticação. Confira as credenciais em DATABASE_URL.")
        if b"connection to server" in stderr or b"could not translate host name" in stderr:
            raise BackupError("pg_dump não conseguiu conectar ao PostgreSQL. Confira a URL e a rede do servidor.")
        if b"permission denied" in stderr:
            raise BackupError("O usuário do PostgreSQL não tem permissão para exportar todos os dados.")
        raise BackupError(f"pg_dump falhou ao exportar o banco (código {result.returncode}).")
    if not os.fstat(sql.fileno()).st_size:
        raise BackupError("pg_dump terminou sem gerar dados para o backup.")


def _generate_snapshot(output):
    password = _setting("BACKUP_PASSWORD")
    if len(password) < 12:
        raise BackupError("Configure BACKUP_PASSWORD com pelo menos 12 caracteres no ambiente do servidor.")
    database_url = _setting("DATABASE_URL")
    if not database_url:
        raise BackupError("DATABASE_URL não configurada no ambiente do servidor.")
    compressed = output.with_name(output.name + ".part")
    try:
        # TemporaryFile is removed automatically; no named plaintext SQL is retained.
        with tempfile.TemporaryFile(mode='w+b', buffering=0, dir=BACKUP_DIR) as sql:
            _dump_database(database_url, sql)
            sql.seek(0)
            with compressed.open("xb") as target:
                os.chmod(compressed, 0o600)
                with pyzipper.AESZipFile(target, 'w', compression=pyzipper.ZIP_DEFLATED,
                                         encryption=pyzipper.WZ_AES, compresslevel=9) as archive:
                    archive.setpassword(password.encode('utf-8'))
                    archive.setencryption(pyzipper.WZ_AES, nbits=256)
                    with archive.open('database.sql', 'w', force_zip64=True) as entry:
                        shutil.copyfileobj(sql, entry)
        with pyzipper.AESZipFile(str(compressed)) as archive:
            archive.setpassword(password.encode('utf-8'))
            if archive.testzip() is not None:
                raise BackupError("O arquivo ZIP protegido falhou na validação.")
        compressed.replace(output)
    finally:
        compressed.unlink(missing_ok=True)


def _lock():
    ensure_backup_dir()
    return FileLock(str(BACKUP_DIR / ".backup.lock"), timeout=0, thread_local=False)


def _initial_state():
    return dict(running=True, last_file=None, last_error=None, warnings=[], destinations={},
                stage="Gerando e compactando banco", started_at=datetime.now(TZ).isoformat(), finished_at=None)


def _execute_backup(lock, state):
    output = None
    try:
        _write_json(BACKUP_DIR / ".state.json", state)
        output = backup_filename()
        _generate_snapshot(output)
        with output.open("rb") as handle:
            digest = hashlib.file_digest(handle, "sha256").hexdigest()
        state.update(last_file=output.name, sha256=digest, size_bytes=output.stat().st_size)
        for name, upload in (("Dropbox", upload_to_dropbox), ("Skybox", upload_to_skybox)):
            state['stage'] = f"Enviando para {name}"
            _write_json(BACKUP_DIR / ".state.json", state)
            try:
                remote = upload(output)
                state['destinations'][name] = dict(status="ok", path=remote)
            except Exception:
                # Provider exceptions can contain credentials or signed URLs.
                state['destinations'][name] = dict(status="error")
                state['warnings'].append(f"{name}: envio não confirmado. Confira credenciais, conexão e permissões.")
            _write_json(output.with_suffix(output.suffix + ".json"), state)
        state['stage'] = "Concluído com pendências" if state['warnings'] else "Concluído"
        return output
    except Exception as exc:
        if isinstance(exc, BackupError):
            state['last_error'] = str(exc)
        elif isinstance(exc, OSError) and exc.errno == errno.ENOSPC:
            state['last_error'] = "Sem espaço em disco para gravar o backup."
        elif isinstance(exc, PermissionError):
            state['last_error'] = "O servidor não tem permissão para gravar na pasta de backups."
        else:
            state['last_error'] = f"Falha na etapa do backup: {state['stage']}."
        state['stage'] = "Falha no backup"
        logger.error("Falha no backup: %s (%s).", state['last_error'], type(exc).__name__)
        raise BackupError(state['last_error']) from None
    finally:
        state.update(running=False, finished_at=datetime.now(TZ).isoformat())
        try:
            _write_json(BACKUP_DIR / ".state.json", state)
            if output and output.exists():
                _write_json(output.with_suffix(output.suffix + ".json"), state)
        finally:
            lock.release()


def run_postgres_backup():
    lock = _lock()
    try:
        lock.acquire()
    except Timeout:
        return None
    state = _initial_state()
    return _execute_backup(lock, state)


def run_backup_async(lock=None, state=None, app=None):
    try:
        if app is not None:
            with app.app_context():
                _execute_backup(lock, state)
        else:
            run_postgres_backup()
    except BackupError:
        pass  # The durable status contains the failure for the UI.


def trigger_backup_async():
    lock = _lock()
    try:
        lock.acquire()
    except Timeout:
        return False
    state = _initial_state()
    try:
        _write_json(BACKUP_DIR / ".state.json", state)
        app = current_app._get_current_object()
        threading.Thread(target=run_backup_async, args=(lock, state, app), daemon=True).start()
    except Exception:
        lock.release()
        raise
    return True


def get_backup_state():
    state = dict(running=False, last_file=None, last_error=None, warnings=[], destinations={})
    state.update(_read_json(BACKUP_DIR / ".state.json"))
    if state['running']:
        lock = _lock()
        try:
            with lock:
                state.update(_read_json(BACKUP_DIR / ".state.json"))
                if state['running']:
                    state.update(running=False, last_error="O processo de backup foi interrompido. Gere uma nova cópia.")
        except Timeout:
            pass
    return state


def start_daily_backup_scheduler():
    global _scheduler_started
    if _scheduler_started:
        return
    app = current_app._get_current_object()
    def daily():
        with app.app_context():
            run_postgres_backup()
    if scheduler.get_job("daily_backup_0500") is None:
        scheduler.add_job(daily, trigger="cron", hour=5, minute=0, timezone=TIMEZONE,
                          id="daily_backup_0500", replace_existing=True, max_instances=1, coalesce=True)
    if not scheduler.running:
        scheduler.start()
    _scheduler_started = True


def list_backups():
    ensure_backup_dir()
    backups = {}
    for path in BACKUP_DIR.iterdir():
        if not path.is_file() or not path.name.endswith((".sql", ".sql.gz", ".zip")):
            continue
        info = path.stat()
        manifest = _read_json(path.with_suffix(path.suffix + ".json"))
        copies = ['Local'] + [name + ' (confirmado no envio)' for name, result in manifest.get('destinations', {}).items() if result.get('status') == 'ok']
        backups[path.name] = dict(name=path.name, path=str(path), size_bytes=info.st_size,
                                  modified_at=datetime.fromtimestamp(info.st_mtime, TZ), is_cloud=len(copies)>1,
                                  copies=copies, warnings=manifest.get('warnings', []), sha256=manifest.get('sha256'))
    try:
        with _dropbox_client() as dbx:
            result = dbx.files_list_folder("/backups")
            while True:
                for entry in result.entries:
                    if isinstance(entry, dropbox.files.FileMetadata) and entry.name.endswith((".sql", ".sql.gz", ".zip")):
                        if entry.name not in backups:
                            backups[entry.name] = dict(name=entry.name, path=entry.path_display, size_bytes=entry.size,
                                modified_at=entry.client_modified.replace(tzinfo=ZoneInfo('UTC')).astimezone(TZ),
                                is_cloud=True, copies=['Dropbox'], warnings=[])
                        elif not any(copy.startswith('Dropbox') for copy in backups[entry.name]['copies']):
                            backups[entry.name]['copies'].append('Dropbox')
                            backups[entry.name]['is_cloud'] = True
                if not result.has_more:
                    break
                result = dbx.files_list_folder_continue(result.cursor)
    except Exception:
        logger.warning("Listagem do Dropbox indisponível; exibindo histórico local de backups.")
    return sorted(backups.values(), key=lambda item: item['modified_at'], reverse=True)
