import base64
import os
import re
import tempfile
from datetime import datetime, timezone
from io import BytesIO
from xml.sax.saxutils import escape

from flask import current_app
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill, Side, Border
from openpyxl.utils import get_column_letter
from app.models import STATUS_EQUIPAMENTO
from app.shared.pdf_watermark import municipal_canvas
from app.shared.maintenance_time import to_sao_paulo

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Image as RLImage
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


OCEANO_BLUE = colors.HexColor("#1f4f82")
OCEANO_BLUE_LIGHT = colors.HexColor("#eaf2fb")
TEXT_DARK = colors.HexColor("#263247")
TEXT_MUTED = colors.HexColor("#6b778d")
BORDER = colors.HexColor("#d9e2ef")
XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _fmt_dt(value):
    if not value:
        return "-"
    try:
        return to_sao_paulo(value).strftime("%d/%m/%Y %H:%M")
    except Exception:
        return str(value)


def _signature_image(data_url, width_mm=78, height_mm=30):
    if not isinstance(data_url, str):
        return None
    match = re.fullmatch(r"data:image/png;base64,([A-Za-z0-9+/]+={0,2})", data_url.strip())
    if not match:
        return None
    try:
        raw = base64.b64decode(match.group(1), validate=True)
        image = RLImage(BytesIO(raw))
        image.drawWidth = width_mm * mm
        image.drawHeight = height_mm * mm
        return image
    except Exception:
        return None


def _fmt_date(value):
    if not value:
        return "-"
    try:
        return value.strftime("%d/%m/%Y")
    except Exception:
        return str(value)


def _safe(value):
    text = "" if value is None else str(value)
    return text if text.strip() else "-"


def _excel_safe(value):
    return "" if value in (None, "-") else value


def _style_worksheet(ws, *, title, freeze_cell="A3"):
    max_col = ws.max_column
    ws.freeze_panes = freeze_cell
    ws.auto_filter.ref = ws.dimensions

    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=max_col)
    title_cell = ws.cell(row=1, column=1)
    title_cell.value = title
    title_cell.font = Font(bold=True, size=14, color="1F4F82")
    title_cell.alignment = Alignment(horizontal="left")

    header_fill = PatternFill("solid", fgColor="1F4F82")
    header_font = Font(bold=True, color="FFFFFF")
    border = Border(
        left=Side(style="thin", color="D9E2EF"),
        right=Side(style="thin", color="D9E2EF"),
        top=Side(style="thin", color="D9E2EF"),
        bottom=Side(style="thin", color="D9E2EF"),
    )

    for cell in ws[2]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = border

    for row in ws.iter_rows(min_row=3):
        for cell in row:
            if isinstance(cell.value, str):
                cell.data_type = "s"
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            cell.border = border

    for column_cells in ws.columns:
        column_letter = get_column_letter(column_cells[0].column)
        max_length = max(len(str(cell.value or "")) for cell in column_cells)
        ws.column_dimensions[column_letter].width = min(max(max_length + 2, 12), 42)


def _workbook_output(workbook):
    output = BytesIO()
    workbook.save(output)
    output.seek(0)
    return output


def _logo_path():
    return os.path.join(current_app.root_path, "static", "img", "logo_oceano_azul_light.png")


def _try_make_logo(width_mm=36):
    try:
        path = _logo_path()
        if not os.path.exists(path):
            return None
        logo = RLImage(path)
        logo.drawWidth = width_mm * mm
        logo.drawHeight = (width_mm * 0.55) * mm
        return logo
    except Exception:
        return None


