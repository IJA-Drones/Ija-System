"""Shared Agro live previews and account-private review of uploaded crops."""

import base64
import binascii
import hashlib
import io
import json
import re
import secrets
from datetime import datetime, timedelta, timezone
from functools import wraps
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from flask import (Response, abort, current_app, flash, jsonify, make_response, redirect,
                   render_template, request, session, url_for)
from flask_login import current_user, login_required
from PIL import Image
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import lazyload, load_only
from werkzeug.exceptions import HTTPException

from app.extensions import db, scheduler
from app.models import AgroControleIA, AgroRelatoIA, PilotoAgro, Usuario
from app.modules.agro.ao_vivo import LivePreview, preview, read_action
from app.modules.agro.service import can_access_agro_panel, can_edit_agro_panel
from app.modules.gestao_ti.permissions import can_access_endpoint
from app.shared.access import (AGRO_CORPORATE_USER_TYPES, GLOBAL_ADMIN_USER_TYPES,
                               apply_prefeitura_scope, get_user_prefeitura_ids,
                               is_admin_global_user, is_covisa_user, normalize_role)
from app.shared.csrf_security import CSRF_SESSION_KEY
from app.shared.login_protection import client_ip
from app.shared.timezone import BRAZIL_TZ


RETENTION = timedelta(days=7)
CODE_LIFETIME = timedelta(minutes=10)
MAX_JPEG = 128 * 1024
PAGE_SIZE = 12
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def _now():
    # Both SQLite and Postgres persist these fields in naive UTC.
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _local(value):
    return value.replace(tzinfo=timezone.utc).astimezone(BRAZIL_TZ)


def _digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _allowed(user, endpoint):
    if not user or not user.is_authenticated:
        return False
    read = endpoint in ("agro_relatos_ia", "agro_ia_imagem", "agro_ia_ao_vivo")
    legacy = can_access_agro_panel(user) if read else can_edit_agro_panel(user)
    return can_access_endpoint(user, "main." + endpoint, "GET" if read else "POST", legacy=legacy)


def _private(response):
    response = make_response(response)
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


def _web(view):
    @wraps(view)
    @login_required
    def guarded(*args, **kwargs):
        if not _allowed(current_user, request.endpoint.split(".")[-1]):
            abort(403)
        # Linking, revocation and review always require CSRF, even on legacy installs.
        if request.method == "POST":
            expected = session.get(CSRF_SESSION_KEY)
            supplied = request.form.get("_csrf_token", "")
            if not expected or not secrets.compare_digest(expected.encode(), supplied.encode()):
                abort(403)
        return _private(view(*args, **kwargs))
    return guarded


def _api(view):
    @wraps(view)
    def guarded():
        try:
            return _private(view())
        except HTTPException as error:
            db.session.rollback()
            return _private((jsonify(error=error.description), error.code))
        except SQLAlchemyError:
            # SQL exceptions can include the original query parameters.
            db.session.rollback()
            current_app.logger.warning("Falha no banco ao receber um relato da IA.")
            return _private((jsonify(error="Serviço temporariamente indisponível."), 503))
    return guarded


def _payload(limit):
    if not request.is_json:
        abort(400, "Envie um objeto JSON.")
    if request.content_length and request.content_length > limit:
        abort(413)
    body = request.stream.read(limit + 1)
    if len(body) > limit:
        abort(413)
    try:
        data = json.loads(body)
    except (ValueError, RecursionError):
        abort(400, "JSON inválido.")
    if not isinstance(data, dict) or not all(isinstance(v, str) for v in data.values()):
        abort(400, "Campos inválidos.")
    return data


def _crop(encoded):
    try:
        raw = base64.b64decode(encoded, validate=True)
        if len(raw) > MAX_JPEG:
            abort(413)
        with Image.open(io.BytesIO(raw), formats=["JPEG"]) as image:
            if max(image.size) > 640:
                abort(413)
            # Decode and re-encode only the pixels. Discard EXIF, GPS and trailing data.
            out = io.BytesIO()
            pixels = image.convert("RGB")
            pixels.info.clear()
            pixels.save(out, format="JPEG", quality=88)
            return out.getvalue()
    except (binascii.Error, ValueError, OSError, Image.DecompressionBombError):
        abort(400, "Recorte JPEG inválido.")


