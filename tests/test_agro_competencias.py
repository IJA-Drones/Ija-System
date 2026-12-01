from contextlib import ExitStack
from datetime import date, timedelta
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from flask import g

from app.extensions import db
from app.models import (
    BancoAgro, ClienteAgro, FinanceiroAgroCompetenciaControle, FinanceiroAgroEntrada, FinanceiroAgroSaida,
    FinanceiroEmpresaPerfil, FornecedorAgro, Prefeitura,
)
from app.modules.agro import routes
from app.modules.agro.service import build_agro_finance_competencia_settings
from tests import test_financeiro_central as central
from tests.test_agro_baixa_integracao import ambiente
from tests.test_agro_installment_modes import data


CHECK = "/agro/financeiro/competencias/consultar"
SETTINGS = "/agro/financeiro/configuracoes"


@pytest.fixture
def finance():
    case = central.FinanceiroCentralTests()
    case.setUp()
    case.login("financeiro_admin")
    try:
        with case.app.app_context():
            for model in (BancoAgro, ClienteAgro, FornecedorAgro, FinanceiroAgroCompetenciaControle,
                          FinanceiroAgroEntrada, FinanceiroAgroSaida):
                model.__table__.create(db.engine)
            outra = Prefeitura(nome="Empresa B", slug="empresa-b", ativa=False)
            db.session.add(outra)
            db.session.flush()
            db.session.add(FinanceiroEmpresaPerfil(empresa_slug="outra", nome="Empresa B", cadastrada=True, prefeitura_id=outra.id))
            db.session.commit()
            case.user.prefeitura_id = outra.id
            yield case
    finally:
        case.doCleanups()


def test_consulta_usa_regra_da_empresa_e_reflete_liberacao_e_novo_bloqueio(finance):
    mes_atual = date.today().isoformat()[:7]
    mes_passado = (date.today().replace(day=1) - timedelta(days=1)).isoformat()[:7]
    params = [("mes", mes_atual), ("mes", mes_passado)]

    def consultar(empresa):
        response = finance.client.get(CHECK, query_string=[*params, ("empresa", empresa)])
        assert response.status_code == 200
        assert "no-store" in response.headers["Cache-Control"]
        return response.json["competencias"]

    assert consultar("ija") == {mes_atual: True, mes_passado: False}
    registro = dict(ano=mes_passado[:4], mes=mes_passado[5:], acao="liberar")
    assert finance.client.post(SETTINGS, data=registro).status_code == 302
    assert consultar("ija")[mes_passado]
    assert not consultar("outra")[mes_passado]
    assert FinanceiroAgroCompetenciaControle.query.one().prefeitura_id is None

    assert finance.client.post(SETTINGS + "?empresa=outra", data=registro).status_code == 302
    assert finance.client.post(SETTINGS, data={**registro, "acao": "bloquear"}).status_code == 302
    assert not consultar("ija")[mes_passado]
    assert consultar("outra")[mes_passado]


def test_ija_aplica_ultima_acao_quando_ha_controles_antigos_duplicados(finance):
    day = date.today().replace(day=1) - timedelta(days=1)
    params = dict(competencia_ano=day.year, competencia_mes=day.month, prefeitura_id=None)
    db.session.add_all([FinanceiroAgroCompetenciaControle(**params, liberado=False),
                        FinanceiroAgroCompetenciaControle(**params, liberado=True)])
    db.session.commit()
    key = day.isoformat()[:7]
    response = finance.client.get(CHECK, query_string={"mes": key})
    assert response.json["competencias"][key]
    with finance.app.test_request_context():
        g.financeiro_empresa = {"slug": "ija"}
        assert build_agro_finance_competencia_settings(1)[0]["liberado"]


@pytest.mark.parametrize("kind,model", [("entradas", FinanceiroAgroEntrada), ("saidas", FinanceiroAgroSaida)])
def test_salvar_revalida_mes_e_exige_confirmacao(finance, kind, model):
    day = date.today().replace(day=1) - timedelta(days=1)
    payload = dict(data_vencimento=day.isoformat(), quantidade_parcelas="1", valor="110,00",
                   descricao="Despesa retroativa", categoria="Administrativo", subcategoria="Internet",
                   cliente_nome="Exemplo", fornecedor_agro_id="1", banco_agro_id="1", status="PENDENTE")
    path = f"/agro/financeiro/{kind}/cadastrar"
    with ExitStack() as stack:
        for name in ("_get_fornecedor_agro", "_get_cliente_agro", "_get_banco_agro"):
            stack.enter_context(patch.object(routes, name, return_value=SimpleNamespace(id=None, nome="Exemplo")))
        for name in ("build_bancos_agro_query", "build_fornecedores_agro_query", "build_clientes_agro_query"):
            stack.enter_context(patch.object(routes, name, return_value=SimpleNamespace(all=lambda: [])))
        stack.enter_context(patch.object(routes, "_build_categoria_subcategoria_choices", return_value={
            "categoria_options": [], "subcategoria_options": [], "categoria_map": [],
        }))
        stack.enter_context(patch.object(routes, "_enforce_agro_caixa_open_or_redirect", return_value=None))
        stack.enter_context(patch.object(routes, "_ensure_financeiro_agro_categoria_subcategoria"))
        stack.enter_context(patch.object(routes, "recalculate_bancos_agro"))
        html = finance.client.get(path).get_data(as_text=True)
        assert 'class="form-no-loading" data-competencias-url' in html
        confirmed = {**payload, "confirmar_lancamento_retroativo": "1"}
        blocked = finance.client.post(path, data=confirmed).get_data(as_text=True)
        assert "bloqueada para lancamentos" in blocked
        assert 'value="Despesa retroativa"' in blocked
        finance.client.post(SETTINGS, data=dict(ano=day.year, mes=day.month, acao="liberar"))
        assert "Confirme o alerta" in finance.client.post(path, data=payload).get_data(as_text=True)
        assert db.session.query(model.id).count() == 0
        assert finance.client.post(path, data=confirmed).status_code == 302
        assert db.session.query(model.id).count() == 1
        account_id = db.session.query(model.id).scalar()
        edit_path = f"/agro/financeiro/{kind}/{account_id}/editar"
        changed = {**payload, "data_emissao": day.isoformat()}
        assert "Confirme o alerta" in finance.client.post(edit_path, data=changed).get_data(as_text=True)
        assert db.session.query(model.data_emissao).scalar() is None
        assert finance.client.post(edit_path, data={**changed, "confirmar_lancamento_retroativo": "1"}).status_code == 302
        assert db.session.query(model.data_emissao).scalar() == day
        assert finance.client.post(edit_path, data=changed).status_code == 302


