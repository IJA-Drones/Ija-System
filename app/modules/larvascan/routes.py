import hashlib
import json
from datetime import timezone
from math import isfinite
from pathlib import Path
from uuid import UUID

from flask import abort, jsonify, redirect, render_template, request, send_from_directory, url_for
from flask_login import current_user, login_required
from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models import OrdemServico, OsAnaliseLarvascan, Solicitacao, Usuario
from app.modules.gestao_ti.permissions import route_access, ui_url_allowed
from app.modules.larvascan import openai_vision
from app.modules.larvascan.training import (
    CLASSES, LOCAL_SOURCES, MAX_REVIEW_BODY, export_reviews, frame_time, read_json_object, store_review,
)
from app.modules.piloto_os.service import build_os_media_context
from app.modules.relatorios.service import can_access_relatorio_coleta_imagens
from app.shared.access import is_dev_user
from app.shared.query_filters import larva_answer_clause, normalize_larva_filter, parse_search_id
from app.shared.retorno_ciclo import apply_retorno_ciclo_access_scope, get_accessible_solicitacao_for_retorno_ciclo


RESOURCES = Path(__file__).resolve().parents[2] / "resources" / "larvascan"
MODEL_CONFIG = json.loads((RESOURCES / "models" / "current.json").read_text(encoding="utf-8"))
VERSIONS = {key: MODEL_CONFIG[key] for key in ("versao", "versaoAproximacao", "versaoAguaRasa")}
MODEL_FILES = {
    f"models/versoes/{version}/{stage}.onnx"
    for key, version in VERSIONS.items()
    for stage in (("areas", "larvas") if key == "versao" else ("areas",))
}
RUNTIME_FILES = {f"vendor/{name}" for name in (
    "ort.wasm.min.mjs", "ort-wasm-simd-threaded.mjs", "ort-wasm-simd-threaded.wasm",
)}
ASSETS = MODEL_FILES | RUNTIME_FILES | {
    "detector-worker.js", "live.js", "workspace.js", "review.js", "openai-live.js", "openai-video.js",
}
MIME_TYPES = {".js": "text/javascript", ".mjs": "text/javascript", ".wasm": "application/wasm"}


def _require_access():
    if not is_dev_user(current_user):
        abort(403)
    if not route_access(current_user, can_access_relatorio_coleta_imagens(current_user)):
        abort(403)


def _find_order(os_id):
    solicitation = get_accessible_solicitacao_for_retorno_ciclo(current_user, os_id)
    return solicitation.ordem_servico if solicitation else None


def _order(os_id):
    _require_access()
    order = _find_order(os_id)
    if not order:
        abort(404)
    return order


def _recent_orders(larva_filter):
    has_video = func.trim(func.coalesce(OrdemServico.video, "")) != ""
    has_photo = or_(func.trim(func.coalesce(OrdemServico.imagem_principal, "")) != "",
                    func.trim(func.coalesce(OrdemServico.outras_imagens, "")).notin_(("", "[]", "null")))
    query = (db.session.query(Solicitacao.id.label("os_id"), Solicitacao.data_agendamento,
                              Usuario.nome_uvis, has_video.label("tem_video"), has_photo.label("tem_foto"))
             .join(OrdemServico, OrdemServico.solicitacao_id == Solicitacao.id)
             .outerjoin(Usuario, Usuario.id == Solicitacao.usuario_id)
             .filter(or_(has_video, has_photo)))
    if larva_filter:
        query = query.filter(larva_answer_clause(OrdemServico.larva_visualizada, larva_filter))
    return (apply_retorno_ciclo_access_scope(query, current_user)
            .order_by(Solicitacao.data_agendamento.desc(), Solicitacao.id.desc()).limit(12).all())


def _sources(order):
    media = build_os_media_context(order)
    os_id = order.solicitacao_id
    candidates = [
        ("video", "video", "Vídeo da OS", "os_video", media["video_path"], {}),
        ("principal", "foto", "Foto principal", "os_imagem_principal", media["imagem_principal_path"], {}),
    ]
    candidates.extend(
        (f"complementar-{index}", "foto", f"Foto complementar {index}", "os_imagem_complementar", path,
         {"image_index": index})
        for index, path in enumerate(media["outras_imagens_paths"], start=1)
    )
    result = {}
    for key, kind, label, endpoint, path, values in candidates:
        if not path:
            continue
        url = url_for(f"main.{endpoint}", os_id=os_id, **values)
        if ui_url_allowed(current_user, url, "GET"):
            result[key] = {"tipo": kind, "titulo": label, "url": url,
                           "referencia": hashlib.sha256(str(path).encode()).hexdigest()}
    result["camera"] = {"tipo": "camera", "titulo": "Câmera ao vivo", "url": None, "referencia": None}
    return result


