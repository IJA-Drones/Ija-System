"""PDF individual da inspeção semanal de um veículo ou drone do Agro."""

import base64
from datetime import timedelta
from io import BytesIO
from math import ceil

from flask import current_app
from PIL import Image
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Image as PDFImage
from reportlab.platypus import KeepTogether, SimpleDocTemplate, Spacer, Table, TableStyle
from requests import RequestException

from app.modules.agenda_notificacoes import agora_brasilia_naive
from app.modules.agro.checklist_images import MAX_IMAGE_BYTES
from app.modules.agro.checklists import GROUP_TITLES, GROUPS, ITEM_LABELS, SIGNATURE_PREFIX, _valid_signature
from app.modules.agro.exporters import (
    BORDER, IJA_GREEN, IJA_GREEN_DARK, SURFACE, TEXT_MAIN, TEXT_MUTED, _paragraph, _try_make_agro_logo,
)
from app.shared import skybox
from app.shared.pdf_watermark import municipal_canvas


MARGIN = 42
WIDTH = A4[0] - 2 * MARGIN
GREEN = colors.HexColor("#196443")
WARNING = colors.HexColor("#AC391E")
COLUMN_WIDTH = (WIDTH - 14) / 2


def _text(value, size=10, color=TEXT_MAIN, *, bold=False, keep=False):
    style = ParagraphStyle("checklist", fontName="Helvetica-Bold" if bold else "Helvetica",
                           fontSize=size, leading=size + 3, textColor=color, keepWithNext=keep)
    return _paragraph(value, style)


def _page_frame(item, title):
    logo = _try_make_agro_logo(width_mm=25)
    start = item["semana_inicio"]
    week = f"{start:%d/%m/%Y} a {start + timedelta(days=6):%d/%m/%Y}"
    issued = agora_brasilia_naive().strftime("%d/%m/%Y às %H:%M")
    right, top = A4[0] - MARGIN, A4[1]

    def draw(canvas, doc):
        canvas.saveState()
        if logo:
            logo.drawOn(canvas, MARGIN, top - 88)
        x = MARGIN + 84 if logo else MARGIN
        canvas.setFont("Helvetica-Bold", 9)
        canvas.setFillColor(GREEN)
        canvas.drawString(x, top - 42, "IJA DRONES    /    OPERAÇÃO AGRO")
        canvas.setFont("Helvetica-Bold", 19)
        canvas.setFillColor(TEXT_MAIN)
        canvas.drawString(x, top - 67, title)
        canvas.setFont("Helvetica-Bold", 8)
        canvas.setFillColor(TEXT_MUTED)
        canvas.drawRightString(right, top - 42, "SEMANA DE REFERÊNCIA")
        canvas.setFont("Helvetica", 10)
        canvas.setFillColor(TEXT_MAIN)
        canvas.drawRightString(right, top - 66, week)
        canvas.setFillColor(IJA_GREEN_DARK)
        canvas.rect(MARGIN, top - 98, WIDTH, 1.5, fill=1, stroke=0)
        canvas.setFillColor(IJA_GREEN)
        canvas.rect(MARGIN, top - 98, 70, 1.5, fill=1, stroke=0)
        canvas.setStrokeColor(BORDER)
        canvas.line(MARGIN, 44, right, 44)
        canvas.setFont("Helvetica-Bold", 8.5)
        canvas.setFillColor(TEXT_MUTED)
        canvas.drawString(MARGIN, 28, f"IJA Drones   /   Agro     ·     Registro #{item['id']}")
        canvas.setFont("Helvetica", 8.5)
        canvas.drawCentredString(A4[0] / 2, 28, f"Emitido em {issued}")
        canvas.drawRightString(right, 28, f"Página {doc.page}")
        canvas.restoreState()

    return draw


