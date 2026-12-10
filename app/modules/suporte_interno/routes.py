"""Abertura, acompanhamento e triagem dos chamados da Oceano Azul."""

import secrets
from io import BytesIO
from pathlib import Path

from flask import Blueprint, abort, current_app, flash, g, jsonify, redirect, render_template, request, send_file, session, url_for
from flask_login import current_user, login_required
from requests import RequestException
from sqlalchemy import case, func, or_
from sqlalchemy.orm import joinedload
from werkzeug.wsgi import get_input_stream

from app.core.errors import _render_error
from app.modules.configuracoes.service import MAX_IMAGE_BYTES, normalize_image
from app.shared.csrf_security import CSRF_SESSION_KEY, csrf_token
from app.shared.file_recovery import FileRecoveryError
from app.shared.skybox import SkyboxError, SkyboxFileNotFoundError, stream_skybox_file
from . import service
from .models import ChamadoInterno, ChamadoInternoEvento, ChamadoInternoImagem, ChamadoInternoRelatorio

bp = Blueprint("suporte_interno", __name__, url_prefix="/suporte-interno")


@bp.url_value_preprocessor
def limitar_formulario(endpoint, values):
    # O CSRF global também lê o formulário. Limitar o stream antes dos hooks de
    # autenticação evita receber um multipart inteiro para só depois medir os arquivos.
    if request.method == "POST":
        limite = 256 * 1024
        if endpoint == "suporte_interno.novo":
            limite += 2 * MAX_IMAGE_BYTES
        elif endpoint == "suporte_interno.publicar_relatorio":
            limite += service.MAX_REPORT_BYTES
        if request.max_content_length is not None:
            limite = min(limite, request.max_content_length)
        request.stream = get_input_stream(request.environ, max_content_length=limite)


@bp.errorhandler(413)
def formulario_muito_grande(error):
    mensagem = {
        "suporte_interno.novo": "Envie até duas imagens de no máximo 5 MB cada.",
        "suporte_interno.publicar_relatorio": "Envie um PDF de no máximo 10 MB.",
    }.get(request.endpoint, "Reduza o texto enviado e tente novamente.")
    return _render_error(413, "O formulário ultrapassou o limite", mensagem)


@bp.before_request
@login_required
def exigir_acesso():
    if not service.is_member(current_user):
        abort(403)
    if request.method == "POST":
        esperado = session.get(CSRF_SESSION_KEY)
        enviado = request.form.get("_csrf_token", "")
        if not esperado or not secrets.compare_digest(esperado.encode(), enviado.encode()):
            abort(403)


@bp.after_request
def manter_privado(response):
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


def _contadores_sidebar():
    if 'suporte_contadores' not in g:
        atualizacoes = triagem = 0
        if service.is_member(current_user):
            atualizacoes = (
                ChamadoInterno.query.filter_by(solicitante_id=current_user.id, novidade=True)
                .with_entities(func.coalesce(func.sum(ChamadoInterno.nao_lidas), 0)).scalar()
            )
            if service.is_dev(current_user):
                triagem = ChamadoInterno.query.filter(ChamadoInterno.aguarda_triagem).count()
        g.suporte_contadores = {'atualizacoes': atualizacoes, 'triagem': triagem}
    return g.suporte_contadores


@bp.app_context_processor
def navegacao_suporte():
    return {
        "suporte_interno_disponivel": service.is_member(current_user),
        "suporte_interno_contadores": _contadores_sidebar,
    }


@bp.context_processor
def opcoes_chamado():
    return {
        "is_dev": service.is_dev(current_user),
        "CATEGORIAS": service.CATEGORIAS,
        "PRIORIDADES": service.PRIORIDADES,
        "STATUS": service.STATUS,
        "suporte_csrf": csrf_token(required=True),
    }


def _chamado_visivel(ticket_id):
    query = ChamadoInterno.query.filter_by(id=ticket_id)
    if not service.is_dev(current_user):
        query = query.filter_by(solicitante_id=current_user.id)
    return query.first_or_404()


