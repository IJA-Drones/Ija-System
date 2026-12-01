"""Cadastros, baixas, saldos e consultas na mesma base, pelos endpoints do financeiro."""
from datetime import date, timedelta
from decimal import Decimal
from io import BytesIO

import pytest
from openpyxl import load_workbook
from pypdf import PdfReader
from sqlalchemy.orm import lazyload

from app.extensions import db
from app.models import (
    BancoAgro, ContratoAgro, FinanceiroAgro, FinanceiroAgroCaixaDiario,
    FinanceiroAgroEntrada, FinanceiroAgroSaida, FinanceiroEmpresaPerfil, FornecedorAgro, OrcamentoAgro, OrdemServicoAgro, Prefeitura,
)
from app.modules.agro.routes import _agro_finance_items_in_period, _build_agro_conciliacao_item
from app.modules.agro.service import build_agro_caixa_diario_report, build_agro_dre_gerencial_report, build_agro_fluxo_caixa_report
from app.shared.formatters import format_currency_br
from tests import test_financeiro_central as financeiro


@pytest.fixture
def ambiente():
    case = financeiro.FinanceiroCentralTests()
    case.setUp()
    case.login("financeiro_admin")
    case.app.jinja_env.filters["currencybr"] = format_currency_br
    try:
        with case.app.app_context():
            db.create_all()
            banco = BancoAgro(nome="Conta teste", banco_nome="Banco teste", saldo_inicial=100)
            db.session.add_all([banco, FornecedorAgro(nome="Fornecedor"), FinanceiroAgroCaixaDiario(data_caixa=date.today())])
            db.session.commit()
            yield case, banco
    finally:
        case.doCleanups()


def test_exemplos_dos_dois_videos_conferem_no_banco_caixa_e_fluxo(ambiente):
    case, banco = ambiente
    hoje = date.today().isoformat()
    form = dict(data_vencimento=hoje, banco_agro_id=banco.id, status="PENDENTE",
                categoria="Administrativo", subcategoria="Serviços", descricao="Teste")
    saida = dict(form, valor="5.000,00", fornecedor_agro_id="1", tipo_saida="DESPESA",
                 imposto_INSS="500", reter_INSS="1", imposto_IR="200", reter_IR="1", imposto_ISS="50")
    entrada = dict(form, valor="6.000,00", cliente_nome="Cliente teste", imposto_INSS="680", reter_INSS="1")
    for tipo, dados in (("saidas", saida), ("entradas", entrada)):
        response = case.client.post(f"/agro/financeiro/{tipo}/cadastrar", data=dados)
        assert response.status_code == 302
    assert banco.saldo_atual == 100
    caixa = build_agro_caixa_diario_report(case.user)
    assert (caixa["total_entradas"], caixa["total_saidas"]) == (0, 0)
    assert banco.saldo_previsto == 100 + 5320 - 4300
    for url, dados in (("saidas/1/pagar", {"juros": "130"}), ("entradas/1/receber", {"desconto": "500"})):
        response = case.client.post(f"/agro/financeiro/{url}", data=dict(dados, data_baixa=hoje))
        assert response.status_code == 302
    assert FinanceiroAgroEntrada.query.one().valor_baixa == 4820
    assert FinanceiroAgroSaida.query.one().valor_baixa == 4430
    assert banco.saldo_atual == banco.saldo_previsto == 100 + 4820 - 4430

    for lista, esperado in (("contas-pagar", "4.430,00"), ("contas-receber", "4.820,00")):
        html = case.client.get(f"/agro/financeiro/{lista}")
        assert html.status_code == 200 and esperado in html.get_data(as_text=True)
    caixa = build_agro_caixa_diario_report(case.user)
    assert (caixa["total_entradas"], caixa["total_saidas"]) == (4820, 4430)
    fluxo = build_agro_fluxo_caixa_report(case.user)["lancamentos"]
    entrada = next(row for row in fluxo if row["origem"] == "ENTRADA_MANUAL")
    saida = next(row for row in fluxo if row["origem"] == "SAIDA_MANUAL")
    assert (entrada["entrada_prevista"], entrada["entrada_realizada"]) == (5320, 4820)
    assert (saida["saida_prevista"], saida["saida_realizada"]) == (4300, 4430)


    exportacao = case.client.get("/agro/financeiro/relatorio-geral/excel")
    assert exportacao.status_code == 200
    planilha = load_workbook(BytesIO(exportacao.data), read_only=True, data_only=True)
    try:
        linhas = planilha["Lancamentos"].iter_rows(min_row=4, values_only=True)
        cabecalho = next(linhas)
        movimentos = {linha[0]: dict(zip(cabecalho, linha)) for linha in linhas}
        assert movimentos["ENTRADA"]["Entrada recebida"] == 4820
        assert movimentos["SAIDA"]["Saida paga"] == 4430
        assert movimentos["ENTRADA"]["Entrada pendente"] == movimentos["SAIDA"]["Saida pendente"] == 0
    finally:
        planilha.close()
    pdf = case.client.get("/agro/financeiro/relatorio-geral/pdf")
    assert pdf.status_code == 200
    texto = " ".join(pagina.extract_text() for pagina in PdfReader(BytesIO(pdf.data)).pages)
    assert "4.820,00" in texto and "4.430,00" in texto


