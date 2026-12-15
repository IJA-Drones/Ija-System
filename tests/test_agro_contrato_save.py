import re
import time
from decimal import Decimal
from io import BytesIO

import pytest
from pypdf import PdfReader
from sqlalchemy.exc import IntegrityError
from werkzeug.exceptions import InternalServerError

from app import create_app
from app.extensions import db
from app.models import (
    AuditoriaUsuario,
    CentralTiPerfilConfiguracao,
    CentralTiSelecao,
    ContratoAgro,
    EquipeAgro,
    OrcamentoAgro,
    OrdemServicoAgro,
    PilotoAgro,
    Prefeitura,
    RdMapeamentoAgro,
    Usuario,
)
from app.modules.agro import routes as agro_routes
from app.shared.session_security import SESSION_KEY
from config import Config


@pytest.fixture
def app(monkeypatch):
    settings = {
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        "SECRET_KEY": "isolated-agro-test-secret-long-enough",
        "DEBUG": True,
        "TESTING": True,
        "AUDIT_SKYBOX_ENABLED": False,
        "AUDIT_SYSLOG_ENABLED": False,
        "CENTRAL_TI_ENABLED": False,
        "CSS_BUNDLE_AUTO_BUILD": False,
        "CSRF_PROTECTION_ENABLED": False,
        "SECURITY_CONTROLS_ENABLED": True,
    }
    for key, value in settings.items():
        monkeypatch.setattr(Config, key, value, raising=False)
    monkeypatch.setattr("app.load_dotenv", lambda *_: None)
    monkeypatch.setattr("app.modules.backup.routes.start_daily_backup_scheduler", lambda *_: None)
    app = create_app()

    with app.app_context():
        db.create_all()
        db.session.add(Prefeitura(id=1, nome="Prefeitura teste", slug="teste"))
        db.session.add(Usuario(
            id=1, login="admin", nome_uvis="Admin teste", senha_hash="unused", tipo_usuario="admin", prefeitura_id=1,
        ))
        db.session.add(EquipeAgro(id=1, nome="Equipe teste", prefeitura_id=1))
        for budget_id, service in ((1, OrcamentoAgro.SERVICO_PULVERIZACAO), (2, OrcamentoAgro.SERVICO_MAPEAMENTO)):
            db.session.add(OrcamentoAgro(
                id=budget_id, prefeitura_id=1, cliente_nome="Cliente teste", nome_fazenda="Fazenda teste",
                servico=service, cep="01000000", logradouro="Rua teste", numero="10", bairro="Centro",
                cidade="São Paulo", uf="SP",
            ))
        db.session.add(RdMapeamentoAgro(
            orcamento_agro_id=2, prefeitura_id=1, equipe_agro_id=1, status=RdMapeamentoAgro.STATUS_PREENCHIDO,
            cliente_nome="Cliente teste", propriedade_nome="Fazenda teste", municipio="São Paulo",
        ))
        db.session.commit()
    yield app
    with app.app_context():
        db.engine.dispose()


@pytest.fixture
def client(app):
    client = app.test_client()
    with client.session_transaction() as session:
        now = time.time()
        session.update(_user_id="1", _fresh=True)
        session[SESSION_KEY] = {"csrf": "test-token", "created_at": now, "last_activity": now}
    return client