def _identification(item, photo_count):
    fields = [(item["actor_label"], item["piloto_nome"])]
    for field in item["meta"]:
        label, value = field["label"], field["value"]
        if label == "Responsável informado":
            continue  # Appears next to the original signature.
        if label == "Quilometragem":
            value = value.replace(".", ",")
        fields.append((label, value))
    fields.append(("Data da inspeção", item["data_registro"].strftime("%d/%m/%Y às %H:%M")))
    if item["tipo"] == "drone":
        fields.append(("Fotos anexadas", photo_count))
    cells = [[_text(label.upper(), 8, TEXT_MUTED, bold=True), _text(value, 10, bold=True)]
             for label, value in fields]
    cells.extend([""] * (-len(cells) % 3))
    return Table([cells[i:i + 3] for i in range(0, len(cells), 3)], colWidths=[WIDTH / 3] * 3, style=[
        ("BACKGROUND", (0, 0), (-1, -1), SURFACE), ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("INNERGRID", (0, 0), (-1, -1), 0.5, BORDER), ("BOX", (0, 0), (-1, -1), 0.5, BORDER),
        ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
        ("LEFTPADDING", (0, 0), (-1, -1), 9),
    ])


def _items(checklist):
    groups = list(GROUPS[checklist.tipo].items())
    half = len(groups) // 2

    def column(sections):
        rows = []
        style = TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("FONTSIZE", (0, 0), (-1, -1), 9),
            ("LEADING", (0, 0), (-1, -1), 11), ("TEXTCOLOR", (0, 0), (-1, -1), TEXT_MAIN),
            ("ALIGN", (1, 0), (1, -1), "RIGHT"), ("TEXTCOLOR", (1, 0), (1, -1), GREEN),
            ("FONTNAME", (1, 0), (1, -1), "Helvetica-Bold"),
            ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
            ("LINEBELOW", (0, 0), (-1, -1), 0.4, BORDER),
        ])
        for key, fields in sections:
            index = len(rows)
            rows.append([GROUP_TITLES[key], ""])
            style.add("SPAN", (0, index), (1, index))
            style.add("BACKGROUND", (0, index), (1, index), colors.HexColor("#EAF4EE"))
            style.add("TEXTCOLOR", (0, index), (0, index), GREEN)
            style.add("FONTNAME", (0, index), (0, index), "Helvetica-Bold")
            for field in fields:
                if field == "tanque" and field not in checklist.respostas:
                    continue
                ok = checklist.respostas.get(field) is True
                if not ok:
                    style.add("TEXTCOLOR", (0, len(rows)), (1, len(rows)), WARNING)
                    style.add("BACKGROUND", (0, len(rows)), (1, len(rows)), colors.HexColor("#FFF3EB"))
                rows.append([ITEM_LABELS[field], "OK" if ok else "Defeito"])
        return Table(rows, colWidths=[COLUMN_WIDTH - 55, 55], style=style)

    return Table([[column(groups[:half]), "", column(groups[half:])]], colWidths=[COLUMN_WIDTH, 14, COLUMN_WIDTH],
                 style=[("VALIGN", (0, 0), (-1, -1), "TOP"),
                        *[(side + "PADDING", (0, 0), (-1, -1), 0) for side in ("LEFT", "RIGHT", "TOP", "BOTTOM")]])


def _signature(checklist):
    signature = checklist.assinatura_piloto
    if _valid_signature(signature):
        data = base64.b64decode(signature[len(SIGNATURE_PREFIX):])
        image = PDFImage(BytesIO(data), width=180, height=45)
    else:
        image = _text("Assinatura indisponível" if signature else "Sem assinatura registrada", 9, TEXT_MUTED)
    signer = [_text("ASSINATURA DO PILOTO", 8, TEXT_MUTED, bold=True),
              _text(checklist.nome_responsavel, 11, bold=True)]
    return Table([[signer, image]], colWidths=[WIDTH - 205, 205], style=[
        ("LINEABOVE", (0, 0), (-1, 0), 0.7, BORDER), ("VALIGN", (0, 0), (-1, 0), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (0, 0), 0),
    ])