def criar_contrato():
    endereco = dict(cep="01001-000", logradouro="Rua", numero="1", bairro="Centro", cidade="São Paulo", uf="SP")
    orcamento = OrcamentoAgro(cliente_nome="Cliente", nome_fazenda="Fazenda", **endereco)
    contrato = ContratoAgro(orcamento=orcamento, contratante_nome="Cliente", contratante_documento="123",
                            propriedade_nome="Fazenda", descricao_servico="Serviço", valor_total=6000,
                            **{f"{prefixo}_{campo}": v for prefixo in ("contratante", "propriedade") for campo, v in endereco.items()})
    os = OrdemServicoAgro(contrato=contrato, orcamento=orcamento, equipe_agro_id=1, status="CONCLUIDA",
                          identificador_os="OS-01", cliente_nome="Cliente", propriedade_nome="Fazenda",
                          data_aplicacao=date.today())
    db.session.add(os)
    db.session.commit()
    return contrato


@pytest.mark.parametrize("desconto,juros,multa,recebido_final", [
    ("500", "", "", 4820), ("", "700", "80", 6100), ("4320", "", "", 1000),
])
def test_contrato_parcial_quitado_com_ajustes(ambiente, desconto, juros, multa, recebido_final):
    case, banco = ambiente
    contrato = criar_contrato()
    hoje = date.today().isoformat()
    form = dict(contrato_agro_id=str(contrato.id), banco_agro_id=str(banco.id), cliente_nome="Cliente",
                status="PENDENTE", data_vencimento=hoje, valor_total_contrato="6000", valor_recebido="1000",
                data_recebimento=hoje, imposto_INSS="680", reter_INSS="1", imposto_PIS="10")
    assert case.client.post("/agro/financeiro/cadastrar", data=form).status_code == 302
    titulo = FinanceiroAgro.query.options(lazyload("*")).one()
    assert titulo.status == "PARCIAL" and titulo.saldo_receber == 4320
    url = f"/agro/financeiro/{titulo.id}/receber"
    assert "4.320,00" in case.client.get(url).get_data(as_text=True)
    assert case.client.post(url, data=dict(data_baixa=hoje, desconto=desconto, juros=juros, multa=multa)).status_code == 302
    assert titulo.status == "RECEBIDO" and titulo.saldo_receber == 0
    assert titulo.valor_total_contrato == 6000 and titulo.valor_recebido == recebido_final
    assert banco.saldo_atual == 100 + recebido_final
    assert case.client.post(url, data={"juros": "900"}).status_code == 302
    assert banco.saldo_atual == 100 + recebido_final
    atualizacao = dict(form, imposto_INSS="680", reter_INSS="1", valor_recebido=str(recebido_final),
                       status="RECEBIDO", desconto=desconto, juros=juros, multa=multa)
    assert case.client.post(f"/agro/financeiro/{titulo.id}/editar", data=atualizacao).status_code == 302
    consulta = case.client.get(url)
    assert consulta.status_code == 200
    assert format_currency_br(recebido_final) in consulta.get_data(as_text=True)
    assert "Confirmar recebimento" not in consulta.get_data(as_text=True)
    with case.app.test_request_context():
        item = _build_agro_conciliacao_item(titulo)
        assert item["display_status"] == "RECEBIDO"
        assert item["valor_realizado"] == recebido_final and item["valor_pendente"] == 0