def _header_footer(canvas, doc):
    canvas.saveState()
    page_width, page_height = A4

    logo = _try_make_logo(width_mm=30)
    if logo:
        logo.drawOn(canvas, doc.leftMargin, page_height - 14 * mm - logo.drawHeight)

    canvas.setFillColor(OCEANO_BLUE)
    canvas.roundRect(doc.leftMargin, page_height - 31 * mm, doc.width, 2.2 * mm, 2, fill=1, stroke=0)

    canvas.setFillColor(TEXT_MUTED)
    canvas.setFont("Helvetica", 8)
    canvas.drawRightString(doc.leftMargin + doc.width, page_height - 15 * mm, f"Página {canvas.getPageNumber()}")

    canvas.setStrokeColor(BORDER)
    canvas.setLineWidth(0.7)
    canvas.line(doc.leftMargin, 22 * mm, doc.leftMargin + doc.width, 22 * mm)

    canvas.setFillColor(OCEANO_BLUE)
    canvas.setFont("Helvetica-Bold", 7.4)
    canvas.drawCentredString(page_width / 2, 16.5 * mm, "OCEANO AZUL COMERCIO INTERNACIONAL LTDA")
    canvas.setFillColor(TEXT_MUTED)
    canvas.setFont("Helvetica", 6.2)
    canvas.drawCentredString(page_width / 2, 12.8 * mm, "Alameda Rio Negro, 503 - sala 2401")
    canvas.drawCentredString(page_width / 2, 9.8 * mm, "Alphaville Centro Industrial e Empresarial - Barueri SP")
    canvas.restoreState()


def _pdf_cell(value, size=8):
    style = ParagraphStyle("maintenance_cell", fontName="Helvetica", fontSize=size, leading=size + 3)
    return Paragraph(escape(str(value)).replace("\n", "<br/>"), style)


def _info_table(rows):
    table = Table([[_pdf_cell(value) for value in row] for row in rows], colWidths=[32 * mm, 55 * mm, 32 * mm, 55 * mm])
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), OCEANO_BLUE_LIGHT),
        ("BOX", (0, 0), (-1, -1), 0.7, BORDER),
        ("INNERGRID", (0, 0), (-1, -1), 0.45, BORDER),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("FONTNAME", (0, 0), (-1, -1), "Helvetica"),
        ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
        ("FONTNAME", (2, 0), (2, -1), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("TEXTCOLOR", (0, 0), (-1, -1), TEXT_DARK),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
    ]))
    return table


def _pecas_table(usos):
    rows = [["Peça", "Nº de série", "Qtd.", "Data", "Responsável", "Observações"]]
    for uso in usos:
        peca = uso.peca
        usuario = uso.usuario
        rows.append([
            _safe(uso.nome_peca_historico) + ("\nDJI: " + uso.codigo_dji_historico if uso.codigo_dji_historico else ""),
            _safe(uso.numero_serie_historico),
            str(uso.quantidade_usada or 0),
            _fmt_dt(uso.criado_em),
            _safe(getattr(usuario, "nome_uvis", None)),
            _safe(uso.observacoes),
        ])

    if len(rows) == 1:
        rows.append(["Nenhuma peça registrada.", "-", "-", "-", "-", "-"])

    table = Table([rows[0]] + [[_pdf_cell(value, 7.5) for value in row] for row in rows[1:]], colWidths=[33 * mm, 28 * mm, 14 * mm, 27 * mm, 30 * mm, 38 * mm], repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), OCEANO_BLUE),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, 0), 8),
        ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
        ("FONTSIZE", (0, 1), (-1, -1), 7.5),
        ("TEXTCOLOR", (0, 1), (-1, -1), TEXT_DARK),
        ("GRID", (0, 0), (-1, -1), 0.45, BORDER),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f7f9fc")]),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    return table


EQUIPMENT_LABELS = {"drones": "Drone", "veiculos": "Veículo", "controles_remotos": "Controle remoto"}