def test_painel_abre_lista_de_contratos_aprovados_sem_os(app, client):
    with app.app_context():
        enderecos = {
            f"{prefixo}_{campo}": valor
            for prefixo in ("contratante", "propriedade")
            for campo, valor in {
                "cep": "01000-000", "logradouro": "Rua teste", "numero": "10",
                "bairro": "Centro", "cidade": "São Paulo", "uf": "SP",
            }.items()
        }
        pendente = ContratoAgro(
            prefeitura_id=1, orcamento_agro_id=1, status=ContratoAgro.STATUS_APROVADO,
            contratante_nome="Serviço aguardando OS", contratante_documento="529.982.247-25",
            propriedade_nome="Fazenda teste", descricao_servico="Pulverização", **enderecos,
        )
        rascunho = ContratoAgro(
            prefeitura_id=1, orcamento_agro_id=2, status=ContratoAgro.STATUS_EM_ELABORACAO,
            contratante_nome="Serviço em rascunho", contratante_documento="529.982.247-25",
            propriedade_nome="Fazenda teste", descricao_servico="Mapeamento", **enderecos,
        )
        db.session.add_all([pendente, rascunho])
        db.session.commit()
        contrato_id = pendente.id

    url_filtrada = "/agro/contratos?status=APROVADO_SEM_OS"
    painel = client.get("/agro/admin")
    assert painel.status_code == 200
    html = painel.get_data(as_text=True)
    assert "Bem-vindo, Admin teste!" in html
    assert f'href="{url_filtrada}"' in html
    assert '<h2 id="agro-field-title">Contratos aprovados sem OS</h2>' in html
    assert '<strong class="agro-field-count">1</strong>' in html

    lista = client.get(url_filtrada)
    assert lista.status_code == 200
    html = lista.get_data(as_text=True)
    assert 'value="APROVADO_SEM_OS" selected' in html
    assert "Serviço aguardando OS" in html
    assert "Serviço em rascunho" not in html

    with app.app_context():
        db.session.add(OrdemServicoAgro(
            contrato_agro_id=contrato_id, orcamento_agro_id=1, equipe_agro_id=1, prefeitura_id=1,
            identificador_os="OS-TESTE", cliente_nome="Cliente teste", propriedade_nome="Fazenda teste",
        ))
        db.session.commit()

    painel = client.get("/agro/admin").get_data(as_text=True)
    assert '<strong class="agro-field-count">0</strong>' in painel
    assert "Nenhum contrato agro encontrado" in client.get(url_filtrada).get_data(as_text=True)
    assert "Serviço aguardando OS" in client.get("/agro/contratos?status=APROVADO").get_data(as_text=True)


def test_deslocamento_do_orcamento_no_pdf_e_no_total_do_contrato(app, client):
    form = {
        "cliente_nome": "Cliente teste", "nome_fazenda": "Fazenda teste",
        "servico": "Pulverização", "area_ha": "58,86", "preco_pulverizacao": "160,00",
        "inicio_aplicacao_prevista": "2026-12-07", "fim_aplicacao_prevista": "2026-12-11",
        "cep": "01000-000", "logradouro": "Rua teste", "numero": "10", "bairro": "Centro",
        "cidade": "São Paulo", "uf": "SP", "deslocamento_habilitado": "SIM",
        "deslocamento_valor_km": "3,25", "deslocamento_km": "42,50",
        "deslocamento_total": "999,00", "valor_total_calculado": "0,01",
    }
    assert client.post("/agro/orcamentos/cadastrar", data=form).status_code == 302
    with app.app_context():
        orcamento = OrcamentoAgro.query.order_by(OrcamentoAgro.id.desc()).first()
        url = f"/agro/orcamentos/{orcamento.id}"
        assert orcamento.deslocamento_total == Decimal("138.13")
        assert orcamento.preco_base == orcamento.valor_total_calculado == Decimal("9555.73")

    def ler_pdf(caminho):
        response = client.get(caminho)
        assert response.mimetype == "application/pdf"
        texto = " ".join(pagina.extract_text() for pagina in PdfReader(BytesIO(response.data)).pages)
        return " ".join(texto.split())

    composicao, observacoes = ler_pdf(f"{url}/pdf").split("Observação comercial", 1)
    assert "Deslocamento" in composicao
    assert "R$ 3,25 por km x 42,5 km = R$ 138,13" in composicao
    assert "R$ 9.555,73" in composicao and "Deslocamento;" in observacoes
    contrato = client.get(f"{url}/contrato").get_data(as_text=True)
    assert 'name="valor_total" value="R$ 9.555,73"' in contrato
    assert (
        "5.1 Serviço de Pulverização a ser executado por hectare no valor de R$ 160,00 (cento e sessenta reais). "
        "Deslocamento no valor de R$ 138,13 (cento e trinta e oito reais e treze centavos). "
        "TOTAL DO CONTRATO: R$ 9.555,73"
    ) in ler_pdf(f"{url}/contrato/pdf")

    invalido = {**form, "deslocamento_valor_km": "-1,50", "deslocamento_km": ""}
    resposta = client.post(f"{url}/editar", data=invalido)
    assert resposta.status_code == 200
    assert "Informe um valor por km" in resposta.get_data(as_text=True)
    assert "Informe a distância em km" in resposta.get_data(as_text=True)
    with app.app_context():
        assert db.session.get(OrcamentoAgro, orcamento.id).deslocamento_total == Decimal("138.13")

    assert client.post(f"{url}/editar", data={**form, "deslocamento_habilitado": "NAO"}).status_code == 302
    composicao, observacoes = ler_pdf(f"{url}/pdf").split("Observação comercial", 1)
    assert "Deslocamento" in composicao and "Sem cobrança" in composicao and "R$ 0,00" in composicao
    assert "R$ 9.417,60" in composicao and "Deslocamento" not in observacoes
    contrato_pdf = ler_pdf(f"{url}/contrato/pdf")
    assert "Deslocamento" not in contrato_pdf
    assert "TOTAL DO CONTRATO: R$ 9.417,60" in contrato_pdf