def test_quitacao_nao_move_recebimento_parcial_para_outro_dia(ambiente):
    case, banco = ambiente
    hoje = date.today()
    anterior = hoje - timedelta(days=1)
    contrato = criar_contrato()
    titulo = FinanceiroAgro(contrato=contrato, banco_agro=banco, cliente_nome="Cliente",
                            status="PARCIAL", data_vencimento=hoje, data_recebimento=anterior,
                            valor_total_contrato=1000, valor_recebido=300)
    db.session.add(titulo)
    db.session.commit()
    edit = dict(contrato_agro_id=str(contrato.id), banco_agro_id=str(banco.id), cliente_nome="Cliente",
                status="PARCIAL", data_vencimento=hoje.isoformat(), valor_total_contrato="1000",
                valor_recebido="400", data_recebimento=(anterior - timedelta(days=1)).isoformat())
    resposta = case.client.post(f"/agro/financeiro/{titulo.id}/editar", data=edit)
    assert resposta.status_code == 200 and "Um novo recebimento" in resposta.get_data(as_text=True)
    assert titulo.valor_recebido == 300 and titulo.data_recebimento == anterior
    url = f"/agro/financeiro/{titulo.id}/receber"
    resposta = case.client.post(url, data=dict(data_baixa=hoje.isoformat(), desconto="100"))
    assert resposta.status_code == 302
    assert titulo.valor_recebido == 900 and titulo.saldo_receber == 0
    assert build_agro_caixa_diario_report(case.user, anterior)["total_entradas"] == 300
    assert build_agro_caixa_diario_report(case.user, hoje)["total_entradas"] == 600
    valores = {}
    for ano in {anterior.year, hoje.year}:
        for item in build_agro_fluxo_caixa_report(case.user, ano)["lancamentos"]:
            if item["data_realizada"]:
                valores[item["data_realizada"]] = item["entrada_realizada"]
    assert valores == {anterior: Decimal("300"), hoje: Decimal("600")}


def test_revisar_banco_do_contrato_antes_de_receber(ambiente):
    case, banco = ambiente
    novo = BancoAgro(nome="Banco revisado", banco_nome="Outro banco", saldo_inicial=0)
    titulo = FinanceiroAgro(contrato=criar_contrato(), cliente_nome="Cliente", banco_agro=banco,
                            valor_total_contrato=400, status="PENDENTE", data_vencimento=date.today())
    db.session.add_all([titulo, novo])
    db.session.commit()
    url = f"/agro/financeiro/{titulo.id}/receber"
    versao = titulo.atualizado_em.isoformat()
    assert f'name="versao_lancamento" value="{versao}"' in case.client.get(url).get_data(as_text=True)
    titulo.banco_agro = novo
    db.session.commit()
    dados = dict(data_baixa=date.today().isoformat(), saldo_conferido="400.00", versao_lancamento=versao)
    resposta = case.client.post(url, data=dados)
    assert resposta.status_code == 200 and "Confira o banco" in resposta.get_data(as_text=True)
    assert titulo.status == "PENDENTE" and novo.saldo_atual == 0
    dados["versao_lancamento"] = titulo.atualizado_em.isoformat()
    assert case.client.post(url, data=dados).status_code == 302
    assert titulo.status == "RECEBIDO" and novo.saldo_atual == 400