def build_manutencao_pdf(equipment, usos, manutencao=None):
    is_vehicle = equipment.tipo_equipamento == "veiculos"
    source = equipment.drone_vinculado if equipment.tipo_equipamento == "controles_remotos" else equipment
    name = equipment.renomacao or str(equipment.id)
    tmp_pdf = tempfile.NamedTemporaryFile(delete=False, suffix=".pdf")
    path = tmp_pdf.name
    tmp_pdf.close()

    doc = SimpleDocTemplate(
        path,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=38 * mm,
        bottomMargin=28 * mm,
        title=f"OS de manutenção {getattr(manutencao, 'numero_os', '')} - {name}",
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "maintenance_title",
        parent=styles["Title"],
        fontName="Helvetica-Bold",
        fontSize=18,
        leading=22,
        textColor=OCEANO_BLUE,
        alignment=0,
        spaceAfter=6,
    )
    subtitle_style = ParagraphStyle(
        "maintenance_subtitle",
        parent=styles["BodyText"],
        fontSize=9,
        leading=12,
        textColor=TEXT_MUTED,
        spaceAfter=14,
    )
    section_style = ParagraphStyle(
        "maintenance_section",
        parent=styles["Heading2"],
        fontName="Helvetica-Bold",
        fontSize=11,
        leading=14,
        textColor=OCEANO_BLUE,
        spaceBefore=12,
        spaceAfter=8,
        keepWithNext=True,
    )

    total_pecas = sum((uso.quantidade_usada or 0) for uso in usos)
    aberta_em = _fmt_dt(getattr(manutencao, "aberta_em", None)) if manutencao else "-"
    encerrada_em = _fmt_dt(getattr(manutencao, "encerrada_em", None)) if manutencao else "-"
    status_manutencao = _safe(getattr(manutencao, "status", None)).capitalize() if manutencao else "Aberta"
    identity_rows = [
        [EQUIPMENT_LABELS[equipment.tipo_equipamento], _safe(name), "Modelo", _safe(equipment.modelo)],
        ["Nº de série", _safe(equipment.numero_serie), "Situação na frota", _safe(equipment.status)],
    ]
    if is_vehicle:
        km = getattr(manutencao, "km_recebimento", None)
        identity_rows.append(["Placa", _safe(equipment.placa), "Km no recebimento", _safe(km)])
    story = [
        Paragraph(f"OS de manutenção {getattr(manutencao, 'numero_os', '')}", title_style),
        Paragraph(
            f"{escape(name)}. Emitido em {_fmt_dt(datetime.now(timezone.utc))} (São Paulo).",
            subtitle_style,
        ),
        _info_table([
            *identity_rows,
            ["Equipe", _safe(getattr(getattr(source, "equipe", None), "nome_equipe", None)), "Status manutenção", status_manutencao],
            ["Abertura", aberta_em, "Encerramento", encerrada_em],
            ["Status do equipamento", STATUS_EQUIPAMENTO.get(getattr(manutencao, "status_equipamento", None), "Sem status registrado"),
             "Última alteração", _fmt_dt(getattr(manutencao, "status_equipamento_em", None))],
            ["Resp. técnico", _safe(getattr(manutencao, "responsavel_manutencao", None)), "Resp. avaria", _safe(getattr(manutencao, "responsavel_avaria", None))],
            ["Condutor responsável" if is_vehicle else "Piloto responsável", _safe(getattr(manutencao, "piloto_responsavel_avaria", None)), "Equipamento testado", "Sim" if getattr(manutencao, "drone_testado", False) else "Não"],
            ["Recebimento", _fmt_dt(getattr(manutencao, "recebido_em", None)), "Tipo", _safe(getattr(manutencao, "tipo_manutencao", None))],
            ["Total de itens usados", str(total_pecas), "Registros", str(len(usos))],
        ]),
        Spacer(1, 8 * mm),

    ]

    from app.modules.equipamentos.manutencao import CONDICOES_CHEGADA, CONDICOES_FINAIS
    for title, value in (
        ("Relato de entrada", getattr(manutencao, "avarias_identificadas", None)),
        ("Condição de chegada", CONDICOES_CHEGADA.get(getattr(manutencao, "condicao_chegada", None))),
        ("Diagnóstico técnico", getattr(manutencao, "diagnostico_tecnico", None)),
        ("Serviços realizados", getattr(manutencao, "servicos_realizados", None)),
        ("Testes após o reparo", getattr(manutencao, "observacoes_teste", None)),
        ("Condição final", CONDICOES_FINAIS.get(getattr(manutencao, "condicao_final", None))),
        ("Observações", getattr(manutencao, "observacoes", None)),
    ):
        story.extend([Paragraph(title, section_style), _pdf_cell(_safe(value), 9)])
    if manutencao and manutencao.historico_status:
        story.append(Paragraph("Histórico de status", section_style))
        for evento in manutencao.historico_status:
            story.append(_pdf_cell(f"{_fmt_dt(evento.alterado_em)} · {STATUS_EQUIPAMENTO[evento.status_equipamento]} · "
                                   f"{evento.usuario_nome or 'Responsável não registrado'}", 9))
    damaged = getattr(manutencao, "pecas_avariadas", None) or []
    if damaged:
        story.append(Paragraph("Peças avariadas (sem baixa de estoque)", section_style))
        for row in damaged:
            label = row["nome"] + (" · DJI: " + row["codigo_dji"] if row.get("codigo_dji") else "")
            story.extend([_pdf_cell(label, 9), _pdf_cell(row["descricao"], 9), Spacer(1, 3 * mm)])
    pending = getattr(manutencao, "pecas_reparo", None) or []
    if pending:
        story.append(Paragraph("Rascunho de peças do reparo (sem baixa)", section_style))
        for row in pending:
            story.append(_pdf_cell(f"{row['nome']} · {row['quantidade']} un. · DJI: {row.get('codigo_dji') or '-'} · {row['observacoes']}", 9))
    story.extend([Paragraph("Peças utilizadas - baixa registrada", section_style), _pecas_table(usos)])

    signature_rows = []
    for label, name, signature in (
        ("Responsável técnico pela manutenção", getattr(manutencao, "responsavel_manutencao", None), getattr(manutencao, "assinatura_responsavel_tecnico", None)),
        ("Responsável pela avaria", getattr(manutencao, "responsavel_avaria", None), getattr(manutencao, "assinatura_responsavel_avaria", None)),
    ):
        image = _signature_image(signature)
        cell = [Paragraph(f"<b>{label}</b>", styles["Normal"]), Paragraph(_safe(name), styles["BodyText"]), Spacer(1, 3)]
        cell.append(image if image else Paragraph("Assinatura não informada.", styles["BodyText"]))
        signature_rows.append(cell)
    signature_table = Table([signature_rows], colWidths=[doc.width / 2, doc.width / 2])
    signature_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F8FAFC")),
        ("BOX", (0, 0), (-1, -1), 0.6, BORDER),
        ("INNERGRID", (0, 0), (-1, -1), 0.4, BORDER),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
    ]))
    story.extend([Paragraph("Assinaturas", section_style), signature_table])

    doc.build(story, onFirstPage=_header_footer, onLaterPages=_header_footer,
              canvasmaker=municipal_canvas(getattr(manutencao, "prefeitura_id", None) or equipment.prefeitura_id))
    return path


