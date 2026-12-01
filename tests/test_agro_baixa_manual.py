from datetime import date
from decimal import Decimal
import re
from unittest.mock import patch

import pytest

from app.extensions import db
from app.models import BancoAgro, ClienteAgro, FinanceiroAgroEntrada, FinanceiroAgroSaida, FornecedorAgro
from app.modules.agro import routes
from app.modules.gestao_ti import permissions
from app.shared.csrf_security import register_csrf_security
from app.shared.formatters import format_currency_br
from tests import test_financeiro_central as financeiro


@pytest.fixture(params=["entrada", "saida"])
def conta(request):
    entrada = request.param == "entrada"
    case = financeiro.FinanceiroCentralTests()
    case.setUp()
    register_csrf_security(case.app)
    case.login("financeiro_admin")
    case.app.jinja_env.filters["currencybr"] = format_currency_br
    try:
        with case.app.app_context():
            for model in (BancoAgro, ClienteAgro, FornecedorAgro, FinanceiroAgroEntrada, FinanceiroAgroSaida):
                model.__table__.create(db.engine)
            lancamento = FinanceiroAgroEntrada(cliente_nome="Cliente") if entrada else FinanceiroAgroSaida(favorecido="Fornecedor")
            lancamento.descricao = "Nota de teste"
            lancamento.categoria = "Serviços"
            lancamento.data_vencimento = date.today()
            lancamento.valor = Decimal("1000")
            lancamento.impostos = {"INSS": {"valor": "100.00", "reter": True}}
            db.session.add(lancamento)
            db.session.commit()
            path = f"/agro/financeiro/entradas/{lancamento.id}/receber" if entrada else f"/agro/financeiro/saidas/{lancamento.id}/pagar"
            with patch.object(routes, "build_agro_caixa_diario_report", return_value={"caixa_aberto": True}), \
                 patch.object(routes, "can_user_write_agro_finance_competencia", return_value=True):
                yield case.client, path, lancamento, entrada
    finally:
        case.doCleanups()


def test_baixa_integral_com_retencao_e_ajustes_e_idempotente(conta):
    client, path, lancamento, entrada = conta
    formulario = client.get(path)
    assert formulario.status_code == 200
    assert 'id="aba-desconto"' in formulario.get_data(as_text=True)
    data = dict(data_baixa=date.today().isoformat(), desconto="50,00", juros="20.00", multa="10")
    assert client.post(path, data=data).status_code == 302
    assert lancamento.valor == Decimal("1000")
    assert lancamento.valor_baixa == Decimal("880")
    assert lancamento.status == ("RECEBIDO" if entrada else "PAGO")
    assert (lancamento.data_recebimento if entrada else lancamento.data_pagamento) == date.today()
    assert client.post(path, data=dict(data, multa="300")).status_code == 302
    assert lancamento.multa == Decimal("10")
    tela = client.get(path).get_data(as_text=True)
    assert "R$ 880,00" in tela and "R$ 1.000,00" in tela
    assert 'id="aba-desconto"' not in tela


def test_baixa_invalida_nao_movimenta_titulo(conta):
    client, path, lancamento, entrada = conta
    for dados in ({"desconto": "901"}, {"juros": "-20"}, {"multa": "NaN"}, {"multa": "1,234"}, {"data_baixa": "x"}):
        resposta = client.post(path, data={"data_baixa": date.today().isoformat(), **dados})
        assert resposta.status_code == 200
        assert 'role="alert"' in resposta.get_data(as_text=True) or "is-invalid" in resposta.get_data(as_text=True)
        assert lancamento.status == "PENDENTE"
        assert (lancamento.data_recebimento if entrada else lancamento.data_pagamento) is None


def test_desconto_integral_quita_sem_movimentar_dinheiro(conta):
    client, path, lancamento, entrada = conta
    assert client.post(path, data={"data_baixa": date.today().isoformat(), "desconto": "900"}).status_code == 302
    assert lancamento.valor_baixa == 0
    assert lancamento.status == ("RECEBIDO" if entrada else "PAGO")


def test_limite_da_baixa_e_de_cada_ajuste_em_centavos(conta):
    client, path, titulo, _ = conta
    hoje = {"data_baixa": date.today().isoformat()}
    for desconto, juros, erro in (
        ("0", "9.999.999.100,00", "O total da baixa ultrapassa"),
        ("901", "10.000.000.000,00", "Informe um valor entre zero"),
    ):
        resposta = client.post(path, data={**hoje, "desconto": desconto, "juros": juros})
        assert resposta.status_code == 200 and erro in resposta.get_data(as_text=True)
        assert titulo.status == "PENDENTE" and titulo.juros == 0
    assert client.post(path, data={**hoje, "juros": "9.999.999.099,99"}).status_code == 302
    assert titulo.valor_baixa == Decimal("9999999999.99")


