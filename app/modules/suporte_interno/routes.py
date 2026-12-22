"""Abertura, acompanhamento e triagem dos chamados da Oceano Azul."""

import hashlib
import json
import secrets
from datetime import date, timedelta
from io import BytesIO
from pathlib import Path

from flask import Blueprint, abort, current_app, flash, g, jsonify, make_response, redirect, render_template, request, send_file, session, url_for
from flask_login import current_user, login_required
from markupsafe import escape
from requests import RequestException
from sqlalchemy import case, false, func, or_
from sqlalchemy.orm import contains_eager, joinedload, load_only
from werkzeug.wsgi import get_input_stream

from app.core.errors import _render_error
from app.models import Notificacao, Usuario
from app.modules.configuracoes.service import MAX_IMAGE_BYTES, normalize_image
from app.shared.csrf_security import CSRF_SESSION_KEY, csrf_token
from app.shared.file_recovery import FileRecoveryError
from app.shared.skybox import SkyboxError, SkyboxFileNotFoundError, stream_skybox_file
from app.shared.timezone import current_brazil_date
from . import service
from .models import ChamadoInterno, ChamadoInternoEvento, ChamadoInternoImagem, ChamadoInternoRelatorio, SprintEquipe, TarefaEquipe

bp = Blueprint("suporte_interno", __name__, url_prefix="/suporte-interno")
PENDENCIAS_QUADRO = {"revisao": "em_revisao", "encerrar": "concluido"}
FILTROS_SPRINT = ("atual", "sem")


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
        "avisos_do_quadro": _avisos_quadro if service.is_dev(current_user) else None,
    }


@bp.context_processor
def opcoes_chamado():
    return {
        "is_dev": service.is_dev(current_user),
        "gerencia_quadro": service.can_manage_team_board(current_user),
        "ETAPAS_QUADRO": service.ETAPAS_QUADRO,
        "PRIORIDADES_QUADRO": service.PRIORIDADES_QUADRO,
        "CANAIS_TAREFA": service.CANAIS_TAREFA,
        "CATEGORIAS": service.CATEGORIAS,
        "PRIORIDADES": service.PRIORIDADES,
        "STATUS": service.STATUS,
        "CHAMADOS_ENCERRADOS": service.ENCERRADOS,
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
    vinculada = _tarefas_visiveis().filter_by(chamado_id=ticket.id).first() if dev else None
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
        tarefa_vinculada=vinculada,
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
            versao=form.get("versao"), concluir_card=form.get("concluir_card"), versao_card=form.get("versao_card"),
        )
    except ValueError as exc:
        conflito = isinstance(exc, service.ConflictError)
        return _detalhe(ticket, erro=str(exc), acao="triagem", conflito=conflito), 409 if conflito else 422
    if form.get("status") == "concluido" and form.get("concluir_card") == "sim":
        flash("Chamado e card concluídos.", "success")
    else:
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


def _tarefas_visiveis():
    try:
        return service.visible_team_tasks(current_user)
    except PermissionError:
        abort(403)


def _filtro_sprint():
    valor = request.args.get("sprint", "")
    if valor in FILTROS_SPRINT:
        return valor
    if len(valor) <= 10 and valor.isascii() and valor.isdecimal() and 0 < int(valor) <= 2_147_483_647:
        return int(valor)
    return None


def _revisao_quadro(revisoes, equipe, filtros, perfil, hoje, sprints):
    calendario = (
        hoje.isoformat(),
        [(sprint.id, sprint.inicio.isoformat(), sprint.fim.isoformat(), sprint.nome, sprint.objetivo,
          sprint.encerrada_em.isoformat() if sprint.encerrada_em else None) for sprint in sprints],
    )
    estado = (perfil, filtros, [tuple(membro) for membro in equipe], calendario, sorted(tuple(linha) for linha in revisoes))
    return hashlib.sha256(json.dumps(estado).encode()).hexdigest()