def _report(data, now):
    required = {"id", "tipo", "origem", "capturado_em", "imagem"}
    if data.get("tipo") == "placa":
        required.add("placa")
        if not re.fullmatch(r"[A-Z]{3}[0-9][0-9A-Z][0-9]{2}", data.get("placa", "")):
            abort(400, "Placa inválida.")
    if (set(data) != required or data["tipo"] not in ("rosto", "placa")
            or data["origem"] not in ("ao_vivo", "video")):
        abort(400, "Campos inválidos.")
    try:
        identifier = str(UUID(data["id"]))
        if identifier != data["id"] or not data["capturado_em"].endswith("Z"):
            raise ValueError
        pattern = "%Y-%m-%dT%H:%M:%S.%fZ" if "." in data["capturado_em"] else "%Y-%m-%dT%H:%M:%SZ"
        captured = datetime.strptime(data["capturado_em"], pattern)
    except ValueError:
        abort(400, "Identificador ou data inválida.")
    if captured <= now - RETENTION:
        abort(410, "Relato expirado.")
    if captured > now + timedelta(minutes=10):
        abort(422, "Confira o relógio do controle.")
    return AgroRelatoIA(
        id=identifier, tipo=data["tipo"], origem=data["origem"], placa=data.get("placa"),
        capturado_em=captured, recebido_em=now, imagem=_crop(data["imagem"]),
        conteudo_hash=_digest(json.dumps(data, sort_keys=True, separators=(",", ":"))),
    )


def _owned():
    return (AgroRelatoIA.query.join(AgroControleIA)
            .filter(AgroControleIA.usuario_id == current_user.id,
                    AgroRelatoIA.apagado_em.is_(None),
                    AgroRelatoIA.capturado_em > _now() - RETENTION))


def _visible_controls():
    """The selector and each frame request share the same read scope."""
    active = AgroControleIA.query.filter(
        AgroControleIA.token_hash.is_not(None),
        AgroControleIA.vinculado_em.is_not(None),
        AgroControleIA.revogado_em.is_(None),
    )
    if is_admin_global_user(current_user):
        return active

    # Pairings have no OS or equipment record. Use the linking account's
    # scope. A missing municipality alone does not confer corporate access.
    owner = db.session.query(Usuario.id).filter(Usuario.id == AgroControleIA.usuario_id)
    if (not get_user_prefeitura_ids(current_user)
            and normalize_role(current_user.tipo_usuario) in AGRO_CORPORATE_USER_TYPES
            and not is_covisa_user(current_user)):
        owner = owner.filter(
            Usuario.prefeitura_id.is_(None),
            Usuario.tipo_usuario.in_(AGRO_CORPORATE_USER_TYPES | GLOBAL_ADMIN_USER_TYPES),
            ~((Usuario.tipo_usuario == "visualizar")
              & (db.func.upper(db.func.trim(db.func.coalesce(Usuario.regiao, ""))) == "COVISA")),
            ~((Usuario.tipo_usuario == "piloto_agro")
              & Usuario.piloto_agro.has(PilotoAgro.prefeitura_id.is_not(None))),
        )
    else:
        owner = apply_prefeitura_scope(owner, current_user, Usuario.prefeitura_id)
    return active.filter((AgroControleIA.usuario_id == current_user.id) | owner.exists())


def _filters():
    return dict(tipo=request.args.get("tipo", ""), status=request.args.get("status", ""),
                pagina=max(1, request.args.get("pagina", 1, type=int)))


def _page(*, codigo=None, controle=None):
    filters = _filters()
    if filters["tipo"] not in ("", "rosto", "placa") or filters["status"] not in ("", "pendente", "revisado"):
        abort(400)
    query = _owned()
    pending = query.filter(AgroRelatoIA.revisado_em.is_(None)).count()
    if filters["tipo"]:
        query = query.filter(AgroRelatoIA.tipo == filters["tipo"])
    if filters["status"]:
        query = query.filter(AgroRelatoIA.revisado_em.is_(None) if filters["status"] == "pendente"
                             else AgroRelatoIA.revisado_em.is_not(None))
    total = query.count()
    pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
    filters["pagina"] = min(pages, filters["pagina"])
    rows = (query.add_columns(AgroControleIA.nome)
            .order_by(AgroRelatoIA.capturado_em.desc(), AgroRelatoIA.id.desc())
            .offset((filters["pagina"] - 1) * PAGE_SIZE).limit(PAGE_SIZE))
    reports = [
        dict(id=row.id, tipo=row.tipo, origem=row.origem, placa=row.placa, controle=name,
             status="revisado" if row.revisado_em else "pendente",
             capturado_em=_local(row.capturado_em), recebido_em=_local(row.recebido_em))
        for row, name in rows
    ]
    devices = (_visible_controls()
               .with_entities(AgroControleIA.id, AgroControleIA.nome, AgroControleIA.vinculado_em,
                              AgroControleIA.usuario_id)
               .order_by(AgroControleIA.vinculado_em.desc(), AgroControleIA.id))
    controls = [dict(id=c.id, nome=c.nome, vinculado_em=_local(c.vinculado_em),
                     proprio=c.usuario_id == current_user.id) for c in devices]
    # The Android client accepts an HTTPS origin, with no path or query string.
    public = urlsplit(current_app.config.get("PUBLIC_BASE_URL") or "")
    host = public.netloc if public.hostname and not public.username else request.host
    partial = request.method == "GET" and request.headers.get("X-Requested-With") == "RelatosIA"
    template = "agro/_relatos_recebidos.html" if partial else "agro_relatos_ia.html"
    response = make_response(render_template(
        template, **filters, paginas=pages, total=total, pendentes=pending, relatos=reports,
        controles=controls, tem_controle_proprio=any(c["proprio"] for c in controls),
        servidor="https://" + host,
        codigo=codigo, nome_controle=controle.nome if controle else None,
        codigo_controle_id=controle.id if controle else None,
        codigo_expira_em=_local(controle.codigo_expira_em) if controle else None,
        pode_assistir=_allowed(current_user, "agro_ia_ao_vivo"),
        pode_vincular=_allowed(current_user, "agro_ia_controle"),
        pode_revogar=_allowed(current_user, "agro_ia_revogar"),
        pode_revisar=_allowed(current_user, "agro_ia_revisar"),
        pode_apagar=_allowed(current_user, "agro_ia_apagar"),
    ))
    response.vary.add("X-Requested-With")
    return response


