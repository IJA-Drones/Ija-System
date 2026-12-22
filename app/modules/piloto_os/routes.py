from app.shared.edit_control import EditConflict
from app.modules.auditoria.diagnostics import record_exception
from sqlalchemy.orm.exc import StaleDataError
from app.modules.gestao_ti.permissions import route_access
from app.modules.gestao_ti.permissions import active_configuration, can_manage_os_media
import hashlib
import json
import mimetypes
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import threading
import time
import uuid
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from functools import wraps
from contextlib import contextmanager
import fcntl
from datetime import datetime, timezone
from urllib.parse import quote, unquote, urlsplit

import requests
from flask import abort, current_app, flash, g, jsonify, redirect, render_template, request, send_file, url_for
from flask_login import current_user, login_required
from sqlalchemy.exc import IntegrityError, OperationalError, SQLAlchemyError
from sqlalchemy.orm import lazyload
from werkzeug.exceptions import HTTPException
from werkzeug.utils import secure_filename

from app.modules.piloto_os.upload_queue import (
    LEASE_SECONDS, QUEUE_MESSAGE, STOP_MESSAGE, STOP_STATES, UploadQueue,
)
from app.extensions import db, scheduler
from app.models import OrdemServico, Solicitacao
from app.modules.piloto_checklists.lembretes import lembrete_pendente_na_home
from app.modules.piloto_os.dosagem import build_piloto_dosagem_context, salvar_piloto_dosagem_planejada
from app.modules.piloto_os.exporters import build_admin_os_excel_v2_export, build_admin_os_pdf_v2_export
from app.modules.piloto_os.service import (
    OS_IMAGE_EXTENSIONS,
    PilotoOsError,
    build_admin_os_form_context,
    build_piloto_os_form_context,
    build_piloto_os_context,
    build_piloto_os_historico_context,
    concluir_os_piloto,
    get_os_complementary_image_path_for_user,
    get_os_principal_image_path_for_user,
    get_os_video_path_for_user,
    get_piloto_drone_payload,
    is_piloto_os_user,
    salvar_admin_os_form,
    salvar_piloto_os_form,
)
from app.shared.access import ADMIN_PANEL_VIEW_TYPES, VEICULOS_SUPERVISOR_USER_TYPES, can_access_regiao, is_dev_user, normalize_role
from app.shared.skybox import (
    SkyboxError,
    SkyboxFileNotFoundError,
    build_os_media_remote_path,
    build_os_video_remote_path,
    build_skybox_marker,
    is_skybox_path,
    skybox_enabled,
    stream_skybox_file,
)


WEBDAV_MARKER_PREFIX = "webdav://"
DEFAULT_WEBDAV_CONNECT_TIMEOUT_SECONDS = 30
DEFAULT_WEBDAV_TRANSFER_TIMEOUT_SECONDS = 3600
DEFAULT_WEBDAV_UPLOAD_CHUNK_SIZE_BYTES = 1024 * 1024
DEFAULT_VIDEO_CONVERSION_TIMEOUT_SECONDS = 7200
MEDIA_STORAGE_UNAVAILABLE_MESSAGE = (
    "Nao foi possivel acessar o armazenamento de midias agora. "
    "Tente novamente em instantes."
)
MEDIA_DATABASE_ERROR_MESSAGE = (
    "A midia foi processada, mas nao foi possivel atualizar o registro da OS. "
    "Atualize a pagina e tente novamente."
)
MEDIA_UNEXPECTED_ERROR_MESSAGE = (
    "Nao foi possivel concluir esta acao agora. "
    "Tente novamente em instantes."
)
VIDEO_BACKGROUND_UPLOAD_CHUNK_SIZE_BYTES = 1024 * 1024
VIDEO_BROWSER_PART_BYTES = 16 * 1024 * 1024
VIDEO_UPLOAD_EXTENSIONS = {"mp4", "mov", "webm", "m4v", "lrf"}
VIDEO_UPLOAD_FORMAT_MESSAGE = "Formatos aceitos: MP4, MOV, WEBM, M4V e LRF/DJI."
VIDEO_BACKGROUND_UPLOAD_LOCK = threading.Lock()
VIDEO_BACKGROUND_UPLOAD_SCHEDULED = set()
VIDEO_BACKGROUND_UPLOAD_EXECUTOR = ThreadPoolExecutor(
    max_workers=max(4, int(os.getenv("VIDEO_BACKGROUND_UPLOAD_WORKERS", "4")))
)


def _require_piloto():
    if not route_access(current_user, normalize_role(getattr(current_user, 'tipo_usuario', None)) in {'piloto', 'equipe_oceano', *VEICULOS_SUPERVISOR_USER_TYPES}):
        abort(403)


def _safe_local_redirect(default_endpoint):
    target = (request.form.get("next") or request.args.get("next") or "").strip()
    parsed = urlsplit(target)

    if target.startswith("/") and not target.startswith("//") and not parsed.scheme and not parsed.netloc:
        return redirect(target)

    return redirect(url_for(default_endpoint))


def _require_admin_os_view():
    if not route_access(current_user, getattr(current_user, 'tipo_usuario', None) in ADMIN_PANEL_VIEW_TYPES):
        abort(403)


def _require_admin_os_export():
    if not route_access(current_user, getattr(current_user, 'tipo_usuario', None) in ADMIN_PANEL_VIEW_TYPES):
        abort(403)


def _ensure_os_region_access(os_id):
    from app.shared.access import apply_solicitacao_prefeitura_scope, apply_solicitacao_regiao_scope
    query = apply_solicitacao_regiao_scope(apply_solicitacao_prefeitura_scope(Solicitacao.query, current_user), current_user)
    solicitacao = (
        query
        .options(
            db.selectinload(Solicitacao.usuario),
        )
        .filter(Solicitacao.id == os_id).first_or_404()
    )
    pedido_regiao = getattr(getattr(solicitacao, "usuario", None), "regiao", None)
    if not can_access_regiao(current_user, pedido_regiao):
        abort(403)


def _query_args_without_page():
    args = request.args.to_dict(flat=True)
    args.pop("page", None)
    return args


def _send_local_os_media(media_path, *, as_attachment=False, image_os_id=None):
    static_root = os.path.realpath(os.path.join(current_app.root_path, "static"))
    relative = str(media_path or "").replace("\\", "/")
    abs_path = os.path.realpath(os.path.join(static_root, relative))
    if os.path.commonpath([static_root, abs_path]) != static_root:
        abort(404)
    if not os.path.isfile(abs_path):
        # Older forms kept the local path after mirroring the same image to Skybox.
        # A replacement instance can lose its local disk but retain that exact copy.
        name = os.path.basename(relative)
        if (
            image_os_id is not None
            and relative == f"uploads/os/{image_os_id}/{name}"
            and secure_filename(name) == name
            and Path(name).suffix.lower()[1:] in OS_IMAGE_EXTENSIONS
            and skybox_enabled()
        ):
            marker = build_skybox_marker(build_os_media_remote_path(image_os_id, name))
            return _send_os_media(marker, as_attachment=as_attachment)
        abort(404)

    response = send_file(
        abs_path,
        mimetype=mimetypes.guess_type(abs_path)[0] or "application/octet-stream",
        as_attachment=as_attachment,
        download_name=os.path.basename(abs_path),
        conditional=True,
    )
    response.cache_control.private = True
    response.cache_control.max_age = 86400
    return response


def _send_os_media(media_path, *, as_attachment=False, image_os_id=None):
    if _is_webdav_path(media_path):
        try:
            return _stream_webdav_file(
                media_path, request.headers.get("Range"), as_attachment=as_attachment, image=image_os_id is not None
            )
        except requests.Timeout as exc:
            record_exception(exc)
            current_app.logger.warning("Tempo esgotado ao ler mídia da OS pelo WebDAV (%s).", type(exc).__name__)
            abort(504)
        except (requests.RequestException, RuntimeError) as exc:
            record_exception(exc)
            current_app.logger.error(
                "Armazenamento WebDAV da OS indisponível (%s, HTTP %s).",
                type(exc).__name__, getattr(getattr(exc, "response", None), "status_code", "-"),
            )
            abort(503)

    if is_skybox_path(media_path):
        try:
            return stream_skybox_file(
                media_path,
                request.headers.get("Range"),
                as_attachment=as_attachment,
                conditional_headers=request.headers,
            )
        except SkyboxFileNotFoundError:
            abort(404)
        except requests.Timeout as exc:
            record_exception(exc)
            current_app.logger.warning("Tempo esgotado ao ler mídia da OS pelo Skybox.")
            abort(504)
        except (SkyboxError, requests.RequestException) as exc:
            record_exception(exc)
            current_app.logger.warning("Armazenamento Skybox da OS indisponível (%s).", type(exc).__name__)
            abort(503)

    return _send_local_os_media(media_path, as_attachment=as_attachment, image_os_id=image_os_id)


def _setting(*names):
    for name in names:
        value = current_app.config.get(name) or os.getenv(name)
        if value:
            return value
    return None


def _setting_int(name, default):
    raw_value = current_app.config.get(name) or os.getenv(name)
    if raw_value in (None, ""):
        return default
    try:
        return int(raw_value)
    except (TypeError, ValueError):
        return default


def _webdav_timeout():
    connect_timeout = _setting_int(
        "WEBDAV_CONNECT_TIMEOUT_SECONDS",
        DEFAULT_WEBDAV_CONNECT_TIMEOUT_SECONDS,
    )
    transfer_timeout = _setting_int(
        "WEBDAV_TRANSFER_TIMEOUT_SECONDS",
        DEFAULT_WEBDAV_TRANSFER_TIMEOUT_SECONDS,
    )
    return connect_timeout, None if transfer_timeout <= 0 else transfer_timeout


def _webdav_upload_chunk_size():
    return _setting_int(
        "WEBDAV_UPLOAD_CHUNK_SIZE_BYTES",
        DEFAULT_WEBDAV_UPLOAD_CHUNK_SIZE_BYTES,
    )


def _video_conversion_timeout_seconds():
    return _setting_int(
        "VIDEO_CONVERSION_TIMEOUT_SECONDS",
        DEFAULT_VIDEO_CONVERSION_TIMEOUT_SECONDS,
    )


def _webdav_config():
    base_url = (_setting("WEBDAV_URL", "SKYBOX_WEBDAV_URL") or "").strip().rstrip("/")
    username = (_setting("WEBDAV_USER", "SKYBOX_USERNAME") or "").strip()
    password = _setting("WEBDAV_PASS", "SKYBOX_APP_PASSWORD") or ""
    if not base_url or not username or not password:
        raise RuntimeError("WEBDAV_URL, WEBDAV_USER e WEBDAV_PASS precisam estar configurados.")
    return base_url, (username, password)


def _is_webdav_path(value):
    return str(value or "").startswith(WEBDAV_MARKER_PREFIX)


def _media_content_type(remote_path, upstream_content_type=None):
    extension = os.path.splitext(str(remote_path or ""))[1].lower()
    if extension == ".lrf":
        return "video/mp4"

    guessed = mimetypes.guess_type(remote_path)[0]
    upstream = (upstream_content_type or "").split(";", 1)[0].strip().lower()
    if guessed and upstream in {"", "application/octet-stream", "binary/octet-stream"}:
        return guessed
    return upstream_content_type or guessed or "application/octet-stream"


def _clean_webdav_remote_path(value):
    parts = [part.strip() for part in str(value or "").replace("\\", "/").split("/") if part.strip()]
    if any(part in {".", ".."} for part in parts):
        abort(404)
    return "/".join(parts)


def _webdav_base_dir():
    return _clean_webdav_remote_path(
        _setting("WEBDAV_BASE_DIR", "SKYBOX_BASE_DIR") or "dados ordens de servi\u00e7o"
    )


def _build_webdav_os_remote_path(os_id, file_name=None):
    parts = [_webdav_base_dir(), str(os_id)]
    if file_name:
        parts.append(file_name)
    return "/".join(part for part in parts if part)


def _build_webdav_marker(os_id, file_name):
    return f"{WEBDAV_MARKER_PREFIX}{_build_webdav_os_remote_path(os_id, file_name)}"


def _webdav_remote_path_from_marker(value):
    remote_path = str(value or "")[len(WEBDAV_MARKER_PREFIX):].replace("\\", "/")
    remote_path = _clean_webdav_remote_path(remote_path)
    if not remote_path:
        abort(404)
    return remote_path


def _webdav_url_for_remote_path(remote_path):
    base_url, _auth = _webdav_config()
    encoded = "/".join(quote(part, safe="") for part in str(remote_path or "").split("/") if part)
    return f"{base_url}/{encoded}" if encoded else base_url


def _delete_webdav_file(value):
    from app.shared.file_recovery import track
    if track('webdav', _webdav_remote_path_from_marker(value), action='delete'):
        return
    _base_url, auth = _webdav_config()
    remote_path = _webdav_remote_path_from_marker(value)
    response = requests.delete(
        _webdav_url_for_remote_path(remote_path),
        auth=auth,
        timeout=_webdav_timeout(),
    )
    if response.status_code not in (200, 202, 204, 404):
        raise requests.RequestException(f"Falha ao remover arquivo do WebDAV ({response.status_code}).")