def _quadro(*, parcial=False, erro=None, codigo=200):
    query = _tarefas_visiveis()
    hoje = current_brazil_date()
    historico_sprints = SprintEquipe.query.order_by(SprintEquipe.inicio).all()
    sprints = [sprint for sprint in historico_sprints if service.sprint_planejavel(sprint, hoje)]
    sprint_atual = next((sprint for sprint in sprints if sprint.inicio <= hoje), None)
    proxima_sprint = next((sprint for sprint in sprints if sprint.inicio > hoje), None)
    filtro_sprint = _filtro_sprint()
    sprint_selecionada = next((sprint for sprint in historico_sprints if sprint.id == filtro_sprint), None)
    if filtro_sprint == "atual":
        query = query.filter(TarefaEquipe.sprint_id == sprint_atual.id if sprint_atual else false())
    elif filtro_sprint == "sem":
        query = query.filter(TarefaEquipe.sprint_id.is_(None))
    elif sprint_selecionada:
        query = query.filter(TarefaEquipe.sprint_id == sprint_selecionada.id)
    else:
        filtro_sprint = None
    pendencia = request.args.get("pendencia")
    if pendencia not in PENDENCIAS_QUADRO:
        pendencia = None
    origem = request.args.get("origem", "")
    canal = request.args.get("canal", "")
    if canal not in service.CANAIS_TAREFA:
        canal = ""
    atribuicao = request.args.get("minhas", "")
    if atribuicao == "1":
        query = query.filter_by(responsavel_id=current_user.id)
    elif atribuicao == "sem":
        query = query.filter_by(responsavel_id=None)
    else:
        atribuicao = ""
    if origem == "internas":
        query = query.filter(TarefaEquipe.chamado_id.is_(None))
    elif origem == "chamados":
        query = query.filter(TarefaEquipe.chamado_id.is_not(None))
    else:
        origem = ""
    if canal:
        query = query.filter_by(canal_origem=canal)

    query = (query.outerjoin(ChamadoInterno, TarefaEquipe.chamado_id == ChamadoInterno.id)
             .outerjoin(SprintEquipe, TarefaEquipe.sprint_id == SprintEquipe.id))
    filtros = {"origem": origem or None, "canal": canal or None, "minhas": atribuicao or None,
               "pendencia": pendencia, "sprint": filtro_sprint}
    sessao = (current_user.id, service.can_manage_team_board(current_user), csrf_token(required=True))
    perfil = hashlib.sha256(json.dumps(sessao).encode()).hexdigest()
    equipe = service.eligible_devs()
    if parcial and request.if_none_match:
        # Na consulta periódica, evite carregar os textos e renderizar cartões sem mudanças.
        revisoes = query.with_entities(
            TarefaEquipe.id, TarefaEquipe.versao, TarefaEquipe.responsavel_id, TarefaEquipe.chamado_id, TarefaEquipe.sprint_id,
            ChamadoInterno.status, SprintEquipe.nome,
        ).all()
        revisao = _revisao_quadro(revisoes, equipe, filtros, perfil, hoje, historico_sprints)
        if request.if_none_match.contains_weak(revisao):
            return "", 304, {"ETag": f'"{revisao}"'}

    tarefas = query.add_columns(ChamadoInterno.status).options(
        joinedload(TarefaEquipe.responsavel).load_only(Usuario.nome_uvis).lazyload("*"),
        contains_eager(TarefaEquipe.sprint).load_only(SprintEquipe.nome),
    ).order_by(
        case({"high": 0, "medium": 1, "low": 2}, value=TarefaEquipe.prioridade),
        TarefaEquipe.atualizado_em.desc(), TarefaEquipe.id.desc(),
    ).all()
    colunas = {etapa: [] for etapa in service.ETAPAS_QUADRO}
    pendencias = dict.fromkeys(PENDENCIAS_QUADRO, 0)
    status_chamados = {}
    revisoes = []
    for tarefa, status_chamado in tarefas:
        pendencia_tarefa = None
        if tarefa.status == "em_revisao":
            pendencia_tarefa = "revisao"
        elif tarefa.status == "concluido" and status_chamado and status_chamado not in service.ENCERRADOS:
            pendencia_tarefa = "encerrar"
        if pendencia_tarefa:
            pendencias[pendencia_tarefa] += 1
        if not pendencia or pendencia == pendencia_tarefa:
            colunas[tarefa.status].append(tarefa)
            status_chamados[tarefa.id] = status_chamado
        revisoes.append((
            tarefa.id, tarefa.versao, tarefa.responsavel_id, tarefa.chamado_id, tarefa.sprint_id, status_chamado,
            tarefa.sprint.nome if tarefa.sprint else None,
        ))
    # Inclua as tarefas dos dois atalhos para atualizar seus totais mesmo com um atalho ativo.
    revisao = _revisao_quadro(revisoes, equipe, filtros, perfil, hoje, historico_sprints)
    contexto = dict(colunas=colunas, equipe=equipe, transicoes=service.team_task_transitions,
                    filtros=filtros, filtros_ativos=sum(bool(filtros[campo]) for campo in ("origem", "canal", "minhas")),
                    status_chamados=status_chamados, pendencias=pendencias, sprints=sprints,
                    sprint_atual=sprint_atual, proxima_sprint=proxima_sprint, hoje=hoje,
                    historico_sprints=historico_sprints, sprint_selecionada=sprint_selecionada)
    if parcial:
        resposta = jsonify(
            colunas=render_template("suporte_interno/_quadro_colunas.html", **contexto),
            progresso=render_template("suporte_interno/_quadro_progresso.html", **contexto),
            sprints=render_template("suporte_interno/_quadro_sprints.html", **contexto),
            pendencias=pendencias,
            perfil=perfil,
        )
        resposta.set_etag(revisao)
        return resposta
    return render_template(
        "suporte_interno/quadro.html", **contexto, revisao=revisao, perfil=perfil, erro=erro,
    ), codigo