@pytest.mark.parametrize(("budget_id", "team_id"), [(1, None), (2, 1)])
def test_create_and_edit_contract(app, client, budget_id, team_id):
    url = f"/agro/orcamentos/{budget_id}/contrato"
    form = {
        "contratante_nome": "Cliente teste", "contratante_documento": "529.982.247-25",
        "contratante_cep": "01000-000", "contratante_logradouro": "Rua teste", "contratante_numero": "10",
        "contratante_bairro": "Centro", "contratante_cidade": "São Paulo", "contratante_uf": "SP",
        "propriedade_nome": "Fazenda teste", "propriedade_cep": "01000-000", "propriedade_logradouro": "Rua teste",
        "propriedade_numero": "10", "propriedade_bairro": "Centro", "propriedade_cidade": "São Paulo",
        "propriedade_uf": "SP", "descricao_servico": "Serviço contratado", "valor_total": "1200,00",
        "prazo_inicio_dias": "10", "prazo_pagamento_dias": "10", "cidade_assinatura": "São Paulo",
        "foro_cidade": "São Paulo", "data_assinatura": "2026-11-23",
    }
    assert client.post(url, data=form, headers={"Accept": "text/html"}).status_code == 302
    with app.app_context():
        contract = ContratoAgro.query.filter_by(orcamento_agro_id=budget_id).one()
        assert contract.equipe_agro_id == team_id
        assert contract.contratante_nome == "Cliente teste"
        assert contract.valor_total == 1200
        contract_id = contract.id

    assert client.post(url, data={**form, "contratante_nome": "Nome atualizado"}).status_code == 302
    with app.app_context():
        contract = ContratoAgro.query.filter_by(orcamento_agro_id=budget_id).one()
        assert contract.id == contract_id
        assert contract.equipe_agro_id == team_id
        assert contract.contratante_nome == "Nome atualizado"