def build_manutencoes_excel(manutencoes):
    workbook = Workbook()
    ws = workbook.active
    ws.title = "Manutencoes"
    ws.append([""])
    ws.append([
        "OS de manutenção",
        "Equipamento",
        "Modelo",
        "Nº de série",
        "Equipe",
        "Status",
        "Abertura",
        "Encerramento",
        "Aberta por",
        "Encerrada por",
        "Total de peças",
        "Registros de peças",
        "Observações", "Recebimento", "Condição de chegada", "Relato de entrada", "Diagnóstico técnico",
        "Tipo de manutenção", "Serviços realizados", "Testes após reparo", "Condição final", "Peças avariadas",
        "Tipo de equipamento", "Placa", "Km no recebimento", "Status do equipamento", "Última alteração de status",
    ])
    historico = workbook.create_sheet("Histórico de status")
    historico.append([""])
    historico.append(["OS de manutenção", "Equipamento", "Status do equipamento", "Data e hora (São Paulo)", "Responsável"])

    for manutencao in manutencoes:
        equipment = manutencao.equipamento
        source = equipment.drone_vinculado if manutencao.controle_id else equipment
        usos = list(manutencao.pecas_usadas)
        ws.append([
            manutencao.numero_os,
            _excel_safe(equipment.renomacao),
            _excel_safe(equipment.modelo),
            _excel_safe(equipment.numero_serie),
            _excel_safe(getattr(source.equipe, "nome_equipe", None)),
            "Aberta" if manutencao.status == "aberta" else "Encerrada",
            _fmt_dt(manutencao.aberta_em),
            _fmt_dt(manutencao.encerrada_em),
            _excel_safe(getattr(getattr(manutencao, "aberta_por", None), "nome_uvis", None)),
            _excel_safe(getattr(getattr(manutencao, "encerrada_por", None), "nome_uvis", None)),
            sum((uso.quantidade_usada or 0) for uso in usos),
            len(usos),
            _excel_safe(manutencao.observacoes), _fmt_dt(manutencao.recebido_em),
            _excel_safe(manutencao.condicao_chegada), _excel_safe(manutencao.avarias_identificadas),
            _excel_safe(manutencao.diagnostico_tecnico), _excel_safe(manutencao.tipo_manutencao),
            _excel_safe(manutencao.servicos_realizados), _excel_safe(manutencao.observacoes_teste),
            _excel_safe(manutencao.condicao_final),
            "; ".join(f"{row['nome']}: {row['descricao']}" for row in (manutencao.pecas_avariadas or [])),
            EQUIPMENT_LABELS[equipment.tipo_equipamento],
            _excel_safe(getattr(equipment, "placa", None)),
            manutencao.km_recebimento,
            STATUS_EQUIPAMENTO.get(manutencao.status_equipamento, "Sem status registrado"),
            _fmt_dt(manutencao.status_equipamento_em),
        ])
        for evento in manutencao.historico_status:
            historico.append([manutencao.numero_os, _excel_safe(equipment.renomacao), STATUS_EQUIPAMENTO[evento.status_equipamento],
                              _fmt_dt(evento.alterado_em), _excel_safe(evento.usuario_nome or "Responsável não registrado")])

    _style_worksheet(ws, title="Histórico de OS de manutenção")
    _style_worksheet(historico, title="Alterações de status do equipamento")
    filename = f"historico_manutencoes_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
    return _workbook_output(workbook), filename