@bp.get("/quadro")
def quadro():
    return _quadro()


@bp.get("/quadro/atualizacoes")
def atualizacoes_quadro():
    resposta = make_response(_quadro(parcial=True))
    # Os avisos são pessoais e independem dos filtros do quadro. O sinal também
    # acompanha um 304, por exemplo quando uma tarefa foi lida em outra aba.
    total, ultimo = service.unread_board_notifications(current_user).with_entities(
        func.count(Notificacao.id), func.max(Notificacao.id),
    ).one()
    resposta.headers["X-Quadro-Avisos"] = f"{total}:{ultimo or 0}"
    return resposta


def _avisos_quadro():
    if "avisos_quadro" not in g:
        aviso = service.unread_board_notifications(current_user).with_entities(
            Notificacao.id, Notificacao.titulo, Notificacao.mensagem, func.count().over().label("total"),
        ).order_by(Notificacao.id.desc()).first()
        g.avisos_quadro = {
            "usuario": current_user.id,
            "total": aviso.total if aviso else 0,
            "ultimo": {
                "id": aviso.id, "titulo": aviso.titulo, "mensagem": aviso.mensagem,
                "url": url_for("main.ler_notificacao", notif_id=aviso.id),
            } if aviso else None,
        }
    return g.avisos_quadro


@bp.get("/quadro/avisos")
def avisos_quadro():
    if not service.is_dev(current_user):
        abort(403)
    return jsonify(_avisos_quadro())


def _filtros_retorno_quadro():
    filtros = {campo: request.args[campo] for campo in ("origem", "canal", "minhas") if request.args.get(campo)}
    pendencia = request.args.get("pendencia")
    if pendencia in PENDENCIAS_QUADRO:
        filtros["pendencia"] = pendencia
    sprint = _filtro_sprint()
    if sprint is not None:
        filtros["sprint"] = sprint
    return filtros


def _voltar_quadro(item):
    filtros = _filtros_retorno_quadro()
    visivel = service.can_manage_team_board(current_user) or item.responsavel_id == current_user.id
    if filtros.get("minhas") == "1":
        visivel = item.responsavel_id == current_user.id
    elif filtros.get("minhas") == "sem":
        visivel = item.responsavel_id is None
    if filtros.get("pendencia"):
        visivel = visivel and item.status == PENDENCIAS_QUADRO[filtros["pendencia"]]
    sprint = filtros.get("sprint")
    if sprint == "sem":
        visivel = visivel and item.sprint_id is None
    elif sprint == "atual":
        hoje = current_brazil_date()
        atual = service.sprints_planejaveis(hoje).filter(SprintEquipe.inicio <= hoje).first()
        visivel = visivel and atual is not None and item.sprint_id == atual.id
    elif sprint is not None:
        visivel = visivel and item.sprint_id == sprint
    return redirect(url_for(".quadro", **filtros, _anchor=f"tarefa-{item.id}" if visivel else None), code=303)