@pytest.mark.parametrize("central_ti", [False, True])
def test_gestao_envia_nova_os_pelo_saldo_do_contrato(app, client, central_ti):
    app.config.update(CENTRAL_TI_ENABLED=central_ti, CENTRAL_TI_ENFORCE_PERMISSIONS=central_ti)
    with app.app_context():
        if central_ti:
            db.session.add(CentralTiPerfilConfiguracao(perfil_codigo="admin", versao=1, atualizado_por_id=1))
            db.session.flush()
            db.session.add_all(
                CentralTiSelecao(perfil_codigo="admin", codigo=codigo)
                for codigo in ("area:agro", "agro.contratos.consultar", "agro.os.consultar", "agro.os.editar")
            )
        contrato = agro_routes._build_contrato_agro_draft(db.session.get(OrcamentoAgro, 1))
        contrato.status = ContratoAgro.STATUS_APROVADO
        contrato.equipe_agro_id = 1
        contrato.area_contratada = "50,00 ha"
        equipe_externa = EquipeAgro(nome="Outra equipe", prefeitura_id=1)
        db.session.add_all([contrato, equipe_externa])
        for user_id, equipe in ((2, db.session.get(EquipeAgro, 1)), (3, equipe_externa)):
            piloto = PilotoAgro(nome=f"Piloto {user_id}", equipe=equipe, prefeitura_id=1)
            db.session.add(Usuario(
                id=user_id, login=f"piloto-{user_id}", nome_uvis=piloto.nome, senha_hash="unused",
                tipo_usuario="piloto_agro", piloto_agro=piloto, prefeitura_id=1,
            ))
        db.session.flush()
        contrato_id = contrato.id
        for identificador, status, area in (
            ("OS-PRIMEIRA", "CONCLUIDA", 20),
            ("OS-CANCELADA", "CANCELADA", 10),
            ("OS-EM-CAMPO", "EM EXECUCAO", 5),
        ):
            db.session.add(OrdemServicoAgro(
                contrato=contrato, orcamento_agro_id=1, equipe_agro_id=1, prefeitura_id=1,
                identificador_os=identificador, status=status, area_total_ha=area,
                cliente_nome="Cliente teste", propriedade_nome="Fazenda teste",
            ))
        db.session.commit()

    lista = client.get("/agro/os?status=CONCLUIDA").get_data(as_text=True)
    assert "20,00 de 50,00 ha concluídos" in lista and "Saldo de 30,00 ha" in lista
    assert "Enviar nova OS" in lista
    pagina_operacional = client.get("/agro/contratos/template").get_data(as_text=True)
    assert "Enviar nova OS" in pagina_operacional and "Saldo de 30,00 ha" in pagina_operacional
    url = f"/agro/contratos/{contrato_id}/os/enviar"
    pagina_envio = client.get(url).get_data(as_text=True)
    identificador = re.search(r'name="identificador_os" value="([^"]+)"', pagina_envio)[1]
    dados = {"identificador_os": identificador, "data_aplicacao": "2026-12-17"}
    assert "Informe a data prevista" in client.post(url, data={**dados, "data_aplicacao": ""}).get_data(as_text=True)
    for _ in range(2):
        assert client.post(url, data=dados).status_code == 302

    with app.app_context():
        nova_os = OrdemServicoAgro.query.filter_by(identificador_os=identificador).one()
        assert nova_os.contrato_agro_id == contrato_id
        assert nova_os.status == OrdemServicoAgro.STATUS_PLANEJADA and nova_os.area_total_ha is None
        assert nova_os.data_aplicacao.isoformat() == dados["data_aplicacao"]
        assert nova_os.equipe_agro_id == 1
        assert OrdemServicoAgro.query.filter_by(contrato_agro_id=contrato_id).count() == 4
        url_editar = f"/agro/os/{nova_os.id}/editar"

    piloto_clientes = {user_id: app.test_client() for user_id in (2, 3)}
    for user_id, piloto_client in piloto_clientes.items():
        with piloto_client.session_transaction() as session:
            now = time.time()
            session.update(_user_id=str(user_id), _fresh=True)
            session[SESSION_KEY] = {"csrf": "test-token", "created_at": now, "last_activity": now}

    piloto, outra_equipe = piloto_clientes[2], piloto_clientes[3]
    assert outra_equipe.get(url_editar).status_code == 404
    assert piloto.get(url).status_code == 403
    assert identificador in piloto.get("/agro/piloto/os").get_data(as_text=True)
    pagina_piloto = piloto.get(url_editar).get_data(as_text=True)
    assert "Saldo do contrato antes de contabilizar esta OS: 30,00 ha" in pagina_piloto
    assert 'name="area_total_ha" inputmode="decimal" value=""' in pagina_piloto
    conclusao = {**dados, "status": "CONCLUIDA", "cliente_nome": "Cliente teste", "propriedade_nome": "Fazenda teste"}
    assert "Informe a área aplicada" in piloto.post(url_editar, data=conclusao).get_data(as_text=True)
    assert piloto.post(url_editar, data={**conclusao, "area_total_ha": "30,00"}).status_code == 302

    lista = client.get("/agro/os").get_data(as_text=True)
    assert "50,00 de 50,00 ha concluídos" in lista and "Saldo de 0,00 ha" in lista
    pagina_envio = client.get(url).get_data(as_text=True)
    assert "Enviar nova OS" in lista and "0,00 ha" in pagina_envio
    identificador_extra = re.search(r'name="identificador_os" value="([^"]+)"', pagina_envio)[1]
    dados_extra = {"identificador_os": identificador_extra, "data_aplicacao": "2026-12-18"}
    assert client.post(url, data=dados_extra).status_code == 302
    with app.app_context():
        os_extra = OrdemServicoAgro.query.filter_by(identificador_os=identificador_extra).one()
        url_extra = f"/agro/os/{os_extra.id}/editar"
    assert piloto.post(url_extra, data={**conclusao, **dados_extra, "area_total_ha": "2,00"}).status_code == 302
    lista = client.get("/agro/os").get_data(as_text=True)
    assert "52,00 de 50,00 ha concluídos" in lista and "Saldo de 0,00 ha" in lista
    assert "Enviar nova OS" in lista