def test_baixa_utiliza_token_csrf_do_formulario(conta):
    client, path, lancamento, _ = conta
    client.application.config["CSRF_PROTECTION_ENABLED"] = True
    tela = client.get(path).get_data(as_text=True)
    token = re.search(r'name="_csrf_token" value="([^"]+)"', tela)[1]
    data = {"data_baixa": date.today().isoformat()}
    assert client.post(path, data=data).status_code == 403
    assert lancamento.status == "PENDENTE"
    assert client.post(path, data={**data, "_csrf_token": token}).status_code == 302
    assert lancamento.status != "PENDENTE"


def test_revisar_saldo_apos_edicao_em_outra_aba(conta):
    client, path, lancamento, _ = conta
    tela = client.get(path).get_data(as_text=True)
    saldo = re.search(r'name="saldo_conferido" value="([^"]+)"', tela)[1]
    lancamento.valor = Decimal("1250")
    db.session.commit()
    data = {"saldo_conferido": saldo, "data_baixa": date.today().isoformat()}
    resposta = client.post(path, data=data)
    assert resposta.status_code == 200
    assert "O saldo mudou" in resposta.get_data(as_text=True)
    assert lancamento.status == "PENDENTE"
    data["saldo_conferido"] = "1150.00"
    assert client.post(path, data=data).status_code == 302
    assert lancamento.valor_baixa == Decimal("1150.00")


def test_revisar_banco_apos_troca_em_outra_aba_mesmo_saldo(conta):
    client, path, lancamento, entrada = conta
    db.create_all()
    original = BancoAgro(nome="Banco original", banco_nome="Original")
    novo = BancoAgro(nome="Banco de destino", banco_nome="Destino")
    db.session.add_all([original, novo])
    lancamento.banco_agro = original
    db.session.commit()
    tela = client.get(path).get_data(as_text=True)
    assert "Banco original" in tela
    dados = dict(re.findall(r'<input type="hidden" name="([^"]+)" value="([^"]*)"', tela))
    dados["data_baixa"] = date.today().isoformat()
    lancamento.banco_agro = novo
    db.session.commit()

    resposta = client.post(path, data=dados)
    assert resposta.status_code == 200
    html = resposta.get_data(as_text=True)
    assert "Banco de destino" in html and 'role="alert"' in html
    assert lancamento.status == "PENDENTE"
    assert not any((original.saldo_atual, novo.saldo_atual))
    revisado = dict(re.findall(r'<input type="hidden" name="([^"]+)" value="([^"]*)"', html))
    assert client.post(path, data={**revisado, "data_baixa": dados["data_baixa"]}).status_code == 302
    assert original.saldo_atual == 0 and novo.saldo_atual == (900 if entrada else -900)


def test_consulta_e_operacao_usam_permissoes_distintas(conta):
    client, path, lancamento, entrada = conta
    lista = "/agro/financeiro/contas-receber" if entrada else "/agro/financeiro/contas-pagar"
    consultar = {"area:financeiro", "financeiro.contas.consultar"}
    data = {"data_baixa": date.today().isoformat()}
    with patch.object(routes, "build_financeiro_agro_query") as contratos:
        contratos.return_value.all.return_value = []
        with patch.object(permissions, "active_configuration", return_value=consultar):
            assert f'href="{path}"' not in client.get(lista).get_data(as_text=True)
            consulta = client.get(path)
            assert consulta.status_code == 200
            assert "Confirmar pagamento" not in consulta.get_data(as_text=True)
            assert "Confirmar recebimento" not in consulta.get_data(as_text=True)
            assert client.post(path, data=data).status_code == 403
        with patch.object(permissions, "active_configuration", return_value=consultar | {"financeiro.contas.operar"}):
            assert f'href="{path}"' in client.get(lista).get_data(as_text=True)
            assert client.post(path, data=data).status_code == 302
        with patch.object(permissions, "active_configuration", return_value=consultar):
            assert f'href="{path}">Ver baixa' in client.get(lista).get_data(as_text=True)
            assert "R$ 900,00" in client.get(path).get_data(as_text=True)


def test_caixa_competencias_e_cancelamento_guardam_a_baixa(conta):
    client, path, lancamento, _ = conta
    retroativa = date(2018, 1, 12)
    lancamento.competencia_ano = 2018
    lancamento.competencia_mes = 2
    db.session.commit()
    data = {"data_baixa": retroativa.isoformat()}
    with patch.object(routes, "build_agro_caixa_diario_report", return_value={"caixa_fechado": True}):
        resposta = client.post(path, data=data)
        assert resposta.status_code == 302 and "caixa_required=1" in resposta.location
    with patch.object(routes, "can_user_write_agro_finance_competencia", side_effect=lambda user, year, month: month != 2):
        assert client.post(path, data=data).status_code == 302
        assert lancamento.status == "PENDENTE"
    with patch.object(routes, "can_user_write_agro_finance_competencia", side_effect=lambda user, year, month: month != 1):
        resposta = client.post(path, data=data)
        assert resposta.status_code == 200 and "01/2018" in resposta.get_data(as_text=True)
        assert lancamento.status == "PENDENTE"
    lancamento.status = "CANCELADO"
    db.session.commit()
    assert client.post(path, data=data).status_code == 302
    assert lancamento.status == "CANCELADO"