def test_recebimentos_no_periodo_da_conciliacao_contas_e_relatorio(ambiente):
    from flask import template_rendered

    case, banco = ambiente
    titulo = FinanceiroAgro(contrato=criar_contrato(), banco_agro=banco, cliente_nome="Contrato em parcelas",
                            status="RECEBIDO", data_vencimento=date(2026, 11, 15), data_recebimento=date(2026, 11, 20),
                            valor_total_contrato=400, valor_recebido=400,
                            recebimentos_anteriores={"2026-10-15": "40.00", "2026-10-21": "60.00"})
    db.session.add(titulo)
    db.session.commit()

    def consulta(path, params):
        captured = {}
        def capture(sender, template, context, **kwargs):
            captured.update(context)
        with template_rendered.connected_to(capture, case.app):
            response = case.client.get(path, query_string=params)
        assert response.status_code == 200
        return captured

    paths = ["/agro/bancos/conciliacao", "/agro/financeiro/contas-receber", "/agro/financeiro/relatorio-geral"]
    for path in paths:
        for params, recebido, previsto, data in (
            ({"ano": 2026, "mes": 10}, 100, 0, date(2026, 10, 21)),
            ({"ano": 2026, "mes": 11}, 300, 400, date(2026, 11, 20)),
            ({"ano": 2026}, 400, 400, date(2026, 11, 20)),
            ({}, 400, 400, date(2026, 11, 20)),
        ):
            context = consulta(path, params)
            resumo = context["resumo"]
            item, = context["lancamentos"]
            assert (item["valor"], item["valor_realizado"], item["valor_recebido"]) == (recebido,) * 3
            assert (item["valor_previsto"], item["realizado_em"]) == (previsto, data)
            assert resumo["total_itens"] == 1
            if path.endswith("/conciliacao"):
                assert resumo["entradas_realizadas"] == recebido
            elif path.endswith("/contas-receber"):
                assert resumo["total_realizado"] == recebido
            else:
                assert resumo["entradas"]["total_realizado"] == recebido

    relatorio = paths[-1]
    params = {"ano": 2026, "mes": 10, "data_inicio": "2026-10-20", "data_fim": "2026-11-20"}
    item, = consulta(relatorio, params)["lancamentos"]
    assert item["valor_realizado"] == 60
    params["data_inicio"] = "2026-11-01"
    assert consulta(relatorio, params)["lancamentos"] == []

    titulo.status = "PARCIAL"
    titulo.valor_total_contrato = 500
    db.session.commit()
    outubro = consulta(paths[1], {"mes": 10, "situacao": "PENDENTE"})
    novembro = consulta(paths[1], {"mes": 11, "situacao": "PENDENTE"})
    assert outubro["resumo"]["total_realizado"] == 100 and outubro["resumo"]["total_pendente"] == 0
    assert novembro["resumo"]["total_realizado"] == 300 and novembro["resumo"]["total_pendente"] == 100

@pytest.mark.parametrize("origem", ["saidas", "entradas"])
def test_ija_nao_liquida_titulo_de_outra_empresa(ambiente, origem):
    case, banco = ambiente
    prefeitura = Prefeitura(nome="Empresa de teste", slug="empreendimento")
    db.session.add(prefeitura)
    db.session.flush()
    db.session.add(FinanceiroEmpresaPerfil(empresa_slug="empreendimento", nome="Empresa de teste", prefeitura_id=prefeitura.id, cadastrada=True))
    entrada = origem == "entradas"
    titulo = FinanceiroAgroEntrada(cliente_nome="Cliente") if entrada else FinanceiroAgroSaida(favorecido="Fornecedor")
    titulo.prefeitura_id = prefeitura.id
    titulo.categoria = "Serviços"
    titulo.descricao = "Outra empresa"
    titulo.valor = Decimal("30")
    titulo.data_vencimento = date.today()
    db.session.add(titulo)
    db.session.commit()
    acao = "receber" if entrada else "pagar"
    url = f"/agro/financeiro/{origem}/{titulo.id}/{acao}"
    assert case.client.get(url).status_code == 404
    assert case.client.post(url, data={"data_baixa": date.today().isoformat()}).status_code == 404
    assert case.client.get(url + "?empresa=empreendimento").status_code == 200
    assert titulo.status == "PENDENTE" and banco.saldo_atual == 0