def build_pecas_usadas_excel(usos):
    workbook = Workbook()
    ws = workbook.active
    ws.title = "Pecas usadas"
    ws.append([""])
    ws.append([
        "ID",
        "OS de manutenção",
        "Status manutenção",
        "Equipamento",
        "Modelo",
        "Peça",
        "Nº de série peça",
        "Quantidade usada",
        "Registrado por",
        "Data do registro",
        "Observações", "Código DJI / Part Number", "Placa",
    ])

    for uso in usos:
        manutencao = uso.manutencao
        equipment = uso.equipamento
        peca = uso.peca
        ws.append([
            uso.id,
            getattr(manutencao, "numero_os", None) or "",
            ("Aberta" if getattr(manutencao, "status", None) == "aberta" else "Encerrada") if manutencao else "",
            _excel_safe(equipment.renomacao),
            _excel_safe(equipment.modelo),
            _excel_safe(uso.nome_peca_historico),
            _excel_safe(uso.numero_serie_historico),
            uso.quantidade_usada or 0,
            _excel_safe(getattr(getattr(uso, "usuario", None), "nome_uvis", None)),
            _fmt_dt(uso.criado_em),
            _excel_safe(uso.observacoes), _excel_safe(uso.codigo_dji_historico),
            _excel_safe(getattr(equipment, "placa", None)),
        ])

    _style_worksheet(ws, title="Histórico geral de peças usadas em manutenções")
    filename = f"pecas_usadas_manutencoes_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
    return _workbook_output(workbook), filename
