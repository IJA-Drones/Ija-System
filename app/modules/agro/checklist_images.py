"""Fotos privadas de cada inspeção semanal do Agro."""

from io import BytesIO
from uuid import uuid4

from flask import abort, current_app, request, url_for
from PIL import Image, ImageOps
from requests import RequestException
from werkzeug.datastructures import FileStorage

from app.extensions import db
from app.models import ChecklistSemanalAgroImagem
from app.shared import file_recovery, skybox


MAX_IMAGES = 6
MAX_IMAGE_MB = 10
MAX_MEGAPIXELS = 25
MAX_IMAGE_BYTES = MAX_IMAGE_MB * 1024 * 1024


class ChecklistImageError(ValueError):
    pass


def _prepare_image(upload):
    raw = upload.stream.read(MAX_IMAGE_BYTES + 1)
    if len(raw) > MAX_IMAGE_BYTES:
        raise ChecklistImageError(f"Cada imagem deve ter até {MAX_IMAGE_MB} MB.")
    try:
        with Image.open(BytesIO(raw), formats=["JPEG", "PNG", "WEBP"]) as image:
            if image.width * image.height > MAX_MEGAPIXELS * 1_000_000 or getattr(image, "is_animated", False):
                raise ChecklistImageError(f"Envie imagens estáticas de até {MAX_MEGAPIXELS} megapixels.")
            image.thumbnail((2048, 2048), Image.Resampling.LANCZOS)
            ImageOps.exif_transpose(image, in_place=True)
            # Preserve orientation and discard metadata, including GPS coordinates.
            pixels = image.convert("RGBA")
            clean = Image.new("RGB", image.size, "white")
            clean.paste(pixels, mask=pixels.getchannel("A"))
            output = BytesIO()
            clean.save(output, format="JPEG", quality=90)
            output.seek(0)
            return FileStorage(stream=output, filename=f"{uuid4().hex}.jpg", content_type="image/jpeg")
    except ChecklistImageError:
        raise
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
        raise ChecklistImageError("Envie uma imagem válida em JPG, PNG ou WebP.") from exc


def prepare_changes(files, form, selected):
    changes = {}
    for kind, label in (("veiculo", "veículo"), ("drone", "drone")):
        uploads = [file for file in files.getlist(f"imagens_{kind}") if file.filename]
        remove_ids = set(form.getlist(f"remover_imagens_{kind}"))
        if not uploads and not remove_ids:
            continue
        if kind not in selected:
            raise ChecklistImageError(f"Selecione o {label} para alterar suas imagens.")
        if len(uploads) > MAX_IMAGES:
            raise ChecklistImageError(f"Envie até {MAX_IMAGES} imagens por equipamento.")
        changes[kind] = ([_prepare_image(upload) for upload in uploads], remove_ids)
    return changes


def _cleanup_untracked(paths):
    for path in paths:
        try:
            skybox.delete_skybox_file(path)
        except (skybox.SkyboxError, RequestException):
            current_app.logger.warning("Falha ao remover imagem do checklist Agro no Skybox.")


def commit_with_images(checklist_ids, week, changes):
    # The upsert holds the checklist row locks. Recount here so concurrent
    # submissions cannot exceed the limit or remove another inspection's files.
    removed = []
    for kind, (uploads, remove_ids) in changes.items():
        images = ChecklistSemanalAgroImagem.query.filter_by(checklist_id=checklist_ids[kind]).all()
        existing = {str(image.id): image for image in images}
        if not remove_ids.issubset(existing):
            raise ChecklistImageError("Confira as imagens salvas antes de removê-las.")
        if len(existing) - len(remove_ids) + len(uploads) > MAX_IMAGES:
            raise ChecklistImageError(f"Cada equipamento pode ter até {MAX_IMAGES} imagens por semana.")
        removed.extend(existing[key] for key in remove_ids)

    if changes and not skybox.skybox_enabled():
        raise skybox.SkyboxError("Skybox indisponível.")

    uploaded = []
    try:
        for kind, (uploads, _) in changes.items():
            checklist_id = checklist_ids[kind]
            for upload in uploads:
                path = f"agro/checklists-semanais/{week}/{checklist_id}/{upload.filename}"
                marker = skybox.upload_file_to_skybox(upload, path)
                uploaded.append(marker)
                db.session.add(ChecklistSemanalAgroImagem(checklist_id=checklist_id, arquivo_path=marker))

        for image in removed:
            if file_recovery.enabled():
                skybox.delete_skybox_file(image.arquivo_path)
            db.session.delete(image)
        db.session.commit()
    except Exception:
        # The recovery worker checks committed references even on an ambiguous
        # commit. Only installations without the journal need direct cleanup.
        if not file_recovery.enabled():
            _cleanup_untracked(uploaded)
        raise
    if not file_recovery.enabled():
        _cleanup_untracked(image.arquivo_path for image in removed)


def image_links(checklist):
    return [
        {"id": image.id, "url": url_for("main.agro_checklist_semanal_imagem",
                                        checklist_id=checklist.id, imagem_id=image.id)}
        for image in checklist.imagens
    ]


def serve_image(path):
    try:
        response = skybox.stream_skybox_file(path, request.headers.get("Range"))
    except skybox.SkyboxFileNotFoundError:
        abort(404)
    except (skybox.SkyboxError, RequestException):
        abort(503, description="Não foi possível carregar a imagem do checklist.")
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Content-Type"] = "image/jpeg"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response