@pytest.mark.parametrize("wrapped", [False, True])
def test_html_error_after_failed_flush_preserves_original_diagnostics(app, client, monkeypatch, wrapped):
    def failed_contract_flush():
        db.session.add(ContratoAgro(prefeitura_id=1, orcamento_agro_id=1))
        try:
            ContratoAgro.query.count()
        except IntegrityError as error:
            if wrapped:
                raise InternalServerError(original_exception=error) from error
            raise

    monkeypatch.setattr(agro_routes, "_build_agro_equipes_ativas", failed_contract_flush)
    response = client.post("/agro/orcamentos/1/contrato", headers={"Accept": "text/html"})
    assert response.status_code == 500
    assert "Identificador da ocorrência" in response.get_data(as_text=True)
    assert "contratante_nome" not in response.get_data(as_text=True)
    with app.app_context():
        assert ContratoAgro.query.count() == 0
        audit = AuditoriaUsuario.query.filter_by(endpoint="main.agro_contrato_editar", status_code=500).one()
        assert audit.requisicao_id in response.get_data(as_text=True)
        assert audit.detalhes["diagnostico"]["excecao"]["tipo"] == "IntegrityError"


@pytest.mark.parametrize("data_atual", ["2026-12-14", "2027-01-02"])
def test_relatorios_respeitam_periodo_status_e_prefeitura(app, client, monkeypatch, data_atual):
    import re
    from datetime import date, datetime, timedelta
    from html import unescape
    from urllib.parse import parse_qs, urlsplit

    from app.models import ClienteAgro
    from app.modules.agro import service

    hoje = date.fromisoformat(data_atual)
    inicio = date(2026, 10, 1)
    monkeypatch.setattr(service, "current_brazil_date", lambda: hoje)
    with app.app_context():
        leitor = db.session.get(Usuario, 1)
        leitor.tipo_usuario = "visualizador"
        leitor.trabalha_agro = True
        db.session.add(Prefeitura(id=2, nome="Outra prefeitura", slug="outra"))
        cliente = ClienteAgro(nome="Sítio Araçá", prefeitura_id=1)
        segundo_cliente = ClienteAgro(nome="Fazenda Cajá", prefeitura_id=1)
        db.session.add_all([cliente, segundo_cliente])
        primeiro = db.session.get(OrcamentoAgro, 1)
        primeiro.cliente = cliente
        primeiro.data_criacao = datetime.combine(inicio, datetime.min.time())
        segundo = db.session.get(OrcamentoAgro, 2)
        segundo.cliente = cliente
        segundo.data_criacao = datetime.combine(hoje, datetime.max.time())
        dados_orcamentos = [(hoje - timedelta(days=3), 1, cliente)] * 11
        dados_orcamentos.extend([
            (inicio - timedelta(days=1), 1, cliente), (hoje + timedelta(days=1), 1, cliente),
            (hoje, 2, cliente), (hoje, 1, None), (hoje, 1, segundo_cliente),
        ])
        for dia, prefeitura, cadastro in dados_orcamentos:
            db.session.add(OrcamentoAgro(
                prefeitura_id=prefeitura, cliente=cadastro, cliente_nome="Cliente teste",
                nome_fazenda="Fazenda teste", data_criacao=datetime.combine(dia, datetime.min.time()),
                cep="01000000", logradouro="Rua", numero="1", bairro="Centro", cidade="São Paulo", uf="SP",
            ))
        contrato = agro_routes._build_contrato_agro_draft(primeiro)
        db.session.add(contrato)
        for identificador, dia, status, prefeitura in (
            ("OS-HOJE", 0, OrdemServicoAgro.STATUS_EM_EXECUCAO, 1),
            ("OS-LIMITE", 6, OrdemServicoAgro.STATUS_PLANEJADA, 1),
            ("OS-DEPOIS", 7, OrdemServicoAgro.STATUS_PLANEJADA, 1),
            ("OS-ANTERIOR", -1, OrdemServicoAgro.STATUS_EM_EXECUCAO, 1),
            ("OS-CONCLUIDA", 1, OrdemServicoAgro.STATUS_CONCLUIDA, 1),
            ("OS-CANCELADA", 1, OrdemServicoAgro.STATUS_CANCELADA, 1),
            ("OS-OUTRA-PREFEITURA", 2, OrdemServicoAgro.STATUS_PLANEJADA, 2),
        ):
            db.session.add(OrdemServicoAgro(
                identificador_os=identificador, contrato=contrato, orcamento=primeiro,
                equipe_agro_id=1, prefeitura_id=prefeitura, cliente_nome=cliente.nome,
                propriedade_nome="Fazenda teste", data_aplicacao=hoje + timedelta(days=dia), status=status,
            ))
        db.session.commit()

        relatorios = service.get_agro_dashboard_context(leitor)["agro_relatorios"]
        cliente_id = str(cliente.id)
        assert relatorios["inicio_clientes"] == inicio
        assert relatorios["hoje"] == hoje
        assert [(row.id, row.nome, row.total) for row in relatorios["clientes"]] == [
            (cliente.id, cliente.nome, 13), (segundo_cliente.id, segundo_cliente.nome, 1),
        ]
        assert relatorios["sem_cliente"] == 1
        assert [row.identificador_os for row in relatorios["agenda"]] == ["OS-HOJE", "OS-LIMITE"]
        assert [row.equipe_nome for row in relatorios["agenda"]] == ["Equipe teste", "Equipe teste"]

    painel = client.get("/agro/admin")
    assert painel.status_code == 200
    html_painel = painel.get_data(as_text=True)
    assert f"Orçamentos criados de 01/10/2026 a {hoje.strftime('%d/%m/%Y')}" in html_painel
    assert 'class="agro-report-bar" value="1" max="13"' in html_painel
    link = re.search(r'href="([^"]+)"\s+aria-label="Sítio Araçá\. Ver 13 orçamentos', html_painel)
    assert link is not None
    caminho = unescape(link.group(1))
    filtros = {"cliente_id": [cliente_id], "criacao_inicio": ["2026-10-01"], "criacao_fim": [hoje.isoformat()]}
    assert parse_qs(urlsplit(caminho).query) == filtros
    lista = client.get(caminho)
    assert lista.status_code == 200
    html = lista.get_data(as_text=True)
    assert "Total de registros: <strong>13</strong>" in html
    assert 'id="criacao_inicio" value="2026-10-01"' in html
    assert f'id="criacao_fim" value="{hoje.isoformat()}"' in html
    proxima = re.search(r'href="([^"]+)" [^>]*>Próxima</a>', html)
    assert proxima is not None
    pagina_dois = unescape(proxima.group(1))
    assert parse_qs(urlsplit(pagina_dois).query) == {**filtros, "page": ["2"]}
    assert "Página <strong>2</strong> de 2" in client.get(pagina_dois).get_data(as_text=True)


