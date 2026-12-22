import mimetypes
import os
import time
import threading
import uuid
from urllib.parse import quote, unquote, urlsplit
from xml.etree import ElementTree

import requests
from flask import Response, current_app, stream_with_context


SKYBOX_MARKER_PREFIX = "skybox://"
REQUEST_TIMEOUT = (15, 300)
_read_connections = threading.local()
STREAM_CHUNK_SIZE = 1024 * 1024


class SkyboxError(RuntimeError):
    pass


class SkyboxFileNotFoundError(SkyboxError):
    pass


class SkyboxAuthenticationError(SkyboxError):
    pass


class SkyboxPermissionError(SkyboxError):
    pass


class SkyboxTemporaryError(SkyboxError):
    """A transient upstream response for which an idempotent PUT can be retried."""


def skybox_enabled():
    return bool(_setting("SKYBOX_WEBDAV_URL") and _setting("SKYBOX_USERNAME") and _setting("SKYBOX_APP_PASSWORD"))


def test_skybox_roundtrip():
    """Executa um teste transacional do WebDAV e remove os artefatos criados."""
    started_at = time.monotonic()
    if not skybox_enabled():
        return {
            "name": "Skybox",
            "status": "Não configurado",
            "detail": "SKYBOX_WEBDAV_URL, SKYBOX_USERNAME e SKYBOX_APP_PASSWORD são necessários.",
            "severity": "warning",
            "steps": [],
        }

    test_path = "/".join([
        _base_dir(),
        "_diagnostico",
        f"dev-{uuid.uuid4().hex}",
        "skybox-healthcheck.txt",
    ])
    parent_path = "/".join(test_path.split("/")[:-1])
    steps = []
    remote_artifact_created = False
    stage = "Preparar pasta (MKCOL)"
    try:
        _ensure_parent_collections(test_path)
        steps.append({"name": "Preparar pasta", "status": "ok"})

        stage = "Upload de teste (PUT)"
        response = _request(
            "PUT",
            test_path,
            data=b"IJA System Skybox healthcheck",
            headers={
                "Content-Type": "text/plain; charset=utf-8",
                "Content-Length": str(len(b"IJA System Skybox healthcheck")),
            },
        )
        _raise_access_error(response.status_code)
        if response.status_code not in (200, 201, 204):
            raise SkyboxError(f"Falha no upload de teste (HTTP {response.status_code}).")
        remote_artifact_created = True
        steps.append({"name": "Upload de teste", "status": "ok"})

        stage = "Confirmação WebDAV (PROPFIND)"
        response = _request("PROPFIND", test_path, headers={"Depth": "0"})
        _raise_access_error(response.status_code)
        if response.status_code not in (200, 207):
            raise SkyboxError(f"Falha ao confirmar arquivo (HTTP {response.status_code}).")
        steps.append({"name": "Confirmação WebDAV", "status": "ok"})
        return {
            "name": "Skybox",
            "status": "Operacional",
            "detail": f"Upload e confirmação WebDAV concluídos ({_elapsed_ms(started_at)} ms).",
            "severity": "success",
            "steps": steps,
        }
    except (SkyboxAuthenticationError, SkyboxPermissionError) as exc:
        authentication_failed = isinstance(exc, SkyboxAuthenticationError)
        status_code = 401 if authentication_failed else 403
        guidance = (
            "Entre no Skybox com a senha principal para verificar/revalidar a conta. "
            "Se persistir, confira SKYBOX_USERNAME e SKYBOX_APP_PASSWORD no ambiente em execução; "
            "a senha de aplicativo pode ter expirado ou sido revogada."
            if authentication_failed else
            "Verifique as permissões da pasta e as restrições de acesso da conta no Skybox."
        )
        current_app.logger.warning("Falha de acesso no teste transacional do Skybox; etapa=%s: %s", stage, exc)
        return {
            "name": "Skybox",
            "status": "Autenticação rejeitada" if authentication_failed else "Acesso negado",
            "detail": f"HTTP {status_code} em {stage}. {guidance} ({_elapsed_ms(started_at)} ms).",
            "severity": "danger",
            "steps": steps,
        }
    except Exception as exc:
        current_app.logger.warning("Falha no teste transacional do Skybox; etapa=%s: %s", stage, exc)
        return {
            "name": "Skybox",
            "status": "Falha",
            "detail": f"{stage}: {str(exc)[:180]} ({_elapsed_ms(started_at)} ms).",
            "severity": "danger",
            "steps": steps,
        }
    finally:
        try:
            if skybox_enabled() and remote_artifact_created:
                # The shared _diagnostico directory may contain another running check.
                for remote_path in (test_path, parent_path):
                    response = _request("DELETE", remote_path)
                    if response.status_code not in (200, 202, 204, 404):
                        current_app.logger.warning("Falha ao limpar artefato do diagnóstico Skybox: %s", response.status_code)
        except Exception:
            current_app.logger.exception("Falha ao limpar artefatos do diagnóstico Skybox.")