@pytest.mark.parametrize("kind,model", [("entradas", FinanceiroAgroEntrada), ("saidas", FinanceiroAgroSaida)])
def test_rebloquear_uma_competencia_apos_consulta_preserva_todas_as_parcelas(ambiente, kind, model):
    case, banco = ambiente
    path = f"/agro/financeiro/{kind}/cadastrar"
    payload = dict(data(count="3", amount="1.000,01"), data_vencimento="2024-01-31",
                   banco_agro_id=banco.id, imposto_INSS="100,01", reter_INSS="1",
                   confirmar_lancamento_retroativo="1")

    def configurar(mes, acao):
        return case.client.post(SETTINGS, data={"ano": 2024, "mes": mes, "acao": acao})

    for mes in (1, 2, 3):
        assert configurar(mes, "liberar").status_code == 302
    meses = ["2024-01", "2024-02", "2024-03"]
    assert case.client.get(CHECK, query_string={"mes": meses}).json["competencias"] == dict.fromkeys(meses, True)
    assert configurar(2, "bloquear").status_code == 302

    outra = Prefeitura(nome="Empresa B", slug="empresa-b", ativa=False)
    db.session.add(outra)
    db.session.flush()
    db.session.add(FinanceiroEmpresaPerfil(empresa_slug="outra", nome="Empresa B", cadastrada=True, prefeitura_id=outra.id))
    db.session.commit()
    liberar_outra = case.client.post(SETTINGS + "?empresa=outra", data={"ano": 2024, "mes": 2, "acao": "liberar"})
    assert liberar_outra.status_code == 302
    assert case.client.get(CHECK, query_string={"mes": "2024-02", "empresa": "outra"}).json["competencias"]["2024-02"]
    saldos_antes = banco.saldo_previsto, banco.saldo_atual
    bloqueado = case.client.post(path, data=payload)
    assert bloqueado.status_code == 200 and "02/2024" in bloqueado.get_data(as_text=True)
    assert model.query.count() == 0
    assert (banco.saldo_previsto, banco.saldo_atual) == saldos_antes

    assert configurar(2, "liberar").status_code == 302
    assert case.client.post(path, data=payload).status_code == 302
    parcelas = model.query.order_by(model.parcela_numero).all()
    assert [p.data_vencimento for p in parcelas] == [date(2024, 1, 31), date(2024, 2, 29), date(2024, 3, 31)]
    assert sum(p.valor_liquido for p in parcelas) == 900
    assert banco.saldo_atual == 100
    assert banco.saldo_previsto == (1000 if kind == "entradas" else -800)


@pytest.mark.parametrize("acao", [None, "desconhecida"])
def test_configuracao_sem_acao_valida_preserva_liberacao(finance, acao):
    dados = {"ano": 2024, "mes": 2}
    assert finance.client.post(SETTINGS, data=dict(dados, acao="liberar")).status_code == 302
    if acao is not None:
        dados["acao"] = acao
    assert finance.client.post(SETTINGS, data=dados).status_code == 302
    consulta = finance.client.get(CHECK, query_string={"mes": "2024-02"})
    assert consulta.json["competencias"] == {"2024-02": True}


@pytest.mark.parametrize("kind,model", [("entradas", FinanceiroAgroEntrada), ("saidas", FinanceiroAgroSaida)])
def test_parcelas_alem_do_calendario_mantem_formulario_sem_gravar(ambiente, kind, model):
    case, banco = ambiente
    path = f"/agro/financeiro/{kind}/cadastrar"
    payload = dict(data(count="2"), data_vencimento="9999-12-31", banco_agro_id=banco.id)
    saldos_antes = banco.saldo_atual, banco.saldo_previsto
    resposta = case.client.post(path, data=payload)
    assert resposta.status_code == 200
    html = resposta.get_data(as_text=True)
    assert "9999-12-31" in html and "última parcela" in html
    assert model.query.count() == 0
    assert (banco.saldo_atual, banco.saldo_previsto) == saldos_antes


@pytest.mark.parametrize("ano,mes", [(0, 1), (10000, 1), (2024, 0), (2024, 13)])
def test_configuracao_com_competencia_invalida_nao_grava_controle(finance, ano, mes):
    resposta = finance.client.post(SETTINGS, data={"ano": ano, "mes": mes, "acao": "liberar"})
    assert resposta.status_code == 302
    assert FinanceiroAgroCompetenciaControle.query.count() == 0