def _lista(*, fila_dev=False):
    query = ChamadoInterno.query.options(joinedload(ChamadoInterno.responsavel))
    if not fila_dev:
        query = query.filter_by(solicitante_id=current_user.id)

    campos = ["q", "status", "categoria"]
    if fila_dev:
        campos.extend(["prioridade", "responsavel_id"])
    filtros = {campo: request.args.get(campo, "").strip()[:160] for campo in campos}
    for campo in campos:
        valor = filtros[campo]
        if not valor:
            continue
        if campo == "q":
            condicoes = [ChamadoInterno.titulo.icontains(valor, autoescape=True)]
            if fila_dev:
                condicoes.append(ChamadoInterno.solicitante_nome.icontains(valor, autoescape=True))
            protocolo = valor.lstrip("#")
            if protocolo.isascii() and protocolo.isdecimal() and len(protocolo) <= 10:
                condicoes.append(ChamadoInterno.id == int(protocolo))
            query = query.filter(or_(*condicoes))
        elif campo == "responsavel_id":
            if valor == "sem_responsavel":
                query = query.filter_by(responsavel_id=None)
            else:
                responsavel_id = request.args.get("responsavel_id", type=int)
                if responsavel_id is None:
                    abort(400)
                query = query.filter_by(responsavel_id=responsavel_id)
        else:
            query = query.filter_by(**{campo: valor})

    if fila_dev:
        query = query.order_by(
            case(
                (ChamadoInterno.status.in_(service.STATUS_ATIVOS), 0),
                (ChamadoInterno.status == "planejada", 1),
                else_=2,
            ),
            case((ChamadoInterno.categoria == "erro", 0), else_=1),
            case({"high": 0, "medium": 1, "low": 2}, value=ChamadoInterno.prioridade, else_=3),
            ChamadoInterno.criado_em, ChamadoInterno.id,
        )
    else:
        query = query.order_by(ChamadoInterno.novidade.desc(), ChamadoInterno.criado_em.desc(), ChamadoInterno.id.desc())
    pagination_args = {k: v for k, v in filtros.items() if v}
    pagina = query.paginate(page=max(1, request.args.get("page", 1, type=int)), per_page=20, error_out=False)
    ultima_pagina = max(1, pagina.pages)
    if pagina.page > ultima_pagina:
        endpoint = ".fila" if fila_dev else ".index"
        return redirect(url_for(endpoint, page=ultima_pagina, **pagination_args))
    return render_template(
        "suporte_interno/index.html", tickets=pagina.items, pagination=pagina, filtros=filtros,
        pagination_args=pagination_args, modo="fila" if fila_dev else "meus",
        ativos=service.active_count(current_user), devs=service.eligible_devs() if fila_dev else [],
    )


@bp.get("/", strict_slashes=False)
def index():
    return _lista()


@bp.get("/fila")
def fila():
    if not service.is_dev(current_user):
        abort(403)
    return _lista(fila_dev=True)


def _imagens():
    arquivos = [f for f in request.files.getlist("imagens") if f.filename]
    if len(arquivos) > 2:
        raise ValueError("Anexe no máximo duas imagens ao chamado.")
    imagens = []
    for arquivo in arquivos:
        dados, nome = normalize_image(arquivo)
        imagens.append((Path(nome).stem[:176] + ".png", "image/png", dados))
    return imagens


@bp.route("/novo", methods=["GET", "POST"])
def novo():
    erro = None
    codigo = 200
    if request.method == "POST":
        try:
            ticket = service.create_ticket(
                current_user, titulo=request.form.get("titulo"), categoria=request.form.get("categoria"),
                descricao=request.form.get("descricao"), tela=request.form.get("tela", ""),
                impacto=request.form.get("impacto", ""), images=_imagens(),
            )
        except ValueError as exc:
            erro = str(exc)
            codigo = 409 if isinstance(exc, service.ConflictError) else 422
        else:
            flash(f"Chamado #{ticket.id} aberto e enviado para análise.", "success")
            return redirect(url_for(".detalhe", ticket_id=ticket.id), code=303)
    return render_template(
        "suporte_interno/novo.html", form=request.form, erro=erro, ativos=service.active_count(current_user),
    ), codigo


def _detalhe(ticket, *, erro=None, acao=None, conflito=False, analise=None):
    dev = service.is_dev(current_user)
    eventos = ChamadoInternoEvento.query.filter_by(chamado_id=ticket.id)
    if not dev:
        eventos = eventos.filter_by(interno=False)
    relatorios = []
    if ticket.status == "concluido":
        relatorios = ChamadoInternoRelatorio.query.filter_by(chamado_id=ticket.id).order_by(
            ChamadoInternoRelatorio.id.desc(),
        ).all()
    return render_template(
        "suporte_interno/detalhe.html", ticket=ticket, eventos=eventos.order_by(ChamadoInternoEvento.id).all(),
        is_owner=ticket.solicitante_id == current_user.id, devs=service.eligible_devs() if dev else [],
        erro=erro, acao=acao, conflito=conflito, form=request.form, analise=analise, relatorios=relatorios,
        transicoes=[ticket.status, *service.TRANSICOES.get(ticket.status, ())],
    )


@bp.get("/chamados/<int:ticket_id>")
def detalhe(ticket_id):
    ticket = _chamado_visivel(ticket_id)
    if request.method == "GET":
        service.mark_read(ticket, current_user)
    return _detalhe(ticket)


