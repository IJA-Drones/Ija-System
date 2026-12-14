"""Finance hub permissions and navigation, without a DB connection."""

import unittest
import re
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from flask import Flask, Response, render_template_string
from flask_login import LoginManager, UserMixin, login_user

from app.extensions import db
from app.models import (
    BancoAgro, Prefeitura, FinanceiroAgroCaixaDiario, FinanceiroAgroSaida, FinanceiroEmpresaPerfil,
    ClienteAgro, ContratoAgro, FornecedorAgro, OrcamentoAgro,
)
from app.modules.auth.routes import bp as auth_bp
from app.modules.auth.service import get_authenticated_redirect_endpoint
from app.modules.financeiro.service import build_financeiro_empresas
from app.modules.agro.service import can_access_agro_panel, can_edit_agro_finance_panel, can_manage_agro_finance_settings
from app.shared.financeiro_navigation import is_financeiro_legacy_endpoint, is_financeiro_settings_endpoint
from app.shared.csrf_security import register_csrf_security
from app.routes import bp as main_bp


APP_DIR = Path(__file__).resolve().parents[1] / "app"


class FinanceUser(UserMixin):
    id = 7
    nome_uvis = "Equipe Financeiro"
    regiao = None
    prefeitura_id = None
    trabalha_oceano_azul = True

    def __init__(self, role="financeiro", trabalha_agro=True):
        self.tipo_usuario = role
        self.trabalha_agro = trabalha_agro


