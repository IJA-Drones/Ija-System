from datetime import date, timedelta
from decimal import Decimal
from importlib import import_module

from alembic.migration import MigrationContext
from alembic.operations import Operations
from flask import template_rendered
import pytest
import sqlalchemy as sa

from app.extensions import db
from app.models import FinanceiroAgroCaixaDiario, FinanceiroAgroEntrada, FinanceiroAgroSaida, FinanceiroEmpresaPerfil, Prefeitura
from app.modules.agro.service import build_agro_caixa_diario_report, build_agro_dre_gerencial_report, build_agro_fluxo_caixa_report
from app.modules.gestao_ti import permissions
from app.shared.csrf_security import register_csrf_security
from tests.test_agro_baixa_integracao import ambiente
from tests.test_agro_baixa_postgres import schema_postgres


CONCILIACAO = "/financeiro/bancos/conciliacao"


def formulario(origem, banco, **campos):
    dados = {
        "banco_agro_id": banco,
        "categoria": "Administrativo",
        "subcategoria": "Serviços",
        "descricao": "Movimento de teste",
        "valor": "23,47",
        "data_vencimento": date.today().isoformat(),
    }
    if origem == "entradas":
        dados["cliente_nome"] = "Cliente teste"
    else:
        dados.update(fornecedor_agro_id=1, tipo_saida="DESPESA")
    return dados | campos


def consultar(case, caminho, **filtros):
    contexto = {}

    def capturar(sender, template, context, **kwargs):
        contexto.update(context)

    with template_rendered.connected_to(capturar, case.app):
        resposta = case.client.get(caminho, query_string=filtros)
    assert resposta.status_code == 200
    return contexto, resposta.get_data(as_text=True)


@pytest.mark.parametrize(("origem", "modelo", "baixa"), [
    ("entradas", FinanceiroAgroEntrada, "receber"),
    ("saidas", FinanceiroAgroSaida, "pagar"),
])
def test_caixinha_exige_motivo_e_preserva_saldos_na_inclusao_baixa_e_edicao(ambiente, origem, modelo, baixa):
    case, banco = ambiente
    hoje = date.today()
    cadastro = f"/financeiro/{origem}/cadastrar"
    motivo = "Movimento de caixa avulso, fora do saldo bancário."

    assert case.client.post(cadastro, data=formulario(origem, banco.id, valor="75,00")).status_code == 302
    bancario = modelo.query.one()
    assert case.client.post(f"/financeiro/{origem}/{bancario.id}/{baixa}", data={"data_baixa": hoje.isoformat()}).status_code == 302

    def saldos():
        db.session.refresh(banco)
        conciliacao, _ = consultar(case, CONCILIACAO)
        relatorio, _ = consultar(case, "/financeiro/relatorio-geral")
        caixa = build_agro_caixa_diario_report(case.user, hoje)
        return {
            "banco": (banco.saldo_inicial, banco.saldo_atual, banco.saldo_previsto),
            "conciliacao": {campo: conciliacao["resumo"][campo] for campo in ("saldo_inicial", "saldo_previsto", "saldo_realizado")},
            "relatorio": relatorio["resumo"],
            "abertura": caixa["saldo_abertura"],
            "fechamento": caixa["saldo_fechamento_calculado"],
            "fluxo": build_agro_fluxo_caixa_report(case.user, ano=hoje.year)["mensal"],
            "fluxo_ano_seguinte": build_agro_fluxo_caixa_report(case.user, ano=hoje.year + 1)["mensal"],
            "dre": build_agro_dre_gerencial_report(case.user, ano=hoje.year)["saldo_total"],
        }

    antes = saldos()
    saldo_com_bancario = 175 if origem == "entradas" else 25
    assert antes["banco"] == (100, saldo_com_bancario, saldo_com_bancario)
    dados = formulario(origem, "caixinha", descricao="Somente CAIXINHA")
    for motivo_invalido in ({}, {"motivo_caixinha": " \t\n "}):
        rejeitado = case.client.post(cadastro, data=dados | motivo_invalido)
        assert rejeitado.status_code == 200
        assert "Informe o motivo do uso da CAIXINHA" in rejeitado.get_data(as_text=True)
        assert modelo.query.count() == 1
    assert case.client.post(cadastro, data=dados | {"motivo_caixinha": f"  {motivo} "}).status_code == 302
    caixinha = modelo.query.filter_by(motivo_caixinha=motivo).one()
    assert caixinha.banco_agro_id is None
    assert saldos() == antes

    editar = f"/financeiro/{origem}/{caixinha.id}/editar"
    formulario_edicao = case.client.get(editar).get_data(as_text=True)
    assert '<option value="caixinha" selected>' in formulario_edicao
    assert 'Banco *</label>' in formulario_edicao
    assert 'Banco Agro' not in formulario_edicao
    assert motivo in formulario_edicao
    rejeitado = case.client.post(editar, data=dados | {"motivo_caixinha": " "})
    assert "Informe o motivo do uso da CAIXINHA" in rejeitado.get_data(as_text=True)
    db.session.refresh(caixinha)
    assert caixinha.motivo_caixinha == motivo

    novo_motivo = "Justificativa atualizada."
    assert case.client.post(editar, data=dados | {"motivo_caixinha": novo_motivo}).status_code == 302
    assert saldos() == antes
    assert case.client.post(f"/financeiro/{origem}/{caixinha.id}/{baixa}", data={"data_baixa": hoje.isoformat()}).status_code == 302
    assert saldos() == antes

    busca = "Entrada manual" if origem == "entradas" else "Saida manual"
    contexto, html = consultar(case, CONCILIACAO, banco_agro_id="caixinha", mes=hoje.month, ano=hoje.year, q=busca)
    item, = contexto["lancamentos"]
    assert item["valor"] == Decimal("23.47")
    assert item["motivo_caixinha"] == novo_motivo and novo_motivo in html
    assert "23,47" in html and "Saldo inicial" not in html
    por_banco, _ = consultar(case, CONCILIACAO, banco_agro_id=banco.id)
    assert [item["id"] for item in por_banco["lancamentos"]] == [bancario.id]

    assert case.client.post("/financeiro/caixa/fechar", data={"data_caixa": hoje.isoformat()}).status_code == 302
    assert FinanceiroAgroCaixaDiario.query.one().saldo_fechamento == antes["fechamento"]
    assert build_agro_caixa_diario_report(case.user, hoje + timedelta(days=1))["saldo_abertura"] == antes["fechamento"]