def _confirmar_atribuicao(item):
    if item.responsavel:
        flash(f"Tarefa #{item.id} atribuída a {escape(item.responsavel.nome_uvis)}.", "success")
    else:
        flash(f"Tarefa #{item.id} ficou sem responsável.", "success")
    return _voltar_quadro(item)


@bp.route("/quadro/sprints/nova", methods=["GET", "POST"])
def nova_sprint():
    if not service.can_manage_team_board(current_user):
        abort(403)
    erro, codigo = None, 200
    filtros = _filtros_retorno_quadro()
    if request.method == "POST":
        form = request.form
        try:
            sprint = service.create_team_sprint(current_user, form)
        except service.ConflictError as exc:
            erro, codigo = str(exc), 409
        except ValueError as exc:
            erro, codigo = str(exc), 422
        else:
            flash(f'Sprint “{escape(sprint.nome)}” criada. Escolha os cards no quadro.', "success")
            return redirect(url_for(".quadro", **{**filtros, "sprint": None}), code=303)
    else:
        hoje = current_brazil_date()
        inicio = hoje - timedelta(days=hoje.weekday())
        calendario = SprintEquipe.query.filter(SprintEquipe.fim >= inicio).order_by(SprintEquipe.inicio)
        for sprint in calendario:
            if sprint.inicio < inicio + SprintEquipe.DURACAO and sprint.fim >= inicio:
                inicio = sprint.fim + timedelta(days=1)
        form = {"inicio": inicio.isoformat()}
    return render_template("suporte_interno/nova_sprint.html", form=form, filtros=filtros, erro=erro), codigo


@bp.route("/quadro/sprints/<int:sprint_id>/editar", methods=["GET", "POST"])
def editar_sprint(sprint_id):
    if not service.can_manage_team_board(current_user):
        abort(403)
    sprint = SprintEquipe.query.filter_by(id=sprint_id).first_or_404()
    if sprint.encerrada_em is not None:
        return _quadro(erro="Esta sprint já foi encerrada.", codigo=409)
    filtros = _filtros_retorno_quadro()
    erro, codigo = None, 200
    form = {"nome": sprint.nome, "fim": sprint.fim.isoformat()}
    if request.method == "POST":
        try:
            service.edit_team_sprint(sprint_id, current_user, request.form)
        except service.ConflictError as exc:
            erro, codigo = str(exc), 409
            sprint = SprintEquipe.query.filter_by(id=sprint_id).first_or_404()
            form = {"nome": sprint.nome, "fim": sprint.fim.isoformat()}
        except ValueError as exc:
            erro, codigo, form = str(exc), 422, request.form
        else:
            flash("Sprint atualizada.", "success")
            return redirect(url_for(".quadro", **filtros), code=303)
    return render_template(
        "suporte_interno/nova_sprint.html", sprint=sprint, form=form, filtros=filtros, erro=erro,
    ), codigo


