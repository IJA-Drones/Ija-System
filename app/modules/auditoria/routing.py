"""Useful routing evidence without persisting arbitrary URL contents."""
import hashlib
import hmac
import re
from pathlib import Path
from urllib.parse import unquote, urlsplit

from flask import current_app, g, request
from werkzeug.exceptions import HTTPException, MethodNotAllowed


def _public_path_parts():
    """Only reviewed route literals and repository assets may be copied verbatim.

    A regex alone cannot distinguish a person's name from a harmless URL slug.
    Never learn this vocabulary from requests, uploads or database values.
    """
    cache = current_app.extensions.get('audit_public_path_parts')
    if cache is not None:
        return cache
    parts = {'favicon.ico', 'apple-touch-icon.png', 'apple-touch-icon-precomposed.png'}
    for rule in current_app.url_map.iter_rules():
        parts.update(part for part in rule.rule.split('/') if part and '<' not in part)
    static = Path(current_app.static_folder) if current_app.static_folder else None
    if static and static.is_dir():
        # Exclude directories which can contain private or uploaded files.
        for folder in ('js', 'css', 'img', 'vendor'):
            root = static / folder
            if root.is_dir():
                for file in root.rglob('*'):
                    if file.is_file() and not file.is_symlink():
                        parts.update(file.relative_to(static).parts)
        parts.update({'static', 'js', 'css', 'img', 'vendor'})
        # Keep names referenced by the shipped templates even if an asset is
        # missing from the deployment: those are precisely the useful 404s.
        templates = static.parent / 'templates'
        if templates.is_dir():
            for template in templates.rglob('*.html'):
                if template.is_symlink():
                    continue
                for asset in re.findall(r"url_for\(['\"]static['\"],\s*filename=['\"]([^'\"]+)",
                                        template.read_text(encoding='utf-8')):
                    if asset.startswith(('js/', 'css/', 'img/', 'vendor/')):
                        parts.update(asset.split('/'))
    current_app.extensions['audit_public_path_parts'] = frozenset(parts)
    return parts


def safe_requested_path(path):
    """Keep the URL structure, omit queries and replace untrusted path values."""
    public = _public_path_parts()
    # Decode before validation, including nested escaping; leftover '%' is untrusted.
    for _ in range(5):
        decoded = unquote(path)
        if decoded == path:
            break
        path = decoded
    path = path.split('?', 1)[0].split('#', 1)[0]
    segments = path.split('/')[:32]
    safe = []
    protected_tail = False
    for part in segments:
        sensitive = bool(re.search(r'(?i)(?:token|secret|password|senha|authorization|session|chave|api[_-]?key)', part))
        if sensitive or protected_tail:
            safe.append('[omitido]')
            protected_tail = True
        else:
            safe.append(part if not part or part in public else '[omitido]')
    return ('/'.join(safe) or '/')[:255]


def request_route_evidence():
    if hasattr(g, 'audit_routing'):
        return g.audit_routing
    rule = request.url_rule
    kind = 'rota_encontrada'
    if rule is None and isinstance(request.routing_exception, MethodNotAllowed):
        adapter = current_app.url_map.bind_to_environ(request.environ)
        for method in request.routing_exception.valid_methods or ():
            rule, _ = adapter.match(method=method, return_rule=True)
            break
        kind = 'metodo_nao_permitido'
    if rule is not None:
        path = safe_requested_path(request.path) if rule.endpoint == 'static' else rule.rule
    else:
        kind = 'rota_desconhecida'
        # A keyed fingerprint separates addresses without exposing their contents.
        key = str(current_app.secret_key or '').encode()
        fingerprint = hmac.new(key, request.path.encode(), hashlib.sha256).hexdigest()[:16]
        path = safe_requested_path(request.path)
    destination = request.headers.get('Sec-Fetch-Dest', '')
    destination = destination if destination in {'document', 'iframe', 'image', 'script', 'style', 'font', 'manifest', 'empty', 'worker', 'serviceworker'} else 'nao_informado'
    source = None
    try:
        referrer = urlsplit(request.referrer or '')
        if referrer.netloc == request.host and referrer.scheme in {'http', 'https'}:
            source_rule, _ = current_app.url_map.bind_to_environ(request.environ).match(
                path_info=referrer.path, method='GET', return_rule=True)
            source = source_rule.rule
    except (HTTPException, ValueError):
        pass
    g.audit_routing = {'path': path[:255], 'tipo': kind, 'destino': destination, 'origem': source}
    if kind == 'rota_desconhecida':
        g.audit_routing['url_sanitizada'] = path
        g.audit_routing['impressao_digital'] = fingerprint
    return g.audit_routing