@pytest.mark.parametrize("modelo", [FinanceiroAgroEntrada, FinanceiroAgroSaida])
def test_baixa_manual_so_entra_no_realizado_do_mes_da_movimentacao(ambiente, modelo):
    case, banco = ambiente
    entrada = modelo is FinanceiroAgroEntrada
    titulo = modelo(banco_agro=banco, data_vencimento=date(2026, 10, 23), valor=Decimal("100"),
                    categoria="Serviços", descricao="Conta", desconto=Decimal("10"))
    titulo.status = "RECEBIDO" if entrada else "PAGO"
    if entrada:
        titulo.cliente_nome = "Cliente"
        titulo.data_recebimento = date(2026, 11, 2)
    else:
        titulo.data_pagamento = date(2026, 11, 2)
    db.session.add(titulo)
    db.session.commit()
    with case.app.test_request_context():
        item = _build_agro_conciliacao_item(titulo)
        outubro, = _agro_finance_items_in_period([item], mes=10, ano=2026)
        novembro, = _agro_finance_items_in_period([item], mes=11, ano=2026)
        assert (outubro["valor_previsto"], outubro["valor_realizado"]) == (100, 0)
        assert (novembro["valor_previsto"], novembro["valor_realizado"]) == (0, 90)


@pytest.mark.parametrize("origem,acao,modelo,sinal", [
    ("entradas", "receber", FinanceiroAgroEntrada, 1),
    ("saidas", "pagar", FinanceiroAgroSaida, -1),
])
@pytest.mark.parametrize("bruto,retido,desconto,juros,multa,efetivo", [
    ("100.01", "10.10", "0.99", "0.11", "0.03", "89.06"),
    ("12.35", "12.35", "0.01", "0.02", "0.01", "0.02"),
    ("20.00", "3.00", "17.03", "0.02", "0.01", "0.00"),
    ("20.00", "3.00", "17.02", "0.02", "0.01", "0.01"),
], ids=["tres-ajustes", "retencao-integral", "liquidacao-sem-dinheiro", "um-centavo"])
def test_tres_ajustes_conferem_no_titulo_banco_caixa_e_dre(
    ambiente, origem, acao, modelo, sinal, bruto, retido, desconto, juros, multa, efetivo,
):
    case, banco = ambiente
    hoje = date.today()
    entrada = modelo is FinanceiroAgroEntrada
    form = dict(valor=bruto, imposto_IR=retido, reter_IR="1", imposto_PIS="0.01",
                status="PENDENTE", banco_agro_id=banco.id, data_vencimento=hoje.isoformat(),
                categoria="Serviços", subcategoria="Teste", descricao="Baixa com centavos")
    form.update({"cliente_nome": "Cliente"} if entrada else {"fornecedor_agro_id": 1, "tipo_saida": "DESPESA"})
    base = f"/agro/financeiro/{origem}"
    assert case.client.post(f"{base}/cadastrar", data=form).status_code == 302
    titulo = modelo.query.one()
    liquido = Decimal(bruto) - Decimal(retido)
    valor = Decimal(efetivo)
    assert banco.saldo_atual == 100 and banco.saldo_previsto == 100 + sinal * liquido

    url = f"{base}/{titulo.id}/{acao}"
    baixa = dict(data_baixa=hoje.isoformat(), saldo_conferido=f"{liquido:.2f}",
                 desconto=desconto, juros=juros, multa=multa)
    desconto_invalido = liquido + Decimal(juros) + Decimal(multa) + Decimal("0.01")
    invalida = case.client.post(url, data={**baixa, "desconto": str(desconto_invalido)})
    assert invalida.status_code == 200 and "O desconto supera" in invalida.get_data(as_text=True)
    assert titulo.status == "PENDENTE" and banco.saldo_atual == 100
    assert not build_agro_caixa_diario_report(case.user, hoje)["movimentos"]

    assert case.client.post(url, data=baixa).status_code == 302
    assert case.client.post(url, data={**baixa, "juros": "100"}).status_code == 302
    db.session.expire_all()
    assert titulo.status == ("RECEBIDO" if entrada else "PAGO")
    assert (titulo.valor, titulo.valor_retido, titulo.valor_liquido) == (Decimal(bruto), Decimal(retido), liquido)
    assert (titulo.desconto, titulo.juros, titulo.multa) == tuple(map(Decimal, (desconto, juros, multa)))
    assert titulo.valor_baixa == valor
    assert banco.saldo_atual == banco.saldo_previsto == 100 + sinal * valor
    consulta = case.client.get(url)
    assert consulta.status_code == 200 and format_currency_br(valor) in consulta.get_data(as_text=True)

    total_entradas, total_saidas = (valor, Decimal(0)) if entrada else (Decimal(0), valor)
    caixa = build_agro_caixa_diario_report(case.user, hoje)
    movimento, = caixa["movimentos"]
    assert (movimento["entrada"], movimento["saida"]) == (total_entradas, total_saidas)
    assert (caixa["total_entradas"], caixa["total_saidas"]) == (total_entradas, total_saidas)
    dre = build_agro_dre_gerencial_report(case.user, hoje.year)
    assert (dre["faturamento_total"], dre["despesas_total"]) == (total_entradas, -total_saidas)
    assert dre["resultado_total"] == sinal * valor
    assert dre["saldo_total"] == banco.saldo_atual