class FinanceiroCentralTests(unittest.TestCase):
    def test_financial_legacy_urls_keep_azul_for_pages_and_chat(self):
        from app.modules.chatbot import persona
        rules = [r for r in self.app.url_map.iter_rules()
                 if is_financeiro_legacy_endpoint(r.endpoint) and 'GET' in r.methods]
        self.assertGreater(len(rules), 10)
        for rule in rules:
            path = re.sub(r"<[^>]+>", "1", rule.rule)
            for role in ('dev', 'financeiro_admin', 'financeiro'):
                user = FinanceUser(role)
                with self.subTest(path=path, role=role):
                    with self.app.test_request_context(path):
                        self.assertEqual(persona.context(user)['azul_agent_id'], 'azul')
                    with self.app.test_request_context('/api/azul/ajuda', method='POST'):
                        self.assertFalse(persona.is_agro(user, path))
        with self.app.test_request_context('/agro/admin'):
            self.assertTrue(persona.is_agro(FinanceUser('dev')))

    def test_financial_layout_wins_over_stale_agro_identity(self):
        self.login('financeiro_admin')
        with self.app.test_request_context('/agro/financeiro/configuracoes'):
            login_user(self.user)
            html = render_template_string(
                "{% extends 'base.html' %}", azul_is_agro=True)
        self.assertIn('class="financeiro-mode"', html)
        self.assertNotIn('class="agro-mode"', html)

    def setUp(self):
        self.user = FinanceUser()
        self.app = Flask(__name__, template_folder=str(APP_DIR / "templates"), static_folder=str(APP_DIR / "static"))
        self.app.config.update(TESTING=True, SECRET_KEY="isolated-finance-hub-test-secret-1234567890", SESSION_PROTECTION=None)
        self.app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///:memory:"
        db.init_app(self.app)
        with self.app.app_context():
            Prefeitura.__table__.create(db.engine)
            FinanceiroEmpresaPerfil.__table__.create(db.engine)
        manager = LoginManager(self.app)
        manager.login_view = "auth.login"
        manager.user_loader(lambda user_id: self.user if user_id == "7" else None)
        self.app.register_blueprint(auth_bp)
        self.app.register_blueprint(main_bp)
        self.client = self.app.test_client()
        self.logo_files = {}
        def upload(storage, path):
            marker = "skybox://" + path
            self.logo_files[marker] = storage.stream.read()
            return marker
        def stream(path, *args, **kwargs):
            return Response(self.logo_files[path], mimetype="image/png")
        def delete(path):
            self.logo_files.pop(path, None)
        for target, handler in (("app.modules.financeiro.logos.upload_file_to_skybox", upload),
                                ("app.modules.financeiro.routes.stream_skybox_file", stream),
                                ("app.modules.financeiro.logos.delete_skybox_file", delete)):
            patcher = patch(target, side_effect=handler)
            patcher.start()
            self.addCleanup(patcher.stop)

    def login(self, role="financeiro", trabalha_agro=True):
        self.user = FinanceUser(role, trabalha_agro)
        with self.client.session_transaction() as stored:
            stored["_user_id"] = "7"
            stored["_fresh"] = True

    def test_caixa_can_reopen_repeatedly_on_any_date_preserving_balance(self):
        def reraise(error):
            raise error
        self.app.register_error_handler(Exception, reraise)
        self.login("financeiro_admin")
        with self.app.app_context():
            Prefeitura.__table__.create(db.engine, checkfirst=True)
            FinanceiroAgroCaixaDiario.__table__.create(db.engine)
            for day in (date(2020, 1, 2), date.today(), date(2030, 1, 2)):
                caixa = FinanceiroAgroCaixaDiario(
                    data_caixa=day, status="FECHADO", saldo_abertura=Decimal("100"),
                    saldo_anterior=Decimal("90"), saldo_fechamento=Decimal("125"),
                    fechado_em=datetime.now(), fechado_por_nome="Operador",
                )
                db.session.add(caixa)
                db.session.commit()
                report = {
                    "caixa": caixa, "dia_anterior_pendente": True,
                    "saldo_sugerido_abertura": Decimal("999"),
                    "possui_fechamento_anterior": True,
                    "saldo_anterior": Decimal("999"),
                    "total_entradas": Decimal("40"), "total_saidas": Decimal("15"),
                    "saldo_fechamento_calculado": Decimal("125"),
                }
                with patch("app.modules.agro.routes.build_agro_caixa_diario_report", return_value=report):
                    for cycle in range(3):
                        with self.subTest(day=day, cycle=cycle):
                            response = self.client.post("/agro/caixa/abrir", data={
                                "data_caixa": day.isoformat(), "saldo_abertura": "999,00",
                            })
                            self.assertEqual(response.status_code, 302, response.get_data(as_text=True))
                            self.assertEqual(caixa.status, "ABERTO")
                            self.assertEqual(caixa.saldo_abertura, Decimal("100"))
                            self.assertEqual(caixa.saldo_fechamento, Decimal("125"))
                            self.assertIsNone(caixa.fechado_em)
                            self.assertIsNone(caixa.fechado_por_nome)
                            opened_at = caixa.aberto_em
                            self.client.post("/agro/caixa/abrir", data={"data_caixa": day.isoformat()})
                            self.assertEqual(caixa.aberto_em, opened_at)
                            response = self.client.post("/agro/caixa/fechar", data={"data_caixa": day.isoformat()})
                            self.assertEqual(response.status_code, 302, response.get_data(as_text=True))
                            self.assertEqual(caixa.status, "FECHADO")
                            self.assertEqual(caixa.saldo_fechamento, Decimal("125"))
                self.assertEqual(FinanceiroAgroCaixaDiario.query.filter_by(data_caixa=day).count(), 1)

    def test_anonymous_users_must_log_in(self):
        for path in ("/financeiro", "/financeiro/empresas/ija"):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 302)
                self.assertIn("/login", response.location)
                self.assertEqual(response.headers["Cache-Control"], "private, no-store")

    def test_finance_and_dev_roles_can_open_hub(self):
        for role in ("financeiro_admin", "financeiro", "dev"):
            with self.subTest(role=role):
                self.login(role)
                response = self.client.get("/financeiro")
                self.assertEqual(response.status_code, 200)
                self.assertIn("Suas empresas", response.get_data(as_text=True))
                self.assertEqual(response.headers["Cache-Control"], "private, no-store")

    def test_other_roles_are_denied_before_building_companies(self):
        with patch("app.modules.financeiro.routes.build_financeiro_empresas") as companies:
            for role in ("admin", "diretor", "piloto", "piloto_agro", "operario", "prefeitura_admin", "regional", "uvis"):
                self.login(role)
                for path in ("/financeiro", "/financeiro/empresas/ija"):
                    with self.subTest(role=role, path=path):
                        self.assertEqual(self.client.get(path).status_code, 403)
            companies.assert_not_called()

    def test_hub_initially_uses_one_company_with_marked_demo_cnpj(self):
        self.login()
        html = self.client.get("/financeiro").get_data(as_text=True)
        self.assertIn("11.111.111/0001-11", html)
        self.assertNotIn("22.222.222/0001-22", html)
        self.assertNotIn("Empresa Demonstrativa Ltda.", html)
        self.assertEqual(html.count("CNPJ fictício para demonstração"), 1)
        self.assertIn('href="/financeiro/empresas/ija"', html)
        self.assertNotIn('href="/financeiro/empresas/oa"', html)
        self.assertNotIn("Disponível em breve", html)

    def test_hub_and_company_do_not_change_selected_company_in_session(self):
        self.login()
        with self.client.session_transaction() as stored:
            original = dict(stored)
        self.assertEqual(self.client.get("/financeiro/empresas/ija").status_code, 200)
        self.assertEqual(self.client.get("/financeiro").status_code, 200)
        with self.client.session_transaction() as stored:
            # Initializing the assistant may add its conversation identifier;
            # financial company selection and the rest of the session stay intact.
            self.assertEqual({k: v for k, v in stored.items() if k != 'azul_chat_id'}, original)

    def test_company_registration_is_available_to_managers(self):
        for role in ("financeiro_admin", "dev"):
            with self.subTest(role=role):
                self.login(role)
                html = self.client.get("/financeiro").get_data(as_text=True)
                self.assertIn('href="/financeiro/empresas/cadastrar"', html)
                self.assertIn("Cadastrar empresa", html)
                self.assertNotIn('id="finance-register-status"', html)
                forms = re.findall(r'<form\b[^>]*>', html)
                self.assertTrue(all('data-azul-compose' in form for form in forms))

    def test_company_registration_preview_is_reserved_for_finance_admin_and_dev(self):
        for role in ("financeiro", "diretor"):
            with self.subTest(role=role):
                self.login(role)
                html = self.client.get("/financeiro").get_data(as_text=True)
                self.assertNotIn("Cadastrar empresa", html)

    def test_hub_and_workspace_support_multiple_company_entries(self):
        self.login()
        with self.app.app_context():
            companies = build_financeiro_empresas(self.user)
        companies.append({
            **companies[0], "slug": "empresa-teste", "nome": "Empresa de teste",
            "sigla": "ET", "razao_social": "Empresa de teste",
            "cnpj": "22222222000122", "cnpj_formatado": "22.222.222/0001-22",
        })
        with patch("app.modules.financeiro.routes.build_financeiro_empresas", return_value=companies):
            html = self.client.get("/financeiro").get_data(as_text=True)
            self.assertIn("2 empresas disponíveis", html)
            self.assertIn('href="/financeiro/empresas/empresa-teste"', html)
            response = self.client.get("/financeiro/empresas/empresa-teste")
            self.assertEqual(response.status_code, 200)
            self.assertIn("Empresa de teste", response.get_data(as_text=True))
            self.assertNotIn('href="/agro/financeiro/contas"', response.get_data(as_text=True))

    def test_finance_company_does_not_require_operational_agro_work_flag(self):
        for role in ("financeiro_admin", "financeiro"):
            with self.subTest(role=role):
                self.login(role, trabalha_agro=False)
                html = self.client.get("/financeiro").get_data(as_text=True)
                self.assertIn('href="/financeiro/empresas/ija"', html)
                self.assertNotIn('data-admin-context="agro"', html)
                self.assertIn('data-admin-context="financeiro"', html)
                self.assertEqual(self.client.get("/financeiro/empresas/ija").status_code, 200)
                self.assertFalse(can_access_agro_panel(self.user))

    def test_dev_can_validate_company_without_operational_agro_work_flag(self):
        self.login("dev", trabalha_agro=False)
        self.assertFalse(can_access_agro_panel(self.user))
        self.assertEqual(get_authenticated_redirect_endpoint(self.user), "main.dev_dashboard")
        self.assertEqual(self.client.get("/login").location, "/dev")
        html = self.client.get("/financeiro").get_data(as_text=True)
        self.assertIn('href="/financeiro/empresas/ija"', html)
        response = self.client.get("/financeiro/empresas/ija")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn('href="/financeiro/empresas/ija/configuracoes"', html)
        self.assertIn('href="/financeiro/categorias"', html)
        # The finance exception does not grant operational Agro access.
        self.assertEqual(self.client.get("/agro/admin").status_code, 403)

    def test_company_workspace_contains_financial_tabs_and_no_operational_menus(self):
        self.login("financeiro_admin")
        response = self.client.get("/financeiro/empresas/ija")
        html = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn("Funcionalidades financeiras", html)
        self.assertIn("Trocar empresa", html)
        self.assertIn("Central Financeiro</span>", html)
        self.assertNotIn('class="navbar-logo', html)
        sidebar = html.split('id="appSidebar"', 1)[1].split('id="appContent"', 1)[0]
        self.assertIn("Empresas", sidebar)
        self.assertIn("Visão geral", sidebar)
        for finance_menu in ("Clientes", "Comercial", "Contas", "Recebíveis", "Contas a Pagar", "Caixa Diário", "Bancos", "Configurações", "Categorias"):
            self.assertIn(finance_menu, sidebar)
        for path in ("/financeiro/painel", "/financeiro/contas", "/financeiro/caixa", "/financeiro/bancos"):
            self.assertIn(f'href="{path}"', sidebar)
        self.assertNotIn('href="/agro/', sidebar)
        for old_menu in ("Notificações", "Ordens de Servico", "Mapas", "Backups"):
            self.assertNotIn(old_menu, sidebar)
        self.assertEqual(response.headers["Cache-Control"], "private, no-store")
        self.assertNotIn("https://maps.googleapis.com/maps/api/js?", html)

    def test_existing_hubs_keep_operational_menus_and_maps_script(self):
        self.user = FinanceUser("diretor")
        with patch("app.core.templating.db.session") as stored:
            stored.query.side_effect = RuntimeError("No database in template regression test")
            for path, expected_menu in (("/admin", "Mapas"), ("/agro/admin", "Comercial")):
                with self.subTest(path=path), self.app.test_request_context(path):
                    login_user(self.user)
                    html = render_template_string('{% extends "base.html" %}{% block content %}Teste{% endblock %}')
                    sidebar = html.split('id="appSidebar"', 1)[1].split('id="appContent"', 1)[0]
                    self.assertIn(expected_menu, sidebar)
                    self.assertNotIn("Central Financeiro", sidebar)
                    self.assertNotIn("menuFinanceiroAgro", sidebar)
                    self.assertNotIn('href="/agro/financeiro', sidebar)
                    self.assertIn("https://maps.googleapis.com/maps/api/js?", html)
                    self.assertIn('class="navbar-logo', html)

    def test_future_and_unknown_companies_cannot_be_opened_directly(self):
        self.login()
        for slug in ("oa", "outra", "IJA"):
            with self.subTest(slug=slug):
                self.assertEqual(self.client.get(f"/financeiro/empresas/{slug}").status_code, 404)

    def test_company_identity_is_escaped(self):
        self.login()
        with self.app.app_context():
            companies = build_financeiro_empresas(self.user)
        companies[0]["razao_social"] = '<script>alert("teste")</script>'
        with patch("app.modules.financeiro.routes.build_financeiro_empresas", return_value=companies):
            for path in ("/financeiro", "/financeiro/empresas/ija"):
                with self.subTest(path=path):
                    html = self.client.get(path).get_data(as_text=True)
                    self.assertNotIn('<script>alert("teste")</script>', html)
                    self.assertIn("&lt;script&gt;", html)

    def test_finance_login_and_root_land_on_hub(self):
        for role in ("financeiro_admin", "financeiro"):
            for work_flag in (True, False):
                with self.subTest(role=role, trabalha_agro=work_flag):
                    self.login(role, work_flag)
                    self.assertEqual(get_authenticated_redirect_endpoint(self.user), "main.financeiro_central")
                    self.assertEqual(self.client.get("/").location, "/financeiro")
                    self.assertEqual(self.client.get("/login").location, "/financeiro")

    def test_finance_users_enter_their_own_central(self):
        self.login()
        html = self.client.get("/financeiro").get_data(as_text=True)
        self.assertIn('data-admin-context="financeiro"', html)
        self.assertNotIn('data-admin-context="agro"', html)
        self.assertNotIn('data-admin-context="uvis_prefeitura"', html)
        self.assertEqual(self.client.get("/agro").status_code, 403)
        self.assertEqual(self.client.get("/agro/admin").status_code, 403)

    def test_finance_central_is_in_context_selector_for_authorized_profiles(self):
        with patch("app.core.templating.db.session") as stored:
            stored.query.side_effect = RuntimeError("No database in navigation test")
            for role in ("admin", "diretor", "dev", "financeiro_admin", "financeiro"):
                self.user = FinanceUser(role)
                for path in ("/admin", "/agro/clientes"):
                    with self.subTest(role=role, path=path), self.app.test_request_context(path):
                        login_user(self.user)
                        html = render_template_string('{% extends "base.html" %}{% block content %}Teste{% endblock %}')
                        sidebar = html.split('id="appSidebar"', 1)[1].split('id="appContent"', 1)[0]
                        self.assertNotIn("Central Financeiro", sidebar)
                        if role in {"financeiro_admin", "financeiro"}:
                            self.assertIn('href="/financeiro"', sidebar)
                            self.assertNotIn('href="/agro', sidebar)
                            self.assertNotIn('href="/mapa-relatorio', sidebar)
                        else:
                            self.assertNotIn('href="/financeiro', sidebar)
                        self.assertEqual('data-admin-context="financeiro"' in html,
                                         role in {"dev", "financeiro_admin", "financeiro"})

    def test_global_admins_keep_original_hubs_without_finance_access(self):
        self.user = FinanceUser("diretor")
        with patch("app.core.templating.db.session") as stored, self.app.test_request_context("/admin"):
            stored.query.side_effect = RuntimeError("No database in navigation test")
            login_user(self.user)
            html = render_template_string('{% extends "base.html" %}{% block content %}Teste{% endblock %}')
            for context in ("uvis_prefeitura", "agro"):
                self.assertIn(f'data-admin-context="{context}"', html)
            self.assertNotIn('data-admin-context="financeiro"', html)

    def test_admin_keeps_operational_centrals_but_cannot_access_finance(self):
        self.login("admin", trabalha_agro=False)
        self.assertTrue(can_access_agro_panel(self.user))
        self.assertEqual(get_authenticated_redirect_endpoint(self.user), "main.admin_dashboard")
        self.assertEqual(self.client.get("/financeiro").status_code, 403)
        self.assertEqual(self.client.get("/financeiro/empresas/ija").status_code, 403)
        with patch("app.modules.agro.routes.get_agro_dashboard_context", return_value={"ultimos_orcamentos": []}), \
             patch("app.core.templating.db.session") as stored:
            stored.query.side_effect = RuntimeError("No database in dashboard test")
            response = self.client.get("/agro/admin")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        for central in ("uvis_prefeitura", "agro"):
            self.assertIn(f'data-admin-context="{central}"', html)

        self.assertNotIn('data-admin-context="financeiro"', html)

    def test_finance_users_cannot_open_operational_centrals_even_with_work_flag(self):
        with patch("app.modules.agro.routes.db.session") as stored:
            for role in ("financeiro_admin", "financeiro"):
                for flag in (True, False):
                    self.login(role, trabalha_agro=flag)
                    for path in ("/agro/admin", "/agro/clientes", "/agro/orcamentos", "/agro/contratos", "/agro/os", "/mapa-relatorio", "/api/heatmap-data"):
                        with self.subTest(role=role, trabalha_agro=flag, path=path):
                            self.assertEqual(self.client.get(path).status_code, 403)
                    response = self.client.get("/admin", follow_redirects=True)
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(response.request.path, "/financeiro")
                    self.assertEqual(self.client.post("/agro/clientes/cadastrar").status_code, 403)
            stored.query.assert_not_called()
            stored.add.assert_not_called()
            stored.commit.assert_not_called()

    def test_finance_keeps_access_to_shared_receipt_files(self):
        with patch("app.modules.agro.routes._get_contrato_agro_or_404", return_value=SimpleNamespace(id=1)), \
             patch("app.modules.agro.routes.resolve_contrato_payment_receipt", return_value=("/tmp", "receipt.pdf", "receipt.pdf")), \
             patch("app.modules.agro.routes.send_from_directory", return_value="receipt"):
            for role in ("financeiro", "financeiro_admin", "admin", "dev"):
                self.login(role, trabalha_agro=False)
                self.assertEqual(self.client.get("/agro/contratos/1/comprovante-pagamento").status_code, 200)
                response = self.client.get("/financeiro/contratos/1/comprovante-pagamento")
                self.assertEqual(response.status_code, 403 if role == "admin" else 200)

    def test_financial_receipt_upload_returns_to_finance_without_referrer(self):
        self.login("financeiro")
        with patch("app.modules.agro.routes._get_contrato_agro_or_404"), \
             patch("app.modules.agro.routes.save_contrato_payment_receipt", return_value=None):
            response = self.client.post("/financeiro/contratos/1/comprovante-pagamento")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.location, "/financeiro/contratos/comprovantes")

    def test_agro_supplier_registration_keeps_existing_operational_permissions(self):
        with patch("app.core.templating.db.session") as stored:
            stored.query.side_effect = RuntimeError("No database in supplier permission test")
            for role, flag in (("diretor", True), ("operario", True), ("admin", False),
                               ("financeiro", False), ("financeiro_admin", False), ("dev", False)):
                with self.subTest(role=role):
                    self.login(role, trabalha_agro=flag)
                    response = self.client.get("/agro/fornecedores/cadastrar")
                    self.assertEqual(response.status_code, 200)
                    self.assertIn('name="nome"', response.get_data(as_text=True))
            self.login("diretor", trabalha_agro=False)
            self.assertEqual(self.client.get("/agro/fornecedores/cadastrar").status_code, 403)
            stored.add.assert_not_called()
            stored.commit.assert_not_called()

    def test_supplier_actions_keep_the_selected_financial_company(self):
        self.login("financeiro_admin", trabalha_agro=False)
        with self.app.app_context():
            BancoAgro.__table__.create(db.engine)
            ClienteAgro.__table__.create(db.engine)
            FornecedorAgro.__table__.create(db.engine)
            FinanceiroAgroSaida.__table__.create(db.engine)
            db.session.add(FornecedorAgro(nome="Fornecedor IJA", documento="52998224725"))
            db.session.commit()
        company = self.client.post("/financeiro/empresas/cadastrar", data={
            "nome": "Outra Empresa", "razao_social": "Outra Ltda", "cnpj": "11222333000181",
        }).location
        slug = company.rsplit("/", 1)[-1]
        company_list = f"{company}/fornecedores"
        ija_list = "/financeiro/empresas/ija/fornecedores"
        supplier_list = "/financeiro/fornecedores"
        create_url = f"{supplier_list}/cadastrar?empresa={slug}"

        for path in (company_list, f"{company}/relacionamentos"):
            self.assertIn(f'href="{create_url}"', self.client.get(path).get_data(as_text=True))
        create_form = self.client.get(create_url).get_data(as_text=True)
        self.assertIn("Financeiro · Outra Empresa", create_form)
        self.assertIn("Cadastrar fornecedor", create_form)
        self.assertNotIn("Cadastrar fornecedor do Agro", create_form)

        invalid = self.client.post(create_url, data={"nome": "Fornecedor Outra Empresa"})
        self.assertIn("Informe o documento do fornecedor", invalid.get_data(as_text=True))
        self.assertIn(f'href="{company_list}"', invalid.get_data(as_text=True))

        # Opening IJA in another tab must not change where the form is saved.
        self.assertIn(f'href="{supplier_list}/cadastrar?empresa=ija"', self.client.get(ija_list).get_data(as_text=True))
        saved = self.client.post(create_url, data={"nome": "Fornecedor Outra Empresa", "documento": "52998224725"})
        self.assertEqual(saved.status_code, 302)
        self.assertEqual(saved.location, f"{supplier_list}?empresa={slug}")
        with self.app.app_context():
            fornecedor = FornecedorAgro.query.filter_by(empresa_slug=slug, documento="52998224725").one()
            self.assertEqual(fornecedor.prefeitura_id, db.session.get(FinanceiroEmpresaPerfil, slug).prefeitura_id)
            item = f"{supplier_list}/{fornecedor.id}"

        edit_url = f"{item}/editar?empresa={slug}"
        delete_url = f"{item}/deletar?empresa={slug}"
        listing = self.client.get(saved.location).get_data(as_text=True)
        self.assertIn("Fornecedor Outra Empresa", listing)
        self.assertNotIn("Fornecedor IJA", listing)
        self.assertIn(f'href="{edit_url}"', listing)
        self.assertIn(f'action="{delete_url}"', listing)
        edit_form = self.client.get(edit_url).get_data(as_text=True)
        self.assertIn("Editar fornecedor", edit_form)
        self.assertNotIn("Editar fornecedor do Agro", edit_form)
        ija_listing = self.client.get(ija_list).get_data(as_text=True)
        self.assertIn("Fornecedor IJA", ija_listing)
        self.assertNotIn("Fornecedor Outra Empresa", ija_listing)
        self.assertEqual(self.client.post(f"{item}/editar?empresa=ija", data={}).status_code, 404)
        self.assertEqual(self.client.post(f"{item}/deletar?empresa=ija").status_code, 404)

        self.login("dev", trabalha_agro=False)
        edited = self.client.post(edit_url, data={"nome": "Fornecedor Atualizado", "documento": "52998224725"})
        self.assertEqual(edited.location, saved.location)
        self.assertIn("Fornecedor Atualizado", self.client.get(company_list).get_data(as_text=True))

        duplicate = self.client.post(create_url, data={"nome": "Nome digitado", "documento": "52998224725"})
        self.assertEqual(duplicate.status_code, 200)
        html = duplicate.get_data(as_text=True)
        self.assertIn("Já existe um fornecedor com esse documento nesta empresa.", html)
        self.assertIn('value="Nome digitado"', html)
        self.assertIn("Financeiro · Outra Empresa", html)
        with self.app.app_context():
            self.assertEqual(FornecedorAgro.query.filter_by(empresa_slug=slug).one().nome, "Fornecedor Atualizado")

        self.login("diretor")
        self.assertEqual(self.client.get(create_url).status_code, 403)
        self.login("financeiro_admin")
        self.assertEqual(self.client.get(f"{supplier_list}/cadastrar?empresa=inexistente").status_code, 404)
        self.assertEqual(self.client.post(delete_url).location, saved.location)
        with self.app.app_context():
            self.assertEqual(FornecedorAgro.query.one().nome, "Fornecedor IJA")

    def test_agro_dashboard_no_longer_contains_financial_shortcuts(self):
        self.login("diretor")
        with patch("app.modules.agro.routes.get_agro_dashboard_context", return_value={"ultimos_orcamentos": []}), \
             patch("app.core.templating.db.session") as stored:
            stored.query.side_effect = RuntimeError("No database in dashboard test")
            response = self.client.get("/agro/admin")
        html = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn("Comercial", html)
        self.assertIn("Operacional", html)
        for old_item in ("Pendencias Financeiras", 'id="menuFinanceiroAgro"', 'href="/agro/financeiro', 'href="/agro/bancos', 'href="/agro/caixa'):
            self.assertNotIn(old_item, html)

    def test_finance_user_has_tabs_but_no_settings(self):
        self.login()
        html = self.client.get("/financeiro/empresas/ija").get_data(as_text=True)
        self.assertIn("Conciliação Bancária", html)
        self.assertNotIn('href="/financeiro/empresas/ija/configuracoes"', html)
        self.assertNotIn('href="/financeiro/categorias"', html)

    def test_all_existing_financial_routes_reject_other_roles_before_queries(self):
        rules = [rule for rule in self.app.url_map.iter_rules() if is_financeiro_legacy_endpoint(rule.endpoint)]
        self.assertGreaterEqual(len(rules), 35)
        with patch("app.modules.agro.routes.db.session") as stored:
            for role in ("admin", "diretor", "operario", "regional", "piloto_agro"):
                self.login(role)
                for rule in rules:
                    path = re.sub(r"<[^>]+>", "1", rule.rule)
                    for method in rule.methods & {"GET", "POST"}:
                        with self.subTest(role=role, endpoint=rule.endpoint, method=method):
                            self.assertEqual(self.client.open(path, method=method).status_code, 403)
            stored.query.assert_not_called()
            stored.add.assert_not_called()
            stored.commit.assert_not_called()

    def test_existing_financial_routes_redirect_anonymous_users_to_login(self):
        for path in ("/agro/financeiro/contas", "/agro/bancos", "/agro/caixa"):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 302)
            self.assertIn("/login", response.location)

    def test_old_financial_links_redirect_with_path_arguments_and_filters(self):
        self.login("financeiro_admin", trabalha_agro=False)
        for old_path, new_path in (
            ("/agro/financeiro", "/financeiro/painel"),
            ("/agro/financeiro/entradas/42/receber", "/financeiro/entradas/42/receber"),
            ("/agro/financeiro/relatorio-geral/excel", "/financeiro/relatorio-geral/excel"),
            ("/agro/bancos", "/financeiro/bancos"),
            ("/agro/caixa", "/financeiro/caixa"),
        ):
            filters = "?empresa=ija&q=Jo%C3%A3o&status=A&status=B"
            with self.subTest(path=old_path):
                response = self.client.get(old_path + filters)
                self.assertEqual(response.status_code, 302)
                self.assertEqual(response.location, new_path + filters)
                self.assertEqual(response.headers["Cache-Control"], "private, no-store")

    def test_settings_routes_are_reserved_for_finance_admin_and_dev(self):
        self.login()
        for rule in self.app.url_map.iter_rules():
            if is_financeiro_settings_endpoint(rule.endpoint):
                path = re.sub(r"<[^>]+>", "1", rule.rule)
                for method in rule.methods & {"GET", "POST"}:
                    with self.subTest(endpoint=rule.endpoint, method=method):
                        self.assertEqual(self.client.open(path, method=method).status_code, 403)
        for role, work_flag in (("financeiro_admin", True), ("financeiro_admin", False), ("dev", True), ("dev", False)):
            with self.subTest(role=role, trabalha_agro=work_flag):
                self.login(role, trabalha_agro=work_flag)
                with patch("app.modules.agro.routes.build_agro_finance_competencia_settings", return_value=[]):
                    response = self.client.get("/financeiro/configuracoes")
                self.assertEqual(response.status_code, 200)

    def test_existing_accounts_and_banks_open_inside_finance_context(self):
        query = MagicMock()
        query.all.return_value = []
        with patch("app.modules.agro.routes.build_financeiro_agro_query", return_value=query), \
             patch("app.modules.agro.routes.build_financeiro_agro_entrada_query", return_value=query), \
             patch("app.modules.agro.routes.build_financeiro_agro_saida_query", return_value=query), \
             patch("app.modules.agro.routes.build_bancos_agro_query", return_value=query):
            for role, work_flag in (("financeiro_admin", True), ("financeiro_admin", False), ("financeiro", True), ("financeiro", False), ("dev", True), ("dev", False)):
                self.login(role, trabalha_agro=work_flag)
                for path in ("/financeiro/contas", "/financeiro/bancos"):
                    with self.subTest(role=role, path=path):
                        response = self.client.get(path)
                        html = response.get_data(as_text=True)
                        self.assertEqual(response.status_code, 200)
                        self.assertIn('class="financeiro-mode"', html)
                        self.assertIn("CNPJ 11.111.111/0001-11", html)
                        self.assertIn('href="/financeiro/empresas/ija"', html)
                        self.assertNotIn('id="menuFinanceiroAgro"', html)
                        self.assertEqual(response.headers["Cache-Control"], "private, no-store")

    def test_dev_financial_mutations_still_require_csrf_when_enabled(self):
        self.app.config["CSRF_PROTECTION_ENABLED"] = True
        register_csrf_security(self.app)
        self.login("dev", trabalha_agro=False)
        self.assertEqual(self.client.get("/financeiro").status_code, 200)
        with self.client.session_transaction() as stored:
            token = stored["_ija_csrf"]
        form = {"tipo_movimento": "ENTRADA", "categoria": "Teste", "subcategoria": "Validação", "ativo": "SIM"}
        # Exercise the real controller, replacing persistence so no DB is used.
        with patch("app.modules.agro.routes._ensure_financeiro_agro_categoria_subcategoria",
                   return_value=(MagicMock(), MagicMock())) as categories, \
             patch("app.modules.agro.routes.db.session") as stored:
            for supplied in (None, "invalid"):
                headers = {} if supplied is None else {"X-CSRFToken": supplied}
                self.assertEqual(self.client.post("/financeiro/categorias/cadastrar", data=form,
                                                 headers=headers).status_code, 403)
            categories.assert_not_called()
            stored.commit.assert_not_called()
            response = self.client.post("/financeiro/categorias/cadastrar", data=form,
                                        headers={"X-CSRFToken": token})
            self.assertEqual(response.status_code, 302)
            categories.assert_called_once_with("ENTRADA", "Teste", "Validação")
            stored.commit.assert_called_once()

    def test_financial_permission_helpers_follow_exclusive_roles(self):
        for role in ("financeiro_admin", "financeiro", "admin", "diretor", "dev", "operario"):
            with self.subTest(role=role):
                user = FinanceUser(role)
                self.assertEqual(can_edit_agro_finance_panel(user), role in {"financeiro_admin", "financeiro", "dev"})
                self.assertEqual(can_manage_agro_finance_settings(user), role in {"financeiro_admin", "dev"})
        user = FinanceUser("dev", trabalha_agro=False)
        self.assertTrue(can_edit_agro_finance_panel(user))
        self.assertTrue(can_manage_agro_finance_settings(user))

    def test_company_consultations_require_authorized_company_before_queries(self):
        paths = tuple("/financeiro/empresas/ija/" + area for area in ("relacionamentos", "clientes", "fornecedores", "comercial"))
        with patch.dict(self.app.view_functions, {endpoint: MagicMock() for endpoint in ("main.agro_clientes_menu", "main.agro_clientes_listar", "main.agro_fornecedores_listar", "main.agro_orcamentos_listar", "main.agro_orcamentos_template_mapeamento", "main.agro_contratos_listar")}):
            consultas = [self.app.view_functions[endpoint] for endpoint in ("main.agro_clientes_menu", "main.agro_clientes_listar", "main.agro_fornecedores_listar", "main.agro_orcamentos_listar", "main.agro_orcamentos_template_mapeamento", "main.agro_contratos_listar")]
            for path in paths:
                self.assertEqual(self.client.get(path).status_code, 302)
            for role, work_flag in (("diretor", True), ("piloto", True)):
                self.login(role, trabalha_agro=work_flag)
                for path in paths:
                    with self.subTest(role=role, path=path):
                        self.assertEqual(self.client.get(path).status_code, 403)
            self.login()
            for suffix in ("relacionamentos", "clientes", "fornecedores", "comercial"):
                self.assertEqual(self.client.get(f"/financeiro/empresas/outra/{suffix}").status_code, 404)
            with self.app.app_context():
                companies = build_financeiro_empresas(self.user)
            companies.append({**companies[0], "slug": "outra", "nome": "Outra empresa", "cnpj": "22222222000122"})
            with patch("app.modules.financeiro.routes.build_financeiro_empresas", return_value=companies):
                for suffix in ("relacionamentos", "clientes", "fornecedores", "comercial"):
                    self.assertEqual(self.client.get(f"/financeiro/empresas/outra/{suffix}").status_code, 403)
            self.assertEqual(self.client.get("/financeiro/empresas/ija/comercial?aba=invalida").status_code, 404)
            for consulta in consultas:
                consulta.assert_not_called()

    def test_company_consultations_reuse_original_screens_and_preserve_agro(self):
        client = ClienteAgro(id=1, nome='Cliente IJA <script>alert(1)</script>', documento="11111111000111")
        budget = OrcamentoAgro(id=2, protocolo="IJA-2", cliente_nome="Cliente IJA", nome_fazenda="Fazenda IJA",
                               servico="Mapeamento", preco_pulverizacao=150, data_criacao=datetime(2026, 10, 7))
        contract = ContratoAgro(id=3, contratante_nome="Cliente IJA", contratante_documento="11111111000111",
                                propriedade_nome="Fazenda IJA", status="APROVADO", valor_total=150,
                                orcamento=budget, criado_em=datetime(2026, 10, 7), atualizado_em=datetime(2026, 10, 7))
        cases = (("clientes", "clientes", "build_clientes_agro_query", client),
                 ("comercial", "orcamentos", "build_orcamentos_agro_query", budget),
                 ("comercial", "mapeamentos", "build_orcamentos_agro_query", budget),
                 ("comercial", "contratos", "build_contratos_agro_query", contract))
        for role, flag in (("financeiro", True), ("financeiro", False), ("financeiro_admin", True),
                           ("financeiro_admin", False), ("admin", False), ("dev", False), ("diretor", True)):
            self.login(role, trabalha_agro=flag)
            for suffix, tab, builder, record in cases:
                with self.subTest(role=role, tipo=tab):
                    query = MagicMock()
                    query.count.return_value = 14
                    query.offset.return_value = query
                    query.limit.return_value = query
                    query.filter.return_value = query
                    query.all.return_value = [record]
                    # Keep the original budget client's filter query isolated too.
                    with patch("app.modules.agro.routes.build_clientes_agro_query", return_value=MagicMock(all=lambda: [])), \
                         patch("app.modules.agro.routes." + builder, return_value=query) as read_query, \
                         patch("app.modules.agro.routes._build_agro_equipes_ativas", return_value=[]), \
                         patch("app.modules.agro.routes._build_latest_os_by_contrato", return_value={}), \
                         patch("app.core.templating.db.session") as stored:
                        stored.query.side_effect = RuntimeError("No database in template regression test")
                        if role in {"admin", "diretor"}:
                            path = {"clientes": "/agro/clientes", "orcamentos": "/agro/orcamentos",
                                    "mapeamentos": "/agro/orcamentos/template-mapeamento", "contratos": "/agro/contratos"}[tab]
                        else:
                            path = f"/financeiro/empresas/ija/{suffix}"
                        response = self.client.get(path + f"?aba={tab}&q=IJA&page=999")
                    self.assertEqual(response.status_code, 200)
                    html = response.get_data(as_text=True)
                    self.assertIn("Cliente IJA", html)
                    self.assertNotIn('<script>alert(1)</script>', html)
                    self.assertEqual(read_query.call_args.kwargs["q"], "IJA")
                    if role not in {"admin", "diretor"}:
                        self.assertEqual(response.headers["Cache-Control"], "private, no-store")
                        self.assertIn('href="/financeiro/empresas/ija"', html)
                        self.assertIn('action="/financeiro/empresas/ija/' + suffix, html)
                        if role not in {"admin"}:
                            self.assertNotIn('data-admin-context="agro"', html)
                        if tab != "clientes":
                            self.assertIn(f'name="aba" value="{tab}"', html)
                    else:
                        self.assertIn('href="/agro/admin"', html)
                        self.assertIn('data-admin-context="agro"', html)
                    if tab == "clientes" and role in {"financeiro", "financeiro_admin", "dev"}:
                        self.assertIn('href="/financeiro/empresas/ija/clientes/cadastrar"', html)
                    if role in {"financeiro", "financeiro_admin"}:
                        self.assertNotIn("Editar orçamento", html)
                        self.assertNotIn("Editar contrato", html)
                        self.assertNotIn("Salvar template de mapeamento", html)
                        self.assertNotIn('action="/agro/clientes/cadastrar"', html)
                    if tab != "mapeamentos":
                        query.offset.assert_called_once_with(12)
                        query.limit.assert_called_once_with(12)
                    else:
                        query.filter.assert_called_once()

    def test_finance_can_register_client_and_use_receivables_client_query(self):
        from app.modules.agro.service import build_clientes_agro_query
        from app.models import Prefeitura

        with self.app.app_context():
            Prefeitura.__table__.create(db.engine, checkfirst=True)
            ClienteAgro.__table__.create(db.engine)
        path = "/financeiro/empresas/ija/clientes/cadastrar"
        for role in ("financeiro", "financeiro_admin", "dev"):
            with self.subTest(role=role):
                self.login(role, trabalha_agro=False)
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertIn('href="/financeiro/empresas/ija/clientes"', response.get_data(as_text=True))
                response = self.client.post(path, data={
                    "nome": "Cliente financeiro", "documento": "52998224725",
                    "cep": "01001000", "logradouro": "Praça da Sé", "numero": "1",
                    "bairro": "Sé", "cidade": "São Paulo", "uf": "SP",
                })
                self.assertEqual(response.status_code, 302)
                self.assertEqual(response.location, "/financeiro/empresas/ija/clientes")
                with self.app.app_context():
                    clients = build_clientes_agro_query(self.user).all()
                    self.assertEqual(len(clients), 1)
                    self.assertEqual(clients[0].nome, "Cliente financeiro")
                    self.assertEqual(clients[0].documento, "52998224725")
                    ClienteAgro.query.delete()
                    db.session.commit()

    def test_finance_client_actions_keep_the_selected_company_and_allow_shared_documents(self):
        self.login("financeiro_admin", trabalha_agro=False)
        with self.app.app_context():
            ClienteAgro.__table__.create(db.engine)
            FornecedorAgro.__table__.create(db.engine)
            ija = ClienteAgro(nome="Cliente IJA", documento="52998224725")
            db.session.add(ija)
            db.session.flush()
            ija_id = ija.id
            db.session.commit()

        company = self.client.post("/financeiro/empresas/cadastrar", data={
            "nome": "Outra Empresa", "razao_social": "Outra Ltda", "cnpj": "11222333000181",
        }).location
        slug = company.rsplit("/", 1)[-1]
        listing_url = f"{company}/clientes"
        create_url = f"{listing_url}/cadastrar"
        ija_url = "/financeiro/empresas/ija/clientes"
        document = "52998224725"
        form = {"nome": "Cliente da Outra Empresa", "documento": document, "cep": "01001000",
                "logradouro": "Praça da Sé", "numero": "1", "bairro": "Sé", "cidade": "São Paulo", "uf": "SP"}

        for url in (listing_url, f"{company}/relacionamentos"):
            self.assertIn(f'href="{create_url}"', self.client.get(url).get_data(as_text=True))
        self.assertIn("Nenhum cliente encontrado", self.client.get(listing_url).get_data(as_text=True))
        self.assertIn("Cliente IJA", self.client.get(ija_url).get_data(as_text=True))
        created = self.client.post(create_url, data=form)
        self.assertEqual((created.status_code, created.location), (302, listing_url))
        with self.app.app_context():
            customer = ClienteAgro.query.filter_by(empresa_slug=slug, documento=document).one()
            customer_id = customer.id
            self.assertEqual(customer.prefeitura_id, db.session.get(FinanceiroEmpresaPerfil, slug).prefeitura_id)
            self.assertEqual(ClienteAgro.query.filter_by(documento=document).count(), 2)

        duplicate = self.client.post(create_url, data=form)
        self.assertEqual(duplicate.status_code, 200)
        self.assertIn("Já existe um cliente com esse documento nesta empresa.", duplicate.get_data(as_text=True))
        edit_url = f"{listing_url}/{customer_id}/editar"
        self.assertEqual(self.client.get(edit_url).status_code, 403)

        self.login("dev", trabalha_agro=True)
        listing = self.client.get(f"{listing_url}?q={document}").get_data(as_text=True)
        self.assertIn(form["nome"], listing)
        self.assertNotIn("Cliente IJA", listing)
        self.assertIn(f'href="{edit_url}"', listing)
        self.assertIn(f'action="{listing_url}/{customer_id}/deletar"', listing)
        self.assertIn(f'href="{listing_url}"', self.client.get(edit_url).get_data(as_text=True))
        edited = self.client.post(edit_url, data={**form, "nome": "Cliente atualizado"})
        self.assertEqual((edited.status_code, edited.location), (302, listing_url))
        self.assertIn("Cliente atualizado", self.client.get(listing_url).get_data(as_text=True))
        self.assertNotIn("Cliente atualizado", self.client.get("/agro/clientes").get_data(as_text=True))
        self.assertEqual(self.client.get(f"{ija_url}/{customer_id}/editar").status_code, 404)
        self.assertEqual(self.client.post(f"{listing_url}/{ija_id}/deletar").status_code, 404)

    def test_finance_client_registration_validates_fields_and_company_access(self):
        self.login(trabalha_agro=False)
        response = self.client.post("/financeiro/empresas/ija/clientes/cadastrar", data={})
        self.assertEqual(response.status_code, 200)
        self.assertIn("Informe o nome do cliente", response.get_data(as_text=True))
        for role in ("admin", "diretor", "piloto", "prefeitura_admin"):
            self.login(role)
            for method in (self.client.get, self.client.post):
                self.assertEqual(method("/financeiro/empresas/ija/clientes/cadastrar").status_code, 403)
        self.login()
        self.assertEqual(self.client.post("/financeiro/empresas/inexistente/clientes/cadastrar").status_code, 404)

    def test_existing_agro_client_creation_permission_exposes_finance_button_and_form(self):
        from app.models import Prefeitura
        from app.modules.gestao_ti.permissions import ui_url_allowed

        self.login(trabalha_agro=False)
        with self.app.app_context():
            Prefeitura.__table__.create(db.engine, checkfirst=True)
            ClienteAgro.__table__.create(db.engine)
        permissions = frozenset({
            "area:financeiro", "financeiro.comercial.consultar",
            "area:agro", "agro.clientes.consultar", "agro.clientes.criar",
        })
        path = "/financeiro/empresas/ija/clientes/cadastrar"
        with patch("app.modules.gestao_ti.permissions.active_configuration", return_value=permissions):
            response = self.client.get("/financeiro/empresas/ija/clientes")
            self.assertEqual(response.status_code, 200)
            html = response.get_data(as_text=True)
            self.assertIn(f'href="{path}"', html)
            self.assertIn("Cadastrar cliente", html)
            with self.app.test_request_context(path):
                self.assertTrue(ui_url_allowed(self.user, path, "GET"))
                self.assertTrue(ui_url_allowed(self.user, path, "POST"))
            self.assertEqual(self.client.get(path).status_code, 200)
            response = self.client.post(path, data={
                "nome": "Cliente financeiro", "documento": "52998224725",
                "cep": "01001000", "logradouro": "Praça da Sé", "numero": "1",
                "bairro": "Sé", "cidade": "São Paulo", "uf": "SP",
            })
            self.assertEqual(response.status_code, 302)
            self.assertEqual(response.location, "/financeiro/empresas/ija/clientes")
            with self.app.app_context():
                self.assertEqual(ClienteAgro.query.one().nome, "Cliente financeiro")

    def test_consultation_permission_does_not_grant_client_creation(self):
        self.login()
        permissions = frozenset({"area:financeiro", "financeiro.comercial.consultar"})
        with patch("app.modules.gestao_ti.permissions.active_configuration", return_value=permissions):
            for method in (self.client.get, self.client.post):
                self.assertEqual(method("/financeiro/empresas/ija/clientes/cadastrar").status_code, 403)

    def test_company_consultations_do_not_allow_mutations(self):
        with patch.dict(self.app.view_functions, {endpoint: MagicMock() for endpoint in ("main.agro_clientes_menu", "main.agro_clientes_listar", "main.agro_fornecedores_listar", "main.agro_orcamentos_listar", "main.agro_orcamentos_template_mapeamento", "main.agro_contratos_listar")}):
            consultas = [self.app.view_functions[endpoint] for endpoint in ("main.agro_clientes_menu", "main.agro_clientes_listar", "main.agro_fornecedores_listar", "main.agro_orcamentos_listar", "main.agro_orcamentos_template_mapeamento", "main.agro_contratos_listar")]
            for role in ("financeiro", "financeiro_admin", "admin", "dev"):
                self.login(role)
                for suffix in ("relacionamentos", "clientes", "fornecedores", "comercial"):
                    with self.subTest(role=role, area=suffix):
                        self.assertEqual(self.client.post(f"/financeiro/empresas/ija/{suffix}").status_code, 405)
            for consulta in consultas:
                consulta.assert_not_called()

    def test_admin_cannot_access_any_company_endpoint(self):
        for flag in (True, False):
            self.login("admin", trabalha_agro=flag)
            for rule in self.app.url_map.iter_rules():
                if not rule.endpoint.startswith("main.financeiro_"):
                    continue
                path = rule.rule.replace("<empresa_slug>", "ija").replace("<int:cliente_id>", "1")
                for method in rule.methods & {"GET", "POST"}:
                    with self.subTest(path=path, method=method, trabalha_agro=flag):
                        self.assertEqual(self.client.open(path, method=method).status_code, 403)

    def test_fiscal_registration_persists_normalized_partial_data(self):
        self.login("financeiro_admin")
        path = "/financeiro/empresas/ija/configuracoes"
        response = self.client.post(path, data={"secao": "fiscal", "cep": "01310-100",
            "cnae_principal": "6201-5/01", "telefone_fiscal": "(11) 99999-9999",
            "uf": "sp", "codigo_municipio_ibge": "3550308", "regime_tributario": "3",
            "logradouro": "Avenida Teste", "numero": "S/N", "email_fiscal": "fiscal@example.com"})
        self.assertEqual(response.status_code, 302)
        with self.app.app_context():
            profile = db.session.get(FinanceiroEmpresaPerfil, "ija")
            self.assertEqual(profile.cep, "01310100")
            self.assertEqual(profile.cnae_principal, "6201501")
            self.assertEqual(profile.telefone_fiscal, "11999999999")
            self.assertEqual(profile.uf, "SP")
            self.assertIsNone(profile.cnpj)
        html = self.client.get(path + "?secao=fiscal").get_data(as_text=True)
        self.assertIn('value="Avenida Teste"', html)
        self.assertIn("ainda não está habilitada", html)
        self.client.post(path, data={"secao": "fiscal", "email_fiscal": ""})
        with self.app.app_context():
            profile = db.session.get(FinanceiroEmpresaPerfil, "ija")
            self.assertIsNone(profile.email_fiscal)
            self.assertEqual(profile.cep, "01310100")

    def test_invalid_fiscal_data_does_not_overwrite_and_preserves_form(self):
        self.login("dev")
        path = "/financeiro/empresas/ija/configuracoes"
        self.client.post(path, data={"secao": "fiscal", "uf": "SP", "logradouro": "Original"})
        for invalid in ({"cep": "abcd1234"}, {"regime_tributario": "9"}, {"uf": "XX"},
                        {"email_fiscal": "invalid"}, {"codigo_municipio_ibge": "3304557"},
                        {"bairro": "x" * 101}, {"telefone_fiscal": "123"}):
            with self.subTest(invalid=invalid):
                response = self.client.post(path, data={"secao": "fiscal", "logradouro": "Digitado", **invalid})
                self.assertEqual(response.status_code, 422)
                self.assertIn('value="Digitado"', response.get_data(as_text=True))
                with self.app.app_context():
                    self.assertEqual(db.session.get(FinanceiroEmpresaPerfil, "ija").logradouro, "Original")

    def test_fiscal_settings_permissions_and_csrf(self):
        path = "/financeiro/empresas/ija/configuracoes"
        self.login("financeiro")
        self.assertEqual(self.client.get(path + "?secao=fiscal").status_code, 403)
        self.assertEqual(self.client.post(path, data={"secao": "fiscal"}).status_code, 403)
        self.login("dev")
        self.assertEqual(self.client.post(path.replace("ija", "outra"), data={"secao": "fiscal"}).status_code, 404)
    def test_fiscal_settings_csrf(self):
        path = "/financeiro/empresas/ija/configuracoes"
        self.login("dev")
        self.app.config["CSRF_PROTECTION_ENABLED"] = True
        register_csrf_security(self.app)
        self.assertEqual(self.client.post(path, data={"secao": "fiscal"}).status_code, 403)
        self.client.get(path + "?secao=fiscal")
        with self.client.session_transaction() as stored:
            token = stored["_ija_csrf"]
        self.assertEqual(self.client.post(path, data={"secao": "fiscal", "_csrf_token": token}).status_code, 302)

    def test_register_company_and_keep_settings_isolated_across_tabs(self):
        self.login("financeiro_admin")
        path = "/financeiro/empresas/ija/configuracoes"
        self.client.post(path, data={"secao": "fiscal", "logradouro": "Endereço IJA"})
        response = self.client.post("/financeiro/empresas/cadastrar", data={
            "nome": "Outra empresa", "razao_social": "Outra Ltda", "cnpj": "11.222.333/0001-81"})
        self.assertEqual(response.status_code, 302)
        self.assertNotIn("configuracoes", response.location)
        self.assertNotIn("secao=fiscal", response.location)
        company = response.location
        slug = company.rstrip("/").split("/")[-1]
        other = f"/financeiro/empresas/{slug}/configuracoes"
        self.assertNotEqual(other, path)
        company_html = self.client.get(company).get_data(as_text=True)
        self.assertIn("O cadastro fiscal e a logo são opcionais", company_html)
        for modulo in ("Painel financeiro", "Contas", "Relatório Geral", "Comprovantes",
                       "Caixa Diário", "Recebíveis", "Contas a Receber", "Nova Entrada Manual",
                       "Contas a Pagar", "Nova Saída Manual", "Bancos", "Conciliação Bancária"):
            self.assertIn(modulo, company_html)
        self.assertIn("Outra empresa", self.client.get("/financeiro").get_data(as_text=True))
        self.client.post(other, data={"secao": "fiscal", "logradouro": "Endereço Outra", "uf": "RJ"})
        self.client.post(path, data={"secao": "fiscal", "uf": "SP"})
        html = self.client.get(other + "?secao=fiscal").get_data(as_text=True)
        self.assertIn("Endereço Outra", html)
        self.assertNotIn("Endereço IJA", html)
        self.assertNotIn('href="/agro/financeiro/listar"', html)
        self.assertNotIn('href="/agro/financeiro/categorias"', html)
        html_ija = self.client.get(path + "?secao=fiscal").get_data(as_text=True)
        self.assertIn("Endereço IJA", html_ija)
        self.assertIn(f'href="/financeiro/empresas/{slug}/clientes"', company_html)
        self.assertIn(f'href="/financeiro/empresas/{slug}/comercial', company_html)
        self.assertIn(f'empresa={slug}', company_html)
        with self.app.app_context():
            self.assertEqual(db.session.get(FinanceiroEmpresaPerfil, "ija").uf, "SP")
            perfil_novo = db.session.get(FinanceiroEmpresaPerfil, slug)
            self.assertEqual(perfil_novo.uf, "RJ")
            self.assertFalse(db.session.get(Prefeitura, perfil_novo.prefeitura_id).ativa)
        from io import BytesIO
        from PIL import Image
        logo = BytesIO()
        Image.new("RGB", (10, 10)).save(logo, format="PNG")
        logo.seek(0)
        self.client.post(other, data={"secao": "layout", "logo": (logo, "logo.png")})
        self.assertEqual(self.client.get(f"/financeiro/empresas/{slug}/logo").status_code, 200)
        self.assertEqual(self.client.get("/financeiro/empresas/ija/logo").status_code, 404)

    def test_registration_rejects_duplicate_invalid_cnpj_and_unauthorized_users(self):
        path = "/financeiro/empresas/cadastrar"
        self.login("financeiro")
        self.assertEqual(self.client.get(path).status_code, 403)
        self.assertEqual(self.client.post(path).status_code, 403)
        self.login("dev")
        data = {"nome": "Empresa", "razao_social": "Empresa Ltda", "cnpj": "11.222.333/0001-81"}
        self.assertEqual(self.client.post(path, data={**data, "cnpj": "123"}).status_code, 422)
        self.assertEqual(self.client.post(path, data=data).status_code, 302)
        self.assertEqual(self.client.post(path, data=data).status_code, 422)
        with self.app.app_context():
            self.assertEqual(FinanceiroEmpresaPerfil.query.filter_by(cadastrada=True).count(), 1)

    def test_company_registration_requires_csrf(self):
        self.app.config["CSRF_PROTECTION_ENABLED"] = True
        register_csrf_security(self.app)
        self.login("dev")
        self.assertEqual(self.client.post("/financeiro/empresas/cadastrar", data={
            "nome": "Empresa", "razao_social": "Empresa", "cnpj": "11.222.333/0001-81"}).status_code, 403)

    def test_company_identity_persists_and_replaces_demo_document(self):
        self.login("financeiro_admin")
        response = self.client.post("/financeiro/empresas/ija/configuracoes", data={
            "secao": "dados", "nome": "Minha empresa", "razao_social": "Minha Empresa Ltda.", "cnpj": "11.222.333/0001-81"})
        self.assertEqual(response.status_code, 302)
        html = self.client.get("/financeiro").get_data(as_text=True)
        self.assertIn("Minha empresa", html)
        self.assertIn("11.222.333/0001-81", html)
        self.assertNotIn("CNPJ fictício", html)
        self.client.post("/financeiro/empresas/ija/configuracoes", data={
            "secao": "dados", "nome": "Inválida", "razao_social": "Inválida", "cnpj": "123"})
        with self.app.app_context():
            self.assertEqual(db.session.get(FinanceiroEmpresaPerfil, "ija").nome, "Minha empresa")

    def test_logo_upload_display_invalid_replacement_and_removal(self):
        from io import BytesIO
        from PIL import Image
        self.login("financeiro_admin")
        upload = BytesIO()
        Image.new("RGBA", (800, 400), (20, 80, 120, 100)).save(upload, format="PNG")
        upload.seek(0)
        response = self.client.post("/financeiro/empresas/ija/configuracoes", data={"secao": "layout", "logo": (upload, "logo.png")})
        self.assertEqual(response.status_code, 302)
        logo = self.client.get("/financeiro/empresas/ija/logo")
        self.assertEqual(logo.mimetype, "image/png")
        self.assertEqual(Image.open(BytesIO(logo.data)).size, (512, 256))
        self.assertEqual(logo.headers["Cache-Control"], "private, no-store")
        for path in ("/financeiro", "/financeiro/empresas/ija", "/financeiro/empresas/ija/configuracoes?secao=layout"):
            self.assertIn('src="/financeiro/empresas/ija/logo"', self.client.get(path).get_data(as_text=True))
        for data in (b"<svg onload=alert(1)></svg>", b"x" * (2 * 1024 * 1024 + 1)):
            self.client.post("/financeiro/empresas/ija/configuracoes", data={"secao": "layout", "logo": (BytesIO(data), "fake.png")})
            self.assertEqual(self.client.get("/financeiro/empresas/ija/logo").data, logo.data)
        self.client.post("/financeiro/empresas/ija/configuracoes", data={"secao": "layout", "remover_logo": "1"})
        self.assertEqual(self.client.get("/financeiro/empresas/ija/logo").status_code, 404)
        self.assertNotIn('src="/financeiro/empresas/ija/logo"', self.client.get("/financeiro").get_data(as_text=True))

    def test_logo_skybox_failure_preserves_previous_path(self):
        from io import BytesIO
        from PIL import Image
        from app.shared.skybox import SkyboxError
        self.login("financeiro_admin")
        with self.app.app_context():
            db.session.add(FinanceiroEmpresaPerfil(empresa_slug="ija", logo_path="skybox://old.png", tem_logo=True))
            db.session.commit()
        upload = BytesIO()
        Image.new("RGB", (10, 10)).save(upload, format="PNG")
        upload.seek(0)
        with patch("app.modules.financeiro.logos.upload_file_to_skybox", side_effect=SkyboxError("Unavailable")):
            self.client.post("/financeiro/empresas/ija/configuracoes", data={"secao": "layout", "logo": (upload, "logo.png")})
        with self.app.app_context():
            self.assertEqual(db.session.get(FinanceiroEmpresaPerfil, "ija").logo_path, "skybox://old.png")
        self.assertEqual(self.logo_files, {})

    def test_logo_replacement_deletes_old_file_only_after_commit(self):
        from io import BytesIO
        from PIL import Image
        self.login("financeiro_admin")
        with self.app.app_context():
            db.session.add(FinanceiroEmpresaPerfil(empresa_slug="ija", logo_path="skybox://old.png", tem_logo=True))
            db.session.commit()
        self.logo_files["skybox://old.png"] = b"old"
        upload = BytesIO()
        Image.new("RGB", (10, 10)).save(upload, format="PNG")
        upload.seek(0)
        self.client.post("/financeiro/empresas/ija/configuracoes", data={"secao": "layout", "logo": (upload, "logo.png")})
        self.assertNotIn("skybox://old.png", self.logo_files)
        with self.app.app_context():
            path = db.session.get(FinanceiroEmpresaPerfil, "ija").logo_path
            self.assertTrue(path.startswith("skybox://financeiro/empresas/ija/logos/"))
            self.assertIn(path, self.logo_files)
            self.assertNotIn("logo", FinanceiroEmpresaPerfil.__table__.columns)

    def test_settings_are_scoped_and_protected(self):
        self.login("financeiro")
        path = "/financeiro/empresas/ija/configuracoes"
        self.assertEqual(self.client.get(path).status_code, 403)
        self.assertEqual(self.client.post(path, data={"secao": "layout", "remover_logo": "1"}).status_code, 403)
        self.login("dev")
        self.assertEqual(self.client.post("/financeiro/empresas/inexistente/configuracoes").status_code, 404)
        with self.app.app_context():
            db.session.add(FinanceiroEmpresaPerfil(empresa_slug="outra", nome="Outra empresa", logo_path="skybox://other.png", tem_logo=True))
            db.session.commit()
        self.client.post(path, data={"secao": "layout", "remover_logo": "1"})
        with self.app.app_context():
            self.assertEqual(db.session.get(FinanceiroEmpresaPerfil, "outra").logo_path, "skybox://other.png")
        self.assertEqual(self.client.get("/financeiro/empresas/outra/logo").status_code, 404)

    def test_company_settings_require_csrf(self):
        self.app.config["CSRF_PROTECTION_ENABLED"] = True
        register_csrf_security(self.app)
        self.login("financeiro_admin")
        path = "/financeiro/empresas/ija/configuracoes"
        self.assertEqual(self.client.post(path, data={"secao": "layout", "remover_logo": "1"}).status_code, 403)
        self.client.get(path)
        with self.client.session_transaction() as stored:
            token = stored["_ija_csrf"]
        self.assertEqual(self.client.post(path, data={"secao": "layout", "remover_logo": "1", "_csrf_token": token}).status_code, 302)

    def test_settings_sections_keep_competencies_separate(self):
        self.login("financeiro_admin")
        for section, expected in (("dados", 'id="empresa-cnpj"'), ("layout", 'id="empresa-logo"'), ("competencias", 'id="competencia_select"')):
            with patch("app.modules.agro.routes.build_agro_finance_competencia_settings", return_value=[]):
                html = self.client.get("/financeiro/empresas/ija/configuracoes?secao=" + section).get_data(as_text=True)
            self.assertIn(expected, html)
            if section != "competencias":
                self.assertNotIn('id="competencia_select"', html)

    def test_views_do_not_accept_mutations(self):
        self.login()
        for path in ("/financeiro", "/financeiro/empresas/ija"):
            with self.subTest(path=path):
                response = self.client.post(path, headers={"Accept": "text/html"})
                self.assertEqual(response.status_code, 405)
                self.assertIn(b"Metodo nao permitido", response.data)
                self.assertEqual(set(response.headers["Allow"].split(", ")), {"GET", "HEAD", "OPTIONS"})


if __name__ == "__main__":
    unittest.main()