@bp.route("/quadro/sprints/<int:sprint_id>/cards", methods=["GET", "POST"])
def adicionar_cards_sprint(sprint_id):
    if not service.can_manage_team_board(current_user):
        abort(403)
    sprint = SprintEquipe.query.filter_by(id=sprint_id).first_or_404()
    erro, codigo = None, 200
    selecao = request.form.getlist("cards")
    if request.method == "POST":
        try:
            total = service.add_team_tasks_to_sprint(
                sprint_id, current_user, selecao, versao=request.form.get("versao"),
            )
        except service.ConflictError as exc:
            erro, codigo = str(exc), 409
        except ValueError as exc:
            erro, codigo = str(exc), 422
        else:
            flash("Card adicionado à sprint." if total == 1 else f"{total} cards adicionados à sprint.", "success")
            return redirect(url_for(".quadro", sprint="atual"), code=303)
    hoje = current_brazil_date()
    atual = sprint.inicio <= hoje and service.sprint_planejavel(sprint, hoje)
    cards = []
    if atual:
        cards = (_tarefas_visiveis()
                 .filter(or_(TarefaEquipe.sprint_id.is_(None), TarefaEquipe.sprint_id != sprint.id))
                 .options(
                     load_only(TarefaEquipe.id, TarefaEquipe.titulo, TarefaEquipe.status, TarefaEquipe.versao,
                               TarefaEquipe.chamado_id, TarefaEquipe.sprint_id),
                     joinedload(TarefaEquipe.sprint).load_only(SprintEquipe.nome),
                 )
                 .order_by(TarefaEquipe.status == "concluido", TarefaEquipe.titulo, TarefaEquipe.id).all())
    elif erro is None:
        erro, codigo = "Esta sprint já não é a atual. Abra o quadro para escolher outra sprint.", 409
    return render_template(
        "suporte_interno/adicionar_cards_sprint.html", sprint=sprint, cards=cards, selecao=set(selecao),
        atual=atual, filtros=_filtros_retorno_quadro(), erro=erro,
    ), codigo


@bp.route("/quadro/sprints/<int:sprint_id>/encerrar", methods=["GET", "POST"])
def encerrar_sprint(sprint_id):
    if not service.can_manage_team_board(current_user):
        abort(403)
    sprint = SprintEquipe.query.filter_by(id=sprint_id).first_or_404()
    filtros = _filtros_retorno_quadro()
    erro, codigo = None, 200
    selecao = request.form.getlist("cards")
    if request.method == "POST":
        try:
            total = service.close_team_sprint(sprint_id, current_user, request.form, selecao)
        except service.ConflictError as exc:
            erro, codigo = str(exc), 409
        except ValueError as exc:
            erro, codigo = str(exc), 422
        else:
            mensagem = "Sprint encerrada."
            if total == 1:
                mensagem += " 1 card foi levado para a próxima sprint."
            elif total:
                mensagem += f" {total} cards foram levados para a próxima sprint."
            flash(mensagem, "success")
            return redirect(url_for(".quadro", sprint=sprint_id), code=303)

    hoje = current_brazil_date()
    if sprint.encerrada_em is not None or sprint.inicio > hoje:
        return _quadro(erro="Esta sprint não está disponível para encerramento.", codigo=409)
    proxima = service.proxima_sprint_para(sprint, hoje)
    cards = (_tarefas_visiveis()
             .filter(TarefaEquipe.sprint_id == sprint.id, TarefaEquipe.status != "concluido")
             .options(load_only(TarefaEquipe.id, TarefaEquipe.titulo, TarefaEquipe.status, TarefaEquipe.versao,
                                TarefaEquipe.chamado_id))
             .order_by(TarefaEquipe.titulo, TarefaEquipe.id).all())
    inicio = None
    if not proxima and cards:
        ultimo_fim = SprintEquipe.query.with_entities(func.max(SprintEquipe.fim)).scalar()
        if ultimo_fim < date.max:
            inicio = max(hoje, ultimo_fim + timedelta(days=1))
    return render_template(
        "suporte_interno/encerrar_sprint.html", sprint=sprint, proxima=proxima, cards=cards, inicio=inicio,
        selecao=set(selecao), form=request.form, filtros=filtros, erro=erro,
    ), codigo


@bp.post("/quadro/tarefas/<int:tarefa_id>/sprint")
def planejar_tarefa(tarefa_id):
    if not service.can_manage_team_board(current_user):
        abort(403)
    _tarefas_visiveis().filter_by(id=tarefa_id).first_or_404()
    try:
        item = service.plan_team_task(
            tarefa_id, current_user, versao=request.form.get("versao"), sprint_id=request.form.get("sprint_id"),
        )
    except service.ConflictError as exc:
        return _quadro(erro=str(exc), codigo=409)
    except ValueError as exc:
        return _quadro(erro=str(exc), codigo=422)
    flash("Tarefa incluída na sprint." if item.sprint_id is not None else "Tarefa retirada da sprint.", "success")
    return _voltar_quadro(item)