@pytest.mark.parametrize("entrada", [False, True], ids=["pagar", "receber"])
def test_reabrir_mudar_de_banco_e_baixar_novamente(ambiente, entrada):
    case, banco = ambiente
    novo = BancoAgro(nome="Conta alternativa", banco_nome="Banco alternativo", saldo_inicial=10)
    db.session.add(novo)
    db.session.commit()
    hoje = date.today().isoformat()
    origem, acao, modelo, sinal = (
        ("entradas", "receber", FinanceiroAgroEntrada, 1) if entrada
        else ("saidas", "pagar", FinanceiroAgroSaida, -1)
    )
    form = dict(valor="80,00", imposto_INSS="8,00", reter_INSS="1", data_vencimento=hoje,
                banco_agro_id=banco.id, status="PENDENTE", categoria="Serviços",
                subcategoria="Teste", descricao="Conferir reabertura")
    form.update({"cliente_nome": "Cliente"} if entrada else {"fornecedor_agro_id": 1, "tipo_saida": "DESPESA"})
    base = f"/agro/financeiro/{origem}"
    assert case.client.post(f"{base}/cadastrar", data=form).status_code == 302
    titulo = modelo.query.one()
    url = f"{base}/{titulo.id}/{acao}"
    assert case.client.post(url, data={"data_baixa": hoje, "desconto": "5", "juros": "2", "multa": "1"}).status_code == 302
    assert banco.saldo_atual == 100 + sinal * 70

    form["banco_agro_id"] = novo.id
    assert case.client.post(f"{base}/{titulo.id}/editar", data=form).status_code == 302
    assert titulo.status == "PENDENTE" and titulo.valor_retido == 8
    assert (titulo.desconto, titulo.juros, titulo.multa) == (0, 0, 0)
    assert (banco.saldo_atual, banco.saldo_previsto) == (100, 100)
    assert (novo.saldo_atual, novo.saldo_previsto) == (10, 10 + sinal * 72)
    assert not build_agro_caixa_diario_report(case.user)["movimentos"]

    assert case.client.post(url, data={"data_baixa": hoje, "multa": "0,01"}).status_code == 302
    assert titulo.valor_baixa == Decimal("72.01")
    assert novo.saldo_atual == novo.saldo_previsto == 10 + sinal * Decimal("72.01")
    movimento, = build_agro_caixa_diario_report(case.user)["movimentos"]
    assert movimento["entrada" if entrada else "saida"] == Decimal("72.01")
