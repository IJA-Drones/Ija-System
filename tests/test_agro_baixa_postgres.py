"""Migração e liquidações simultâneas em schemas descartáveis de PostgreSQL de teste."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
from importlib import import_module
import os
from threading import Barrier
import time
from uuid import uuid4

from alembic.migration import MigrationContext
from alembic.operations import Operations
from flask import Flask
from flask_login import LoginManager
import pytest
import sqlalchemy as sa

from app.extensions import db
from app.models import BancoAgro, EquipeAgro, FinanceiroAgro, FinanceiroAgroCaixaDiario, FinanceiroAgroEntrada, FinanceiroAgroSaida
from tests.test_agro_baixa_integracao import criar_contrato
from tests import test_financeiro_central as central


@pytest.fixture
def schema_postgres():
    target = os.environ.get("IJA_FINANCEIRO_TEST_POSTGRES_URL")
    if not target:
        pytest.skip("Defina IJA_FINANCEIRO_TEST_POSTGRES_URL para testar no PostgreSQL.")
    url = sa.engine.make_url(target)
    assert url.get_backend_name() == "postgresql"
    schema = "fin_baixa_" + uuid4().hex
    admin = sa.create_engine(url)
    try:
        with admin.begin() as conn:
            conn.execute(sa.schema.CreateSchema(schema))
        yield url, {"options": f"-csearch_path={schema} -cstatement_timeout=30000",
                    "application_name": schema, "client_encoding": "UTF8"}
    finally:
        with admin.begin() as conn:
            conn.execute(sa.schema.DropSchema(schema, cascade=True, if_exists=True))
        admin.dispose()


def test_upgrade_downgrade_com_dados_anteriores(schema_postgres):
    url, options = schema_postgres
    migration = import_module("migrations.versions.bf724a1e36cd_retencoes_e_ajustes_de_baixa")
    tabelas = {"financeiro_agro": "valor_total_contrato", "financeiro_agro_entradas": "valor", "financeiro_agro_saidas": "valor"}
    engine = sa.create_engine(url, connect_args=options)
    try:
        with engine.begin() as conn:
            for tabela, campo in tabelas.items():
                conn.exec_driver_sql(f"CREATE TABLE {tabela} (id INTEGER PRIMARY KEY, {campo} NUMERIC(12,2) NOT NULL)")
                conn.exec_driver_sql(f"INSERT INTO {tabela} VALUES (1, 1234.56)")
            with Operations.context(MigrationContext.configure(conn)):
                migration.upgrade()
                for tabela, campo in tabelas.items():
                    row = conn.exec_driver_sql(f"SELECT {campo}, impostos, desconto, juros, multa FROM {tabela}").one()
                    assert tuple(row) == (Decimal("1234.56"), {}, 0, 0, 0)
                    conn.exec_driver_sql(f"INSERT INTO {tabela} (id, {campo}) VALUES (2, 99.99)")
                    assert conn.exec_driver_sql(f"SELECT impostos, desconto, juros, multa FROM {tabela} WHERE id=2").one() == ({}, 0, 0, 0)
                migration.downgrade()
            for tabela, campo in tabelas.items():
                assert [c["name"] for c in sa.inspect(conn).get_columns(tabela)] == ["id", campo]
                assert conn.exec_driver_sql(f"SELECT id, {campo} FROM {tabela} ORDER BY id").all() == [
                    (1, Decimal("1234.56")), (2, Decimal("99.99"))
                ]
    finally:
        engine.dispose()


@pytest.fixture
def app_postgres(schema_postgres):
    url, options = schema_postgres
    app = Flask(__name__, template_folder=str(central.APP_DIR / "templates"), static_folder=str(central.APP_DIR / "static"))
    app.config.update(TESTING=True, SECRET_KEY="test-financeiro-concorrencia", SESSION_PROTECTION=None,
                      SQLALCHEMY_DATABASE_URI=url, SQLALCHEMY_ENGINE_OPTIONS={"connect_args": options})
    db.init_app(app)
    manager = LoginManager(app)
    manager.user_loader(lambda _: central.FinanceUser("financeiro_admin"))
    app.register_blueprint(central.auth_bp)
    app.register_blueprint(central.main_bp)
    with app.app_context():
        engine = db.engine
        try:
            db.create_all()
            banco = BancoAgro(nome="Banco de teste", banco_nome="Banco", saldo_inicial=1000)
            db.session.add_all([banco, FinanceiroAgroCaixaDiario(data_caixa=date.today())])
            db.session.flush()
            comum = dict(banco_agro_id=banco.id, descricao="Teste", categoria="Teste", data_vencimento=date.today(),
                         impostos={"INSS": {"valor": "50.00", "reter": True}})
            entrada = FinanceiroAgroEntrada(cliente_nome="Cliente", valor=500, **comum)
            saida = FinanceiroAgroSaida(favorecido="Fornecedor", valor=250, **comum)
            db.session.add_all([entrada, saida])
            db.session.commit()
            yield app, banco.id, entrada.id, saida.id
        finally:
            db.session.remove()
            engine.dispose()


def postar_baixa(app, url, ajustes):
    client = app.test_client()
    with client.session_transaction() as sessao:
        sessao["_user_id"] = "7"
        sessao["_fresh"] = True
    resposta = client.post(url, data={"data_baixa": date.today().isoformat(), **ajustes})
    assert resposta.status_code == 302
    with client.session_transaction() as sessao:
        return sessao["_flashes"][-1][0]


def baixas_simultaneas(app, schema, tabela, codigo, primeira_url, segunda_url):
    with ThreadPoolExecutor(max_workers=2) as executor:
        # Hold the target until both HTTP requests are actually queued on PostgreSQL row locks.
        with db.engine.begin() as conn:
            conn.execute(sa.text(f"SELECT id FROM {tabela} WHERE id=:codigo FOR NO KEY UPDATE"), {"codigo": codigo})
            a = executor.submit(postar_baixa, app, primeira_url, {"desconto": "10"})
            b = executor.submit(postar_baixa, app, segunda_url, {"juros": "20"})
            fim = time.monotonic() + 12
            while True:
                conn.exec_driver_sql("SELECT pg_stat_clear_snapshot()")
                esperando = conn.execute(sa.text("""
                    SELECT count(*) FROM pg_stat_activity
                    WHERE application_name=:schema AND wait_event_type='Lock' AND pid <> pg_backend_pid()
                """), {"schema": schema}).scalar_one()
                if esperando == 2:
                    break
                for result in (a, b):
                    if result.done():
                        pytest.fail(f"A requisição terminou antes da disputa pela linha: {result.result()}")
                if time.monotonic() >= fim:
                    pytest.fail(f"Somente {esperando} requisições aguardaram a linha bloqueada")
                time.sleep(0.02)
        return [a.result(timeout=15), b.result(timeout=15)]


@pytest.mark.parametrize("origem", ["entrada", "saida", "contrato"])
def test_mesmo_titulo_nao_baixa_duas_vezes(app_postgres, schema_postgres, origem):
    app, banco_id, entrada_id, saida_id = app_postgres
    if origem == "entrada":
        modelo, codigo, liquido = FinanceiroAgroEntrada, entrada_id, 450
        url = f"/agro/financeiro/entradas/{codigo}/receber"
    elif origem == "saida":
        modelo, codigo, liquido = FinanceiroAgroSaida, saida_id, 200
        url = f"/agro/financeiro/saidas/{codigo}/pagar"
    else:
        db.session.add(EquipeAgro(nome="Equipe de teste"))
        db.session.flush()
        contrato = criar_contrato()
        modelo, liquido = FinanceiroAgro, 500
        titulo = modelo(contrato=contrato, cliente_nome="Cliente", data_vencimento=date.today(), banco_agro_id=banco_id,
                        valor_total_contrato=550, valor_recebido=100, status="PARCIAL",
                        impostos={"INSS": {"valor": "50.00", "reter": True}})
        db.session.add(titulo)
        db.session.commit()
        codigo = titulo.id
        url = f"/agro/financeiro/{codigo}/receber"

    respostas = baixas_simultaneas(app, schema_postgres[1]["application_name"], modelo.__tablename__, codigo, url, url)
    db.session.expire_all()
    titulo = db.session.get(modelo, codigo)
    banco = db.session.get(BancoAgro, banco_id)
    assert sorted(respostas) == ["info", "success"]
    assert titulo.status == ("PAGO" if origem == "saida" else "RECEBIDO")
    total = liquido + (-10 if respostas[0] == "success" else 20)
    assert titulo.valor_baixa == total
    if origem == "contrato":
        assert titulo.valor_recebido == total
        assert titulo.saldo_receber == 0
    assert banco.saldo_atual == 1000 + (-total if origem == "saida" else total)
    outros_pendentes = {"entrada": -200, "saida": 450, "contrato": 250}
    assert banco.saldo_previsto == banco.saldo_atual + outros_pendentes[origem]


def test_titulos_diferentes_preservam_saldos_do_mesmo_banco(app_postgres, schema_postgres):
    app, banco_id, entrada_id, saida_id = app_postgres
    entrada = f"/agro/financeiro/entradas/{entrada_id}/receber"
    saida = f"/agro/financeiro/saidas/{saida_id}/pagar"
    respostas = baixas_simultaneas(app, schema_postgres[1]["application_name"], "banco_agro", banco_id, entrada, saida)
    db.session.expire_all()
    recebimento = db.session.get(FinanceiroAgroEntrada, entrada_id)
    pagamento = db.session.get(FinanceiroAgroSaida, saida_id)
    banco = db.session.get(BancoAgro, banco_id)
    assert respostas == ["success", "success"]
    assert (recebimento.status, pagamento.status) == ("RECEBIDO", "PAGO")
    assert (recebimento.valor_baixa, pagamento.valor_baixa) == (440, 220)
    assert banco.saldo_atual == banco.saldo_previsto == 1220


def test_reenvio_simultaneo_de_pagamento_e_recebimento_com_centavos(app_postgres):
    app, banco_id, entrada_id, saida_id = app_postgres
    entrada = f"/agro/financeiro/entradas/{entrada_id}/receber"
    saida = f"/agro/financeiro/saidas/{saida_id}/pagar"
    ajustes = {"desconto": "0,07", "juros": "0,02", "multa": "0,01"}

    largada = Barrier(4)

    def enviar(url):
        largada.wait(timeout=10)
        return postar_baixa(app, url, ajustes)

    with ThreadPoolExecutor(max_workers=4) as executor:
        respostas = list(executor.map(enviar, (entrada, saida, entrada, saida)))

    assert sorted(respostas[::2]) == ["info", "success"]
    assert sorted(respostas[1::2]) == ["info", "success"]
    db.session.expire_all()
    assert db.session.get(FinanceiroAgroEntrada, entrada_id).valor_baixa == Decimal("449.96")
    assert db.session.get(FinanceiroAgroSaida, saida_id).valor_baixa == Decimal("199.96")
    banco = db.session.get(BancoAgro, banco_id)
    assert banco.saldo_atual == banco.saldo_previsto == Decimal("1250.00")


@pytest.mark.parametrize(
    "origem, saldo_inicial, ajuste, saldo_apos_baixa",
    [
        pytest.param("entrada", "9999999549.99", "juros", "9999999999.99", id="limite-superior-atual"),
        pytest.param("saida", "-9999999799.99", "juros", "-9999999999.99", id="limite-inferior-atual"),
        pytest.param("saida", "9999999749.99", "desconto", "9999999549.99", id="limite-superior-previsto"),
    ],
)
def test_limite_do_saldo_bancario_nao_gera_baixa_parcial(app_postgres, origem, saldo_inicial, ajuste, saldo_apos_baixa):
    app, banco_id, entrada_id, saida_id = app_postgres
    banco = db.session.get(BancoAgro, banco_id)
    if origem == "entrada":
        modelo, codigo = FinanceiroAgroEntrada, entrada_id
        url = f"/agro/financeiro/entradas/{codigo}/receber"
    else:
        modelo, codigo = FinanceiroAgroSaida, saida_id
        url = f"/agro/financeiro/saidas/{codigo}/pagar"
    inicial = Decimal(saldo_inicial)
    banco.saldo_inicial = banco.saldo_atual = inicial
    banco.saldo_previsto = inicial + Decimal("250")
    db.session.commit()

    assert postar_baixa(app, url, {ajuste: "0,01"}) == "warning"
    db.session.expire_all()
    titulo = db.session.get(modelo, codigo)
    assert titulo.status not in ("RECEBIDO", "PAGO")
    assert getattr(titulo, ajuste) == 0
    assert banco.saldo_atual == inicial
    assert banco.saldo_previsto == inicial + Decimal("250")

    assert postar_baixa(app, url, {}) == "success"
    db.session.expire_all()
    assert banco.saldo_atual == Decimal(saldo_apos_baixa)