def _elapsed_ms(started_at):
    return round((time.monotonic() - started_at) * 1000)


def _raise_access_error(status_code):
    if status_code == 401:
        raise SkyboxAuthenticationError("Autenticação rejeitada pelo Skybox (HTTP 401).")
    if status_code == 403:
        raise SkyboxPermissionError("Acesso negado pelo Skybox (HTTP 403).")


def is_skybox_path(value):
    return str(value or "").startswith(SKYBOX_MARKER_PREFIX)


def build_skybox_marker(remote_path):
    return f"{SKYBOX_MARKER_PREFIX}{_clean_remote_path(remote_path)}"


def remote_path_from_marker(value):
    value = str(value or "").strip()
    if not is_skybox_path(value):
        return _clean_remote_path(value)
    return _clean_remote_path(value[len(SKYBOX_MARKER_PREFIX):])


def _skybox_folder_entries(folder):
    """Return immediate names, or None when WebDAV cannot confirm a complete listing."""
    with _request(
        "PROPFIND", folder, headers={"Depth": "1", "Content-Type": "application/xml"},
        data=b'<propfind xmlns="DAV:"><prop><resourcetype/></prop></propfind>',
        timeout=(2, 3), allow_redirects=False,
    ) as response:
        if response.status_code in (404, 410):
            return set()
        if response.status_code != 207:
            return None
        root = ElementTree.fromstring(response.content)
    if root.tag != "{DAV:}multistatus":
        return None

    expected_parent = unquote(urlsplit(_remote_url(folder)).path).rstrip("/")
    parent_seen = False
    names = set()
    for item in root.findall("{DAV:}response"):
        href = item.findtext("{DAV:}href")
        resource_type = None
        for propstat in item.findall("{DAV:}propstat"):
            status = (propstat.findtext("{DAV:}status") or "").split()
            if status[1:2] == ["200"]:
                resource_type = propstat.find("{DAV:}prop/{DAV:}resourcetype")
                if resource_type is not None:
                    break
        if not href or resource_type is None:
            return None
        path = unquote(urlsplit(href).path, errors="strict").rstrip("/")
        if path == expected_parent:
            parent_seen = resource_type.find("{DAV:}collection") is not None
        else:
            parent, _, name = path.rpartition("/")
            if parent != expected_parent:
                return None
            names.add(name)
    return names if parent_seen else None


def missing_skybox_files(markers):
    """Find missing files with one metadata request per distinct parent directory."""
    if not skybox_enabled():
        return set()
    folders = {}
    for marker in markers:
        if not is_skybox_path(marker):
            continue
        try:
            path = remote_path_from_marker(marker)
        except SkyboxError:
            continue
        folder, _, name = path.rpartition("/")
        if name:
            folders.setdefault(folder, []).append((name, marker))
    missing = set()
    for folder, entries in folders.items():
        try:
            names = _skybox_folder_entries(folder)
        except (SkyboxError, requests.RequestException, ElementTree.ParseError, ValueError, LookupError):
            continue
        if names is not None:
            missing.update(marker for name, marker in entries if name not in names)
    return missing


def upload_file_to_skybox(file_storage, remote_path, *, recoverable=True, reference_aliases=(), timeout=REQUEST_TIMEOUT):
    if not skybox_enabled():
        raise SkyboxError("Skybox nao esta configurado.")

    remote_path = _clean_remote_path(remote_path)
    if recoverable:
        from app.shared.file_recovery import track
        track('skybox', remote_path, aliases=reference_aliases)
    _ensure_parent_collections(remote_path)

    stream = file_storage.stream
    content_length = _stream_content_length(stream)
    try:
        stream.seek(0)
    except Exception:
        pass

    headers = {"Content-Type": file_storage.mimetype or "application/octet-stream"}
    if content_length is not None:
        headers["Content-Length"] = str(content_length)

    response = _request(
        "PUT",
        remote_path,
        data=stream,
        headers=headers,
        timeout=timeout,
    )
    if response.status_code not in (200, 201, 204):
        current_app.logger.warning(
            "Falha no upload do Skybox para %s: status=%s body=%s",
            remote_path,
            response.status_code,
            (response.text or "")[:500],
        )
        error = SkyboxTemporaryError if response.status_code in (408, 429, 500, 502, 503, 504) else SkyboxError
        raise error(f"Falha no upload do Skybox ({response.status_code}).")

    return build_skybox_marker(remote_path)