def _content_disposition(remote_path, *, as_attachment=False):
    disposition = "attachment" if as_attachment else "inline"
    return f'{disposition}; filename="{os.path.basename(remote_path)}"'


def _open_webdav_file(remote_path, auth, headers, *, image):
    url = _webdav_url_for_remote_path(remote_path)
    timeout = _webdav_timeout()
    if image:
        # Only retry the idempotent GET before any bytes reach the browser.
        # The video transfer timeout can be an hour, far too long for a thumbnail.
        connect, read = timeout
        timeout = min(connect, 8), min(read or 30, 30)
        try:
            response = requests.get(url, auth=auth, headers=headers, stream=True, timeout=timeout)
        except requests.exceptions.SSLError:
            raise
        except (requests.ConnectionError, requests.Timeout):
            pass
        else:
            if response.status_code not in (408, 502, 503, 504) or response.headers.get('Retry-After'):
                return response
            response.close()
        current_app.logger.info("Repetindo leitura de imagem da OS após falha transitória no WebDAV.")
    return requests.get(url, auth=auth, headers=headers, stream=True, timeout=timeout)


def _stream_webdav_file(value, range_header=None, *, as_attachment=False, image=False):
    _base_url, auth = _webdav_config()
    headers = {}
    if range_header:
        headers["Range"] = range_header
    for header in ("If-None-Match", "If-Modified-Since"):
        if request.headers.get(header):
            headers[header] = request.headers[header]

    remote_path = _webdav_remote_path_from_marker(value)
    upstream = _open_webdav_file(remote_path, auth, headers, image=image)
    if upstream.status_code in (404, 410):
        upstream.close()
        abort(404)
    if upstream.status_code == 304:
        upstream.close()
        response_headers = {"Cache-Control": "private, max-age=86400"}
        for header in ("Last-Modified", "ETag"):
            if upstream.headers.get(header):
                response_headers[header] = upstream.headers[header]
        return current_app.response_class(status=304, headers=response_headers)
    if upstream.status_code not in (200, 206):
        status_code = upstream.status_code
        upstream.close()
        if status_code in (408, 504):
            raise requests.Timeout(f"Tempo esgotado no WebDAV ({status_code}).")
        raise requests.RequestException(f"Falha ao baixar arquivo do WebDAV ({status_code}).", response=upstream)

    if range_header and upstream.status_code == 200:
        ranged_response = _build_webdav_range_response_from_full_upstream(
            upstream,
            remote_path,
            range_header,
            as_attachment=as_attachment,
        )
        if ranged_response is not None:
            return ranged_response

    def generate():
        with upstream:
            for chunk in upstream.iter_content(chunk_size=1024 * 1024):
                if chunk:
                    yield chunk

    return current_app.response_class(
        generate(),
        status=upstream.status_code,
        headers={
            key: value
            for key, value in {
                "Content-Type": _media_content_type(remote_path, upstream.headers.get("Content-Type")),
                "Content-Length": upstream.headers.get("Content-Length"),
                "Content-Range": upstream.headers.get("Content-Range"),
                "Accept-Ranges": upstream.headers.get("Accept-Ranges") or "bytes",
                "Last-Modified": upstream.headers.get("Last-Modified"),
                "ETag": upstream.headers.get("ETag"),
                "Content-Disposition": _content_disposition(remote_path, as_attachment=as_attachment),
                "Cache-Control": "private, max-age=86400",
            }.items()
            if value
        },
        direct_passthrough=True,
    )


def _parse_range_header(range_header, total_size):
    if not range_header or not str(range_header).startswith("bytes="):
        return None
    if not total_size or total_size <= 0:
        return None

    range_value = str(range_header).split("=", 1)[1].split(",", 1)[0].strip()
    if "-" not in range_value:
        return None

    start_raw, end_raw = range_value.split("-", 1)
    try:
        if start_raw == "":
            suffix_length = int(end_raw)
            if suffix_length <= 0:
                return None
            start = max(total_size - suffix_length, 0)
            end = total_size - 1
        else:
            start = int(start_raw)
            end = int(end_raw) if end_raw else total_size - 1
    except ValueError:
        return None

    if start < 0 or start >= total_size:
        return None
    end = min(end, total_size - 1)
    if end < start:
        return None
    return start, end


def _build_webdav_range_response_from_full_upstream(upstream, remote_path, range_header, *, as_attachment=False):
    try:
        total_size = int(upstream.headers.get("Content-Length") or 0)
    except (TypeError, ValueError):
        total_size = 0

    parsed_range = _parse_range_header(range_header, total_size)
    if parsed_range is None:
        return None

    start, end = parsed_range
    response_length = end - start + 1
    content_type = _media_content_type(remote_path, upstream.headers.get("Content-Type"))

    def generate():
        remaining_skip = start
        remaining_send = response_length
        with upstream:
            for chunk in upstream.iter_content(chunk_size=1024 * 1024):
                if not chunk:
                    continue
                if remaining_skip:
                    if len(chunk) <= remaining_skip:
                        remaining_skip -= len(chunk)
                        continue
                    chunk = chunk[remaining_skip:]
                    remaining_skip = 0
                if remaining_send <= 0:
                    break
                if len(chunk) > remaining_send:
                    chunk = chunk[:remaining_send]
                remaining_send -= len(chunk)
                yield chunk
                if remaining_send == 0:
                    break

    return current_app.response_class(
        generate(),
        status=206,
        headers={
            "Content-Type": content_type,
            "Content-Length": str(response_length),
            "Content-Range": f"bytes {start}-{end}/{total_size}",
            "Accept-Ranges": "bytes",
            "Content-Disposition": _content_disposition(remote_path, as_attachment=as_attachment),
        },
        direct_passthrough=True,
    )


def _build_upload_context(os_id):
    if getattr(current_user, "tipo_usuario", None) in ADMIN_PANEL_VIEW_TYPES or (active_configuration(current_user) is not None and getattr(current_user, "tipo_usuario", None) not in {"piloto", "equipe_oceano", *VEICULOS_SUPERVISOR_USER_TYPES}):
        context = build_admin_os_form_context(current_user, os_id)
    else:
        _require_piloto()
        context = build_piloto_os_form_context(current_user, os_id)

    if not can_manage_os_media(current_user, context):
        abort(403)
    from app.shared.edit_control import check_available
    check_available("solicitacao", os_id)
    return context


def _media_error_response(message=MEDIA_UNEXPECTED_ERROR_MESSAGE, status=500):
    return jsonify({"success": False, "error": message}), status


def _build_stream_upload_file_name(os_id, media_prefix, *, encoded_name=None, content_type=None):
    encoded_name = (encoded_name if encoded_name is not None else request.headers.get("X-File-Name") or "").strip()
    if not encoded_name:
        return None

    decoded_name = unquote(encoded_name).strip()
    original_file_name = secure_filename(decoded_name)
    if not original_file_name:
        return None

    _root, extension = os.path.splitext(original_file_name)
    if not extension:
        extension = mimetypes.guess_extension(content_type or request.headers.get("Content-Type") or "") or ""

    safe_prefix = secure_filename(str(media_prefix or "arquivo")).strip("_") or "arquivo"
    stamp = datetime.now().strftime("%Y%m%d%H%M%S%f")
    return secure_filename(f"{safe_prefix}_os_{os_id}_{stamp}{extension.lower()}")


def _validate_video_upload_extension(file_name):
    extension = os.path.splitext(str(file_name or ""))[1].lower().lstrip(".")
    if not extension or extension not in VIDEO_UPLOAD_EXTENSIONS:
        return f"Arquivo de video invalido. {VIDEO_UPLOAD_FORMAT_MESSAGE}"
    return None


def _upload_request_stream_to_webdav(os_id, media_prefix):
    file_name = _build_stream_upload_file_name(os_id, media_prefix)
    if not file_name:
        return None, None, jsonify({"success": False, "error": "Header X-File-Name ausente ou invalido."}), 400
    if media_prefix == "video":
        validation_error = _validate_video_upload_extension(file_name)
        if validation_error:
            return None, None, jsonify({"success": False, "error": validation_error}), 400

    _base_url, auth = _webdav_config()
    base_remote_path = _webdav_base_dir()
    folder_remote_path = _build_webdav_os_remote_path(os_id)
    file_remote_path = _build_webdav_os_remote_path(os_id, file_name)
    base_url = _webdav_url_for_remote_path(base_remote_path)
    folder_url = _webdav_url_for_remote_path(folder_remote_path)
    file_url = _webdav_url_for_remote_path(file_remote_path)
    content_type = _media_content_type(file_name, request.headers.get("Content-Type"))

    try:
        requests.request("MKCOL", base_url, auth=auth, timeout=_webdav_timeout())
        requests.request("MKCOL", folder_url, auth=auth, timeout=_webdav_timeout())
    except requests.RequestException:
        current_app.logger.info("MKCOL WebDAV ignorado para OS %s; a pasta pode ja existir.", os_id, exc_info=True)

    upload_headers = {"Content-Type": content_type}
    content_length = request.content_length
    if content_length is not None:
        upload_headers["Content-Length"] = str(content_length)

    def stream_chunks():
        chunk_size = max(64 * 1024, _webdav_upload_chunk_size())
        while True:
            chunk = request.stream.read(chunk_size)
            if not chunk:
                break
            yield chunk

    class SizedRequestStream:
        def __iter__(self):
            return stream_chunks()

        def __len__(self):
            return int(content_length or 0)

    upload_body = SizedRequestStream() if content_length is not None else stream_chunks()
    from app.shared.file_recovery import track
    track('webdav', file_remote_path)

    try:
        response = requests.put(
            file_url,
            data=upload_body,
            headers=upload_headers,
            auth=auth,
            timeout=_webdav_timeout(),
        )
    except requests.Timeout:
        return None, None, jsonify({
            "success": False,
            "error": "Tempo limite ao enviar o arquivo para o WebDAV. O Skybox/Nextcloud demorou demais para receber os dados.",
        }), 504
    except requests.RequestException as exc:
        current_app.logger.exception("Falha de conexao no upload WebDAV da OS %s para %s", os_id, file_url)
        return None, None, jsonify({
            "success": False,
            "error": MEDIA_STORAGE_UNAVAILABLE_MESSAGE,
        }), 502
    if response.status_code not in (200, 201, 204):
        current_app.logger.warning(
            "Falha no upload WebDAV da OS %s para %s: status=%s body=%s",
            os_id,
            file_url,
            response.status_code,
            response.text[:500],
        )
        return None, None, jsonify({
            "success": False,
            "error": MEDIA_STORAGE_UNAVAILABLE_MESSAGE,
            "status_code": response.status_code,
        }), 502

    return file_name, file_url, None, None


def _build_ordem_servico_upload_stub(solicitacao):
    return OrdemServico(
        solicitacao_id=solicitacao.id,
        equipe_id=solicitacao.equipe_id,
        identificador_os="",
        respondido_por="",
        respondido_em=None,
        situacao_aplicacao="",
        larva_visualizada="",
        retornar_proxima_semana_monitorar_larvas="NAO",
        distrito_administrativo=getattr(solicitacao, "distrito_administrativo", None) or "",
        nome_rf_ace_responsavel_os="",
        criadouro_os_tipo_volume="",
        data_aplicacao=None,
        hora_inicio_aplicacao=None,
        hora_termino_aplicacao=None,
        tratamento_adicional_realizado="",
        quantos_quais="",
        descricao_produto="",
        formulacao_produto="",
        dosagem_g_10l="",
        tipo_aplicacao="",
        quantidade_produto_administrada_ml=None,
        pulverizacao_area_l_ha=None,
        prefixo_aeronave_pulverizacao="",
        prefixo_aeronave_monitoramento="",
        quantidade_videos_registradas=None,
        quantidade_imagens_registradas=None,
        ponta_pulverizacao="",
        temperatura_c=None,
        umidade_relativa_pct=None,
        velocidade_vento_kmh=None,
        motivo_nao_realizacao="",
        observacoes="",
        piloto="",
        assinatura_piloto="",
        auxiliar="",
        proprietario_ou_preposto="",
        assinatura_proprietario_ou_preposto="",
        drone_id=None,
        drone_monitoramento_id=None,
        drone_denominacao="",
        drone_modelo="",
        drone_numero_serie="",
        drone_registro_anatel="",
        drone_registro_anac="",
        drone_monitoramento_denominacao="",
        drone_monitoramento_modelo="",
        drone_monitoramento_numero_serie="",
        drone_monitoramento_registro_anatel="",
        drone_monitoramento_registro_anac="",
    )


def _query_ordem_servico_for_upload(solicitacao_id, *, lock=False):
    query = (
        OrdemServico.query
        .options(lazyload("*"))
        .filter_by(solicitacao_id=solicitacao_id)
    )
    if lock:
        # Another upload may have changed the row while this session sent its file.
        query = query.populate_existing().with_for_update(of=OrdemServico)
    return query


def _upload_queue():
    return UploadQueue(_video_upload_root())


class _VideoUploadStopped(Exception):
    """Cooperative stop of this session only, including across Gunicorn workers."""


