from decimal import Decimal
from itertools import product

import pytest
from sqlalchemy.orm import lazyload

from app.extensions import db
from app.models import BancoAgro, ClienteAgro, FinanceiroAgroEntrada, FinanceiroAgroSaida, FornecedorAgro
from app.modules.agro import routes
from app.shared.finance_values import IMPOSTOS
from tests.test_agro_installment_modes import data, env


FLOWS = [("entradas", FinanceiroAgroEntrada, "data_recebimento", "RECEBIDO"),
         ("saidas", FinanceiroAgroSaida, "data_pagamento", "PAGO")]


@pytest.mark.parametrize("kind,model,date_field,settled", FLOWS)
def test_title_keeps_unretained_tax_and_settles_net(env, kind, model, date_field, settled):
    for related in (BancoAgro, ClienteAgro, FornecedorAgro):
        related.__table__.create(db.engine)
    payload = data(count="1", amount="5.000,00")
    payload.update(imposto_INSS="500,00", reter_INSS="1", imposto_IR="23,50")
    payload[date_field] = payload["data_vencimento"]
    client = env[0].client
    assert client.post(f"/agro/financeiro/{kind}/cadastrar", data=payload).status_code == 302

    row = model.query.options(lazyload("*")).one()
    assert row.valor == Decimal("5000.00") and row.status == settled
    assert row.valor_retido == Decimal("500.00") and row.valor_baixa == Decimal("4500.00")
    assert row.impostos["IR"] == {"valor": "23.50", "reter": False}

    # An older form submission can edit the description without clearing the taxes.
    del payload["imposto_INSS"], payload["reter_INSS"], payload["imposto_IR"]
    url = f"/agro/financeiro/{kind}/{row.id}/editar"
    payload["descricao"] = "Descrição corrigida"
    assert client.post(url, data=payload).status_code == 302
    assert row.valor_baixa == Decimal("4500.00")
    assert row.descricao == "Descrição corrigida"

    row.desconto = Decimal("100")
    db.session.commit()
    outdated = {**payload, "versao_lancamento": "2000-01-01T00:00:00", date_field: ""}
    assert client.post(url, data=outdated).status_code == 200
    assert "versao_lancamento" in env[1].call_args.kwargs["errors"]
    assert row.desconto == Decimal("100") and row.status == settled

    payload.update(impostos_presentes="1", imposto_INSS="4.950,00", reter_INSS="1")
    assert client.post(url, data=payload).status_code == 200
    assert "valor" in env[1].call_args.kwargs["errors"]
    assert row.valor_baixa == Decimal("4400.00")

    payload[date_field] = ""
    assert client.post(url, data=payload).status_code == 302
    assert row.valor_liquido == Decimal("50.00")
    assert row.desconto == 0 and row.status == "PENDENTE"


@pytest.mark.parametrize("mode,totals", [("dividir", [1, 1, 0]), ("repetir", [2, 2, 2])])
def test_installments_keep_tax_cents_without_exceeding_their_gross(env, mode, totals):
    payload = data(mode, count="3", amount="0,02")
    payload.update(imposto_PIS="0,01", reter_PIS="1", imposto_ISS="0,01", reter_ISS="1")
    assert env[0].client.post("/agro/financeiro/saidas/cadastrar", data=payload).status_code == 302
    rows = FinanceiroAgroSaida.query.options(lazyload("*")).order_by(FinanceiroAgroSaida.parcela_numero).all()
    assert [int(row.valor_retido * 100) for row in rows] == totals
    assert all(row.valor_liquido == 0 for row in rows)
    for tax in ["PIS", "ISS"]:
        total = sum(Decimal(row.impostos.get(tax, {}).get("valor", "0")) for row in rows)
        assert total == (Decimal("0.01") if mode == "dividir" else Decimal("0.03"))


@pytest.mark.parametrize("kind,model", [("entradas", FinanceiroAgroEntrada), ("saidas", FinanceiroAgroSaida)])
@pytest.mark.parametrize("tax_value,error", [("5.000,01", "impostos"), ("0", "imposto_INSS"), ("", "imposto_INSS"),
                                             ("1e2", "imposto_INSS"), ("-1", "imposto_INSS"),
                                             ("5,001", "imposto_INSS")])
def test_invalid_taxes_redisplay_values_without_saving(env, kind, model, tax_value, error):
    payload = data(count="1", amount="5000,00")
    payload.update(imposto_INSS=tax_value, reter_INSS="1")
    assert env[0].client.post(f"/agro/financeiro/{kind}/cadastrar", data=payload).status_code == 200
    assert db.session.query(model.id).count() == 0
    context = env[1].call_args.kwargs
    assert error in context["errors"]
    assert context["form"]["impostos"]["INSS"] == {"valor": tax_value, "reter": True}