def _number(value):
    return type(value) in (float, int) and 0 <= value <= 1 and isfinite(value)


def _evidence(payload, source):
    if payload.get("modelos") != VERSIONS or payload.get("referencia") != source["referencia"]:
        abort(409, description="A mídia ou os modelos mudaram. Reabra a análise.")
    time = frame_time(payload, source["tipo"])
    search = payload.get("busca_larvas")
    boxes = payload.get("marcacoes")
    if type(search) is not bool or not isinstance(boxes, list) or len(boxes) > 64:
        abort(400, description="Marcações inválidas.")
    accepted = []
    for box in boxes:
        if not isinstance(box, dict) or not isinstance(box.get("classe"), str) or box["classe"] not in CLASSES:
            abort(400, description="Classe de marcação inválida.")
        xywh = box.get("caixa")
        confidence = box.get("confianca")
        motion = box.get("movimento")
        if (not isinstance(xywh, list) or len(xywh) != 4 or not all(map(_number, xywh))
            or not _number(confidence) or type(motion) is not bool or not xywh[2] or not xywh[3]
            or xywh[0] + xywh[2] > 1.000001 or xywh[1] + xywh[3] > 1.000001
            or (box["classe"] == "larva" and not search) or (motion and box["classe"] != "larva")):
            abort(400, description="Coordenadas ou confiança inválidas.")
        accepted.append({"classe": box["classe"], "caixa": xywh, "confianca": confidence, "movimento": motion})
    return {"tempo_ms": time, "marcacoes": accepted, "busca_larvas": search}


def _summary(record):
    created = record.criado_em
    if created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    return {"fonte": record.fonte, "referencia": record.referencia, "tempo_ms": record.tempo_ms,
            "busca_larvas": record.busca_larvas, "criado_em": created.isoformat(),
            "marcacoes": record.marcacoes}