def _check_video_stop(sid):
    if sid and _upload_queue().stop_requested(sid):
        raise _VideoUploadStopped


def _video_stopped_response():
    return jsonify(success=False, code='video_upload_cancelled', error=STOP_MESSAGE), 409


def _queue_response(ticket):
    if ticket['state'] in STOP_STATES:
        return dict(success=True, session_id=ticket['id'], os_id=ticket['os_id'],
                    status='error', code='video_upload_cancelled', error=STOP_MESSAGE,
                    job_id=ticket.get('job_id'), message=STOP_MESSAGE)
    message = 'Enviando vídeo. Você pode continuar usando o Sistema. Mantenha o Sistema aberto.'
    if ticket['state'] == 'waiting':
        if ticket['waiting_for_own_upload']:
            message = 'Este vídeo começa depois do envio atual desta conta. Mantenha o Sistema aberto.'
        else:
            message = QUEUE_MESSAGE.format(position=ticket['position'])
    return {
        'success': True, 'session_id': ticket['id'], 'os_id': ticket['os_id'],
        'status': ticket['state'], 'queue_position': ticket.get('position', 0),
        'job_id': ticket.get('job_id'), 'max_active': 4,
        'message': message,
    }


def _queued_video_operation(fn):
    @wraps(fn)
    def guarded(session_id, **kwargs):
        queue = _upload_queue()
        ticket = queue.get(session_id) if os.path.isfile(queue.path) else None
        if not ticket or not re.fullmatch(r'[0-9a-f]{32}', session_id):
            return _missing_video_upload_session(session_id)
        if ticket['user_id'] != current_user.id:
            abort(403)
        if ticket['state'] in STOP_STATES:
            return _video_stopped_response()
        try:
            with queue.operation(session_id):
                ticket = _poll_owned_video_upload(queue, session_id)
                if not ticket:
                    return _missing_video_upload_session(session_id)
                if ticket['state'] in STOP_STATES:
                    return _video_stopped_response()
                if ticket['state'] == 'waiting':
                    return jsonify(**_queue_response(ticket), code='video_upload_queued'), 409
                if ticket['state'] == 'error':
                    return jsonify(success=False, code='video_upload_failed', error='O processamento foi interrompido. O vídeo foi mantido neste aparelho. Tente novamente.'), 409
                # Check the job before reading temporary parts. A late PUT
                # after assembly must not trigger a second upload.
                if ticket.get('job_id'):
                    if fn.__name__ == 'video_upload_session_complete':
                        return jsonify(success=True, job_id=ticket['job_id'], os_id=ticket['os_id']), 202
                    return jsonify(success=False, code='video_upload_processing', error='O vídeo já está em processamento.'), 409
                try:
                    response = fn(session_id, **kwargs)
                    _check_video_stop(session_id)
                    return response
                except _VideoUploadStopped:
                    _finish_video_stop(queue, session_id)
                    return _video_stopped_response()
        except RuntimeError as exc:
            if str(exc) != 'video_upload_busy':
                raise
            return jsonify(success=False, code='video_upload_busy', error='Uma parte deste vídeo ainda está sendo recebida. Aguarde.'), 409
    return guarded


def _poll_owned_video_upload(queue, session_id):
    try:
        return queue.poll(session_id, user_id=current_user.id)
    except PermissionError:
        abort(403)


def _video_resume_manifest(session):
    total = session['total_bytes']
    part_size = VIDEO_BROWSER_PART_BYTES
    if session['total_chunks'] != (total + part_size - 1) // part_size:
        raise ValueError('Este envio usa um tamanho de parte incompatível com a retomada pelo painel.')
    received = session.get('received_chunks', [])
    sizes = session.get('chunk_sizes', {})
    for index in received:
        expected = min(part_size, total - index * part_size)
        if index < 0 or expected <= 0 or sizes.get(str(index)) != expected:
            raise ValueError('As partes registradas deste envio estão inconsistentes.')
    return dict(session_id=session['id'], os_id=session['os_id'], total_bytes=total,
                part_size=part_size, received_chunks=received)


def _queued_legacy_video(fn):
    """Older direct-upload clients share the four slots; the current UI uses FIFO."""
    @wraps(fn)
    def guarded(os_id):
        _build_upload_context(os_id)
        queue = _upload_queue()
        sid = uuid.uuid4().hex
        try:
            queue.register(sid, current_user.id, os_id, sid)
        except ValueError as exc:
            return _media_error_response(str(exc), 409)
        ticket = queue.poll(sid)
        if ticket['state'] != 'active':
            queue.finish(sid, 'error')
            return jsonify(success=False, code='video_upload_queued', error='Os quatro envios estão ocupados. Use o botão de envio na OS para entrar na fila.'), 429
        g.video_queue_ticket_id = sid
        try:
            with queue.operation(sid):
                try:
                    _check_video_stop(sid)
                    response = fn(os_id)
                    _check_video_stop(sid)
                    return response
                except _VideoUploadStopped:
                    _finish_video_stop(queue, sid)
                    return _video_stopped_response()
        finally:
            ticket = queue.get(sid)
            if not ticket.get('job_id'):
                queue.finish(sid, 'error')
    return guarded


def _video_upload_jobs_dir():
    path = os.path.join(_video_upload_root(), "video_upload_jobs")
    os.makedirs(path, exist_ok=True)
    return path


def _video_upload_job_meta_path(job_id):
    return os.path.join(_video_upload_jobs_dir(), f"{job_id}.json")


def _video_upload_root():
    return current_app.config.get("VIDEO_UPLOAD_TEMP_DIR") or current_app.instance_path


def _video_upload_sessions_dir(*, create=True):
    path = os.path.join(_video_upload_root(), "video_upload_sessions")
    if create:
        os.makedirs(path, exist_ok=True)
    return path


def _video_upload_session_dir(session_id, *, create=True):
    path = os.path.join(_video_upload_sessions_dir(create=create), session_id)
    if create:
        os.makedirs(path, exist_ok=True)
    return path


def _video_upload_session_meta_path(session_id, *, create=True):
    return os.path.join(_video_upload_session_dir(session_id, create=create), "session.json")


def _write_json_file(path, payload):
    temp_path = f"{path}.tmp"
    with open(temp_path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=True)
    os.replace(temp_path, path)


def _read_json_file(path):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except FileNotFoundError:
        return None


def _now_epoch():
    return time.time()


def _set_video_upload_job(job_id, **updates):
    with VIDEO_BACKGROUND_UPLOAD_LOCK:
        path = _video_upload_job_meta_path(job_id)
        job = _read_json_file(path)
        if not job:
            return None
        job.update(updates)
        job["updated_at"] = _now_epoch()
        _write_json_file(path, job)
        return job


def _get_video_upload_job(job_id):
    with VIDEO_BACKGROUND_UPLOAD_LOCK:
        return _read_json_file(_video_upload_job_meta_path(job_id))


def _build_video_upload_status_from_os(os_id):
    if getattr(current_user, "tipo_usuario", None) in ADMIN_PANEL_VIEW_TYPES:
        context = build_admin_os_form_context(current_user, os_id)
    else:
        context = build_piloto_os_form_context(current_user, os_id)

    ordem = context.get("ordem")
    if getattr(ordem, "video", None):
        return {
            "success": True,
            "job_id": None,
            "status": "success",
            "progress": 100,
            "message": "Video enviado com sucesso.",
            "os_id": os_id,
            "file_name": os.path.basename(str(ordem.video or "").replace("\\", "/")),
            "media_url": url_for("main.os_video", os_id=os_id),
        }

    return {
        "success": True,
        "job_id": None,
        "status": "uploading",
        "progress": 1,
        "message": "Video ainda em processamento. Voce pode continuar usando o sistema.",
        "os_id": os_id,
        "file_name": None,
        "media_url": None,
    }


def _create_video_upload_job(
    *,
    os_id,
    user_id,
    file_name,
    original_name,
    content_type,
    temp_path,
    total_bytes,
    source_session_id=None,
    upload_started_at=None,
):
    from app.shared.edit_control import media_job_credentials
    edit_credentials = media_job_credentials()
    queue_ticket_id = source_session_id or getattr(g, "video_queue_ticket_id", None)
    job_id = uuid.uuid4().hex
    now = _now_epoch()
    with VIDEO_BACKGROUND_UPLOAD_LOCK:
        job = {
            "id": job_id,
            "os_id": os_id,
            "user_id": user_id,
            "file_name": file_name,
            "source_file_name": file_name,
            "original_name": original_name,
            "content_type": content_type,
            "temp_path": temp_path,
            "total_bytes": total_bytes,
            "source_session_id": source_session_id,
            "upload_started_at": upload_started_at,
            "queue_ticket_id": queue_ticket_id,
            **edit_credentials,
            "status": "queued",
            "progress": 0,
            "message": "Video recebido. Aguardando envio para o Skybox.",
            "error": None,
            "media_url": None,
            "created_at": now,
            "updated_at": now,
        }
        _write_json_file(_video_upload_job_meta_path(job_id), job)
    if queue_ticket_id:
        _upload_queue().processing(queue_ticket_id, job_id)
    return job_id


def _format_video_upload_error_message(exc):
    if isinstance(exc, requests.Timeout):
        return "Tempo limite ao enviar o video para o armazenamento remoto."
    if isinstance(exc, requests.RequestException):
        raw_message = str(exc).strip()
        return f"Falha de conexao com o armazenamento remoto. {raw_message}" if raw_message else (
            "Falha de conexao com o armazenamento remoto."
        )
    if isinstance(exc, SQLAlchemyError):
        return "O video foi enviado, mas houve falha ao atualizar o registro da OS no banco."
    if isinstance(exc, OSError):
        raw_message = str(exc).strip()
        return f"Falha ao ler o arquivo temporario do video. {raw_message}" if raw_message else (
            "Falha ao ler o arquivo temporario do video."
        )

    raw_message = str(exc).strip()
    if raw_message:
        return raw_message[:500]
    return "Nao foi possivel concluir o envio do video."


def _video_upload_chunk_file_path(session_id, chunk_index):
    return os.path.join(_video_upload_session_dir(session_id), f"chunk_{int(chunk_index):06d}.part")


def _get_video_upload_session(session_id):
    if not re.fullmatch(r"[0-9a-f]{32}", session_id):
        return None
    with VIDEO_BACKGROUND_UPLOAD_LOCK:
        return _read_json_file(_video_upload_session_meta_path(session_id, create=False))


def _missing_video_upload_session(session_id):
    current_app.logger.warning(
        "Sessao temporaria de video ausente: sessao=%s usuario_id=%s endpoint=%s servidor=%s",
        session_id, current_user.id, request.endpoint, socket.gethostname(),
    )
    return jsonify(success=False, code="video_upload_session_missing", error=(
        "O servidor perdeu a sessão temporária deste envio. "
        "É necessário reiniciar o envio do vídeo; mantenha o arquivo selecionado."
    )), 404


def _set_video_upload_session(session_id, **updates):
    with VIDEO_BACKGROUND_UPLOAD_LOCK:
        session = _read_json_file(_video_upload_session_meta_path(session_id, create=False))
        if not session:
            return None
        session.update(updates)
        session["updated_at"] = _now_epoch()
        _write_json_file(_video_upload_session_meta_path(session_id), session)
        return dict(session)


def _create_video_upload_session(*, os_id, user_id, file_name, original_name, content_type, total_bytes, total_chunks, client_id=None):
    session_id = uuid.uuid4().hex
    now = _now_epoch()
    _upload_queue().register(session_id, user_id, os_id, client_id or session_id)
    session_dir = _video_upload_session_dir(session_id)
    payload = {
        "id": session_id,
        "os_id": os_id,
        "user_id": user_id,
        "file_name": file_name,
        "original_name": original_name,
        "content_type": content_type,
        "total_bytes": int(total_bytes or 0),
        "total_chunks": int(total_chunks or 0),
        "uploaded_bytes": 0,
        "received_chunks": [],
        "chunk_sizes": {},
        "session_dir": session_dir,
        "status": "receiving",
        "created_at": now,
        "updated_at": now,
    }
    with VIDEO_BACKGROUND_UPLOAD_LOCK:
        _write_json_file(_video_upload_session_meta_path(session_id), payload)
    current_app.logger.info(
        "Sessao temporaria de video criada: sessao=%s usuario_id=%s os_id=%s servidor=%s",
        session_id, user_id, os_id, socket.gethostname(),
    )
    return payload


def _delete_video_upload_session(session_id):
    session_dir = os.path.join(_video_upload_sessions_dir(create=False), session_id)
    try:
        if os.path.isdir(session_dir):
            shutil.rmtree(session_dir)
    except OSError:
        current_app.logger.info("Falha ignorada ao remover sessao de upload de video %s.", session_id, exc_info=True)


def _save_video_chunk_request(session_id, chunk_index):
    chunk_path = _video_upload_chunk_file_path(session_id, chunk_index)
    total_bytes = 0
    chunk_size = max(64 * 1024, _webdav_upload_chunk_size())
    with open(chunk_path, "wb") as temp_file:
        while True:
            chunk = request.stream.read(chunk_size)
            if not chunk:
                break
            _check_video_stop(session_id)
            temp_file.write(chunk)
            total_bytes += len(chunk)
    return chunk_path, total_bytes


