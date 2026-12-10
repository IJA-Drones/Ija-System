import base64
import binascii
from hashlib import sha256
from io import BytesIO
import json
from math import isfinite
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import UUID

import click
from flask import abort, jsonify, request
from flask.cli import with_appcontext
from flask_login import current_user
from PIL import Image
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models import LarvascanExemploTreino


CLASSES = {"agua_visivel", "possivel_acumulo", "larva"}
MAX_JPEG_BYTES = 2 * 1024 * 1024
MAX_REVIEW_BODY = 4 * ((MAX_JPEG_BYTES + 2) // 3) + 32_768
LOCAL_SOURCES = {"video_local": "video", "foto_local": "foto", "camera": "camera"}


def read_json_object(limit):
    if request.content_length is not None and request.content_length > limit:
        abort(413)
    if not request.is_json:
        abort(415, description="Envie as marcações em JSON.")
    body = request.stream.read(limit + 1)
    if len(body) > limit:
        abort(413)
    try:
        payload = json.loads(body)
    except (ValueError, UnicodeError):
        abort(400, description="JSON inválido.")
    if not isinstance(payload, dict):
        abort(400, description="Envie as marcações do quadro.")
    return payload


def frame_time(payload, kind):
    time = payload.get("tempo_ms")
    if kind == "foto":
        valid = time is None
    else:
        valid = type(time) is int and 0 <= time <= 86_400_000
    if not valid:
        abort(400, description="Tempo do quadro inválido.")
    return time


def review_image(value):
    if not isinstance(value, str):
        abort(400, description="Envie a imagem revisada.")
    try:
        jpeg = base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError):
        abort(400, description="Imagem revisada inválida.")
    if len(jpeg) > MAX_JPEG_BYTES:
        abort(413, description="O quadro revisado excedeu 2 MB.")
    try:
        with Image.open(BytesIO(jpeg), formats=("JPEG",)) as image:
            width, height = image.size
            if not 1 <= width <= 4096 or not 1 <= height <= 4096:
                abort(400, description="Use um quadro de até 4096 pixels por lado.")
            image.load()
    except (OSError, ValueError, Image.DecompressionBombError):
        abort(400, description="Quadro JPEG inválido.")
    return jpeg, width, height


def review_boxes(boxes, width, height, larvae_assessable):
    if not isinstance(boxes, list) or len(boxes) > 250:
        abort(400, description="O quadro aceita até 250 marcações.")
    result = []
    for box in boxes:
        if not isinstance(box, dict):
            abort(400, description="Confira as marcações.")
        label = box.get("classe")
        rect = box.get("caixa")
        if not isinstance(label, str) or label not in CLASSES or (label == "larva" and not larvae_assessable):
            abort(400, description="Confira a classe das marcações e a visibilidade das larvas.")
        if (not isinstance(rect, list) or len(rect) != 4
                or not all(type(n) in (int, float) and 0 <= n <= 1 and isfinite(n) for n in rect)):
            abort(400, description="Coordenadas inválidas.")
        x, y, w, h = rect
        if x + w > 1.000001 or y + h > 1.000001:
            abort(400, description="Desenhe as caixas dentro do quadro.")
        left, top, right, bottom = round(x * width), round(y * height), round((x + w) * width), round((y + h) * height)
        if right > width or bottom > height or right - left < 2 or bottom - top < 2:
            abort(400, description="Desenhe as caixas dentro do quadro.")
        result.append({"classe": label, "caixa": [left, top, right - left, bottom - top]})
    return result


def store_review(payload, order, sources):
    try:
        identifier = str(UUID(payload.get("id") or ""))
    except (AttributeError, TypeError, ValueError):
        abort(400, description="Identificador da revisão inválido.")
    key = payload.get("fonte")
    source = sources.get(key) if isinstance(key, str) else None
    if not source:
        abort(404, description="Fonte indisponível para revisão.")
    if payload.get("referencia") != source["referencia"]:
        abort(409, description="A mídia mudou. Reabra a análise.")
    raw_group = payload.get("grupo")
    group = " ".join(raw_group.casefold().split()) if isinstance(raw_group, str) else ""
    larvae_assessable = payload.get("larvas_avaliaveis")
    if (payload.get("revisado") is not True or not 2 <= len(group) <= 80 or not group.isprintable()
            or type(larvae_assessable) is not bool):
        abort(400, description="Informe o local ou voo e confirme que conferiu o quadro.")
    time = frame_time(payload, source["tipo"])
    jpeg, width, height = review_image(payload.get("jpeg"))
    boxes = review_boxes(payload.get("caixas"), width, height, larvae_assessable)
    fields = dict(ordem_servico_id=order.id if order is not None else None, usuario_id=current_user.id,
                  fonte=key, referencia=source["referencia"], tempo_ms=time, grupo=group,
                  larvas_avaliaveis=larvae_assessable, largura=width, altura=height, caixas=boxes, jpeg=jpeg)
    row = LarvascanExemploTreino(id=identifier, **fields)
    db.session.add(row)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        existing = db.session.get(LarvascanExemploTreino, identifier)
        if existing is None or any(getattr(existing, name) != value for name, value in fields.items()):
            abort(409, description="Identificador da revisão já em uso.")
        return jsonify(id=identifier)
    return jsonify(id=identifier), 201


def write_export(path, contents):
    with NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        temporary_path = Path(temp.name)
        try:
            temp.write(contents)
            temp.close()
            temporary_path.replace(path)
        finally:
            temporary_path.unlink(missing_ok=True)


@click.command("larvascan-exportar-revisoes")
@click.option("--saida", required=True, type=click.Path(file_okay=False, path_type=Path),
              help="Diretório dados_locais usado pelo treinador LarvaScan.")
@with_appcontext
def export_reviews(saida):
    """Exporta os quadros conferidos no formato do treinador LarvaScan."""
    records = db.session.execute(db.select(LarvascanExemploTreino).order_by(
        LarvascanExemploTreino.criado_em.desc(), LarvascanExemploTreino.id.desc()
    )).scalars().yield_per(10)
    seen = set()
    for row in records:
        key = sha256(row.grupo.encode() + b"\0" + row.jpeg).hexdigest()
        if key in seen:
            continue
        seen.add(key)
        if row.larvas_avaliaveis:
            target = saida / "revisados" / f"{key}.json"
            target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            data = dict(id=key, grupo=row.grupo, jpeg=base64.b64encode(row.jpeg).decode("ascii"), revisado=True,
                        largura=row.largura, altura=row.altura, caixas=row.caixas)
            write_export(target, json.dumps(data, ensure_ascii=False).encode("utf-8"))
        else:
            target = saida / f"lote-ija-agua-{key}"
            target.mkdir(mode=0o700, parents=True, exist_ok=True)
            write_export(target / "quadro.jpg", row.jpeg)
            annotations = [dict(imagem="quadro.jpg", **box) for box in row.caixas]
            write_export(target / "revisao_areas.json", json.dumps(dict(
                anotacoes=annotations, quadros_sem_indicios=[] if annotations else ["quadro.jpg"]
            )).encode("utf-8"))
            manifest = dict(origens=[dict(id="V001", grupo=row.grupo, conjunto="treino")],
                            quadros=[dict(imagem="quadro.jpg", video="V001", revisao="revisado")])
            write_export(target / "manifesto.json", json.dumps(manifest, ensure_ascii=False).encode("utf-8"))
    click.echo(f"{len(seen)} quadros exportados.")