@pytest.mark.parametrize("quantidade", [1, 2, 3, 7, 12, 119, 120])
def test_rateio_preserva_cada_tributo_e_respeita_valor_de_cada_parcela(quantidade):
    from app.modules.agro.finance_tax_form import impostos_por_parcela
    from app.shared.finance_values import total_retido

    for centavos in (1, 5, 11, 97, 12345, 999999999999):
        bruto = Decimal(centavos).scaleb(-2)
        impostos = {
            "INSS": {"valor": str(Decimal(centavos // 2).scaleb(-2)), "reter": True},
            "IR": {"valor": str(Decimal(centavos - centavos // 2).scaleb(-2)), "reter": True},
            "PIS": {"valor": "11.29", "reter": False},
        }
        valores = routes._split_agro_installment_values(bruto, quantidade)
        parcelas = impostos_por_parcela(impostos, quantidade, "dividir")
        assert all(total_retido(tributos) == valor for tributos, valor in zip(parcelas, valores, strict=True))
        for sigla, item in impostos.items():
            assert sum(Decimal(p.get(sigla, {}).get("valor", "0")) for p in parcelas) == Decimal(item["valor"])


@pytest.mark.parametrize("kind,model,date_field,settled", FLOWS)
def test_cadastro_persiste_as_64_combinacoes_de_retencao(env, subtests, kind, model, date_field, settled):
    # Each subset has a distinct retained total in cents, including zero and the full gross.
    cents = dict(PIS=1, COFINS=2, CSLL=4, IR=8, ISS=16, INSS=32)
    assert set(cents) == set(IMPOSTOS)
    client = env[0].client
    for flags in product((False, True), repeat=len(cents)):
        retained = dict(zip(cents, flags, strict=True))
        with subtests.test(retidos=[tax for tax in cents if retained[tax]]):
            payload = data(count="1", amount="0,63")
            payload[date_field] = payload["data_vencimento"]
            expected_taxes = {}
            for tax, value in cents.items():
                payload[f"imposto_{tax}"] = f"0,{value:02}"
                if retained[tax]:
                    payload[f"reter_{tax}"] = "1"
                expected_taxes[tax] = {"valor": f"0.{value:02}", "reter": retained[tax]}

            response = client.post(f"/agro/financeiro/{kind}/cadastrar", data=payload)
            assert response.status_code == 302
            row = model.query.options(lazyload("*")).order_by(model.id.desc()).first()
            total = sum(value for tax, value in cents.items() if retained[tax])
            assert row.impostos == expected_taxes
            assert row.status == settled
            assert row.valor == Decimal("0.63")
            assert row.valor_retido == Decimal(total).scaleb(-2)
            assert row.valor_baixa == row.valor_liquido == Decimal(63 - total).scaleb(-2)
    assert db.session.query(model.id).count() == 64


@pytest.mark.parametrize("kind,model", [("entradas", FinanceiroAgroEntrada), ("saidas", FinanceiroAgroSaida)])
@pytest.mark.parametrize("mode", ["dividir", "repetir"])
def test_alterar_e_limpar_retencoes_de_uma_parcela_preserva_as_demais(env, kind, model, mode):
    for related in (BancoAgro, ClienteAgro, FornecedorAgro):
        related.__table__.create(db.engine)
    client = env[0].client
    payload = data(mode, count="3", amount="100,01")
    payload.update(imposto_INSS="10,01", reter_INSS="1", imposto_ISS="1,01")
    assert client.post(f"/agro/financeiro/{kind}/cadastrar", data=payload).status_code == 302
    query = model.query.options(lazyload("*")).order_by(model.parcela_numero)
    first, middle, last = query.all()
    siblings = [(row.valor, row.impostos, row.valor_liquido) for row in (first, last)]
    edit_url = f"/agro/financeiro/{kind}/{middle.id}/editar"
    assert client.get(edit_url).status_code == 200
    form = env[1].call_args.kwargs["form"]
    original_taxes = dict(middle.impostos)
    assert form["impostos"]["INSS"]["reter"] is True
    assert form["impostos"]["ISS"]["reter"] is False

    edit = data(count="1", amount=form["valor"])
    edit.update(data_vencimento=form["data_vencimento"], impostos_presentes="1",
                imposto_INSS=form["impostos"]["INSS"]["valor"],
                imposto_ISS=form["impostos"]["ISS"]["valor"], reter_ISS="1")
    assert client.post(edit_url, data=edit).status_code == 302
    db.session.expire_all()
    first, middle, last = query.all()
    assert middle.impostos == {
        "INSS": {**original_taxes["INSS"], "reter": False},
        "ISS": {**original_taxes["ISS"], "reter": True},
    }
    assert middle.valor_liquido == middle.valor - Decimal(original_taxes["ISS"]["valor"])
    assert [(row.valor, row.impostos, row.valor_liquido) for row in (first, last)] == siblings

    edit.update(imposto_ISS="", imposto_INSS="")
    del edit["reter_ISS"]
    assert client.post(edit_url, data=edit).status_code == 302
    db.session.expire_all()
    first, middle, last = query.all()
    assert middle.impostos == {} and middle.valor_liquido == middle.valor
    assert [(row.valor, row.impostos, row.valor_liquido) for row in (first, last)] == siblings
