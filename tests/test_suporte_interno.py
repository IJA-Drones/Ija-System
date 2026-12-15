"""Fluxos HTTP da central interna com usuários fictícios e banco descartável."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from datetime import date
from io import BytesIO
import json
from threading import Barrier
from types import SimpleNamespace

from PIL import Image
from pypdf import PdfWriter
import pytest

from app import create_app
from app.extensions import db
from app.models import AuditoriaUsuario, FeedbackTopico, Usuario
from app.modules.suporte_interno import azul, routes, service
from app.modules.suporte_interno.models import (
    ChamadoInterno, ChamadoInternoEvento, ChamadoInternoImagem, ChamadoInternoRelatorio,
)
from app.shared import skybox
from config import Config


BASE = "/suporte-interno"
TOKEN = "token-do-formulario-de-teste"


@pytest.fixture
def app(monkeypatch, tmp_path):
    for name, value in {
        "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / 'suporte.sqlite'}",
        "SECRET_KEY": "chave-apenas-para-testes-locais-da-central",
        "DEBUG": True, "TESTING": True, "CSRF_PROTECTION_ENABLED": True,
        "CENTRAL_TI_ENABLED": True, "CENTRAL_TI_ENFORCE_PERMISSIONS": True,
        "SECURITY_CONTROLS_ENABLED": False, "CSS_BUNDLE_AUTO_BUILD": False,
        "AUDIT_SKYBOX_ENABLED": False, "AUDIT_SYSLOG_ENABLED": False,
    }.items():
        monkeypatch.setattr(Config, name, value, raising=False)
    monkeypatch.setattr("app.modules.backup.routes.start_daily_backup_scheduler", lambda *_: None)
    application = create_app()
    with application.app_context():
        db.create_all()
        for user_id, name, role, member in [
            (1, "Ana Costa", "operario", True), (2, "Bia Lima", "admin", True),
            (3, "Davi Silva", "dev", True), (4, "Dev externo", "dev", False),
            (5, "Ester Santos", "dev", True),
        ]:
            db.session.add(Usuario(id=user_id, nome_uvis=name, login=f"teste-{user_id}",
                                   senha_hash="unused", tipo_usuario=role, trabalha_oceano_azul=member))
        db.session.commit()
    yield application
    with application.app_context():
        db.engine.dispose()


def logged_in(app, user_id):
    client = app.test_client()
    with client.session_transaction() as session:
        session.update(_user_id=str(user_id), _fresh=True, _ija_csrf=TOKEN)
    return client


def open_ticket(client, title, category="erro", **fields):
    form = {"titulo": title, "categoria": category, "descricao": "Descrição do caso de teste.",
            "tela": "Relatórios", "_csrf_token": TOKEN}
    if category == "erro":
        form["impacto"] = "bloqueia"
    return client.post(BASE + "/novo", data={**form, **fields})


def triage(app, dev, path, **changes):
    with app.app_context():
        ticket = db.session.get(ChamadoInterno, int(path.rsplit("/", 1)[1]))
        form = {"versao": ticket.versao, "status": ticket.status, "categoria": ticket.categoria,
                "prioridade": ticket.prioridade, "estimativa_dias": ticket.estimativa_dias or "",
                "responsavel_id": 3, "_csrf_token": TOKEN}
    return dev.post(path + "/triagem", data={**form, **changes})


def message(client, path, body, visibility="publica"):
    return client.post(path + "/mensagens",
                       data={"corpo": body, "visibilidade": visibility, "_csrf_token": TOKEN})


def image_upload():
    file = BytesIO()
    Image.new("RGB", (16, 16), color="blue").save(file, format="PNG")
    file.seek(0)
    return file, "evidencia.png"


def test_dev_priorities_precede_management_and_link_to_scoped_work(app):
    admin, dev = logged_in(app, 2), logged_in(app, 3)
    ticket = open_ticket(admin, 'Erro no formulário').location
    assert triage(app, dev, ticket, status='em_andamento', estimativa_dias=1).status_code == 303
    assert open_ticket(admin, 'Outro chamado').status_code == 303
    with app.app_context():
        failure = AuditoriaUsuario(usuario_nome='Teste', metodo='GET', path='/test', tipo_evento='ACESSO', status_code=500)
        db.session.add(failure)
        db.session.commit()
        error_link = f'/dev?erro={failure.id}'
    page = dev.get('/admin')
    assert page.status_code == 200
    assert page.text.index('Falhas de servidor · 5xx') < page.text.index('Chamados para triagem') < page.text.index('Prioridades da gestão')
    assert error_link in page.text
    assert 'status=em_analise&amp;responsavel_id=sem_responsavel' in page.text
    assert 'status=em_andamento&amp;responsavel_id=3' in page.text
    assert 'Prioridades de desenvolvimento' in dev.get('/dev').text
    assert 'Prioridades de desenvolvimento' not in admin.get('/admin').text
    assert 'azulPriorityQueue' not in logged_in(app, 4).get('/dev').text


def test_azul_analysis_access_and_local_prompt(app):
    app.config["OPENAI_API_KEY"] = ""
    member, dev, outsider = [logged_in(app, i) for i in (1, 3, 4)]
    path = open_ticket(member, "Filtro por equipe", "sugestao").location
    target = path + "/analise-azul"
    assert "Analisar com a Azul" in dev.get(path).text
    assert "Analisar com a Azul" not in member.get(path).text
    for client in (member, outsider):
        assert client.post(target, data={"_csrf_token": TOKEN}).status_code == 403
    assert dev.post(target).status_code == 403
    assert dev.get(target, headers={"Accept": "application/json"}).status_code == 405
    assert message(dev, path, "Confirmar equipes ativas.").status_code == 303
    assert message(dev, path, "Avaliação reservada", "interna").status_code == 303

    response = dev.post(target, data={"_csrf_token": TOKEN}, headers={"Accept": "application/json"})
    assert response.status_code == 200 and "no-store" in response.cache_control
    assert response.json["modo"] == "local"
    assert "Filtro por equipe" in response.json["resumo"]
    assert "Confirmar equipes ativas." in response.json["prompt"]
    assert "critérios de aceitação" in response.json["roteiro"]
    assert "Avaliação reservada" not in response.json["prompt"]
    html = dev.post(target, data={"_csrf_token": TOKEN, "incluir_notas": "1"})
    assert html.status_code == 200 and "Prompt gerado" in html.text and "Avaliação reservada" in html.text
    with app.app_context():
        assert ChamadoInternoEvento.query.count() == 3


def test_azul_sends_only_selected_evidence_and_keeps_triage_unchanged(app, monkeypatch):
    app.config["OPENAI_API_KEY"] = "somente-para-teste"
    member, dev = logged_in(app, 1), logged_in(app, 3)
    path = open_ticket(member, "Relatório sem filtro", descricao="Não lista a equipe. token=valor-reservado",
                       imagens=[image_upload(), image_upload()]).location
    assert message(dev, path, "Nota da investigação", "interna").status_code == 303
    monkeypatch.setattr(azul, "consume_help_quota", lambda user_id: user_id == 3)
    monkeypatch.setattr(azul, "OpenAI", lambda **kwargs: nullcontext(object()))
    calls = []

    def respond(client, **payload):
        calls.append(payload)
        return SimpleNamespace(
            status="completed", output_text=json.dumps({
                "resumo": "O relatório não apresenta a equipe.", "pontos": "Confirmar o filtro aplicado.",
                "roteiro": "Validar o resultado com a equipe do solicitante.",
            }),
        )

    monkeypatch.setattr(azul.metering, "respond", respond)
    target = path + "/analise-azul"
    headers = {"Accept": "application/json"}
    plain = dev.post(target, data={"_csrf_token": TOKEN}, headers=headers)
    assert plain.json["modo"] == "ia" and plain.json["imagens_analisadas"] == 0
    selected = dev.post(target, data={
        "_csrf_token": TOKEN, "incluir_imagens": "1", "incluir_notas": "1",
    }, headers=headers)
    assert selected.json["imagens_analisadas"] == 2
    assert "Nota da investigação" in selected.json["prompt"]
    assert "Validar o resultado" in selected.json["prompt"]
    assert all(not payload["store"] and "tools" not in payload for payload in calls)
    no_images, with_images = [call["input"][0]["content"] for call in calls]
    assert [part["type"] for part in no_images] == ["input_text"]
    assert [part["type"] for part in with_images].count("input_image") == 2
    assert "Nota da investigação" not in no_images[0]["text"]
    assert "valor-reservado" not in with_images[0]["text"]
    assert "Ana Costa" not in with_images[0]["text"]
    with app.app_context():
        assert ChamadoInterno.query.one().status == "em_analise"
        assert ChamadoInternoEvento.query.count() == 2


def test_member_scope_and_evidence(app):
    member, peer, dev, outsider = [logged_in(app, i) for i in (1, 2, 3, 4)]
    assert app.test_client().get(BASE + "/").status_code == 302
    assert outsider.get(BASE + "/").status_code == 403
    assert outsider.get(BASE + "/fila").status_code == 403
    assert member.post(BASE + "/novo", data={"titulo": "Sem token"}).status_code == 403
    assert member.get(BASE + "/fila").status_code == 403
    assert open_ticket(member, "Muitos arquivos", imagens=[image_upload() for _ in range(3)]).status_code == 422
    assert open_ticket(member, "Arquivo inválido", imagens=(BytesIO(b"documento"), "foto.png")).status_code == 422
    created = open_ticket(member, "Exportação interrompida", imagens=[image_upload(), image_upload()])
    assert created.status_code == 303
    path = created.location
    assert peer.get(path).status_code == 404
    assert "Exportação interrompida" not in peer.get(BASE + "/").text
    assert "Exportação interrompida" in dev.get(BASE + "/fila").text
    with app.app_context():
        assert ChamadoInterno.query.count() == 1
        assert ChamadoInternoImagem.query.count() == 2
        image_id = ChamadoInternoImagem.query.first().id
    url = f"{BASE}/anexos/{image_id}"
    for client in (member, dev):
        evidence = client.get(url)
        assert evidence.status_code == 200 and evidence.mimetype == "image/png"
        assert "no-store" in evidence.cache_control
    assert peer.get(url).status_code == 404
    assert outsider.get(url).status_code == 403
    assert message(member, path, "Nota indevida", "interna").status_code == 403
    assert triage(app, member, path, prioridade="high").status_code == 403


@pytest.mark.parametrize(("triage_date", "expected_deadline"), [
    (date(2026, 12, 10), date(2026, 12, 11)),  # quinta conta como primeiro dia útil
    (date(2026, 12, 11), date(2026, 12, 14)),  # sexta conta e o fim de semana é pulado
    (date(2026, 12, 12), date(2026, 12, 15)),  # sábado não conta
])
def test_public_conversation_deadline_history_and_completion(app, monkeypatch, triage_date, expected_deadline):
    monkeypatch.setattr(service, "current_brazil_date", lambda: triage_date)
    member, dev = logged_in(app, 1), logged_in(app, 3)
    path = open_ticket(member, "Relatório mensal interrompido").location
    assert message(dev, path, "Diagnóstico reservado", "interna").status_code == 303
    assert "Diagnóstico reservado" not in member.get(path).text
    assert "Diagnóstico reservado" in dev.get(path).text
    assert triage(app, dev, path, status="aguardando_solicitante", resumo="Qual filtro foi usado?").status_code == 303
    assert "Qual filtro foi usado?" in member.get(path).text
    assert message(member, path, "Filtro do mês atual.").status_code == 303
    with app.app_context():
        assert ChamadoInterno.query.one().status == "em_analise"
    assert triage(app, dev, path, status="em_andamento", estimativa_dias="2", prioridade="high").status_code == 303
    with app.app_context():
        assert ChamadoInterno.query.one().previsao == expected_deadline
    assert triage(app, dev, path, versao=1, prioridade="low").status_code == 409
    assert triage(app, dev, path, estimativa_dias="4").status_code == 422
    assert triage(app, dev, path, estimativa_dias="4", justificativa="Ajuste da exportação.").status_code == 303
    with app.app_context():
        ticket = ChamadoInterno.query.one()
        assert ticket.estimativa_dias == 4 and ticket.prioridade == "high" and ticket.novidade
        due = ticket.previsao.strftime("%d/%m/%Y")
    detail = member.get(path).text
    assert due in detail and "Ajuste da exportação." in detail and "Davi Silva" in detail
    assert triage(app, dev, path, status="concluido").status_code == 422
    assert triage(app, dev, path, status="concluido", resumo="Exportação corrigida e validada.").status_code == 303
    assert "Exportação corrigida e validada." in member.get(path).text
    with app.app_context():
        ticket = ChamadoInterno.query.one()
        assert ticket.concluido_em and ticket.vaga is None and not ticket.novidade


@pytest.mark.parametrize("use_skybox", [False, True])
def test_completion_report_is_private_and_notifies_requester(app, monkeypatch, use_skybox):
    member, peer, dev, outsider = [logged_in(app, i) for i in (1, 2, 3, 4)]
    path = open_ticket(member, "Melhoria no filtro", "sugestao").location
    target = f"{path}/relatorios"
    report_file = BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    writer.write(report_file)
    pdf = report_file.getvalue()

    def publish(client, contents=pdf, token=TOKEN):
        return client.post(target, data={"relatorio": (BytesIO(contents), "melhoria.pdf"), "_csrf_token": token})

    assert publish(dev).status_code == 422
    assert triage(app, dev, path, status="concluido", resumo="Filtro entregue.").status_code == 303
    assert "Publicar PDF" in dev.get(path).text
    assert "Relatórios de conclusão" not in member.get(path).text
    assert publish(member).status_code == 403
    assert publish(dev, token="inválido").status_code == 403
    assert publish(dev, b"arquivo invalido").status_code == 422
    assert publish(dev, b"0" * (service.MAX_REPORT_BYTES + 256 * 1024)).status_code == 413

    monkeypatch.setattr(service, "skybox_enabled", lambda: use_skybox)
    if use_skybox:
        def unavailable(*args, **kwargs):
            raise skybox.SkyboxError("Falha simulada no upload.")

        monkeypatch.setattr(service, "upload_file_to_skybox", unavailable)
        assert publish(dev).status_code == 503
        with app.app_context():
            assert ChamadoInternoRelatorio.query.count() == 0
            assert not ChamadoInterno.query.one().novidade

        def upload(file, remote_path, **kwargs):
            assert file.mimetype == "application/pdf" and file.stream.read() == pdf
            assert remote_path.startswith(f"suporte-interno/chamados/{path.rsplit('/', 1)[1]}/")
            return skybox.build_skybox_marker(remote_path)

        def download(marker, range_header, *, as_attachment):
            assert skybox.is_skybox_path(marker) and as_attachment
            return app.response_class(pdf)

        monkeypatch.setattr(service, "upload_file_to_skybox", upload)
        monkeypatch.setattr(routes, "stream_skybox_file", download)

    published = publish(dev)
    assert published.status_code == 303 and published.location.endswith("#relatorios-conclusao")
    with app.app_context():
        report = ChamadoInternoRelatorio.query.one()
        assert bool(report.arquivo_path) == use_skybox
        assert report.dados == (None if use_skybox else pdf)
        assert ChamadoInterno.query.one().novidade
        download_url = f"{target}/{report.id}"
    detail = member.get(path).text
    assert "Baixar melhoria.pdf" in detail and "Relatório de conclusão publicado" in detail
    assert "Publicar PDF" not in detail
    assert peer.get(download_url).status_code == 404
    assert outsider.get(download_url).status_code == 403
    for client in (member, dev):
        response = client.get(download_url)
        assert response.status_code == 200 and response.data == pdf
        assert response.mimetype == "application/pdf"
        assert response.headers["Content-Disposition"] == "attachment; filename=melhoria.pdf"
        assert "no-store" in response.cache_control


def test_two_slots_queue_order_and_planned_suggestions(app):
    member, dev = logged_in(app, 1), logged_in(app, 3)
    suggestion = open_ticket(member, "Adicionar filtro de equipe", "sugestao").location
    bug = open_ticket(member, "Erro na tela de filtros").location
    assert open_ticket(member, "Terceiro chamado").status_code == 409
    assert message(member, bug, "Complemento do relato.").status_code == 303
    assert triage(app, dev, suggestion, prioridade="high").status_code == 303
    queue = dev.get(BASE + "/fila").text
    assert queue.index("Erro na tela de filtros") < queue.index("Adicionar filtro de equipe")
    assert triage(app, dev, suggestion, status="planejada").status_code == 303
    assert open_ticket(member, "Outro chamado da equipe", "ajuste").status_code == 303
    queue = dev.get(BASE + "/fila").text
    assert queue.index("Outro chamado da equipe") < queue.index("Adicionar filtro de equipe")
    recovery = dev.get(BASE + "/fila?page=5&status=planejada", follow_redirects=True)
    assert len(recovery.history) == 1
    assert recovery.request.args["status"] == "planejada"
    assert "Adicionar filtro de equipe" in recovery.text and "Outro chamado da equipe" not in recovery.text
    with app.app_context():
        assert ChamadoInterno.query.filter(ChamadoInterno.vaga.is_not(None)).count() == 2
        assert ChamadoInterno.query.count() == 3


def test_duplicate_requester_receives_resolution_privately(app):
    first, second, dev = [logged_in(app, i) for i in (1, 2, 3)]
    original = open_ticket(first, "Travamento na exportação").location
    duplicate = open_ticket(second, "Mesmo travamento no relatório").location
    assert message(dev, original, "Observação restrita da investigação", "interna").status_code == 303
    assert triage(app, dev, duplicate, status="duplicado", duplicado_de_id=original.rsplit("/", 1)[1]).status_code == 303
    assert triage(app, dev, original, status="em_andamento", estimativa_dias=1).status_code == 303
    assert triage(app, dev, original, status="concluido", resumo="Correção disponibilizada.").status_code == 303
    assert second.get(original).status_code == 404
    detail = second.get(duplicate).text
    assert "Observação restrita da investigação" not in detail
    with app.app_context():
        linked = db.session.get(ChamadoInterno, int(duplicate.rsplit("/", 1)[1]))
        assert linked.status == "concluido" and linked.concluido_em


def test_concurrent_requests_for_the_last_slot(app):
    start = Barrier(4)
    assert open_ticket(logged_in(app, 1), "Primeira vaga").status_code == 303

    def submit(index):
        with app.app_context():
            member = db.session.get(Usuario, 1)
            start.wait(timeout=10)
            try:
                service.create_ticket(member, titulo=f"Pedido {index}", categoria="ajuste", descricao="Mesmo usuário.")
                return True
            except service.ConflictError:
                return False

    with ThreadPoolExecutor(max_workers=4) as executor:
        assert sum(executor.map(submit, range(4))) == 1
    with app.app_context():
        assert sorted(row.vaga for row in ChamadoInterno.query.all()) == [1, 2]


def test_requester_sidebar_counts_each_unread_public_update(app):
    member, peer, dev = [logged_in(app, i) for i in (1, 2, 3)]
    first = open_ticket(member, "Primeiro chamado").location
    second = open_ticket(member, "Segundo chamado").location
    other = open_ticket(peer, "Chamado de outra conta").location
    assert "data-suporte-contador" not in member.get("/treinamentos").text

    assert message(member, first, "Mais detalhes do solicitante.").status_code == 303
    assert message(dev, first, "Conversa interna.", "interna").status_code == 303
    assert "data-suporte-contador" not in member.get("/treinamentos").text

    assert message(dev, first, "Primeiro retorno.").status_code == 303
    assert message(dev, first, "Segundo retorno.").status_code == 303
    assert message(dev, second, "Outra atualização.").status_code == 303
    assert message(dev, other, "Atualização de outro solicitante.").status_code == 303
    assert member.head(first).status_code == 200
    assert "data-suporte-contador>3</span>" in member.get("/treinamentos").text
    assert "data-suporte-contador>1</span>" in peer.get(BASE + "/").text
    assert "2 atualizações não lidas" in member.get(BASE + "/").text

    assert "data-suporte-contador>1</span>" in member.get(first).text
    assert "data-suporte-contador" not in member.get(second).text
    assert message(dev, first, "Retorno após a leitura.").status_code == 303
    assert "data-suporte-contador>1</span>" in member.get(BASE + "/").text


def test_dev_sidebar_counts_tickets_awaiting_triage(app):
    member, peer, dev, outsider, other_dev = [logged_in(app, i) for i in (1, 2, 3, 4, 5)]
    suggestion = open_ticket(member, "Novo filtro", "sugestao").location
    open_ticket(member, "Erro ao exportar")
    open_ticket(peer, "Ajustar relatório", "ajuste")

    assert "data-suporte-contador" not in member.get("/treinamentos").text
    assert "sidebar-suporte" not in outsider.get("/treinamentos").text
    queue = dev.get(BASE + "/fila").text
    assert "data-suporte-contador>3</span>" in queue
    assert queue.count(">Aguardando triagem</span>") == 3
    assert "3 chamados aguardando triagem" in queue
    assert "data-suporte-contador>3</span>" in other_dev.get("/treinamentos").text

    assert "data-suporte-contador>3</span>" in dev.get(suggestion).text
    assert triage(app, dev, suggestion, status="em_andamento").status_code == 422
    assert "data-suporte-contador>3</span>" in dev.get(BASE + "/fila").text

    assert triage(app, dev, suggestion).status_code == 303
    queue = other_dev.get(BASE + "/fila").text
    assert "data-suporte-contador>2</span>" in queue
    assert queue.count(">Aguardando triagem</span>") == 2
    assert "data-suporte-contador>1</span>" in member.get(BASE + "/").text


def test_dev_requester_sees_updates_and_head_keeps_notification(app):
    requester, dev = logged_in(app, 5), logged_in(app, 3)
    path = open_ticket(requester, "Revisar exportação", "ajuste").location
    assert message(dev, path, "O ajuste está em análise.").status_code == 303
    assert requester.head(path).status_code == 200
    queue = requester.get(BASE + "/fila").text
    assert "1 chamado aguardando triagem, 1 atualização não lida" in queue
    assert "data-suporte-contador>2</span>" in queue
    assert "Nova atualização" in requester.get(BASE + "/").text
    assert "O ajuste está em análise." in requester.get(path).text
    assert "Nova atualização" not in requester.get(BASE + "/").text


@pytest.mark.parametrize("vigilancia_enabled", [True, False])
def test_legacy_report_flow_is_retired_and_internal_support_remains_available(app, vigilancia_enabled):
    app.config["VIGILANCIA_UI_ENABLED"] = vigilancia_enabled
    with app.app_context():
        reporter = db.session.get(Usuario, 2)
        reporter.tipo_usuario = "regional"
        reporter.trabalha_oceano_azul = False
        db.session.add(FeedbackTopico(
            id=1, uvis_usuario_id=2, uvis_nome=reporter.nome_uvis, criado_por_id=2,
            criado_por_nome=reporter.nome_uvis, titulo="Relato arquivado", descricao="Histórico antigo",
            categoria="bug", setor_suporte="tecnico",
        ))
        db.session.commit()

    dev, regional = logged_in(app, 3), logged_in(app, 2)
    for client in (dev, regional):
        library = client.get("/treinamentos")
        assert library.status_code == 200
        for label in ("Reportar bug", "Caixa de bugs", "Bugs reportados", "guia-reporte-acompanhamento-bugs"):
            assert label not in library.text
        assert client.get("/treinamentos/arquivos/guia-reporte-acompanhamento-bugs").status_code == 403
        for path in ("/bugs", "/bugs/ajuda", "/bugs/novo", "/bugs/1/acompanhar", "/feedback",
                     "/feedback/1", "/feedback/1/status", "/feedback/anexos/1", "/feedback/notificacoes/status"):
            assert client.get(path).status_code == 404, path
        for path in ("/bugs/novo", "/feedback/novo?tipo=bug", "/feedback/1/comentar", "/feedback/1/corrigir"):
            assert client.post(path, data={"_csrf_token": TOKEN}).status_code == 404, path

    assert dev.get(BASE + "/fila").status_code == 200
    assert regional.get(BASE + "/").status_code == 403
    member = logged_in(app, 1)
    assert "Suporte e melhorias" in member.get(BASE + "/").text
    assert open_ticket(member, "Chamado na central atual").status_code == 303
    assert "Chamado na central atual" in dev.get(BASE + "/fila").text
    with app.app_context():
        assert FeedbackTopico.query.one().titulo == "Relato arquivado"