@bp.route("/quadro/tarefas/nova", methods=["GET", "POST"])
def nova_tarefa():
    if not service.is_dev(current_user):
        abort(403)
    rascunho = None
    token = request.args.get("rascunho", request.form.get("rascunho"))
    if token is not None:
        from . import rascunho_azul
        rascunho = rascunho_azul.obter(token, current_user)
        if not rascunho:
            return _render_error(409, "Rascunho indisponível", "Peça um novo rascunho à Azul no seu chat.")
    form = rascunho["form"] if rascunho else {"prioridade": "medium"}
    erro = None
    codigo = 200
    if request.method == "POST":
        form = request.form
        try:
            if rascunho and (form.get("rascunho") != token or form.get("confirmar") != "sim"):
                raise ValueError("Revise o rascunho e confirme a criação da tarefa.")
            criada = service.create_team_task(current_user, form, sprint_id=form.get("sprint_id") if rascunho else None)
        except ValueError as exc:
            erro = str(exc)
            codigo = 409 if isinstance(exc, service.ConflictError) else 422
        else:
            if rascunho:
                session.pop(rascunho_azul.CHAVE, None)
            if not service.can_manage_team_board(current_user) and criada.responsavel_id != current_user.id:
                return _confirmar_atribuicao(criada)
            flash("Tarefa criada no quadro.", "success")
            return redirect(url_for(".tarefa", tarefa_id=criada.id), code=303)
    equipe = service.eligible_devs()
    sprints = []
    if rascunho:
        gestor = service.can_manage_team_board(current_user)
        if gestor:
            sprints = service.sprints_planejaveis(current_brazil_date()).all()
        if form.get("responsavel_id") and not any(str(m.id) == str(form["responsavel_id"]) for m in equipe):
            form = dict(form, responsavel_id="" if gestor else current_user.id)
            erro = erro or "O responsável perdeu acesso ao quadro. Confira a nova seleção."
        if form.get("sprint_id") and not any(str(s.id) == str(form["sprint_id"]) for s in sprints):
            erro = erro or "A sprint não está mais disponível. Confira a nova seleção."
    return render_template(
        "suporte_interno/tarefa.html", form=form, erro=erro, rascunho=rascunho,
        sprints=sprints, equipe=equipe, editavel=True, editar_canal=True, transicoes=(),
    ), codigo


@bp.route("/chamados/<int:ticket_id>/tarefas/nova", methods=["GET", "POST"])
def nova_tarefa_vinculada(ticket_id):
    # Links antigos e formulários já abertos só podem levar ao cartão visível.
    item = _tarefas_visiveis().filter_by(chamado_id=ticket_id).first_or_404()
    return redirect(url_for(".tarefa", tarefa_id=item.id), code=303)


@bp.route("/quadro/tarefas/<int:tarefa_id>", methods=["GET", "POST"])
def tarefa(tarefa_id):
    item = _tarefas_visiveis().filter_by(id=tarefa_id).first_or_404()
    gerencia = service.can_manage_team_board(current_user)
    if request.method == "GET":
        service.read_task_notifications(item, current_user)
    erro = form = None
    codigo = 200
    if request.method == "POST":
        if not gerencia and (item.status == "concluido" or item.responsavel_id is None):
            abort(403)
        try:
            service.update_team_task(item, current_user, request.form)
        except service.ConflictError as exc:
            erro, codigo = str(exc), 409
        except ValueError as exc:
            erro, codigo, form = str(exc), 422, request.form
        else:
            if not gerencia and item.responsavel_id != current_user.id:
                return _confirmar_atribuicao(item)
            flash("Tarefa atualizada.", "success")
            return redirect(url_for(".tarefa", tarefa_id=item.id), code=303)
        item = _tarefas_visiveis().filter_by(id=tarefa_id).first_or_404()
    return _detalhe_tarefa(item, form=form, erro=erro), codigo


def _detalhe_tarefa(item, *, form=None, erro=None, analise=None):
    gerencia = service.can_manage_team_board(current_user)
    atribuivel = gerencia or item.status != "concluido"
    editavel = gerencia or (atribuivel and item.responsavel_id == current_user.id)
    return render_template(
        "suporte_interno/tarefa.html", tarefa=item, form=form, erro=erro, editavel=editavel, analise=analise,
        editar_canal=editavel and service.can_edit_task_channel(item, current_user),
        equipe=service.eligible_devs() if atribuivel else [],
        transicoes=service.team_task_transitions(item, current_user),
    )