def register_routes(bp):
    @bp.record_once
    def register_export(state):
        state.app.cli.add_command(export_reviews)

    @bp.app_template_global()
    def larvascan_sidebar_url():
        if not is_dev_user(current_user):
            return None
        url = url_for("main.larvascan_central")
        return url if ui_url_allowed(current_user, url, "GET") else None

    @bp.get("/larvascan", endpoint="larvascan_central")
    @login_required
    def central():
        _require_access()
        search = request.args.get("os_id", "").strip()
        larva_filter = normalize_larva_filter(request.args.get("larva_visualizada"), strict=False)
        error = None
        if search:
            try:
                os_id = parse_search_id(search, prefixes=("os", "id")) if len(search) <= 20 else None
            except ValueError:
                os_id = None
            if os_id is None or not 0 < os_id <= 2_147_483_647:
                error = "Informe um número de OS válido."
            else:
                order = _find_order(os_id)
                if order:
                    larva_answer = normalize_larva_filter(order.larva_visualizada, strict=False) or "NAO_INFORMADO"
                    if not larva_filter or larva_answer == larva_filter:
                        return redirect(url_for("main.larvascan_os", os_id=os_id))
                    error = "A OS não corresponde ao filtro de larva visualizada."
                else:
                    error = "Ordem de serviço indisponível para análise."
        return render_template(
            "larvascan_central.html",
            orders=_recent_orders(larva_filter),
            search=search[:20],
            larva_visualizada_selecionada=larva_filter,
            review_url=_review_url("larvascan_review_local"),
            openai_url=_openai_url(),
            error=error,
        )

    @bp.get("/relatorios-coleta-imagens/os/<int:os_id>/larvascan", endpoint="larvascan_os")
    @login_required
    def workspace(os_id):
        order = _order(os_id)
        sources = _sources(order)
        records = (OsAnaliseLarvascan.query.filter_by(ordem_servico_id=order.id)
                   .order_by(OsAnaliseLarvascan.criado_em.desc(), OsAnaliseLarvascan.id.desc()).limit(30).all())
        return render_template("larvascan_os.html", os_id=os_id, sources=sources, versions=VERSIONS,
                               history=[_summary(item) for item in records if item.fonte in sources],
                               central_url=url_for("main.larvascan_central"),
                               review_url=_review_url("larvascan_review_os", os_id=os_id),
                               openai_url=_openai_url(),
                               can_save=ui_url_allowed(current_user, url_for("main.larvascan_save", os_id=os_id), "POST"))

    @bp.post("/larvascan/openai", endpoint="larvascan_openai")
    @login_required
    def openai_analysis():
        _require_access()
        key = openai_vision.api_key()
        if not key:
            return jsonify(erro="Configure a chave da OpenAI no servidor para usar esta análise."), 503
        try:
            payload = read_json_object(openai_vision.MAX_BODY)
            if payload.get("modo") == openai_vision.SECOND_LOOK_MODE:
                if not openai_vision.second_look_enabled():
                    raise openai_vision.AnalysisError("A segunda leitura com OpenAI está desativada.", 403)
                result = openai_vision.second_look(payload, key)
            else:
                frames, mode = openai_vision.frames_from_request(payload)
                result = openai_vision.analyze(frames, key, detailed=mode == "video",
                                               motion_only=mode == "video_movimento")
            response = jsonify(result)
            response.cache_control.no_store = True
            return response
        except openai_vision.AnalysisError as exc:
            return jsonify(erro=str(exc)), exc.status

    @bp.post("/larvascan/treino/revisoes", endpoint="larvascan_review_local")
    @login_required
    def review_local():
        _require_access()
        sources = {name: {"tipo": kind, "referencia": None} for name, kind in LOCAL_SOURCES.items()}
        return store_review(read_json_object(MAX_REVIEW_BODY), None, sources)

    @bp.post("/relatorios-coleta-imagens/os/<int:os_id>/larvascan/treino/revisoes", endpoint="larvascan_review_os")
    @login_required
    def review_os(os_id):
        order = _order(os_id)
        return store_review(read_json_object(MAX_REVIEW_BODY), order, _sources(order))

    @bp.get("/relatorios-coleta-imagens/larvascan/modelos", endpoint="larvascan_status")
    @login_required
    def status():
        _require_access()
        response = jsonify(areas=all((RESOURCES / name).is_file() for name in MODEL_FILES if name.endswith("areas.onnx")),
                           larvas=all((RESOURCES / name).is_file() for name in MODEL_FILES if name.endswith("larvas.onnx")),
                           runtime=all((RESOURCES / name).is_file() for name in RUNTIME_FILES),
                           segundaLeituraOpenAI=openai_vision.second_look_enabled() and bool(_openai_url()),
                           experimental=True, **MODEL_CONFIG)
        response.cache_control.no_store = True
        return response

    @bp.get("/relatorios-coleta-imagens/larvascan/recursos/<path:asset>", endpoint="larvascan_asset")
    @login_required
    def resource(asset):
        _require_access()
        if asset not in ASSETS:
            abort(404)
        response = send_from_directory(RESOURCES, asset, conditional=True,
                                       mimetype=MIME_TYPES.get(Path(asset).suffix, "application/octet-stream"))
        response.cache_control.private = True
        return response

    @bp.post("/relatorios-coleta-imagens/os/<int:os_id>/larvascan/marcacoes", endpoint="larvascan_save")
    @login_required
    def save(os_id):
        order = _order(os_id)
        payload = read_json_object(32_768)
        try:
            identifier = str(UUID(payload.get("id") or ""))
        except (AttributeError, ValueError, TypeError):
            abort(400, description="Identificador da análise inválido.")
        key = payload.get("fonte")
        source = _sources(order).get(key) if isinstance(key, str) else None
        if not source:
            abort(404, description="Mídia indisponível.")
        fields = _evidence(payload, source)
        row = OsAnaliseLarvascan(id=identifier, ordem_servico_id=order.id, usuario_id=current_user.id,
                                fonte=key, referencia=source["referencia"], modelos=VERSIONS, **fields)
        db.session.add(row)
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            existing = db.session.get(OsAnaliseLarvascan, identifier)
            if (not existing or existing.ordem_servico_id != order.id or existing.usuario_id != current_user.id
                or existing.fonte != key or existing.referencia != source["referencia"] or existing.modelos != VERSIONS
                or any(getattr(existing, prop) != value for prop, value in fields.items())):
                abort(409, description="Identificador da análise já em uso.")
            return jsonify(_summary(existing))
        return jsonify(_summary(row)), 201


def _review_url(endpoint, **params):
    url = url_for(f"main.{endpoint}", **params)
    return url if ui_url_allowed(current_user, url, "POST") else None


def _openai_url():
    if not openai_vision.api_key():
        return None
    url = url_for("main.larvascan_openai")
    return url if ui_url_allowed(current_user, url, "POST") else None