def _stream_content_length(stream):
    try:
        current_position = stream.tell()
        stream.seek(0, os.SEEK_END)
        end_position = stream.tell()
        stream.seek(current_position)
        return max(0, int(end_position))
    except Exception:
        return None


def delete_skybox_file(value, *, reference_aliases=()):
    from app.shared.file_recovery import track
    if track('skybox', remote_path_from_marker(value), action='delete', aliases=reference_aliases):
        return
    if not skybox_enabled():
        return

    response = _request("DELETE", remote_path_from_marker(value))
    if response.status_code in (200, 202, 204, 404):
        return
    raise SkyboxError(f"Falha ao remover arquivo do Skybox ({response.status_code}).")


def download_skybox_bytes(value, *, max_bytes, timeout=REQUEST_TIMEOUT):
    """Read a bounded private asset, also usable outside a request in PDF jobs."""
    if not skybox_enabled():
        raise SkyboxError("Skybox nao esta configurado.")
    with _request("GET", remote_path_from_marker(value), stream=True, timeout=timeout) as upstream:
        if upstream.status_code != 200:
            raise SkyboxError(f"Falha ao baixar arquivo do Skybox ({upstream.status_code}).")
        output = bytearray()
        for chunk in upstream.iter_content(chunk_size=64 * 1024):
            if len(output) + len(chunk) > max_bytes:
                raise SkyboxError("Arquivo excede o limite de leitura.")
            output.extend(chunk)
        return bytes(output)


def stream_skybox_file(value, range_header=None, *, as_attachment=False, conditional_headers=None):
    if not skybox_enabled():
        raise SkyboxError("Skybox nao esta configurado.")

    remote_path = remote_path_from_marker(value)
    headers = {}
    if range_header:
        headers["Range"] = range_header
    for header in ("If-None-Match", "If-Modified-Since"):
        if conditional_headers and conditional_headers.get(header):
            headers[header] = conditional_headers[header]

    upstream = _request("GET", remote_path, headers=headers, stream=True)
    if upstream.status_code in (404, 410):
        upstream.close()
        raise SkyboxFileNotFoundError("Arquivo nao encontrado no Skybox.")
    if upstream.status_code == 304:
        upstream.close()
        response_headers = {"Cache-Control": "private, max-age=86400"}
        for header in ("Last-Modified", "ETag"):
            if upstream.headers.get(header):
                response_headers[header] = upstream.headers[header]
        return Response(status=304, headers=response_headers)
    if upstream.status_code not in (200, 206):
        status_code = upstream.status_code
        upstream.close()
        raise SkyboxError(f"Falha ao baixar arquivo do Skybox ({status_code}).")

    if range_header and upstream.status_code == 200:
        ranged_response = _build_range_response_from_full_upstream(
            upstream,
            remote_path,
            range_header,
            as_attachment=as_attachment,
        )
        if ranged_response is not None:
            return ranged_response

    response_headers = {}
    for header in ("Content-Length", "Content-Range", "Accept-Ranges", "Last-Modified", "ETag"):
        if upstream.headers.get(header):
            response_headers[header] = upstream.headers[header]

    content_type = _media_content_type(remote_path, upstream.headers.get("Content-Type"))
    response_headers["Content-Type"] = content_type
    response_headers.setdefault("Accept-Ranges", "bytes")
    response_headers["Content-Disposition"] = _content_disposition(remote_path, as_attachment=as_attachment)
    response_headers["Cache-Control"] = "private, max-age=86400"

    def generate():
        with upstream:
            for chunk in upstream.iter_content(chunk_size=STREAM_CHUNK_SIZE):
                if chunk:
                    yield chunk

    return Response(
        stream_with_context(generate()),
        status=upstream.status_code,
        headers=response_headers,
        direct_passthrough=True,
    )


def _setting(name):
    return current_app.config.get(name) or os.getenv(name)


def _media_content_type(remote_path, upstream_content_type=None):
    extension = os.path.splitext(str(remote_path or ""))[1].lower()
    if extension == ".lrf":
        return "video/mp4"

    guessed = mimetypes.guess_type(remote_path)[0]
    upstream = (upstream_content_type or "").split(";", 1)[0].strip().lower()
    if guessed and upstream in {"", "application/octet-stream", "binary/octet-stream"}:
        return guessed
    return upstream_content_type or guessed or "application/octet-stream"