def _assemble_video_upload_session(session):
    session_id = session["id"]
    assembled_path = os.path.join(
        _video_upload_jobs_dir(),
        f"{session_id}_{session['file_name']}",
    )
    with open(assembled_path, "wb") as destination:
        for chunk_index in range(int(session["total_chunks"])):
            _check_video_stop(session_id)
            chunk_path = _video_upload_chunk_file_path(session_id, chunk_index)
            if not os.path.isfile(chunk_path):
                raise RuntimeError(f"Chunk {chunk_index + 1} do video nao foi recebido.")
            with open(chunk_path, "rb") as source:
                shutil.copyfileobj(source, destination, length=1024 * 1024)
    return assembled_path


def _save_video_request_to_temp(file_name):
    temp_path = os.path.join(_video_upload_jobs_dir(), f"{uuid.uuid4().hex}_{file_name}")
    total_bytes = 0
    chunk_size = max(64 * 1024, _webdav_upload_chunk_size())
    try:
        with open(temp_path, "wb") as temp_file:
            while chunk := request.stream.read(chunk_size):
                _check_video_stop(g.video_queue_ticket_id)
                temp_file.write(chunk)
                total_bytes += len(chunk)
    except _VideoUploadStopped:
        os.remove(temp_path)
        raise
    return temp_path, total_bytes


def _file_contains_bytes(path, needle, *, chunk_size=1024 * 1024):
    overlap = max(len(needle) - 1, 0)
    previous_tail = b""
    with open(path, "rb") as handle:
        while True:
            chunk = handle.read(chunk_size)
            if not chunk:
                break
            data = previous_tail + chunk
            if needle in data:
                return True
            previous_tail = data[-overlap:] if overlap else b""
    return False


def _ffmpeg_path():
    configured = (_setting("FFMPEG_PATH") or "").strip()
    if configured:
        return configured
    return shutil.which("ffmpeg")


def _converted_video_file_name(file_name):
    base_name = os.path.splitext(str(file_name or ""))[0]
    return f"{base_name}.mp4"


def _video_needs_mp4_conversion(file_name):
    return os.path.splitext(str(file_name or ""))[1].lower() != ".mp4"


def _convert_video_to_mp4(source_path, target_path, lock_fd, sid):
    ffmpeg_path = _ffmpeg_path()
    if not ffmpeg_path:
        raise RuntimeError(
            "Conversao de video indisponivel: ffmpeg nao foi encontrado no servidor."
        )

    command = [
        ffmpeg_path,
        "-y",
        "-i",
        source_path,
        "-c:v",
        "libx264",
        "-threads",
        "1",
        "-preset",
        "veryfast",
        "-crf",
        "23",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        "-c:a",
        "aac",
        "-b:a",
        "128k",
        target_path,
    ]

    try:
        deadline = time.monotonic() + _video_conversion_timeout_seconds()
        # ffmpeg keeps the conversion lock if its Gunicorn worker dies first.
        with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              text=True, pass_fds=(lock_fd,)) as process:
            try:
                while True:
                    _check_video_stop(sid)
                    try:
                        stdout, stderr = process.communicate(timeout=min(1, deadline - time.monotonic()))
                        break
                    except subprocess.TimeoutExpired:
                        if time.monotonic() >= deadline:
                            raise
            finally:
                if process.poll() is None:
                    process.kill()
                    process.communicate()
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(
            "Tempo limite ao converter o video para MP4 no servidor."
        ) from exc
    except OSError as exc:
        raise RuntimeError(
            f"Falha ao iniciar a conversao do video para MP4. {exc}"
        ) from exc

    if process.returncode != 0 or not os.path.isfile(target_path):
        ffmpeg_output = (stderr or stdout or "").strip().replace("\n", " ")
        if ffmpeg_output:
            ffmpeg_output = ffmpeg_output[:500]
            raise RuntimeError(
                f"Falha ao converter o video para MP4. ffmpeg: {ffmpeg_output}"
            )
        raise RuntimeError("Falha ao converter o video para MP4.")

    return target_path