def _back():
    return redirect(url_for("main.agro_relatos_ia", **_filters()), code=303)


def _cleanup(app):
    with app.app_context():
        now = _now()
        (AgroRelatoIA.query.filter(AgroRelatoIA.capturado_em <= now - RETENTION)
         .delete(synchronize_session=False))
        (AgroControleIA.query.filter(
            (AgroControleIA.codigo_expira_em <= now)
            | (AgroControleIA.revogado_em <= now - RETENTION - timedelta(minutes=10)))
         .delete(synchronize_session=False))
        db.session.commit()


def schedule_report_cleanup(app):
    scheduler.add_job(_cleanup, "interval", args=[app], minutes=15, next_run_time=datetime.now(timezone.utc),
                      id="agro_relatos_ia_expiracao", replace_existing=True, coalesce=True, max_instances=1)
    if not scheduler.running:
        scheduler.start()


def _token_digest():
    auth = re.fullmatch(r"Bearer ([A-Za-z0-9_-]{43})", request.headers.get("Authorization", ""))
    if not auth:
        abort(401)
    return _digest(auth[1])


def _controller(token):
    # Read the bounded request body before taking the lock. Revocation takes an
    # exclusive lock, so no shared reader can publish again after it commits.
    # Resolve the owner in the same round trip. Permissions are still checked
    # for every upload, and only the controller row needs to be locked.
    pair = (db.session.query(AgroControleIA.id, Usuario)
            .join(Usuario, Usuario.id == AgroControleIA.usuario_id)
            .filter(AgroControleIA.token_hash == token, AgroControleIA.revogado_em.is_(None))
            .options(lazyload("*"), load_only(Usuario.id, Usuario.tipo_usuario, Usuario.regiao, Usuario.trabalha_agro))
            .with_for_update(read=True, of=AgroControleIA).first())
    if not pair:
        abort(401)
    device, owner = pair
    if not _allowed(owner, "agro_ia_controle"):
        abort(403)
    return device