def test_caixinha_parcelada_respeita_empresa_permissoes_e_legado(ambiente, monkeypatch):
    case, _ = ambiente
    case.app.config["CSRF_PROTECTION_ENABLED"] = True
    register_csrf_security(case.app)
    with case.client.session_transaction() as sessao:
        sessao["_ija_csrf"] = "csrf-caixinha"

    hoje = date.today()
    empresa = Prefeitura(nome="Empresa de teste", slug="empresa-b")
    db.session.add(empresa)
    db.session.flush()
    db.session.add_all([
        FinanceiroEmpresaPerfil(empresa_slug="empresa-b", nome="Empresa de teste", prefeitura_id=empresa.id, cadastrada=True),
        FinanceiroAgroEntrada(cliente_nome="Cliente", categoria="Serviços", descricao="Legado sem banco", data_vencimento=hoje, valor=10),
        FinanceiroAgroEntrada(prefeitura_id=empresa.id, cliente_nome="Cliente", categoria="Serviços", descricao="CAIXINHA empresa B",
                             data_vencimento=hoje, valor=20, motivo_caixinha="Motivo da empresa B"),
    ])
    db.session.commit()
    cadastro = "/financeiro/entradas/cadastrar"
    dados = formulario("entradas", "caixinha", quantidade_parcelas="2", descricao="Parcelas CAIXINHA", _csrf_token="csrf-caixinha")
    sem_token = dados | {"motivo_caixinha": "Motivo da IJA", "_csrf_token": ""}
    assert case.client.post(cadastro, data=sem_token).status_code == 403
    assert case.client.post(cadastro, data=dados).status_code == 200
    assert FinanceiroAgroEntrada.query.count() == 2
    assert case.client.post(cadastro, data=dados | {"motivo_caixinha": "Motivo da IJA"}).status_code == 302
    parcelas = FinanceiroAgroEntrada.query.filter_by(motivo_caixinha="Motivo da IJA").order_by(FinanceiroAgroEntrada.parcela_numero).all()
    assert [(p.parcela_numero, p.valor, p.banco_agro_id) for p in parcelas] == [(1, Decimal("11.74"), None), (2, Decimal("11.73"), None)]

    apenas_consulta = {"area:financeiro", "financeiro.bancos.consultar", "financeiro.contas.consultar"}
    with monkeypatch.context() as permissao:
        permissao.setattr(permissions, "active_configuration", lambda user: apenas_consulta)
        assert case.client.post(cadastro, data=dados).status_code == 403
        assert case.client.post(f"/financeiro/entradas/{parcelas[0].id}/editar", data=dados).status_code == 403
        contexto, _ = consultar(case, CONCILIACAO, banco_agro_id="caixinha")
        assert {item["descricao"].split(" | ")[0] for item in contexto["lancamentos"]} == {"Parcelas CAIXINHA"}

    contexto, html = consultar(case, CONCILIACAO, banco_agro_id="caixinha", empresa="empresa-b")
    assert [item["descricao"] for item in contexto["lancamentos"]] == ["CAIXINHA empresa B"]
    assert 'name="empresa" value="empresa-b"' in html
    assert FinanceiroAgroEntrada.query.filter_by(descricao="Legado sem banco").one().motivo_caixinha is None