@pytest.mark.parametrize(("dados", "sem_orcamentos"), [
    ({"clientes": [{"total": 3}]}, False),
    ({"conversao": [], "clientes": [{"total": 3}]}, False),
    ({"conversao": [], "sem_cliente": 1}, False),
    ({"conversao": [], "clientes": [], "sem_cliente": 0}, True),
])
def test_mensagem_de_conversao_quando_o_relatorio_esta_vazio(app, dados, sem_orcamentos):
    from datetime import date
    from flask import render_template

    relatorios = {"inicio_clientes": date(2026, 11, 15), "hoje": date(2026, 12, 14), **dados}
    with app.test_request_context():
        html = render_template("agro/_conversao_clientes.html", agro_relatorios=relatorios)

    assert ("Nenhum orçamento criado neste período." in html) == sem_orcamentos
    assert ("Os dados de conversão estão indisponíveis no momento." in html) == (not sem_orcamentos)


@pytest.mark.parametrize("data_atual", ["2026-12-14", "2027-01-02"])
def test_conversao_por_cliente_conta_contratos_e_soma_somente_aprovados(app, client, monkeypatch, data_atual):
    import re
    from datetime import datetime, timedelta
    from html import unescape
    from urllib.parse import parse_qs, urlsplit

    from app.models import ClienteAgro
    from app.modules.agro import service

    hoje = datetime.fromisoformat(data_atual).replace(hour=12)
    inicio = datetime(2026, 10, 1)
    antes_do_inicio = inicio - timedelta(microseconds=1)
    monkeypatch.setattr(service, "current_brazil_date", lambda: hoje.date())
    with app.app_context():
        OrcamentoAgro.query.update({OrcamentoAgro.data_criacao: antes_do_inicio})
        leitor = db.session.get(Usuario, 1)
        leitor.tipo_usuario = "visualizador"
        leitor.trabalha_agro = True
        db.session.add(Prefeitura(id=2, nome="Outra prefeitura", slug="outra"))
        principal, sem_contratos, em_negociacao, menor = [
            ClienteAgro(nome=nome, prefeitura_id=1)
            for nome in ("Cooperativa Horizonte", "Fazenda Aurora", "Grupo Guará", "Sítio Ipê")
        ]
        db.session.add_all([principal, sem_contratos, em_negociacao, menor])

        def registrar(
            cadastro, status=None, valor="0.00", *, dias=0, criado_em=None,
            prefeitura=1, prefeitura_contrato=None,
        ):
            orcamento = OrcamentoAgro(
                cliente=cadastro, cliente_nome=cadastro.nome if cadastro else principal.nome,
                prefeitura_id=prefeitura, data_criacao=criado_em or hoje + timedelta(days=dias),
                nome_fazenda="Fazenda teste", cep="01000000", logradouro="Rua teste", numero="10",
                bairro="Centro", cidade="São Paulo", uf="SP",
            )
            db.session.add(orcamento)
            if status:
                contrato = agro_routes._build_contrato_agro_draft(orcamento)
                contrato.status = status
                contrato.valor_total = Decimal(valor)
                contrato.prefeitura_id = prefeitura_contrato or prefeitura
                db.session.add(contrato)
            return orcamento

        aprovado = ContratoAgro.STATUS_APROVADO
        rascunho = ContratoAgro.STATUS_EM_ELABORACAO
        registrar(principal, aprovado, "1000.10", criado_em=inicio)
        registrar(principal, aprovado, "234.46", criado_em=datetime.combine(hoje.date(), datetime.max.time()))
        registrar(principal, rascunho, "4999.99")
        registrar(principal)
        registrar(principal)
        registrar(principal, aprovado, "7999.99", prefeitura_contrato=2)
        registrar(principal, aprovado, "8999.99", criado_em=antes_do_inicio)
        registrar(
            principal, aprovado, "9999.99",
            criado_em=datetime.combine(hoje.date() + timedelta(days=1), datetime.min.time()),
        )
        registrar(principal, aprovado, "6999.99", prefeitura=2)
        manual = registrar(None, aprovado, "5999.99")
        manual.cliente_documento = "12.345.678/0001-95"
        mesmo_manual = registrar(None, dias=-1)
        mesmo_manual.cliente_documento = manual.cliente_documento
        mesmo_manual.cliente_nome = f" {principal.nome} "
        mesmo_manual.nome_fazenda = "Fazenda Cedro Azul"
        homonimo_manual = registrar(None, dias=-1)
        homonimo_manual.cliente_documento = "98.765.432/0001-98"
        homonimo_manual.nome_fazenda = "Fazenda Cedro Verde"
        manual_externo = registrar(None, aprovado, "8999.99", prefeitura=2)
        manual_externo.cliente_documento = manual.cliente_documento
        registrar(sem_contratos)
        registrar(sem_contratos)
        registrar(em_negociacao, rascunho, "99.90")
        registrar(em_negociacao)
        registrar(menor, aprovado, "15.50")
        db.session.commit()

        relatorios = service.get_agro_dashboard_context(leitor)["agro_relatorios"]
        assert relatorios["inicio_clientes"] == inicio.date()
        assert relatorios["hoje"] == hoje.date()
        assert menor.id not in [row.id for row in relatorios["clientes"]]
        resultado = {
            row.id: (row.total, row.contratos, row.aprovados, row.taxa_aprovacao, row.valor_fechado)
            for row in relatorios["conversao"] if row.id is not None
        }
        assert resultado == {
            principal.id: (6, 3, 2, Decimal("33.3"), Decimal("1234.56")),
            sem_contratos.id: (2, 0, 0, 0, 0),
            em_negociacao.id: (2, 1, 0, 0, 0),
            menor.id: (1, 1, 1, 100, Decimal("15.50")),
        }
        grupos_manuais = {
            row.referencia_manual: (row.total, row.contratos, row.aprovados, row.valor_fechado)
            for row in relatorios["conversao"] if row.id is None
        }
        referencia_manual = str(manual.id)
        referencia_externa = manual_externo.id
        assert grupos_manuais == {
            manual.id: (2, 1, 1, Decimal("5999.99")),
            homonimo_manual.id: (1, 0, 0, 0),
        }

    response = client.get("/agro/admin")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "Conversão por cliente" in html
    assert f"Orçamentos criados de 01/10/2026 a {hoje.strftime('%d/%m/%Y')}" in html
    assert "Sítio Ipê" in html
    assert "33,3%" in html
    assert "R$ 1.234,56" in html
    assert "R$ 15,50" in html
    links_manuais = [
        unescape(href) for href in re.findall(r'href="([^"]*referencia_manual=[^"]*)"', html)
    ]
    link_manual = next(
        href for href in links_manuais
        if parse_qs(urlsplit(href).query).get("referencia_manual") == [referencia_manual]
    )
    assert parse_qs(urlsplit(link_manual).query) == {
        "referencia_manual": [referencia_manual], "criacao_inicio": ["2026-10-01"], "criacao_fim": [hoje.date().isoformat()],
    }
    orcamentos = client.get(link_manual)
    assert orcamentos.status_code == 200
    assert "Total de registros: <strong>2</strong>" in orcamentos.get_data(as_text=True)
    busca = client.get("/agro/orcamentos", query_string={
        "referencia_manual": referencia_manual, "criacao_inicio": (hoje.date() - timedelta(days=1)).isoformat(),
        "criacao_fim": (hoje.date() - timedelta(days=1)).isoformat(), "q": "Cedro",
    })
    assert busca.status_code == 200
    html_busca = busca.get_data(as_text=True)
    assert "Total de registros: <strong>1</strong>" in html_busca
    assert "Fazenda Cedro Azul" in html_busca
    assert "Fazenda Cedro Verde" not in html_busca
    externa = client.get("/agro/orcamentos", query_string={"referencia_manual": referencia_externa})
    assert externa.status_code == 200
    assert "Total de registros: <strong>0</strong>" in externa.get_data(as_text=True)