@bp.post("/chamados/<int:ticket_id>/analise-azul")
def analise_azul(ticket_id):
    if not service.is_dev(current_user):
        abort(403)
    from .azul import analyze

    ticket = _chamado_visivel(ticket_id)
    resultado = analyze(
        ticket, current_user, include_images=request.form.get("incluir_imagens") == "1",
        include_notes=request.form.get("incluir_notas") == "1",
    )
    if request.accept_mimetypes.best == "application/json":
        return jsonify(resultado)
    return _detalhe(ticket, analise=resultado)


@bp.post("/chamados/<int:ticket_id>/mensagens")
def mensagem(ticket_id):
    ticket = _chamado_visivel(ticket_id)
    visibilidade = request.form.get("visibilidade", "publica")
    if visibilidade not in {"publica", "interna"}:
        abort(400)
    interna = visibilidade == "interna"
    if interna and not service.is_dev(current_user):
        abort(403)
    try:
        service.add_message(ticket, current_user, texto=request.form.get("corpo", ""), interna=interna)
    except ValueError as exc:
        conflito = isinstance(exc, service.ConflictError)
        return _detalhe(ticket, erro=str(exc), acao="mensagem", conflito=conflito), 409 if conflito else 422
    return redirect(url_for(".detalhe", ticket_id=ticket_id), code=303)


@bp.post("/chamados/<int:ticket_id>/triagem")
def triagem(ticket_id):
    if not service.is_dev(current_user):
        abort(403)
    ticket = _chamado_visivel(ticket_id)
    form = request.form
    try:
        service.update_ticket(
            ticket, current_user, categoria=form.get("categoria"), prioridade=form.get("prioridade"),
            responsavel_id=form.get("responsavel_id") or None, status=form.get("status"),
            estimativa_dias=form.get("estimativa_dias") or None, motivo=form.get("justificativa", ""),
            texto=form.get("resumo", ""), duplicado_de_id=form.get("duplicado_de_id") or None,
            versao=form.get("versao"),
        )
    except ValueError as exc:
        conflito = isinstance(exc, service.ConflictError)
        return _detalhe(ticket, erro=str(exc), acao="triagem", conflito=conflito), 409 if conflito else 422
    flash("Triagem atualizada.", "success")
    return redirect(url_for(".detalhe", ticket_id=ticket_id), code=303)


@bp.post("/chamados/<int:ticket_id>/relatorios")
def publicar_relatorio(ticket_id):
    if not service.is_dev(current_user):
        abort(403)
    ticket = _chamado_visivel(ticket_id)
    arquivos = request.files.getlist("relatorio")
    try:
        if len(arquivos) != 1:
            raise ValueError("Selecione um arquivo PDF por envio.")
        service.publish_report(ticket, current_user, arquivos[0])
    except (service.ReportStorageError, FileRecoveryError):
        return _detalhe(ticket, erro="O Skybox está indisponível. Tente publicar o PDF novamente."), 503
    except service.ConflictError as exc:
        return _detalhe(ticket, erro=str(exc)), 409
    except ValueError as exc:
        return _detalhe(ticket, erro=str(exc)), 422
    flash("Relatório publicado para o solicitante.", "success")
    return redirect(url_for(".detalhe", ticket_id=ticket_id, _anchor="relatorios-conclusao"), code=303)


@bp.get("/chamados/<int:ticket_id>/relatorios/<int:report_id>")
def baixar_relatorio(ticket_id, report_id):
    ticket = _chamado_visivel(ticket_id)
    if ticket.status != "concluido":
        abort(404)
    report = ChamadoInternoRelatorio.query.filter_by(chamado_id=ticket.id, id=report_id).first_or_404()
    if not report.arquivo_path:
        return send_file(BytesIO(report.dados), mimetype="application/pdf", as_attachment=True,
                         download_name=report.nome)
    try:
        response = stream_skybox_file(report.arquivo_path, request.headers.get("Range"), as_attachment=True)
    except SkyboxFileNotFoundError:
        abort(404)
    except (SkyboxError, RequestException):
        current_app.logger.exception("Falha ao baixar relatório %s do Skybox.", report.id)
        abort(503)
    response.mimetype = "application/pdf"
    response.headers.set("Content-Disposition", "attachment", filename=report.nome)
    return response


@bp.get("/anexos/<int:anexo_id>")
def anexo(anexo_id):
    query = ChamadoInternoImagem.query.filter_by(id=anexo_id)
    if not service.is_dev(current_user):
        query = query.join(ChamadoInterno, ChamadoInterno.id == ChamadoInternoImagem.chamado_id).filter(
            ChamadoInterno.solicitante_id == current_user.id,
        )
    imagem = query.first_or_404()
    return send_file(BytesIO(imagem.dados), mimetype=imagem.mimetype, download_name=imagem.nome)