@bp.post("/quadro/tarefas/<int:tarefa_id>/analise-azul")
def analise_azul_tarefa(tarefa_id):
    from .azul import analyze_task

    item = _tarefas_visiveis().filter_by(id=tarefa_id).first_or_404()
    versao = item.versao
    if request.form.get("versao", str(versao)) != str(versao):
        abort(409)
    try:
        resultado = analyze_task(item, current_user)
    except PermissionError:
        abort(403)
    # A tarefa pode ter sido editada ou transferida enquanto a Azul respondia.
    item = _tarefas_visiveis().filter_by(id=tarefa_id).first_or_404()
    if item.versao != versao:
        abort(409)
    if request.accept_mimetypes.best == "application/json":
        return jsonify(resultado)
    return _detalhe_tarefa(item, analise=resultado)


def _acao_cartao(tarefa_id, acao):
    item = _tarefas_visiveis().filter_by(id=tarefa_id).first_or_404()
    if not service.can_manage_team_board(current_user):
        if item.status == "concluido" or (item.responsavel_id is None and acao != "assign"):
            abort(403)
    try:
        service.update_team_task(item, current_user, request.form, action=acao)
    except service.ConflictError as exc:
        return _quadro(erro=str(exc), codigo=409)
    except ValueError as exc:
        return _quadro(erro=str(exc), codigo=422)
    if acao == "assign":
        return _confirmar_atribuicao(item)
    flash(f"Tarefa movida para {service.ETAPAS_QUADRO[item.status]}.", "success")
    return _voltar_quadro(item)


@bp.post("/quadro/tarefas/<int:tarefa_id>/mover")
def mover_tarefa(tarefa_id):
    return _acao_cartao(tarefa_id, "move")


@bp.route("/quadro/tarefas/<int:tarefa_id>/devolver", methods=["GET", "POST"])
def devolver_tarefa(tarefa_id):
    if not service.can_manage_team_board(current_user):
        abort(403)
    item = _tarefas_visiveis().filter_by(id=tarefa_id).first_or_404()
    erro, codigo = None, 200
    if request.method == "POST":
        try:
            service.update_team_task(item, current_user, request.form, action="return")
        except service.ConflictError as exc:
            erro, codigo = str(exc), 409
        except ValueError as exc:
            erro, codigo = str(exc), 422
        else:
            flash(f"Tarefa #{item.id} devolvida para ajustes.", "success")
            return _voltar_quadro(item)
        item = _tarefas_visiveis().filter_by(id=tarefa_id).first_or_404()
    elif item.status != "em_revisao":
        erro, codigo = "A tarefa já saiu de revisão.", 409
    return render_template(
        "suporte_interno/devolver_tarefa.html", tarefa=item, filtros=_filtros_retorno_quadro(),
        limite_motivo=service.MOTIVO_DEVOLUCAO_MAX, motivo=request.form.get("motivo_devolucao", ""), erro=erro,
    ), codigo


@bp.post("/quadro/tarefas/<int:tarefa_id>/responsavel")
def atribuir_tarefa(tarefa_id):
    return _acao_cartao(tarefa_id, "assign")


@bp.post("/quadro/tarefas/<int:tarefa_id>/apagar")
def apagar_tarefa(tarefa_id):
    if not service.can_manage_team_board(current_user):
        abort(403)
    TarefaEquipe.query.filter_by(id=tarefa_id, chamado_id=None).first_or_404()
    try:
        service.delete_team_task(
            tarefa_id, current_user, versao=request.form.get("versao"),
            confirmada=request.form.get("confirmar") == "sim",
        )
    except service.ConflictError as exc:
        return _quadro(erro=str(exc), codigo=409)
    except ValueError as exc:
        return _quadro(erro=str(exc), codigo=422)
    flash(f"Tarefa #{tarefa_id} apagada.", "success")
    return redirect(url_for(".quadro", **_filtros_retorno_quadro()), code=303)