def _content_disposition(remote_path, *, as_attachment=False):
    disposition = "attachment" if as_attachment else "inline"
    return f'{disposition}; filename="{os.path.basename(remote_path)}"'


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


def _build_range_response_from_full_upstream(upstream, remote_path, range_header, *, as_attachment=False):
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
            for chunk in upstream.iter_content(chunk_size=STREAM_CHUNK_SIZE):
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

    return Response(
        stream_with_context(generate()),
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


def _base_dir():
    return _clean_remote_path(_setting("SKYBOX_BASE_DIR") or "dados ordens de serviço")


def _clean_remote_path(value):
    parts = [part.strip() for part in str(value or "").replace("\\", "/").split("/") if part.strip()]
    if any(part in {".", ".."} for part in parts):
        raise SkyboxError("Caminho remoto invalido.")
    return "/".join(parts)


def _remote_url(remote_path):
    base_url = (_setting("SKYBOX_WEBDAV_URL") or "").strip().rstrip("/")
    if not base_url:
        raise SkyboxError("URL WebDAV do Skybox ausente.")

    encoded = "/".join(quote(part, safe="") for part in _clean_remote_path(remote_path).split("/"))
    return f"{base_url}/{encoded}" if encoded else base_url


def _auth():
    username = (_setting("SKYBOX_USERNAME") or "").strip()
    password = _setting("SKYBOX_APP_PASSWORD") or ""
    if not username or not password:
        raise SkyboxError("Credenciais do Skybox ausentes.")
    return username, password


def _request(method, remote_path, *, reuse_connection=False, **kwargs):
    kwargs.setdefault("timeout", REQUEST_TIMEOUT)
    url, auth = _remote_url(remote_path), _auth()
    if not reuse_connection or method.upper() not in {'GET', 'HEAD'}:
        return requests.request(method, url, auth=auth, **kwargs)
    # TIFF viewing performs many small range reads. Keep TLS connections alive,
    # but never share mutable Sessions between threads or across a fork/config change.
    identity = (os.getpid(), _setting('SKYBOX_WEBDAV_URL'), auth)
    if getattr(_read_connections, 'identity', None) != identity:
        previous = getattr(_read_connections, 'session', None)
        if previous is not None:
            previous.close()
        _read_connections.session = requests.Session()
        _read_connections.identity = identity
    session = _read_connections.session
    session.cookies.clear()
    return session.request(method, url, auth=auth, **kwargs)


def _ensure_parent_collections(remote_path):
    parts = _clean_remote_path(remote_path).split("/")[:-1]
    if not parts:
        return

    # Usually the dated folder already exists. Check/create it directly instead
    # of sending MKCOL for every ancestor on every upload. A 409 means that an
    # ancestor is missing; only then build the hierarchy from the root.
    response = _request("MKCOL", "/".join(parts))
    if response.status_code in (201, 405):
        return
    _raise_access_error(response.status_code)
    if response.status_code != 409 or len(parts) == 1:
        raise SkyboxError(f"Falha ao preparar pasta no Skybox ({response.status_code}).")

    for depth in range(1, len(parts) + 1):
        response = _request("MKCOL", "/".join(parts[:depth]))
        if response.status_code in (201, 405):
            continue
        _raise_access_error(response.status_code)
        raise SkyboxError(f"Falha ao preparar pasta no Skybox ({response.status_code}).")


def build_os_media_remote_path(os_id, filename):
    return "/".join([_base_dir(), str(os_id), filename])


def build_manutencao_media_remote_path(manutencao_id, filename):
    """Keep equipment maintenance uploads separate from Ordem de Serviço files."""
    return "/".join([
        "manutencoes de equipamentos",
        str(manutencao_id),
        _clean_remote_path(filename),
    ])


def build_os_video_remote_path(os_id, filename):
    return build_os_media_remote_path(os_id, filename)


def build_veiculo_media_remote_path(placa, subfolder, filename, day=None):
    remote_subfolder = _veiculo_media_subfolder(subfolder)
    parts = [
        "registros abastecimento",
        _clean_remote_path(placa),
    ]
    if day:
        parts.append(_clean_remote_path(str(day)))
    parts.extend([
        remote_subfolder,
        filename,
    ])
    return "/".join([
        part for part in parts
        if part
    ])


def _veiculo_media_subfolder(subfolder):
    normalized = _clean_remote_path(subfolder).lower()
    mapping = {
        "paineis": "foto do painel",
        "painel": "foto do painel",
        "foto do painel": "foto do painel",
        "notas": "nota fiscal",
        "nota": "nota fiscal",
        "nota fiscal": "nota fiscal",
    }
    return mapping.get(normalized, _clean_remote_path(subfolder))