def _photo(image, width, height):
    try:
        raw = skybox.download_skybox_bytes(image.arquivo_path, max_bytes=MAX_IMAGE_BYTES, timeout=(3, 10))
        with Image.open(BytesIO(raw), formats=["JPEG"]) as source:
            if max(source.size) > 2048:
                raise ValueError("Foto fora do padrão do checklist")
            source.load()
            scale = min(width / source.width, height / source.height)
            return PDFImage(BytesIO(raw), width=source.width * scale, height=source.height * scale)
    except (skybox.SkyboxError, RequestException, OSError, ValueError, Image.DecompressionBombError):
        current_app.logger.warning("Foto %s do checklist Agro indisponível para o PDF.", image.id)
        return _text("Foto indisponível", 11, WARNING, bold=True)


def _photos(checklist):
    count = len(checklist.imagens)
    compact = checklist.tipo == "drone" and count <= 2
    columns = count if compact else (1 if count <= 2 else 2)
    height = 250 if compact else 555 / ceil(count / columns)
    width = WIDTH / columns
    cells = []
    for index, image in enumerate(checklist.imagens, 1):
        photo = _photo(image, width - 20, height - 35)
        cells.append([photo, Spacer(1, 5), _text(f"Foto {index} de {count}", 9, TEXT_MUTED, bold=True)])
    cells.extend([""] * (-count % columns))
    return Table([cells[i:i + columns] for i in range(0, len(cells), columns)],
                 colWidths=[width] * columns, style=[
                     ("GRID", (0, 0), (-1, -1), 0.5, BORDER),
                     ("TOPPADDING", (0, 0), (-1, -1), 9), ("BOTTOMPADDING", (0, 0), (-1, -1), 9),
                     ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                     ("LEFTPADDING", (0, 0), (-1, -1), 10), ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                 ])


def build_checklist_pdf(item, checklist):
    output = BytesIO()
    title = "Checklist semanal do " + item["tipo_label"].lower()
    doc = SimpleDocTemplate(output, pagesize=A4, author="IJA Drones", title=f"{title} | IJA Drones",
                            leftMargin=MARGIN - 6, rightMargin=MARGIN - 6, topMargin=105, bottomMargin=46)
    frame = _page_frame(item, title)
    failures = item["falhas"]
    status = "1 pendência" if failures == 1 else f"{failures} pendências"
    result = f"{item['itens_ok']} de {item['itens_total']} itens em ordem"
    if failures:
        result += f"    ·    {status}"
    summary = Table([[_text("Itens verificados", 13, bold=True), result]], colWidths=[165, WIDTH - 165], style=[
        ("ALIGN", (1, 0), (1, 0), "RIGHT"), ("VALIGN", (0, 0), (-1, 0), "MIDDLE"),
        ("TEXTCOLOR", (1, 0), (1, 0), WARNING if failures else GREEN),
        ("FONTNAME", (1, 0), (1, 0), "Helvetica-Bold"), ("LEFTPADDING", (0, 0), (0, 0), 0),
        ("RIGHTPADDING", (1, 0), (1, 0), 0),
    ])
    story = [_identification(item, len(checklist.imagens)), Spacer(1, 11), summary, Spacer(1, 5),
             _items(checklist), Spacer(1, 13), _text("Observações", 12, bold=True, keep=True)]
    if not item["observacoes"]:
        story.append(_text("Sem observações registradas.", 10, TEXT_MUTED))
    for note in item["observacoes"]:
        story.extend([_text(note["label"], 9, GREEN, bold=True, keep=True), _text(note["value"]), Spacer(1, 4)])
    story.extend([Spacer(1, 12), _signature(checklist)])
    if checklist.imagens:
        story.append(KeepTogether([
            Spacer(1, 10), _text("Fotos da inspeção", 13, bold=True),
            _text(f"{item['subtitulo']}   ·   {item['titulo']}", 10, TEXT_MUTED),
            Spacer(1, 9), _photos(checklist),
        ]))
    doc.build(story, onFirstPage=frame, onLaterPages=frame, canvasmaker=municipal_canvas(checklist.prefeitura_id))
    output.seek(0)
    return output