def test_reclassificacao_explicita_atualiza_apenas_o_saldo_do_banco_vinculado(ambiente):
    case, banco = ambiente
    cadastro = "/financeiro/entradas/cadastrar"
    dados = formulario("entradas", banco.id)
    assert case.client.post(cadastro, data=dados).status_code == 302
    titulo = FinanceiroAgroEntrada.query.one()
    editar = f"/financeiro/entradas/{titulo.id}/editar"
    assert (banco.saldo_atual, banco.saldo_previsto) == (100, Decimal("123.47"))

    com_caixinha = dados | {"banco_agro_id": "caixinha", "motivo_caixinha": "Classificação corrigida."}
    assert case.client.post(editar, data=com_caixinha).status_code == 302
    assert titulo.banco_agro_id is None and titulo.motivo_caixinha == "Classificação corrigida."
    assert (banco.saldo_atual, banco.saldo_previsto) == (100, 100)

    assert case.client.post(editar, data=dados).status_code == 302
    assert titulo.banco_agro_id == banco.id and titulo.motivo_caixinha is None
    assert (banco.saldo_atual, banco.saldo_previsto) == (100, Decimal("123.47"))


@pytest.fixture(params=["sqlite", "postgresql"])
def banco_migracao(request):
    if request.param == "postgresql":
        url, options = request.getfixturevalue("schema_postgres")
        engine = sa.create_engine(url, connect_args=options)
    else:
        engine = sa.create_engine("sqlite://")
    try:
        with engine.begin() as conn:
            yield conn
    finally:
        engine.dispose()


def test_migracao_caixinha_preserva_vinculos_e_legados_sem_banco(banco_migracao):
    migration = import_module("migrations.versions.f7a8b9c0d1e2_caixinha_financeiro")
    conn = banco_migracao
    for tabela in migration.TABELAS:
        conn.exec_driver_sql(f"CREATE TABLE {tabela} (id INTEGER PRIMARY KEY, banco_agro_id INTEGER, valor NUMERIC(12, 2))")
        conn.exec_driver_sql(f"INSERT INTO {tabela} VALUES (1, 7, 42.50), (2, NULL, 30.25)")

    with Operations.context(MigrationContext.configure(conn)):
        migration.upgrade()
        for tabela in migration.TABELAS:
            assert conn.exec_driver_sql(f"SELECT * FROM {tabela} ORDER BY id").all() == [(1, 7, 42.50, None), (2, None, 30.25, None)]
            with pytest.raises(sa.exc.IntegrityError), conn.begin_nested():
                conn.exec_driver_sql(f"UPDATE {tabela} SET motivo_caixinha = 'Motivo' WHERE id = 1")
            with pytest.raises(sa.exc.IntegrityError), conn.begin_nested():
                conn.exec_driver_sql(f"UPDATE {tabela} SET motivo_caixinha = '   ' WHERE id = 2")
        tabela = migration.TABELAS[0]
        conn.exec_driver_sql(f"INSERT INTO {tabela} VALUES (3, NULL, 23.47, 'Motivo preservado')")
        with pytest.raises(RuntimeError, match="Há lançamentos CAIXINHA"):
            migration.downgrade()
        assert conn.exec_driver_sql(f"SELECT motivo_caixinha FROM {tabela} WHERE id = 3").scalar_one() == "Motivo preservado"

        conn.exec_driver_sql(f"DELETE FROM {tabela} WHERE id = 3")
        migration.downgrade()
        for tabela in migration.TABELAS:
            assert conn.exec_driver_sql(f"SELECT * FROM {tabela} ORDER BY id").all() == [(1, 7, 42.50), (2, None, 30.25)]