def register_routes(bp):
    from app.modules.mobile.routes import _rate_ok

    @bp.record_once
    def setup_preview(state):
        state.app.extensions["agro_live"] = LivePreview()

    @bp.app_template_global()
    def pode_ver_relatos_ia():
        return _allowed(current_user, "agro_relatos_ia")

    @bp.get("/agro/relatos-ia")
    @_web
    def agro_relatos_ia():
        return _page()

    @bp.post("/agro/relatos-ia/controles")
    @_web
    def agro_ia_controle():
        name = request.form.get("nome", "").strip()
        if not name or len(name) > 50 or not name.isprintable():
            flash("Escolha um nome de até 50 caracteres para o controle.", "warning")
            return _back()
        if not _rate_ok(f"agro-code:{current_user.id}", 12, 600):
            abort(429)
        code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(12))
        control = AgroControleIA(
            id=str(uuid4()), usuario_id=current_user.id, nome=name, codigo_hash=_digest(code),
            codigo_expira_em=_now() + CODE_LIFETIME,
        )
        db.session.add(control)
        db.session.commit()
        return _page(codigo=code, controle=control)

    @bp.post("/agro/relatos-ia/controles/<controle_id>/revogar")
    @_web
    def agro_ia_revogar(controle_id):
        control = (AgroControleIA.query.filter_by(id=controle_id, usuario_id=current_user.id)
                   .with_for_update().first_or_404())
        control.codigo_hash = control.token_hash = None
        control.revogado_em = _now()
        db.session.commit()
        preview().clear(controle_id)
        flash("Controle desvinculado.", "success")
        return _back()

    @bp.get("/agro/relatos-ia/<relato_id>/imagem")
    @_web
    def agro_ia_imagem(relato_id):
        report = _owned().filter(AgroRelatoIA.id == relato_id).first_or_404()
        return Response(report.imagem, mimetype="image/jpeg")

    @bp.post("/agro/relatos-ia/<relato_id>/revisar")
    @_web
    def agro_ia_revisar(relato_id):
        report = _owned().filter(AgroRelatoIA.id == relato_id).first_or_404()
        if not report.revisado_em:
            report.revisado_em = _now()
            db.session.commit()
        return _back()

    @bp.post("/agro/relatos-ia/<relato_id>/apagar")
    @_web
    def agro_ia_apagar(relato_id):
        report = _owned().filter(AgroRelatoIA.id == relato_id).first_or_404()
        # Keep only a receipt until expiry to make late retries harmless.
        report.apagado_em = _now()
        report.placa = report.imagem = None
        db.session.commit()
        return _back()

    @bp.get("/agro/relatos-ia/controles/<controle_id>/ao-vivo")
    @_web
    def agro_ia_ao_vivo(controle_id):
        if request.headers.get("Sec-Fetch-Site") in {"cross-site", "same-site"}:
            abort(403)
        if not _rate_ok(f"agro-watch:{current_user.id}", 30, 1):
            abort(429)
        (_visible_controls().with_entities(AgroControleIA.id).filter_by(id=controle_id)
         .with_for_update(read=True, of=AgroControleIA).first_or_404())
        return preview().watch(controle_id)

    @bp.post("/api/mobile/agro/ao-vivo")
    @_api
    def mobile_agro_ao_vivo():
        token = _token_digest()
        session_id, action, body, sequence = read_action()
        device = _controller(token)
        v2 = request.headers.get("X-Live-Version") == "2"
        # Leave room for control messages and out-of-order arrivals during
        # sequenced bursts. The frame limit is enforced across workers.
        limit = 20 if sequence is not None or (v2 and action != "frame") else 16
        if not _rate_ok("agro-live:" + device, limit, 1):
            abort(429)
        demand = preview().publish(device, session_id, action, body, sequence)
        result = {"assistindo": bool(demand)}
        if v2 and action in {"open", "ping", "frame", "video"}:
            result["sequencia"] = True
            if demand == "avc":
                result["avc"] = True
        return jsonify(result)

    @bp.post("/api/mobile/agro/vincular")
    @_api
    def mobile_agro_vincular():
        if not _rate_ok("agro-pair:" + client_ip(), 30, 600):
            abort(429)
        data = _payload(512)
        code = data.get("codigo", "").strip().upper()
        if set(data) != {"codigo"} or not re.fullmatch(r"[A-Z0-9]{12}", code):
            abort(400, "Código inválido.")
        now = _now()
        pending = AgroControleIA.query.filter(AgroControleIA.codigo_hash == _digest(code),
                                             AgroControleIA.codigo_expira_em > now)
        control = pending.first()
        if not control or not _allowed(db.session.get(Usuario, control.usuario_id), "agro_ia_controle"):
            abort(401, "Código inválido ou expirado.")
        name = control.nome
        token = secrets.token_urlsafe(32)
        # A single conditional write also consumes the code across workers.
        if pending.update(dict(codigo_hash=None, codigo_expira_em=None, token_hash=_digest(token),
                               vinculado_em=now), synchronize_session=False) != 1:
            abort(401, "Código inválido ou expirado.")
        db.session.commit()
        return jsonify(token=token, nome=name)

    @bp.post("/api/mobile/agro/relatos")
    @_api
    def mobile_agro_relatos():
        token = _token_digest()
        data = _payload(192 * 1024)
        device = _controller(token)
        if not _rate_ok("agro-send:" + device, 120, 60):
            abort(429)
        report = _report(data, _now())
        report.controle_id = device
        identifier, fingerprint = report.id, report.conteudo_hash
        db.session.add(report)
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            saved = db.session.get(AgroRelatoIA, identifier)
            if not saved or saved.controle_id != device or saved.conteudo_hash != fingerprint:
                abort(409, "Identificador já utilizado.")
            return jsonify(id=identifier)
        return jsonify(id=identifier), 201