def _validate_uploaded_video_file(temp_path, file_name):
    extension_error = _validate_video_upload_extension(file_name)
    if extension_error:
        return extension_error

    extension = os.path.splitext(str(file_name or ""))[1].lower()
    if extension in {".mp4", ".mov", ".m4v"} and not _file_contains_bytes(temp_path, b"moov"):
        return "O arquivo de video chegou incompleto ou corrompido. Envie novamente o video original."

    ffprobe_path = shutil.which("ffprobe")
    if not ffprobe_path:
        return None

    try:
        result = subprocess.run(
            [
                ffprobe_path,
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=codec_name",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                temp_path,
            ],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        current_app.logger.info("Validacao ffprobe ignorada para video %s.", file_name, exc_info=True)
        return None

    if result.returncode != 0:
        current_app.logger.warning(
            "Video invalido no upload %s: %s",
            file_name,
            (result.stderr or result.stdout or "").strip()[:500],
        )
        return "O arquivo de video chegou incompleto ou corrompido. Envie novamente o video original."

    return None


def _submit_video_upload_job(app, job_id, recovery_sid=None):
    with VIDEO_BACKGROUND_UPLOAD_LOCK:
        if job_id in VIDEO_BACKGROUND_UPLOAD_SCHEDULED:
            return
        VIDEO_BACKGROUND_UPLOAD_SCHEDULED.add(job_id)

    def finished(future):
        with VIDEO_BACKGROUND_UPLOAD_LOCK:
            VIDEO_BACKGROUND_UPLOAD_SCHEDULED.discard(job_id)
        try:
            future.result()
        except Exception:
            app.logger.exception("Falha no executor de vídeo. A fila verificará o trabalho novamente.")

    try:
        future = VIDEO_BACKGROUND_UPLOAD_EXECUTOR.submit(_run_video_upload_job, app, job_id, recovery_sid)
    except RuntimeError:
        with VIDEO_BACKGROUND_UPLOAD_LOCK:
            VIDEO_BACKGROUND_UPLOAD_SCHEDULED.discard(job_id)
        app.logger.warning("Executor de vídeo indisponível. O trabalho permanece na fila.", exc_info=True)
        return
    future.add_done_callback(finished)


def _recover_video_upload_jobs(app):
    with app.app_context():
        queue = _upload_queue()
        for ticket in queue.snapshot(history_limit=0):
            if ticket['state'] == 'cancelling':
                try:
                    _try_finish_video_stop(queue, ticket['id'])
                except (OSError, ValueError, sqlite3.Error):
                    app.logger.exception('Falha ao encerrar vídeo %s. Nova tentativa no próximo ciclo.', ticket['id'])
            elif ticket['state'] == 'processing':
                _submit_video_upload_job(app, ticket['job_id'], ticket['id'])


def schedule_video_upload_recovery(app):
    scheduler.add_job(_recover_video_upload_jobs, "interval", args=[app], seconds=10,
                      next_run_time=datetime.now(timezone.utc), id="video_upload_recovery",
                      replace_existing=True, coalesce=True, max_instances=1)
    if not scheduler.running:
        scheduler.start()


def _run_video_upload_job(app, job_id, recovery_sid=None):
    with app.app_context():
        queue = _upload_queue()
        sid = recovery_sid
        if sid is None:
            job = _get_video_upload_job(job_id)
            if not job:
                return
            sid = job['queue_ticket_id']
        try:
            with queue.operation(sid, blocking=recovery_sid is None):
                ticket = queue.get(sid)
                if not ticket or ticket['state'] != 'processing' or ticket['job_id'] != job_id:
                    return
                job = _get_video_upload_job(job_id) if job_id else None
                if job and job['status'] not in {'success', 'error'}:
                    try:
                        _run_video_upload_job_inner(job)
                        _check_video_stop(sid)
                    except _VideoUploadStopped:
                        _finish_video_stop(queue, sid)
                        return
                    job = _get_video_upload_job(job_id)
                if job:
                    _cleanup_video_upload_job(job)
                queue.finish(sid, 'success' if job and job['status'] == 'success' else 'error')
        except RuntimeError as exc:
            if str(exc) != 'video_upload_busy':
                raise


@contextmanager
def _video_conversion_slot(sid):
    # One conversion for the whole instance, across all Gunicorn workers.
    os.makedirs(_video_upload_root(), exist_ok=True)
    with open(os.path.join(_video_upload_root(), 'video_conversion.lock'), 'a') as handle:
        while True:
            _check_video_stop(sid)
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                time.sleep(0.5)
        try:
            yield handle.fileno()
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def _video_job_source_path(job):
    return os.path.join(_video_upload_jobs_dir(), os.path.basename(job['temp_path']))


def _video_job_conversion_path(job):
    return os.path.join(_video_upload_jobs_dir(), f"{job['id']}.converted.mp4")


def _cleanup_video_upload_job(job):
    for path in (_video_job_source_path(job), _video_job_conversion_path(job)):
        try:
            os.unlink(path)
        except FileNotFoundError:
            pass
        except OSError:
            current_app.logger.info("Falha ignorada ao limpar temporário de vídeo.", exc_info=True)
    if job.get('source_session_id'):
        _delete_video_upload_session(job['source_session_id'])


def _ticket_video_job(ticket):
    job_id = ticket.get('job_id')
    if not job_id or not re.fullmatch(r'[a-f0-9]{32}', job_id):
        return None
    job = _get_video_upload_job(job_id)
    if job is not None and (not isinstance(job, dict) or job.get('id') != job_id
                            or job.get('queue_ticket_id') != ticket['id'] or job.get('os_id') != ticket['os_id']
                            or job.get('source_session_id') not in (None, ticket['id'])
                            or not job.get('temp_path') or not job.get('status')):
        raise ValueError('Inconsistent video job')
    return job


def _finish_video_stop(queue, sid):
    """The caller owns the session lock. No other writer can still be using its temporary files."""
    ticket = queue.get(sid)
    if not ticket or ticket['state'] != 'cancelling':
        return
    job = _ticket_video_job(ticket)
    if job:
        _set_video_upload_job(job['id'], status='error', code='video_upload_cancelled',
                              message=STOP_MESSAGE, error=STOP_MESSAGE)
        _cleanup_video_upload_job(job)
    else:
        # Keep session.json for the history (file name and original start time).
        # A partial assembly may exist even before a job was registered.
        session_dir = Path(_video_upload_session_dir(sid, create=False))
        jobs_dir = Path(queue.root) / 'video_upload_jobs'
        for part in (*session_dir.glob('chunk_*.part'), *jobs_dir.glob(f'{sid}_*')):
            try:
                part.unlink(missing_ok=True)
            except OSError:
                current_app.logger.warning('Falha ao remover temporário do envio %s.', sid, exc_info=True)
    queue.finish_stop(sid)


def _try_finish_video_stop(queue, sid):
    if not re.fullmatch(r'[a-f0-9]{32}', sid):
        return False
    try:
        with queue.operation(sid, renew=False):
            _finish_video_stop(queue, sid)
            return True
    except RuntimeError as exc:
        if str(exc) != 'video_upload_busy':
            raise
        return False


def _send_video_upload_job(job, source_name, remote_path):
    job_id = job["id"]
    sid = job['queue_ticket_id']
    _check_video_stop(sid)
    source_path = _video_job_source_path(job)
    if os.path.getsize(source_path) != job["total_bytes"]:
        raise RuntimeError("O arquivo recebido está incompleto. Tente enviar o vídeo novamente.")
    upload_source_path = source_path
    converted = _video_needs_mp4_conversion(source_name)
    if converted:
        _set_video_upload_job(
            job_id, status="uploading", progress=2, error=None,
            message="Aguardando preparação do vídeo. Você pode continuar usando o Sistema.",
        )
        with _video_conversion_slot(sid) as lock_fd:
            _set_video_upload_job(job_id, message="Preparando vídeo para envio ao Skybox.")
            upload_source_path = _video_job_conversion_path(job)
            _convert_video_to_mp4(source_path, upload_source_path, lock_fd, sid)

    _set_video_upload_job(
        job_id, status="uploading", progress=12, error=None, remote_path=remote_path,
        message="Enviando vídeo para o Skybox.",
    )
    total_bytes = os.path.getsize(upload_source_path)
    file_url = _webdav_url_for_remote_path(remote_path)
    _base_url, auth = _webdav_config()
    try:
        parent_parts = []
        for part in remote_path.split("/")[:-1]:
            _check_video_stop(sid)
            parent_parts.append(part)
            requests.request(
                "MKCOL",
                _webdav_url_for_remote_path("/".join(parent_parts)),
                auth=auth,
                timeout=_webdav_timeout(),
            )
    except requests.RequestException:
        current_app.logger.info("MKCOL WebDAV ignorado para video em background da OS %s.", job["os_id"], exc_info=True)

    class ProgressFileStream:
        def __iter__(self):
            uploaded_bytes = 0
            with open(upload_source_path, "rb") as video_file:
                while chunk := video_file.read(VIDEO_BACKGROUND_UPLOAD_CHUNK_SIZE_BYTES):
                    _check_video_stop(sid)
                    uploaded_bytes += len(chunk)
                    progress = min(95, 12 + int((uploaded_bytes / total_bytes) * 83))
                    _set_video_upload_job(job_id, progress=progress, message=f"Enviando vídeo para o Skybox... {progress}%")
                    yield chunk

        def __len__(self):
            return total_bytes

    from app.shared.file_recovery import track

    # Retry the same WebDAV path under the file recovery lock. An interrupted
    # attempt may have left an incomplete object, or the journal may have cleaned it up.
    _check_video_stop(sid)
    track("webdav", remote_path)
    response = requests.put(
        file_url,
        data=ProgressFileStream(),
        headers={
            "Content-Type": "video/mp4" if converted else job.get("content_type") or "application/octet-stream",
            "Content-Length": str(total_bytes),
        },
        auth=auth,
        timeout=_webdav_timeout(),
    )
    if response.status_code not in (200, 201, 204):
        response_excerpt = (response.text or "").strip().replace("\n", " ")[:500]
        current_app.logger.warning(
            "Falha no upload de video background da OS %s: status=%s body=%s",
            job["os_id"], response.status_code, response_excerpt,
        )
        message = f"Falha ao enviar video para o Skybox (HTTP {response.status_code})."
        if response_excerpt:
            message += f" Resposta: {response_excerpt}"
        raise RuntimeError(message)


def _video_job_is_linked(job, marker):
    statement = db.select(OrdemServico.video).where(OrdemServico.solicitacao_id == job["os_id"])
    with db.engine.connect() as connection:
        return connection.execute(statement).scalar_one_or_none() == marker


def _link_video_upload_job(job, marker):
    from app.shared.edit_control import background_media_versions, prepare_background_media

    job_id = job["id"]
    os_id = job["os_id"]
    _set_video_upload_job(job_id, progress=97, message="Atualizando registro da OS.")
    edit_versions_before = prepare_background_media(job)
    solicitacao = db.session.get(Solicitacao, os_id)
    ordem, _error_response = _get_or_create_ordem_for_upload({"solicitacao": solicitacao}, lock=True)
    link_version = ordem.versao_edicao
    if job.get("link_version", link_version) != link_version:
        raise EditConflict("A OS mudou durante a retomada do vídeo. Revise a OS antes de tentar novamente.", reason="stale")
    ordem.video = marker
    if not ordem.quantidade_videos_registradas or ordem.quantidade_videos_registradas < 1:
        ordem.quantidade_videos_registradas = 1
    db.session.flush()
    # Save the exact version transition before committing. Recovery can
    # acknowledge a committed job without blessing later edits to the OS.
    _set_video_upload_job(
        job_id,
        link_version=link_version,
        edit_versions_before=edit_versions_before,
        edit_versions_after=background_media_versions(os_id),
    )
    db.session.commit()


def _run_video_upload_job_inner(job):
    job_id = job["id"]
    os_id = job["os_id"]
    sid = job['queue_ticket_id']
    # Older jobs changed file_name after conversion. Their staged filename
    # still has the original extension and can be used to repeat conversion.
    source_name = job.get("source_file_name") or re.sub(
        r"^[0-9a-f]{32}_", "", os.path.basename(job["temp_path"]),
    )
    file_name = _converted_video_file_name(source_name) if _video_needs_mp4_conversion(source_name) else source_name
    remote_path = job.get("remote_path") or build_os_video_remote_path(os_id, file_name)
    marker = build_skybox_marker(remote_path)
    try:
        if job["status"] != "uploading" or not _video_job_is_linked(job, marker):
            _send_video_upload_job(job, source_name, remote_path)
            with _upload_queue().operation('link-' + sid, blocking=True, renew=False):
                _check_video_stop(sid)
                _link_video_upload_job(job, marker)
    except _VideoUploadStopped:
        db.session.rollback()
        raise
    except (OperationalError, sqlite3.OperationalError):
        # The database may have lost the connection during commit. The next
        # worker checks the exact marker before it transfers or links again.
        db.session.rollback()
        raise
    except Exception as exc:
        db.session.rollback()
        current_app.logger.exception("Erro no upload de video em background da OS %s.", os_id)
        error_message = _format_video_upload_error_message(exc)
        _set_video_upload_job(job_id, status="error", message=error_message, error=error_message)
    else:
        _set_video_upload_job(
            job_id, status="success", progress=100, message="Video enviado com sucesso.",
            error=None, file_name=file_name, media_url=f"/os/{os_id}/video",
        )
    finally:
        db.session.info.pop("_edit_background_media", None)
        db.session.info.pop("_edit_background_direct", None)


def _get_or_create_ordem_for_upload(context, *, lock=False):
    solicitacao = context["solicitacao"]
    solicitacao_id = solicitacao.id

    with db.session.no_autoflush:
        ordem = _query_ordem_servico_for_upload(solicitacao_id, lock=lock).first()
    if ordem:
        return ordem, None

    ordem = _build_ordem_servico_upload_stub(solicitacao)
    db.session.add(ordem)
    try:
        db.session.flush()
    except IntegrityError:
        db.session.rollback()
        ordem = _query_ordem_servico_for_upload(solicitacao_id, lock=lock).first()
        if ordem is None:
            raise

    return ordem, None


def _parse_media_list(value):
    if not value:
        return []
    try:
        parsed = json.loads(value)
    except (TypeError, ValueError):
        return []
    if not isinstance(parsed, list):
        return []
    return [str(item) for item in parsed if item]


def _delete_os_media_path(os_id, media_path):
    if not media_path:
        return

    if _is_webdav_path(media_path):
        try:
            _delete_webdav_file(media_path)
        except requests.RequestException:
            current_app.logger.info("Falha ignorada ao remover arquivo WebDAV da OS %s.", os_id, exc_info=True)
        return

    if is_skybox_path(media_path):
        try:
            from app.shared.skybox import delete_skybox_file

            delete_skybox_file(media_path)
        except SkyboxError:
            current_app.logger.info("Falha ignorada ao remover arquivo Skybox da OS %s.", os_id, exc_info=True)
        return

    static_root = os.path.abspath(os.path.join(current_app.root_path, "static"))
    abs_path = os.path.abspath(os.path.join(static_root, str(media_path).replace("/", os.sep)))
    if os.path.commonpath([static_root, abs_path]) == static_root and os.path.isfile(abs_path):
        try:
            from app.shared.file_recovery import remove_file
            remove_file(abs_path)
        except OSError:
            current_app.logger.info("Falha ignorada ao remover arquivo local da OS %s.", os_id, exc_info=True)


def _redirect_from_piloto_os_error(exc, *, os_id=None):
    if exc.redirect_endpoint in {"main.piloto_os_formulario_view", "main.piloto_os_dosagem"} and os_id is not None:
        return redirect(url_for(exc.redirect_endpoint, os_id=os_id))
    return redirect(url_for(exc.redirect_endpoint))


def register_routes(bp):
    @bp.get('/dev/envios-videos', endpoint='dev_video_uploads')
    @login_required
    def dev_video_uploads():
        if not is_dev_user(current_user):
            abort(403)
        response = current_app.make_response(render_template('dev_video_uploads.html'))
        response.headers['Cache-Control'] = 'private, no-store'
        return response

    @bp.get('/dev/envios-videos/data', endpoint='dev_video_uploads_data')
    @login_required
    def dev_video_uploads_data():
        if not is_dev_user(current_user):
            abort(403)
        from app.modules.piloto_os.upload_monitor import build_upload_monitor
        try:
            response = jsonify(build_upload_monitor(_video_upload_root()))
        except (OSError, sqlite3.Error, SQLAlchemyError):
            db.session.rollback()
            current_app.logger.exception('Falha ao consultar o painel de envios de vídeos.')
            response = jsonify(error='Não foi possível consultar os envios agora. Tentaremos novamente automaticamente.')
            response.status_code = 503
        response.headers['Cache-Control'] = 'private, no-store'
        return response

    @bp.post('/dev/envios-videos/<session_id>/interromper', endpoint='dev_video_upload_stop')
    @login_required
    def dev_video_upload_stop(session_id):
        if not is_dev_user(current_user):
            abort(403)
        queue = _upload_queue()
        missing = 'Envio não encontrado. Atualize o painel.'
        if not re.fullmatch(r'[0-9a-f]{32}', session_id) or not os.path.isfile(queue.path):
            return _media_error_response(missing, 404)
        try:
            if not queue.get(session_id):
                return _media_error_response(missing, 404)
            # This short lock covers only the final OS commit, never the transfer.
            # Once the stop is acknowledged no worker can link this video later.
            with queue.operation('link-' + session_id, renew=False):
                ticket = queue.get(session_id)
                state = ticket['state']
                if state not in STOP_STATES:
                    if state not in {'waiting', 'active', 'processing'}:
                        return _media_error_response('Este envio já foi encerrado. Atualize o painel.', 409)
                    job = _ticket_video_job(ticket)
                    if job and (job['status'] in {'success', 'error'} or (
                            job.get('remote_path') and _video_job_is_linked(job, build_skybox_marker(job['remote_path'])))):
                        return _media_error_response('O envio já terminou ou o vídeo já está vinculado à OS.', 409)
                    state = queue.request_stop(session_id)
                    if state not in STOP_STATES:
                        return _media_error_response('Este envio já foi encerrado. Atualize o painel.', 409)
                    current_app.logger.info('Interrupção de envio solicitada: dev=%s os=%s sessao=%s',
                                            current_user.id, ticket['os_id'], session_id)
            if state == 'cancelled' or _try_finish_video_stop(queue, session_id):
                return jsonify(success=True, status='cancelled', message=STOP_MESSAGE)
            return jsonify(success=True, status='cancelling',
                           message='Interrupção solicitada. Aguarde o encerramento no servidor.'), 202
        except RuntimeError as exc:
            if str(exc) != 'video_upload_busy':
                raise
            return _media_error_response('A finalização está em andamento. Atualize o painel e confira a OS.', 409)
        except (OSError, ValueError, sqlite3.Error, SQLAlchemyError):
            current_app.logger.exception('Falha ao interromper envio de vídeo %s', session_id)
            return _media_error_response('Não foi possível confirmar a interrupção. Atualize o painel.', 503)

    @bp.route('/dev/envios-videos/<session_id>/retomar', methods=['GET', 'POST'], endpoint='dev_video_upload_resume')
    @login_required
    def dev_video_upload_resume(session_id):
        if not is_dev_user(current_user):
            abort(403)
        if not re.fullmatch(r'[0-9a-f]{32}', session_id):
            abort(404)
        queue = _upload_queue()
        if not os.path.isfile(queue.path):
            return _missing_video_upload_session(session_id)
        unavailable = 'Este envio já voltou a ficar ativo ou tem outro vídeo em andamento na mesma OS.'
        try:
            with queue.operation(session_id, renew=False):
                ticket = queue.get(session_id)
                session = _get_video_upload_session(session_id)
                if not ticket or not session:
                    return _missing_video_upload_session(session_id)
                if ticket['state'] not in {'active', 'waiting'} or ticket.get('job_id'):
                    return _media_error_response(unavailable, 409)
                already_taken = ticket['user_id'] == current_user.id and ticket['client_id'] == session_id
                if not already_taken and ticket['seen'] >= time.time() - LEASE_SECONDS:
                    return _media_error_response(unavailable, 409)
                _build_upload_context(ticket['os_id'])
                manifest = _video_resume_manifest(session)
                if request.method == 'POST':
                    proof = request.get_json(silent=True)
                    if not isinstance(proof, dict) or proof.get('size') != manifest['total_bytes']:
                        return _media_error_response('Selecione o arquivo original com o mesmo tamanho do vídeo registrado.', 400)
                    hashes = proof.get('hashes')
                    received = manifest['received_chunks']
                    if not isinstance(hashes, dict) or hashes.keys() != {str(index) for index in received}:
                        return _media_error_response('As partes do envio mudaram. Selecione o arquivo novamente.', 409)
                    if not received and secure_filename(str(proof.get('name') or '')) != session['original_name']:
                        return _media_error_response('Selecione o original com o nome registrado no envio.', 400)
                    for index in received:
                        digest = hashes[str(index)]
                        if not isinstance(digest, str) or not re.fullmatch(r'[0-9a-f]{64}', digest):
                            return _media_error_response('A verificação das partes está incompleta.', 400)
                        with open(_video_upload_chunk_file_path(session_id, index), 'rb') as part:
                            if (os.fstat(part.fileno()).st_size != session['chunk_sizes'][str(index)]
                                    or hashlib.file_digest(part, 'sha256').hexdigest() != digest):
                                return _media_error_response('O arquivo selecionado difere das partes já gravadas.', 409)
                    if not queue.take_over(session_id, current_user.id, session_id):
                        return _media_error_response(unavailable, 409)
                response = jsonify(success=True, **manifest)
                response.headers['Cache-Control'] = 'no-store'
                return response
        except PilotoOsError as exc:
            return _media_error_response(str(exc), 403)
        except ValueError as exc:
            return _media_error_response(str(exc), 409)
        except FileNotFoundError:
            return _media_error_response('Uma das partes gravadas está indisponível no servidor.', 409)
        except RuntimeError as exc:
            if str(exc) != 'video_upload_busy':
                raise
            return _media_error_response('Este envio está sendo usado. Aguarde e tente novamente.', 409)

    @bp.route("/piloto/os", methods=["GET"], endpoint="piloto_os")
    @login_required
    def piloto_os():
        _require_piloto()

        lembrete_checklist = None
        if normalize_role(current_user.tipo_usuario) == "piloto":
            try:
                lembrete_checklist = lembrete_pendente_na_home(current_user.id)
            except SQLAlchemyError:
                db.session.rollback()
                current_app.logger.exception("Falha ao sincronizar o lembrete semanal do piloto.")

        google_maps_key = (
            os.getenv("KEY_API_GOOGLE_MAPS")
            or current_app.config.get("GOOGLE_MAPS_API_KEY", "")
        )

        try:
            context = build_piloto_os_context(current_user, request.args, google_maps_key)
        except PilotoOsError as exc:
            flash(str(exc), exc.category)
            return redirect(url_for(exc.redirect_endpoint))

        if context["sem_equipe_ativa"]:
            flash("Voce ainda nao esta vinculado a nenhuma equipe ativa.", "warning")

        return render_template(
            "piloto_os.html",
            lembrete_checklist=lembrete_checklist,
            pedidos=context["pedidos"],
            anexos_por_os=context["anexos_por_os"],
            paginacao=context["paginacao"],
            status_ok=context["status_ok"],
            pilot_team_nome=context["pilot_team_nome"],
            pilot_team_regiao=context["pilot_team_regiao"],
            pilot_team_papel=context["pilot_team_papel"],
            pilot_regiao_principal=context["pilot_regiao_principal"],
            pilot_regiao_alternativa=context["pilot_regiao_alternativa"],
            google_maps_key=context["google_maps_key"],
            drones_equipe=context["drones_equipe"],
            baterias_equipe=context["baterias_equipe"],
            veiculos_equipe=context["veiculos_equipe"],
            busca=context["busca"],
            data_hoje=context["data_hoje"],
            pagination_args={k: v for k, v in request.args.items() if k != "page"},
        )

    @bp.route("/piloto/dosagem", methods=["GET"], endpoint="piloto_dosagem")
    @login_required
    def piloto_dosagem():
        _require_piloto()
        return render_template("piloto_dosagem.html", **build_piloto_dosagem_context(current_user))

    @bp.route("/piloto/os/<int:os_id>/dosagem", methods=["GET", "POST"], endpoint="piloto_os_dosagem")
    @login_required
    def piloto_os_dosagem(os_id):
        _require_piloto()

        if request.method == "POST":
            try:
                flash(
                    salvar_piloto_dosagem_planejada(
                        current_user,
                        os_id,
                        request.form.get("calculo_dosagem_planejado"),
                    ),
                    "success",
                )
                return redirect(url_for("main.piloto_os_dosagem", os_id=os_id))
            except PilotoOsError as exc:
                flash(str(exc), exc.category)
                return _redirect_from_piloto_os_error(exc, os_id=os_id)

        try:
            return render_template(
                "piloto_dosagem.html",
                **build_piloto_dosagem_context(current_user, os_id=os_id),
            )
        except PilotoOsError as exc:
            flash(str(exc), exc.category)
            return _redirect_from_piloto_os_error(exc, os_id=os_id)

    @bp.route("/piloto/os/historico", methods=["GET"], endpoint="piloto_os_historico")
    @login_required
    def piloto_os_historico():
        _require_piloto()

        try:
            context = build_piloto_os_historico_context(current_user, request.args)
        except PilotoOsError as exc:
            flash(str(exc), exc.category)
            return _redirect_from_piloto_os_error(exc)

        return render_template(
            "piloto_os_historico.html",
            **context,
        )

    @bp.route("/piloto/os/<int:os_id>/concluir", methods=["POST"], endpoint="piloto_concluir_os")
    @login_required
    def piloto_concluir_os(os_id):
        _require_piloto()

        try:
            flash(concluir_os_piloto(current_user, os_id), "success")
        except PilotoOsError as exc:
            flash(str(exc), exc.category)
            return _redirect_from_piloto_os_error(exc, os_id=os_id)

        return _safe_local_redirect("main.piloto_os")

    @bp.route("/piloto/os/formulario", methods=["GET"], endpoint="piloto_os_formulario_redirect")
    @login_required
    def piloto_os_formulario_redirect():
        _require_piloto()

        os_id = request.args.get("os_id", type=int) or request.args.get("solicitacao_id", type=int)
        if not os_id:
            flash("Selecione uma OS para preencher o formulario.", "info")
            return redirect(url_for("main.piloto_os"))

        return redirect(url_for("main.piloto_os_formulario_view", os_id=os_id))

    @bp.route("/piloto/os/<int:os_id>/formulario", methods=["GET", "POST"], endpoint="piloto_os_formulario_view")
    @login_required
    def piloto_os_formulario_view(os_id):
        _require_piloto()

        try:
            context = build_piloto_os_form_context(current_user, os_id)
        except PilotoOsError as exc:
            flash(str(exc), exc.category)
            return _redirect_from_piloto_os_error(exc, os_id=os_id)

        if request.method == "POST":
            if context["modo_visualizacao"]:
                flash("Esta OS ja foi concluida e nao pode mais ser editada pelo piloto.", "warning")
                return redirect(url_for("main.piloto_os_formulario_view", os_id=os_id))

            try:
                # 1. Salva os dados padrão da OS (Ordem de Serviço)
                msg_sucesso = salvar_piloto_os_form(
                    current_user,
                    os_id,
                    request.form,
                    request.files,
                    current_app.root_path,
                )

                flash(msg_sucesso, "success")
                return redirect(url_for("main.piloto_os"))

            except PilotoOsError as exc:
                flash(str(exc), exc.category)
                return _redirect_from_piloto_os_error(exc, os_id=os_id)
            except (EditConflict, StaleDataError):
                raise
            except Exception:
                from app.extensions import db

                db.session.rollback()
                current_app.logger.exception("Erro ao salvar formulario da OS %s", os_id)
                flash("Erro ao salvar o formulario. Verifique os campos e tente novamente.", "danger")

        return render_template(
            "piloto_os_formulario.html",
            **context,
            url_voltar=url_for("main.piloto_os"),
            form_action=url_for("main.piloto_os_formulario_view", os_id=os_id),
        )

    @bp.route("/os/<int:os_id>/video", methods=["GET"], endpoint="os_video")
    @login_required
    def os_video(os_id):
        try:
            video_path = get_os_video_path_for_user(current_user, os_id)
        except PilotoOsError as exc:
            abort(404 if "video" in str(exc).lower() else 403)

        return _send_os_media(video_path, as_attachment=request.args.get("download") == "1")

    @bp.route("/os/<int:os_id>/imagem-principal", methods=["GET"], endpoint="os_imagem_principal")
    @login_required
    def os_imagem_principal(os_id):
        try:
            image_path = get_os_principal_image_path_for_user(current_user, os_id)
        except PilotoOsError as exc:
            abort(404 if "foto" in str(exc).lower() or "imagem" in str(exc).lower() else 403)

        return _send_os_media(image_path, image_os_id=os_id)

    @bp.route("/os/<int:os_id>/imagem-complementar/<int:image_index>", methods=["GET"], endpoint="os_imagem_complementar")
    @login_required
    def os_imagem_complementar(os_id, image_index):
        try:
            image_path = get_os_complementary_image_path_for_user(current_user, os_id, image_index)
        except PilotoOsError as exc:
            abort(404 if "imagem" in str(exc).lower() else 403)

        return _send_os_media(image_path, image_os_id=os_id)

    @bp.route("/piloto/api/drone/<int:drone_id>", methods=["GET"], endpoint="piloto_api_drone")
    @login_required
    def piloto_api_drone(drone_id):
        _require_piloto()

        try:
            return jsonify(get_piloto_drone_payload(current_user, drone_id))
        except PilotoOsError as exc:
            return jsonify({"error": str(exc)}), 403

    @bp.route("/api/os/<int:os_id>/upload-stream", methods=["PUT"], endpoint="os_upload_stream")
    @login_required
    def os_upload_stream(os_id):
        try:
            context = _build_upload_context(os_id)
            _ordem_existente, error_response = _get_or_create_ordem_for_upload(context)
            if error_response is not None:
                return error_response
            db.session.commit()

            file_name, file_url, error_response, error_status = _upload_request_stream_to_webdav(os_id, "principal")
            if error_response is not None:
                return error_response, error_status

            ordem, error_response = _get_or_create_ordem_for_upload(context, lock=True)
            if error_response is not None:
                return error_response

            ordem.imagem_principal = _build_webdav_marker(os_id, file_name)
            if not ordem.quantidade_imagens_registradas or ordem.quantidade_imagens_registradas < 1:
                ordem.quantidade_imagens_registradas = 1
            db.session.commit()

            return jsonify({
                "success": True,
                "message": "Upload concluido com sucesso.",
                "file_name": file_name,
                "webdav_url": file_url,
                "media_url": url_for("main.os_imagem_principal", os_id=os_id),
            }), 201
        except RuntimeError:
            db.session.rollback()
            current_app.logger.exception("Configuracao de armazenamento indisponivel no upload principal da OS %s", os_id)
            return _media_error_response(MEDIA_STORAGE_UNAVAILABLE_MESSAGE, 500)
        except (EditConflict, StaleDataError):
            raise
        except SQLAlchemyError:
            db.session.rollback()
            current_app.logger.exception("Erro de banco no upload principal da OS %s", os_id)
            return _media_error_response(MEDIA_DATABASE_ERROR_MESSAGE, 500)
        except HTTPException:
            raise
        except Exception:
            db.session.rollback()
            current_app.logger.exception("Erro no upload stream da OS %s", os_id)
            return _media_error_response()

    @bp.route("/api/os/<int:os_id>/upload-video-stream", methods=["PUT"], endpoint="os_upload_video_stream")
    @login_required
    @_queued_legacy_video
    def os_upload_video_stream(os_id):
        try:
            context = _build_upload_context(os_id)
            _ordem_existente, error_response = _get_or_create_ordem_for_upload(context)
            if error_response is not None:
                return error_response
            db.session.commit()

            file_name, file_url, error_response, error_status = _upload_request_stream_to_webdav(os_id, "video")
            if error_response is not None:
                return error_response, error_status

            ordem, error_response = _get_or_create_ordem_for_upload(context, lock=True)
            if error_response is not None:
                return error_response

            ordem.video = _build_webdav_marker(os_id, file_name)
            if not ordem.quantidade_videos_registradas or ordem.quantidade_videos_registradas < 1:
                ordem.quantidade_videos_registradas = 1
            db.session.commit()

            return jsonify({
                "success": True,
                "message": "Upload do video concluido com sucesso.",
                "file_name": file_name,
                "webdav_url": file_url,
                "media_url": url_for("main.os_video", os_id=os_id),
            }), 201
        except RuntimeError:
            db.session.rollback()
            current_app.logger.exception("Configuracao de armazenamento indisponivel no upload de video da OS %s", os_id)
            return _media_error_response(MEDIA_STORAGE_UNAVAILABLE_MESSAGE, 500)
        except (EditConflict, StaleDataError):
            raise
        except SQLAlchemyError:
            db.session.rollback()
            current_app.logger.exception("Erro de banco no upload de video da OS %s", os_id)
            return _media_error_response(MEDIA_DATABASE_ERROR_MESSAGE, 500)
        except HTTPException:
            raise
        except Exception:
            db.session.rollback()
            current_app.logger.exception("Erro no upload stream do video da OS %s", os_id)
            return _media_error_response()

    @bp.route("/api/os/<int:os_id>/upload-video-background", methods=["PUT"], endpoint="os_upload_video_background")
    @login_required
    @_queued_legacy_video
    def os_upload_video_background(os_id):
        try:
            context = _build_upload_context(os_id)
            _ordem_existente, error_response = _get_or_create_ordem_for_upload(context)
            if error_response is not None:
                return error_response
            db.session.commit()

            file_name = _build_stream_upload_file_name(os_id, "video")
            if not file_name:
                return _media_error_response("Header X-File-Name ausente ou invalido.", 400)

            original_name = secure_filename(unquote((request.headers.get("X-File-Name") or "").strip()))
            content_type = _media_content_type(file_name, request.headers.get("Content-Type"))
            expected_bytes = request.content_length
            temp_path, total_bytes = _save_video_request_to_temp(file_name)
            if total_bytes <= 0:
                try:
                    os.remove(temp_path)
                except OSError:
                    pass
                return _media_error_response("Arquivo de video vazio ou invalido.", 400)
            if expected_bytes is not None and int(expected_bytes) != int(total_bytes):
                try:
                    os.remove(temp_path)
                except OSError:
                    pass
                return _media_error_response(
                    "O upload do video foi interrompido antes de terminar. Envie o arquivo novamente.",
                    400,
                )
            validation_error = _validate_uploaded_video_file(temp_path, file_name)
            if validation_error:
                try:
                    os.remove(temp_path)
                except OSError:
                    pass
                return _media_error_response(validation_error, 400)

            job_id = _create_video_upload_job(
                os_id=os_id,
                user_id=getattr(current_user, "id", None),
                file_name=file_name,
                original_name=original_name or file_name,
                content_type=content_type,
                temp_path=temp_path,
                total_bytes=total_bytes,
            )
            _submit_video_upload_job(current_app._get_current_object(), job_id)

            return jsonify({
                "success": True,
                "message": "Video recebido. O envio para o Skybox continuara em segundo plano.",
                "job_id": job_id,
                "os_id": os_id,
                "file_name": file_name,
                "progress": 0,
            }), 202
        except _VideoUploadStopped:
            raise
        except RuntimeError:
            db.session.rollback()
            current_app.logger.exception("Configuracao de armazenamento indisponivel no upload background de video da OS %s", os_id)
            return _media_error_response(MEDIA_STORAGE_UNAVAILABLE_MESSAGE, 500)
        except (EditConflict, StaleDataError):
            raise
        except SQLAlchemyError:
            db.session.rollback()
            current_app.logger.exception("Erro de banco ao preparar upload background de video da OS %s", os_id)
            return _media_error_response(MEDIA_DATABASE_ERROR_MESSAGE, 500)
        except HTTPException:
            raise
        except Exception:
            db.session.rollback()
            current_app.logger.exception("Erro ao iniciar upload background de video da OS %s", os_id)
            return _media_error_response()

    @bp.route("/api/os/<int:os_id>/upload-video-background/init", methods=["POST"], endpoint="os_upload_video_background_init")
    @login_required
    def os_upload_video_background_init(os_id):
        payload = request.get_json(silent=True) or {}
        client_id = str(payload.get('client_upload_id') or uuid.uuid4().hex)
        if not re.fullmatch(r'[0-9a-f]{32}', client_id):
            return _media_error_response('Identificação do envio inválida.', 400)
        with _upload_queue().operation('init-' + str(current_user.id) + '-' + client_id, blocking=True):
            existing = _upload_queue().find(current_user.id, client_id)
            if existing:
                if existing['os_id'] != os_id:
                    abort(403)
                _build_upload_context(os_id)
                return jsonify(_queue_response(_poll_owned_video_upload(_upload_queue(), existing['id']))), 200
            return _init_queued_video(os_id, client_id)

    def _init_queued_video(os_id, client_id):
        try:
            context = _build_upload_context(os_id)
            _ordem_existente, error_response = _get_or_create_ordem_for_upload(context)
            if error_response is not None:
                return error_response
            db.session.commit()

            payload = request.get_json(silent=True) or {}
            original_name = secure_filename(str(payload.get("file_name") or "").strip())
            content_type = str(payload.get("content_type") or "").strip()
            total_bytes = int(payload.get("total_bytes") or 0)
            total_chunks = int(payload.get("total_chunks") or 0)

            file_name = _build_stream_upload_file_name(
                os_id,
                "video",
                encoded_name=quote(original_name) if original_name else "",
                content_type=content_type,
            )
            if not file_name:
                return _media_error_response("Nome do arquivo de video ausente ou invalido.", 400)
            if total_bytes <= 0:
                return _media_error_response("Arquivo de video vazio ou invalido.", 400)
            if total_chunks <= 0:
                return _media_error_response("Quantidade de partes do video invalida.", 400)

            validation_error = _validate_video_upload_extension(file_name)
            if validation_error:
                return _media_error_response(validation_error, 400)

            session = _create_video_upload_session(
                os_id=os_id,
                user_id=getattr(current_user, "id", None),
                file_name=file_name,
                original_name=original_name or file_name,
                content_type=_media_content_type(file_name, content_type),
                total_bytes=total_bytes,
                total_chunks=total_chunks,
                client_id=client_id,
            )
            return jsonify(_queue_response(_upload_queue().poll(session['id']))), 201
        except (TypeError, ValueError):
            db.session.rollback()
            return _media_error_response("Metadados inválidos ou já existe um vídeo pendente para esta OS. Acompanhe o painel de vídeos.", 400)
        except RuntimeError:
            db.session.rollback()
            current_app.logger.exception("Configuracao de armazenamento indisponivel ao iniciar upload em partes da OS %s", os_id)
            return _media_error_response(MEDIA_STORAGE_UNAVAILABLE_MESSAGE, 500)
        except (EditConflict, StaleDataError):
            raise
        except SQLAlchemyError:
            db.session.rollback()
            current_app.logger.exception("Erro de banco ao iniciar upload em partes da OS %s", os_id)
            return _media_error_response(MEDIA_DATABASE_ERROR_MESSAGE, 500)
        except HTTPException:
            raise
        except Exception:
            db.session.rollback()
            current_app.logger.exception("Erro ao iniciar sessao de upload em partes da OS %s", os_id)
            return _media_error_response()

    @bp.route('/api/video-upload-sessions/<session_id>/cancel', methods=['POST'], endpoint='video_upload_session_cancel')
    @login_required
    def video_upload_session_cancel(session_id):
        if not re.fullmatch(r'[0-9a-f]{32}', session_id):
            abort(404)
        if not os.path.isfile(os.path.join(_video_upload_root(), 'video_admission.sqlite')):
            return jsonify(success=True)
        queue = _upload_queue()
        ticket = queue.get(session_id)
        if not ticket:
            return jsonify(success=True)
        if ticket['user_id'] != current_user.id:
            abort(403)
        if ticket['state'] in STOP_STATES:
            return jsonify(success=True)
        try:
            with queue.operation(session_id):
                ticket = _poll_owned_video_upload(queue, session_id)
                if ticket['state'] in STOP_STATES:
                    return jsonify(success=True)
                if ticket['state'] == 'processing':
                    return _media_error_response('O vídeo ainda está em processamento. Aguarde a conclusão antes de tentar novamente.', 409)
                if ticket['state'] == 'success':
                    return _media_error_response('O vídeo já foi concluído. Atualize a página para consultar o resultado.', 409)
                queue.finish(session_id, 'error')
                _delete_video_upload_session(session_id)
                return jsonify(success=True)
        except RuntimeError as exc:
            if str(exc) != 'video_upload_busy':
                raise
            return _media_error_response('Uma parte do vídeo ainda está sendo recebida. Aguarde e tente novamente.', 409)

    @bp.route('/api/video-upload-sessions/<session_id>/status', methods=['GET'], endpoint='video_upload_session_status')
    @login_required
    def video_upload_session_status(session_id):
        if not re.fullmatch(r'[0-9a-f]{32}', session_id):
            abort(404)
        if not os.path.isfile(os.path.join(_video_upload_root(), 'video_admission.sqlite')):
            return _missing_video_upload_session(session_id)
        queue = _upload_queue()
        ticket = queue.get(session_id)
        if not ticket:
            return _missing_video_upload_session(session_id)
        if ticket['user_id'] != current_user.id:
            abort(403)
        # Read the ticket again after the manifest: a worker may already
        # have removed the parts and published a job in the meantime.
        session = _get_video_upload_session(session_id)
        ticket = _poll_owned_video_upload(queue, session_id)
        if not ticket:
            return _missing_video_upload_session(session_id)
        result = _queue_response(ticket)
        if ticket['state'] in STOP_STATES:
            return jsonify(result), 200, {'Cache-Control': 'no-store'}
        if ticket['state'] == 'active' and queue.operation_in_progress(session_id):
            # A second page may have resumed before the previous request finished.
            # Wait for the writer to publish a consistent received_chunks manifest.
            result.update(operation_in_progress=True, message='Aguardando a confirmação da parte enviada.')
        if session:
            result['received_chunks'] = session.get('received_chunks', [])
            result['uploaded_bytes'] = session.get('uploaded_bytes', 0)
        elif not ticket.get('job_id') and not result.get('operation_in_progress'):
            queue.finish(session_id, 'error')
            return _missing_video_upload_session(session_id)
        if ticket.get('job_id'):
            job = _get_video_upload_job(ticket['job_id'])
            if job:
                result.update(status=job['status'], progress=job.get('progress', 0),
                              message=job.get('message', ''), error=job.get('error'),
                              media_url=job.get('media_url'), file_name=job.get('file_name'))
            else:
                result.update(status='error', error='O servidor perdeu o processamento deste vídeo. O arquivo foi mantido neste aparelho. Tente novamente.')
            if ticket['state'] == 'error':
                result.update(status='error', error='O processamento foi interrompido. O vídeo foi mantido neste aparelho. Tente novamente.')
        response = jsonify(result)
        response.headers['Cache-Control'] = 'no-store'
        return response

    @bp.route("/api/video-upload-sessions/<session_id>/chunks/<int:chunk_index>", methods=["PUT"], endpoint="video_upload_session_chunk")
    @login_required
    @_queued_video_operation
    def video_upload_session_chunk(session_id, chunk_index):
        session = _get_video_upload_session(session_id)
        if not session:
            # The owner was checked under the operation lock. Release this
            # ticket so a confirmed restart is not rejected as a duplicate.
            _upload_queue().finish(session_id, 'error')
            return _missing_video_upload_session(session_id)

        total_chunks = int(session.get("total_chunks") or 0)
        if chunk_index < 0 or chunk_index >= total_chunks:
            return _media_error_response("Parte do video fora do intervalo esperado.", 400)

        if chunk_index in session.get('received_chunks', []):
            return jsonify(success=True, session_id=session_id, chunk_index=chunk_index,
                           uploaded_bytes=session.get('uploaded_bytes', 0), message='Parte já recebida.')

        chunk_path = None
        try:
            chunk_path, chunk_bytes = _save_video_chunk_request(session_id, chunk_index)
            if chunk_bytes <= 0:
                if chunk_path and os.path.isfile(chunk_path):
                    os.remove(chunk_path)
                return _media_error_response("Parte do video vazia ou invalida.", 400)

            expected_chunk_bytes = request.content_length
            if expected_chunk_bytes is not None and int(expected_chunk_bytes) != int(chunk_bytes):
                if chunk_path and os.path.isfile(chunk_path):
                    os.remove(chunk_path)
                return _media_error_response("O envio de uma das partes do video foi interrompido. Tente novamente.", 400)

            chunk_sizes = dict(session.get("chunk_sizes") or {})
            previously_uploaded = int(chunk_sizes.get(str(chunk_index)) or 0)
            chunk_sizes[str(chunk_index)] = chunk_bytes
            received_chunks = sorted({int(item) for item in (session.get("received_chunks") or [])} | {chunk_index})
            uploaded_bytes = max(0, int(session.get("uploaded_bytes") or 0) - previously_uploaded + chunk_bytes)
            updated_session = _set_video_upload_session(
                session_id,
                chunk_sizes=chunk_sizes,
                received_chunks=received_chunks,
                uploaded_bytes=uploaded_bytes,
                status="receiving",
            )
            if not updated_session:
                _upload_queue().finish(session_id, 'error')
                return _missing_video_upload_session(session_id)
            progress = 0
            if updated_session and int(updated_session.get("total_bytes") or 0) > 0:
                progress = min(100, int((uploaded_bytes / int(updated_session["total_bytes"])) * 100))

            return jsonify({
                "success": True,
                "session_id": session_id,
                "chunk_index": chunk_index,
                "uploaded_bytes": uploaded_bytes,
                "progress": progress,
                "message": f"Parte {chunk_index + 1} de {total_chunks} recebida.",
            })
        except (HTTPException, _VideoUploadStopped):
            raise
        except (EditConflict, StaleDataError):
            raise
        except Exception:
            current_app.logger.exception("Erro ao receber chunk %s da sessao %s.", chunk_index, session_id)
            return _media_error_response("Nao foi possivel receber uma das partes do video.", 500)

    @bp.route("/api/video-upload-sessions/<session_id>/complete", methods=["POST"], endpoint="video_upload_session_complete")
    @login_required
    @_queued_video_operation
    def video_upload_session_complete(session_id):
        session = _get_video_upload_session(session_id)
        if not session:
            _upload_queue().finish(session_id, 'error')
            return _missing_video_upload_session(session_id)

        try:
            expected_chunks = list(range(int(session.get("total_chunks") or 0)))
            received_chunks = sorted(int(item) for item in (session.get("received_chunks") or []))
            if received_chunks != expected_chunks:
                return _media_error_response("Ainda faltam partes do video para concluir o upload.", 400)

            temp_path = _assemble_video_upload_session(session)
            total_bytes = int(os.path.getsize(temp_path) or 0)
            if total_bytes != int(session["total_bytes"]):
                os.remove(temp_path)
                return _media_error_response("O tamanho recebido difere do vídeo original. Tente novamente.", 400)
            if total_bytes <= 0:
                if os.path.isfile(temp_path):
                    os.remove(temp_path)
                return _media_error_response("Arquivo de video montado vazio ou invalido.", 400)

            validation_error = _validate_uploaded_video_file(temp_path, session["file_name"])
            if validation_error:
                if os.path.isfile(temp_path):
                    os.remove(temp_path)
                return _media_error_response(validation_error, 400)

            _set_video_upload_session(session_id, status="assembled", uploaded_bytes=total_bytes)

            job_id = _create_video_upload_job(
                os_id=int(session["os_id"]),
                user_id=current_user.id,
                file_name=session["file_name"],
                original_name=session.get("original_name") or session["file_name"],
                content_type=session.get("content_type"),
                temp_path=temp_path,
                total_bytes=total_bytes,
                source_session_id=session_id,
                upload_started_at=session.get("created_at"),
            )
            _submit_video_upload_job(current_app._get_current_object(), job_id)

            return jsonify({
                "success": True,
                "message": "Video recebido por partes. O processamento continuara em segundo plano.",
                "job_id": job_id,
                "os_id": int(session["os_id"]),
                "file_name": session["file_name"],
                "progress": 100,
            }), 202
        except RuntimeError as exc:
            current_app.logger.exception("Erro ao finalizar upload em partes da sessao %s.", session_id)
            return _media_error_response(str(exc) or MEDIA_UNEXPECTED_ERROR_MESSAGE, 400)
        except (HTTPException, _VideoUploadStopped):
            raise
        except (EditConflict, StaleDataError):
            raise
        except Exception:
            current_app.logger.exception("Erro ao finalizar upload em partes da sessao %s.", session_id)
            return _media_error_response("Nao foi possivel concluir a montagem do video.", 500)

    @bp.route("/api/video-upload-jobs/<job_id>", methods=["GET"], endpoint="video_upload_job_status")
    @login_required
    def video_upload_job_status(job_id):
        job = _get_video_upload_job(job_id)
        if not job:
            fallback_os_id = request.args.get("os_id", type=int)
            if fallback_os_id:
                try:
                    return jsonify(_build_video_upload_status_from_os(fallback_os_id))
                except PilotoOsError:
                    abort(403)

            return jsonify({
                "success": False,
                "error": "Upload de video nao encontrado.",
                "status": "missing",
            }), 404

        current_user_id = getattr(current_user, "id", None)
        if job.get("user_id") != current_user_id and getattr(current_user, "tipo_usuario", None) not in ADMIN_PANEL_VIEW_TYPES:
            abort(403)

        if job.get('queue_ticket_id') and _upload_queue().stop_requested(job['queue_ticket_id']):
            return jsonify(success=True, job_id=job_id, os_id=job['os_id'], status='error',
                           code='video_upload_cancelled', error=STOP_MESSAGE, message=STOP_MESSAGE)
        from app.shared.edit_control import publish_media_transition
        publish_media_transition(job)
        return jsonify({
            "success": True,
            "job_id": job["id"],
            "status": job["status"],
            "progress": int(job.get("progress") or 0),
            "message": job.get("message") or "",
            "error": job.get("error"),
            "os_id": job.get("os_id"),
            "file_name": job.get("file_name"),
            "media_url": job.get("media_url"),
        })

    @bp.route("/api/os/<int:os_id>/upload-complementary-stream", methods=["PUT"], endpoint="os_upload_complementary_stream")
    @login_required
    def os_upload_complementary_stream(os_id):
        try:
            context = _build_upload_context(os_id)
            ordem, error_response = _get_or_create_ordem_for_upload(context)
            if error_response is not None:
                return error_response
            db.session.commit()

            imagens = _parse_media_list(getattr(ordem, "outras_imagens", None))
            image_index = len(imagens) + 1
            file_name, file_url, error_response, error_status = _upload_request_stream_to_webdav(os_id, f"complementar_{image_index}")
            if error_response is not None:
                db.session.rollback()
                return error_response, error_status

            ordem, error_response = _get_or_create_ordem_for_upload(context, lock=True)
            if error_response is not None:
                return error_response

            imagens = _parse_media_list(getattr(ordem, "outras_imagens", None))
            image_index = len(imagens) + 1
            imagens.append(_build_webdav_marker(os_id, file_name))
            ordem.outras_imagens = json.dumps(imagens, ensure_ascii=False)
            total_imagens = len(imagens) + (1 if getattr(ordem, "imagem_principal", None) else 0)
            if not ordem.quantidade_imagens_registradas or ordem.quantidade_imagens_registradas < total_imagens:
                ordem.quantidade_imagens_registradas = total_imagens
            db.session.commit()

            return jsonify({
                "success": True,
                "message": "Upload da imagem complementar concluido com sucesso.",
                "file_name": file_name,
                "webdav_url": file_url,
                "image_index": image_index,
                "media_url": url_for("main.os_imagem_complementar", os_id=os_id, image_index=image_index),
                "total_complementary_images": len(imagens),
            }), 201
        except RuntimeError:
            db.session.rollback()
            current_app.logger.exception("Configuracao de armazenamento indisponivel no upload complementar da OS %s", os_id)
            return _media_error_response(MEDIA_STORAGE_UNAVAILABLE_MESSAGE, 500)
        except (EditConflict, StaleDataError):
            raise
        except SQLAlchemyError:
            db.session.rollback()
            current_app.logger.exception("Erro de banco no upload complementar da OS %s", os_id)
            return _media_error_response(MEDIA_DATABASE_ERROR_MESSAGE, 500)
        except HTTPException:
            raise
        except Exception:
            db.session.rollback()
            current_app.logger.exception("Erro no upload stream da imagem complementar da OS %s", os_id)
            return _media_error_response()

    @bp.route("/api/os/<int:os_id>/imagem-principal", methods=["DELETE"], endpoint="os_delete_principal_image")
    @login_required
    def os_delete_principal_image(os_id):
        try:
            context = _build_upload_context(os_id)
            ordem = context.get("ordem")
            image_path = getattr(ordem, "imagem_principal", None) if ordem else None
            if not image_path:
                return jsonify({"success": False, "error": "Foto principal nao encontrada."}), 404

            _delete_os_media_path(os_id, image_path)
            ordem.imagem_principal = None
            imagens = _parse_media_list(getattr(ordem, "outras_imagens", None))
            ordem.quantidade_imagens_registradas = len(imagens) or None
            db.session.commit()

            return jsonify({
                "success": True,
                "message": "Foto principal removida com sucesso.",
                "total_images": len(imagens),
            })
        except RuntimeError:
            db.session.rollback()
            current_app.logger.exception("Configuracao de armazenamento indisponivel ao remover foto principal da OS %s", os_id)
            return _media_error_response(MEDIA_STORAGE_UNAVAILABLE_MESSAGE, 500)
        except (EditConflict, StaleDataError):
            raise
        except SQLAlchemyError:
            db.session.rollback()
            current_app.logger.exception("Erro de banco ao remover foto principal da OS %s", os_id)
            return _media_error_response(MEDIA_DATABASE_ERROR_MESSAGE, 500)
        except HTTPException:
            raise
        except Exception:
            db.session.rollback()
            current_app.logger.exception("Erro ao remover foto principal da OS %s", os_id)
            return _media_error_response()

    @bp.route("/api/os/<int:os_id>/video", methods=["DELETE"], endpoint="os_delete_video")
    @login_required
    def os_delete_video(os_id):
        try:
            context = _build_upload_context(os_id)
            ordem = context.get("ordem")
            video_path = getattr(ordem, "video", None) if ordem else None
            if not video_path:
                return jsonify({"success": False, "error": "Video nao encontrado."}), 404

            _delete_os_media_path(os_id, video_path)
            ordem.video = None
            ordem.quantidade_videos_registradas = None
            db.session.commit()

            return jsonify({
                "success": True,
                "message": "Video removido com sucesso.",
            })
        except RuntimeError:
            db.session.rollback()
            current_app.logger.exception("Configuracao de armazenamento indisponivel ao remover video da OS %s", os_id)
            return _media_error_response(MEDIA_STORAGE_UNAVAILABLE_MESSAGE, 500)
        except (EditConflict, StaleDataError):
            raise
        except SQLAlchemyError:
            db.session.rollback()
            current_app.logger.exception("Erro de banco ao remover video da OS %s", os_id)
            return _media_error_response(MEDIA_DATABASE_ERROR_MESSAGE, 500)
        except HTTPException:
            raise
        except Exception:
            db.session.rollback()
            current_app.logger.exception("Erro ao remover video da OS %s", os_id)
            return _media_error_response()

    @bp.route("/api/os/<int:os_id>/imagem-complementar/<int:image_index>", methods=["DELETE"], endpoint="os_delete_complementary_image")
    @login_required
    def os_delete_complementary_image(os_id, image_index):
        try:
            context = _build_upload_context(os_id)
            ordem = context.get("ordem")
            imagens = _parse_media_list(getattr(ordem, "outras_imagens", None) if ordem else None)
            index = int(image_index) - 1
            if index < 0 or index >= len(imagens):
                return jsonify({"success": False, "error": "Imagem complementar nao encontrada."}), 404

            removed_path = imagens.pop(index)
            _delete_os_media_path(os_id, removed_path)

            ordem.outras_imagens = json.dumps(imagens, ensure_ascii=False) if imagens else None
            total_imagens = len(imagens) + (1 if getattr(ordem, "imagem_principal", None) else 0)
            ordem.quantidade_imagens_registradas = total_imagens or None
            db.session.commit()

            return jsonify({
                "success": True,
                "message": "Imagem complementar removida com sucesso.",
                "removed_index": image_index,
                "total_complementary_images": len(imagens),
            })
        except RuntimeError:
            db.session.rollback()
            current_app.logger.exception("Configuracao de armazenamento indisponivel ao remover imagem complementar da OS %s", os_id)
            return _media_error_response(MEDIA_STORAGE_UNAVAILABLE_MESSAGE, 500)
        except (EditConflict, StaleDataError):
            raise
        except SQLAlchemyError:
            db.session.rollback()
            current_app.logger.exception("Erro de banco ao remover imagem complementar da OS %s", os_id)
            return _media_error_response(MEDIA_DATABASE_ERROR_MESSAGE, 500)
        except HTTPException:
            raise
        except Exception:
            db.session.rollback()
            current_app.logger.exception("Erro ao remover imagem complementar da OS %s", os_id)
            return _media_error_response()

    @bp.post("/admin/os/<int:os_id>/status-endereco", endpoint="admin_os_status_endereco")
    @login_required
    def admin_os_status_endereco(os_id):
        if normalize_role(getattr(current_user, "tipo_usuario", None)) not in {"dev", "diretor"}:
            abort(403)
        try:
            context = build_admin_os_form_context(current_user, os_id)
        except PilotoOsError:
            abort(403)
        solicitacao = context["solicitacao"]
        # The dedicated action changes only the address, including for completed OSs.
        solicitacao.endereco_bloqueado = request.form.get("endereco_concluido") == "true"
        db.session.commit()
        flash("Status do endereço salvo com sucesso.", "success")
        return redirect(url_for("main.admin_os_formulario_view", os_id=os_id))

    @bp.route("/admin/os/<int:os_id>/formulario", methods=["GET", "POST"], endpoint="admin_os_formulario_view")
    @login_required
    def admin_os_formulario_view(os_id):
        _require_admin_os_view()

        if request.method == "POST":
            try:
                flash(
                    salvar_admin_os_form(
                        current_user,
                        os_id,
                        request.form,
                        request.files,
                        current_app.root_path,
                    ),
                    "success",
                )
                return redirect(url_for("main.admin_os_formulario_view", os_id=os_id))
            except PilotoOsError as exc:
                flash(str(exc), exc.category)
                if exc.redirect_endpoint == "main.admin_os_formulario_view":
                    return redirect(url_for("main.admin_os_formulario_view", os_id=os_id))
                return redirect(url_for(exc.redirect_endpoint))
            except (EditConflict, StaleDataError):
                raise
            except Exception:
                db.session.rollback()
                current_app.logger.exception("Erro ao salvar formulario admin da OS %s", os_id)
                flash("Erro ao salvar o formulario. Verifique os campos e tente novamente.", "danger")

        try:
            context = build_admin_os_form_context(current_user, os_id)
        except PilotoOsError as exc:
            flash(str(exc), exc.category)
            return redirect(url_for(exc.redirect_endpoint))

        return render_template(
            "piloto_os_formulario.html",
            **context,
            url_voltar=url_for("main.admin_historico_os"),
            form_action=url_for("main.admin_os_formulario_view", os_id=os_id),
        )

    @bp.route("/admin/os/<int:os_id>/export/pdf/v2", methods=["GET"], endpoint="admin_export_os_pdf_v2")
    @login_required
    def admin_export_os_pdf_v2(os_id):
        _require_admin_os_export()
        _ensure_os_region_access(os_id)

        caminho_pdf, download_name = build_admin_os_pdf_v2_export(os_id, request.args)
        return send_file(
            caminho_pdf,
            as_attachment=True,
            download_name=download_name,
            mimetype="application/pdf",
        )

    @bp.route("/admin/os/<int:os_id>/export/excel/v2", methods=["GET"], endpoint="admin_export_os_excel_v2")
    @login_required
    def admin_export_os_excel_v2(os_id):
        _require_admin_os_export()
        _ensure_os_region_access(os_id)

        output, download_name = build_admin_os_excel_v2_export(os_id, request.args)
        return send_file(
            output,
            as_attachment=True,
            download_name=download_name,
            mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
