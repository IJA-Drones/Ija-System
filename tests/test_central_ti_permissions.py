"""Real grants/revocations, disposable SQLite only; never the project's DB."""
import re
import tempfile
import unittest
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import patch

from flask import g, url_for
from sqlalchemy.exc import SQLAlchemyError
from werkzeug.datastructures import MultiDict

from app.extensions import db
from app.models import CentralTiPerfilConfiguracao, CentralTiSelecao, EquipePiloto, EstoquePeca, Pilotos, Solicitacao
from app.modules.gestao_ti.catalog import AREA_CODES, CATALOG, PERMISSION_CODES
from app.modules.gestao_ti.permissions import EXCLUSIONS, FIXED_ENDPOINTS, POLICY, active_configuration, can_access_endpoint, has_permission
from app.modules.gestao_ti.service import save_configurations
from app.shared.interface_visibility import interface_endpoint_visible
from app.modules.auth.service import get_authenticated_redirect_endpoint
from app.modules.relatorios.service import build_relatorios_solicitacoes_context, build_relatorios_os_context, build_relatorios_coleta_imagens_context
from app.modules.dji_flight_logs import service as dji_service
from app.models import DjiFlightKmlRoute, Denuncia, OrdemServico, Prefeitura
from scripts.prepare_central_ti_neon import seed_profiles
from tests import test_central_ti as central_base
from tests.test_relatorios_region_team_filters import _seed_relatorio_rows


class CentralTiPermissionsTests(unittest.TestCase):
    tearDown = central_base.CentralTiTests.tearDown
    login = central_base.CentralTiTests.login
    editor_data = central_base.CentralTiTests.editor_data
    token = central_base.CentralTiTests.token
    save = central_base.CentralTiTests.save

    def setUp(self):
        central_base.CentralTiTests.setUp(self)
        self.app.config['CENTRAL_TI_ENFORCE_PERMISSIONS'] = True

    def configure(self, role, permissions=(), areas=None):
        row = db.session.get(CentralTiPerfilConfiguracao, role)
        version = row.versao if row else 0
        if areas is None: areas = sorted({code.split('.')[0] for code in permissions})
        save_configurations(self.users['dev'], {'profiles': [{
            'id': role, 'version': version, 'areas': list(areas), 'permissions': list(permissions),
        }]})
        g.pop('_central_ti_permissions', None)

    def test_every_business_endpoint_and_method_has_an_explicit_policy(self):
        for rule in self.app.url_map.iter_rules():
            if not rule.endpoint.startswith('main.'): continue
            if rule.endpoint in EXCLUSIONS or rule.endpoint in FIXED_ENDPOINTS: continue
            self.assertIn(rule.endpoint, POLICY, rule.endpoint)
            for method in rule.methods - {'HEAD', 'OPTIONS'}:
                self.assertIn(method, POLICY[rule.endpoint], (rule.endpoint, method))
        for methods in POLICY.values():
            for value in methods.values():
                for code in value if isinstance(value, list) else [value]:
                    self.assertIn(code[5:], AREA_CODES) if code.startswith('area:') else self.assertIn(code, PERMISSION_CODES)

    def test_azul_page_and_sidebar_follow_grants_and_revocations(self):
        self.configure('uvis', [], areas=['prefeitura'])
        self.login('uvis')
        response = self.client.get('/azul')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.text.count('data-azul-help'), 1)
        self.assertIn('href="/azul"', response.text)
        self.assertNotIn('data-intent="start_report"', response.text)
        self.assertNotIn('data-intent="attention_today"', response.text)
        self.configure('uvis', [], areas=[])
        self.assertEqual(self.client.get('/azul').status_code, 403)
        denied = self.client.post('/api/azul/ajuda', json={'message': 'oi'})
        self.assertEqual(denied.status_code, 403)
        with self.app.test_request_context('/inicio'):
            # The shared layout must also stop offering the page after revocation.
            from flask_login import login_user
            login_user(self.users['uvis'])
            context = {}
            self.app.update_template_context(context)
            self.assertIsNone(context['azul_page_url'])

    def test_azul_queue_is_limited_to_admin_diretor_and_dev_even_with_dashboard_grants(self):
        selection = '?atencao=decisao_hoje&referencia=2026-12-15&tipo_usuario=admin'
        for role in ('admin', 'diretor', 'dev', 'operario', 'prefeitura_admin'):
            with self.subTest(role=role):
                self.configure(role, ['prefeitura.solicitacoes.consultar', 'prefeitura.solicitacoes.exportar'])
                self.users[role].trabalha_oceano_azul = True
                db.session.commit()
                self.login(role)
                page = self.client.get('/admin')
                self.assertEqual(page.status_code, 200)
                allowed = role in ('admin', 'diretor', 'dev')
                self.assertEqual('id="azulPriorityQueue"' in page.text, allowed)
                self.assertNotIn('Prioridades de desenvolvimento', page.text)
                self.assertEqual(self.client.get('/admin' + selection).status_code, 200 if allowed else 403)
                if not allowed:
                    self.assertEqual(self.client.get('/admin/exportar_excel' + selection).status_code, 403)

    def test_azul_management_queue_requires_current_membership_and_dashboard_access(self):
        self.configure('admin', ['prefeitura.solicitacoes.consultar', 'prefeitura.solicitacoes.exportar'])
        self.login('admin')
        user = self.users['admin']
        user.trabalha_oceano_azul = True
        db.session.commit()
        page = self.client.get('/admin')
        self.assertIn('id="azulPriorityQueue"', page.text)
        self.assertIn('A fila está em dia!', page.text)
        selection = '?atencao=decisao_hoje&referencia=2026-12-15&trabalha_oceano_azul=1'
        self.assertEqual(self.client.get('/admin' + selection).status_code, 200)

        user.trabalha_oceano_azul = False
        db.session.commit()
        with patch('app.modules.admin_dashboard.attention._priority_query') as query:
            self.assertNotIn('azulPriorityQueue', self.client.get('/admin?trabalha_oceano_azul=1').text)
            for path in ('/admin', '/admin/exportar_excel'):
                for group in ('decisao_hoje', 'agenda_dia', 'abertas_dia', 'concluidas_dia', 'retornos_semana',
                              'decisoes_semana', 'historico_pendencias'):
                    self.assertEqual(self.client.get(path + selection.replace('decisao_hoje', group)).status_code, 403)
            query.assert_not_called()

        user.trabalha_oceano_azul = True
        db.session.commit()
        self.configure('admin', areas=['prefeitura'])
        self.assertEqual(self.client.get('/admin' + selection).status_code, 403)
        self.assertEqual(self.client.get('/admin/exportar_excel' + selection).status_code, 403)

    def test_a_new_unmapped_route_is_detected_before_activation(self):
        from app.modules.gestao_ti.permissions import validate_route_policy
        from werkzeug.routing import Rule
        validate_route_policy(self.app)
        self.app.url_map.add(Rule('/demo-unmapped',endpoint='main.demo_unmapped',methods=['GET']))
        with self.assertRaisesRegex(ValueError,'rota sem permissão'):
            validate_route_policy(self.app)

    def test_os_media_grants_do_not_allow_stopping_video_uploads_in_dev_panel(self):
        for role in ('admin', 'gestor_ti'):
            with self.subTest(role=role):
                self.configure(role, ['prefeitura.os.consultar', 'prefeitura.os.midias'])
                self.assertTrue(has_permission(self.users[role], 'prefeitura.os.midias'))
                self.login(role)
                with patch('app.modules.piloto_os.routes._upload_queue') as queue:
                    response = self.client.post('/dev/envios-videos/' + 'a' * 32 + '/interromper')
                    self.assertEqual(response.status_code, 403)
                    queue.assert_not_called()

    def test_vigilancia_hub_does_not_require_general_reports_permission(self):
        from app.modules.gestao_ti.navigation import area_home_endpoint
        self.configure('uvis', ['prefeitura.vigilancia.consultar'])
        self.login('uvis')
        self.app.config.update(VIGILANCIA_IMPORT_ENABLED=True, VIGILANCIA_PREVIEW_ENABLED=True)
        response = self.client.get('/vigilancia')
        self.assertEqual(response.status_code, 200)
        self.assertIn('<span>Vigilância</span>', response.text)
        self.assertEqual(response.text.count('class="vigilancia-central-module"'), 7)
        self.assertEqual(self.client.get('/relatorios').status_code, 403)
        self.assertEqual(area_home_endpoint(self.users['uvis'], 'prefeitura'), 'main.vigilancia')
        self.configure('uvis', [])
        self.assertEqual(self.client.get('/vigilancia').status_code, 403)

    def test_sinan_consult_permission_grants_and_revokes_page_and_api(self):
        self.configure('uvis', ['prefeitura.vigilancia.consultar'])
        self.login('uvis')
        with patch('app.modules.vigilancia.sinan.fetch_page', return_value={'persisted': False}) as source:
            self.assertEqual(self.client.get('/vigilancia/sinan').status_code, 200)
            self.assertEqual(self.client.get('/api/vigilancia/sinan?ibge=2610905&year=2025').status_code, 200)
            source.assert_called_once_with(ibge='2610905', year=2025, offset=0, disease='dengue')
            source.reset_mock()
            self.configure('uvis', [])
            self.assertEqual(self.client.get('/vigilancia/sinan').status_code, 403)
            self.assertEqual(self.client.get('/api/vigilancia/sinan?ibge=2610905&year=2025').status_code, 403)
            source.assert_not_called()

    def test_sinan_import_and_export_require_their_own_permissions(self):
        from app.modules.vigilancia.sinan_workflow_routes import _store
        directory = tempfile.TemporaryDirectory(prefix='sinan-permissions-')
        self.addCleanup(directory.cleanup)
        self.app.config['SINAN_STORAGE_PATH'] = directory.name + '/sinan.sqlite'
        municipality = Prefeitura(nome='SINAN teste isolado', slug='sinan-teste-isolado')
        db.session.add(municipality)
        db.session.flush()
        self.users['uvis'].prefeitura_id = municipality.id
        db.session.commit()
        scope = {'disease': 'zika', 'ibge': '2610905', 'year': 2025}
        self.configure('uvis', ['prefeitura.vigilancia.consultar'])
        self.login('uvis')
        self.client.get('/vigilancia/sinan')
        with self.client.session_transaction() as stored:
            csrf = stored['_ija_csrf']
        headers = {'X-CSRFToken': csrf}
        path = '/api/vigilancia/sinan/importacoes'
        self.assertEqual(self.client.post(path, json=scope, headers=headers).status_code, 403)
        self.configure('uvis', ['prefeitura.vigilancia.consultar', 'prefeitura.vigilancia.editar'])
        with patch('app.modules.vigilancia.sinan_import.threading.Thread.start'):
            response = self.client.post(path, json=scope, headers=headers)
        self.assertEqual(response.status_code, 202, response.get_data(as_text=True))
        job_id = response.json['job']['id']
        _store().finish(job_id, 'completed', {'total': 0, 'groups': []})
        self.assertEqual(self.client.get(f'{path}/{job_id}/exportar.csv').status_code, 403)
        self.configure('uvis', ['prefeitura.vigilancia.consultar', 'prefeitura.vigilancia.editar', 'prefeitura.relatorios.consultar', 'prefeitura.relatorios.exportar'])
        self.assertEqual(self.client.get(f'{path}/{job_id}/exportar.csv').status_code, 200)

    def test_field_import_requires_actions_and_keeps_delegated_municipal_scope(self):
        from io import BytesIO
        from app.modules.vigilancia.sample import build_sample_csv
        from app.modules.vigilancia.field_store import FieldStore
        self.app.config.update(VIGILANCIA_IMPORT_ENABLED=True)
        municipality = Prefeitura(nome='Campo isolado', slug='campo-isolado')
        db.session.add(municipality)
        db.session.flush()
        self.users['uvis'].prefeitura_id = municipality.id
        db.session.commit()
        self.configure('uvis', ['prefeitura.vigilancia.consultar'])
        self.login('uvis')
        self.assertEqual(self.client.get('/vigilancia/importacoes').status_code, 200)
        with self.client.session_transaction() as stored:
            csrf = stored['_ija_csrf']
        def prepare():
            return self.client.post('/vigilancia/importacoes', data={
                'acao': 'preparar', 'fonte': 'Amostra de teste', 'demo': 'true', '_csrf_token': csrf,
                'arquivo': (BytesIO(build_sample_csv(municipality.id)), 'sample.csv'),
            })
        self.assertEqual(prepare().status_code, 403)
        self.configure('uvis', ['prefeitura.vigilancia.consultar', 'prefeitura.vigilancia.editar'])
        self.assertEqual(prepare().status_code, 303)
        batch = FieldStore().history(municipality.id)[0]
        self.assertEqual(self.client.get('/vigilancia/importacoes?prefeitura_id=999').status_code, 403)
        export = f"/vigilancia/importacoes/{batch['id']}/origem.csv"
        self.assertEqual(self.client.get(export).status_code, 403)
        self.configure('uvis', ['prefeitura.vigilancia.consultar', 'prefeitura.vigilancia.editar', 'prefeitura.relatorios.consultar', 'prefeitura.relatorios.exportar'])
        self.assertEqual(self.client.get(export).status_code, 200)
        self.configure('uvis', [])
        self.assertEqual(self.client.get('/vigilancia/importacoes').status_code, 403)
        self.assertEqual(self.client.get(export).status_code, 403)

    def test_public_chatbot_keeps_its_tokens_when_logged_in_profile_has_no_business_access(self):
        self.configure('admin')
        self.login('admin')
        self.app.config.update(CSRF_PROTECTION_ENABLED=True, OPENAI_API_KEY='test-key')
        with self.client.session_transaction() as stored:
            stored['portal_chat_token'] = 'portal-test-token'
            stored['_ija_csrf'] = 'csrf-test-token'
        endpoint = '/portal-cidadao/chatbot'
        module = 'app.modules.portal_cidadao.chatbot.'
        with patch(module + 'OpenAI') as provider, patch(module + 'consume_quota', return_value=True):
            provider.return_value.__enter__.return_value.responses.create.return_value = SimpleNamespace(
                status='completed', output_text='Use o formulário do portal.', output=[],
            )
            with self.assertLogs(self.app.logger, level='WARNING'):
                response = self.client.post(endpoint, json={'message': 'Como registro um relato?'})
            self.assertEqual(response.status_code, 403)
            self.assertEqual(response.json['code'], 'csrf_invalid')
            response = self.client.post(endpoint, json={'message': 'Como registro um relato?'},
                headers={'X-CSRFToken': 'csrf-test-token'})
            self.assertEqual(response.status_code, 403)
            self.assertIn('Recarregue', response.json['error'])
            provider.assert_not_called()
            response = self.client.post(endpoint, json={'message': 'Como registro um relato?'},
                headers={'X-CSRFToken': 'csrf-test-token', 'X-Portal-Chat-Token': 'portal-test-token'})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json['answer'], 'Use o formulário do portal.')
            self.assertTrue(response.cache_control.no_store)
            provider.assert_called_once()

    def test_central_denuncia_grants_keep_triage_state_checks_and_same_session_revocation(self):
        report = Denuncia(protocolo='MERGE-TEST', status=Denuncia.STATUS_RECEBIDA,
            tipo_visita='Aedes', foco='Piscina', logradouro='Rua fictícia', numero='1',
            bairro='Teste', cidade='Teste', uf='SP', cidadao_nome='Pessoa fictícia',
            cidadao_cpf='00000000000', cidadao_rg='', cidadao_telefone='000')
        db.session.add(report)
        db.session.commit()
        endpoint = f'/denuncias/{report.id}'
        consult = 'prefeitura.denuncias.consultar'
        forward = 'prefeitura.denuncias.encaminhar'
        archive = 'prefeitura.denuncias.arquivar'
        self.configure('admin', [consult])
        self.login('admin')
        self.assertEqual(self.client.get(endpoint).status_code, 200)
        self.assertEqual(self.client.post(endpoint + '/encaminhar-coordenadoria',
            data={'coordenadoria': 'NORTE'}).status_code, 403)
        self.assertEqual(self.client.post(endpoint + '/arquivar',
            data={'motivo': 'Relato duplicado de teste'}).status_code, 403)
        self.assertEqual(report.status, Denuncia.STATUS_RECEBIDA)
        self.configure('admin', [consult, forward])
        self.assertEqual(self.client.post(endpoint + '/encaminhar-coordenadoria',
            data={'coordenadoria': 'NORTE'}).status_code, 302)
        self.assertEqual(report.status, Denuncia.STATUS_ENCAMINHADA_COORDENADORIA)
        self.configure('admin', [consult, archive])
        self.assertEqual(self.client.post(endpoint + '/encaminhar-coordenadoria',
            data={'coordenadoria': 'SUL'}).status_code, 403)
        self.assertEqual(report.coordenadoria, 'NORTE')
        self.assertEqual(self.client.post(endpoint + '/arquivar',
            data={'motivo': 'Relato duplicado de teste'}).status_code, 302)
        self.assertEqual(report.status, Denuncia.STATUS_ARQUIVADA)
        self.configure('admin', [consult, forward, archive])
        self.assertEqual(self.client.post(endpoint + '/encaminhar-coordenadoria',
            data={'coordenadoria': 'SUL'}).status_code, 302)
        self.assertEqual(report.status, Denuncia.STATUS_ARQUIVADA)
        self.assertEqual(report.coordenadoria, 'NORTE')
        self.assertIn('Triagem encerrada', self.client.get(endpoint).get_data(as_text=True))

    def test_area_access_alone_does_not_expose_unselected_agro_dashboard_data(self):
        self.configure('piloto',areas=['agro'])
        self.login('piloto')
        response=self.client.get('/agro/admin')
        self.assertEqual(response.status_code,302)
        self.assertTrue(response.location.endswith('/inicio'))
        self.assertNotIn('Seus acessos',self.client.get('/inicio').get_data(as_text=True))

    def test_clearing_a_profile_denies_all_business_routes_before_handlers(self):
        self.configure('admin')
        self.login('admin')
        with self.app.test_request_context():
            urls={}
            for rule in self.app.url_map.iter_rules():
                if rule.endpoint not in POLICY: continue
                values = dict(rule.defaults or {})
                values.update({key: 'test' if converter.__class__.__name__ in {'UnicodeConverter', 'PathConverter'} else 1
                               for key, converter in rule._converters.items()})
                urls[rule.endpoint]=url_for(rule.endpoint,**values)
        for endpoint,methods in POLICY.items():
            for method in methods:
                with self.subTest(endpoint=endpoint,method=method):
                    response=self.client.open(urls[endpoint],method=method)
                    self.assertEqual(response.status_code, 403 if interface_endpoint_visible(endpoint) else 404)
        self.assertEqual(self.client.get('/inicio').status_code,200)
        self.assertEqual(self.client.get('/acessos').status_code,302)
        self.assertEqual(EstoquePeca.query.count(),0)

    def test_a_newly_granted_report_appears_in_the_pilot_sidebar_and_opens(self):
        self.configure('piloto',['prefeitura.relatorios.consultar'])
        self.login('piloto')
        response=self.client.get('/relatorios')
        self.assertEqual(response.status_code,200)
        html=response.get_data(as_text=True)
        self.assertRegex(html,r'class="nav-link[^"\n]*"\s+href="/relatorios"')
        self.assertEqual(self.client.get('/relatorios/solicitacoes?mes=7&ano=2026').status_code,200)
        self.assertEqual(self.client.get('/admin').status_code,403)
        self.assertEqual(self.client.get('/agro/admin').status_code,403)

    def test_consulting_inventory_does_not_grant_creation_editing_or_deletion(self):
        db.session.add(Prefeitura(id=1, nome="Município", slug="municipio"))
        self.users["piloto"].prefeitura_id = 1
        item=EstoquePeca(modelo_peca='Peça isolada',quantidade=3,prefeitura_id=1)
        db.session.add(item);db.session.commit()
        self.configure('piloto',['sistema.estoque.consultar'])
        self.login('piloto')
        response=self.client.get('/estoque')
        self.assertEqual(response.status_code,200)
        html=response.get_data(as_text=True)
        self.assertRegex(html,r'href="/estoque/novo"[^>]*data-ti-allowed="false"')
        self.assertRegex(html,rf'href="/estoque/{item.id}/editar"[^>]*data-ti-allowed="false"')
        self.assertRegex(html,rf'action="/estoque/{item.id}/deletar"[^>]*data-ti-allowed="false"')
        for path in ('/estoque/novo',f'/estoque/{item.id}/editar'):
            self.assertEqual(self.client.get(path).status_code,403)
        for path in ('/estoque/novo',f'/estoque/{item.id}/editar',f'/estoque/{item.id}/deletar'):
            self.assertEqual(self.client.post(path,data={'modelo_peca':'Alterada','quantidade':'0'}).status_code,403)
        self.assertEqual(db.session.get(EstoquePeca,item.id).quantidade,3)

    def test_each_inventory_mutation_can_be_granted_and_removed_independently(self):
        db.session.add(Prefeitura(id=1, nome="Município", slug="municipio"))
        self.users["piloto"].prefeitura_id = 1
        db.session.commit()
        self.configure('piloto',['sistema.estoque.consultar','sistema.estoque.criar'])
        self.login('piloto')
        response=self.client.post('/estoque/novo',data={'modelo_peca':'Peça nova','quantidade':'2'})
        self.assertEqual(response.status_code,302)
        item=EstoquePeca.query.one()
        self.assertEqual(self.client.post(f'/estoque/{item.id}/deletar').status_code,403)
        self.configure('piloto',['sistema.estoque.consultar','sistema.estoque.editar'])
        self.assertEqual(self.client.get('/estoque/novo').status_code,403)
        response=self.client.post(f'/estoque/{item.id}/editar',data={'modelo_peca':'Peça editada','quantidade':'7'})
        self.assertEqual(response.status_code,302)
        self.assertEqual(db.session.get(EstoquePeca,item.id).quantidade,7)
        self.configure('piloto',['sistema.estoque.consultar','sistema.estoque.excluir'])
        self.assertEqual(self.client.get(f'/estoque/{item.id}/editar').status_code,403)
        self.assertEqual(self.client.post(f'/estoque/{item.id}/deletar').status_code,302)
        self.assertEqual(EstoquePeca.query.count(),0)

    def test_revocation_applies_to_the_same_logged_in_session(self):
        self.configure('piloto',['prefeitura.relatorios.consultar'])
        self.login('piloto')
        self.assertEqual(self.client.get('/relatorios').status_code,200)
        self.configure('piloto')
        self.assertEqual(self.client.get('/relatorios').status_code,403)
        response=self.client.get('/inicio')
        self.assertNotIn('Seus acessos',response.get_data(as_text=True))
        self.assertRegex(response.get_data(as_text=True),r'href="/relatorios"[^>]*data-ti-allowed="false"')
        with self.client.session_transaction() as stored:
            self.assertEqual(stored['_user_id'],str(self.users['piloto'].id))

    def test_admin_agenda_changes_saved_by_dev_apply_to_the_same_admin_session(self):
        self.login('dev')
        state = next(item for item in self.editor_data()['states'] if item['id'] == 'admin')
        self.assertTrue(self.token())
        version = state['version']
        admin_client = self.app.test_client()
        with admin_client.session_transaction() as stored:
            stored['_user_id'] = str(self.users['admin'].id)
            stored['_fresh'] = True

        def save_admin_permissions(permissions):
            nonlocal version
            response = self.save([{
                'id': 'admin', 'version': version, 'areas': ['prefeitura'],
                'permissions': permissions,
            }])
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.json['active_rules_changed'])
            saved = response.json['profiles'][0]
            self.assertEqual(saved['id'], 'admin')
            self.assertGreater(saved['version'], version)
            version = saved['version']
            reloaded = next(item for item in self.editor_data()['states'] if item['id'] == 'admin')
            self.assertEqual(reloaded['version'], version)
            self.assertEqual(set(reloaded['permissions']), set(permissions))

        requests_permission = 'prefeitura.solicitacoes.consultar'
        agenda_permission = 'prefeitura.mapas.consultar'
        export_permission = 'prefeitura.mapas.exportar'
        save_admin_permissions([requests_permission, agenda_permission, export_permission])
        response = admin_client.get('/admin')
        self.assertEqual(response.status_code, 200)
        self.assertRegex(response.get_data(as_text=True), r'href="/agenda"[^>]*data-ti-allowed="true"')
        self.assertEqual(admin_client.get('/agenda').status_code, 200)
        self.assertEqual(admin_client.get('/agenda/exportar_excel').status_code, 200)

        save_admin_permissions([requests_permission])
        response = admin_client.get('/admin')
        self.assertEqual(response.status_code, 200)
        self.assertRegex(response.get_data(as_text=True), r'href="/agenda"[^>]*data-ti-allowed="false"')
        for path in ('/agenda', '/agenda/rotas-dia', '/agenda/exportar_excel'):
            with self.subTest(revoked_path=path):
                self.assertEqual(admin_client.get(path).status_code, 403)

        save_admin_permissions([requests_permission, agenda_permission])
        response = admin_client.get('/admin')
        self.assertEqual(response.status_code, 200)
        self.assertRegex(response.get_data(as_text=True), r'href="/agenda"[^>]*data-ti-allowed="true"')
        self.assertEqual(admin_client.get('/agenda').status_code, 200)
        self.assertEqual(admin_client.get('/agenda/exportar_excel').status_code, 403)
        with admin_client.session_transaction() as stored:
            self.assertEqual(stored['_user_id'], str(self.users['admin'].id))
            self.assertTrue(stored['_fresh'])

    def test_export_requires_its_own_permission(self):
        self.configure('admin',['prefeitura.relatorios.consultar'])
        self.login('admin')
        self.assertEqual(self.client.get('/relatorios').status_code,200)
        for url in ('/admin/exportar_relatorio_excel','/relatorios-os/export/pdf','/relatorios-coleta-imagens/export/pdf-zip'):
            self.assertEqual(self.client.get(url).status_code,403)
        with self.app.test_request_context():
            self.assertFalse(can_access_endpoint(self.users['admin'],'main.relatorios_os_export_excel'))

    def test_area_and_consultar_dependencies_cannot_be_bypassed_by_db_codes(self):
        db.session.add(CentralTiPerfilConfiguracao(perfil_codigo='piloto',versao=1,atualizado_por_id=self.users['dev'].id))
        db.session.add(CentralTiSelecao(perfil_codigo='piloto',codigo='sistema.estoque.excluir'))
        db.session.commit()
        with self.app.test_request_context():
            self.assertFalse(has_permission(self.users['piloto'],'sistema.estoque.excluir'))

    def test_neutral_seeds_keep_legacy_rules_until_a_profile_is_saved(self):
        seed_profiles(db.session.connection(), CATALOG["profiles"]);db.session.commit()
        self.login('admin')
        self.assertEqual(self.client.get('/admin/usuarios').status_code,200)
        self.login('piloto')
        self.assertEqual(self.client.get('/relatorios').status_code,302)  # legacy guard redirects
        self.configure('piloto',['prefeitura.relatorios.consultar'])
        self.assertEqual(self.client.get('/relatorios').status_code,200)

    def test_dev_and_ti_manager_cannot_lock_their_central_out(self):
        for role in ('dev','gestor_ti'):
            self.configure(role)
            self.login(role)
            self.assertEqual(self.client.get('/central-ti').status_code,200)
            self.assertEqual(self.client.get('/admin/usuarios').status_code,403)

    def test_a_business_profile_cannot_grant_itself_the_ti_central(self):
        with self.assertRaisesRegex(ValueError,'exclusiva'):
            self.configure('admin',['sistema.perfis.consultar','sistema.perfis.configurar'])
        self.configure('admin',['sistema.usuarios.consultar'])
        self.login('admin')
        self.assertEqual(self.client.get('/central-ti').status_code,403)

    def test_the_editor_reports_active_rules_and_updates_current_checkmarks(self):
        self.login('dev');self.editor_data()
        response=self.save([{'id':'piloto','version':0,'areas':['prefeitura'],'permissions':['prefeitura.relatorios.consultar']}])
        self.assertEqual(response.status_code,200)
        self.assertTrue(response.json['active_rules_changed'])
        state=next(state for state in self.editor_data()['states'] if state['id']=='piloto')
        self.assertEqual(state['current_rules']['permissions'],['prefeitura.relatorios.consultar'])

    def test_a_database_failure_does_not_restore_broad_legacy_access(self):
        self.login('admin')
        with self.assertLogs(self.app.logger,level='ERROR'), patch.object(db.session,'get',side_effect=SQLAlchemyError('isolated failure')):
            # Patch after login-user loading to exercise the permission lookup only.
            with self.app.test_request_context():
                with self.assertRaises(Exception) as raised:active_configuration(self.users['admin'])
                self.assertEqual(raised.exception.code,503)

    def seed_pilot_reports(self):
        _,north,south=_seed_relatorio_rows()
        pilot=Pilotos(nome_piloto='Piloto isolado',prefeitura_id=north.prefeitura_id)
        db.session.add(pilot);db.session.flush()
        self.users['piloto'].piloto=pilot
        db.session.add(EquipePiloto(equipe_id=north.id,piloto_id=pilot.id,papel='piloto'))
        db.session.commit()
        return north,south

    def test_new_report_grants_preserve_the_pilots_team_scope_in_all_reports(self):
        north,south=self.seed_pilot_reports()
        self.configure('piloto',['prefeitura.relatorios.consultar'])
        user=self.users['piloto']
        with self.app.test_request_context('/relatorios/solicitacoes'):
            args=MultiDict({'mes':'7','ano':'2026'})
            context=build_relatorios_solicitacoes_context(user,args)
            self.assertEqual(context['total_solicitacoes'],1)
            self.assertEqual([team.id for team in context['equipes_disponiveis']],[north.id])
            context=build_relatorios_solicitacoes_context(user,MultiDict({'mes':'7','ano':'2026','equipe_id':str(south.id)}))
            self.assertEqual(context['total_solicitacoes'],0)
            os_context=build_relatorios_os_context(user,args)
            self.assertEqual(os_context['total_os'],1)
            media_context=build_relatorios_coleta_imagens_context(user,args)
            self.assertEqual(media_context['paginacao'].total,1)

    def test_missing_municipal_binding_does_not_expose_other_tenants(self):
        _seed_relatorio_rows()
        self.configure('financeiro',['prefeitura.relatorios.consultar'])
        user=self.users['financeiro']
        with self.app.test_request_context('/relatorios/solicitacoes'):
            context=build_relatorios_solicitacoes_context(user,MultiDict({'mes':'7','ano':'2026'}))
            self.assertEqual(context['total_solicitacoes'],0)
            self.assertEqual(context['equipes_disponiveis'],[])
            self.assertEqual(context['uvis_disponiveis'],[])

    def test_editing_a_request_does_not_grant_approval_or_team_assignment(self):
        north,south=self.seed_pilot_reports()
        self.configure('admin',['prefeitura.solicitacoes.consultar','prefeitura.solicitacoes.editar'])
        self.login('admin')
        request_row=Solicitacao.query.filter_by(equipe_id=north.id).one()
        old=request_row.status
        response=self.client.post(f'/admin/atualizar/{request_row.id}',data={'status':'APROVADO'})
        self.assertEqual(response.status_code,403)
        self.assertEqual(db.session.get(Solicitacao,request_row.id).status,old)
        self.assertEqual(self.client.post(f'/admin/atualizar/{request_row.id}',data={'equipe_id':str(south.id)}).status_code,403)

    def test_files_cannot_be_uploaded_through_an_edit_form_without_media_permission(self):
        self.configure('admin',['prefeitura.os.consultar','prefeitura.os.editar'])
        self.login('admin')
        response=self.client.post('/admin/os/1/formulario',data={'imagem_principal':(BytesIO(b'isolated'),'test.jpg')})
        self.assertEqual(response.status_code,403)

    def test_os_media_and_exports_preserve_the_newly_authorized_pilots_scope(self):
        north,south=self.seed_pilot_reports()
        self.configure('piloto',['prefeitura.os.consultar','prefeitura.os.exportar'])
        self.login('piloto')
        from app.shared.retorno_ciclo import get_accessible_solicitacao_for_retorno_ciclo
        mine=Solicitacao.query.filter_by(equipe_id=north.id).one()
        other=Solicitacao.query.filter_by(equipe_id=south.id).one()
        self.assertIsNotNone(get_accessible_solicitacao_for_retorno_ciclo(self.users['piloto'],mine.id))
        self.assertIsNone(get_accessible_solicitacao_for_retorno_ciclo(self.users['piloto'],other.id))
        from app.modules.piloto_os.routes import _ensure_os_region_access
        with self.app.test_request_context():
            from flask_login import login_user
            login_user(self.users['piloto'])
            with self.assertRaises(Exception) as raised:_ensure_os_region_access(other.id)
            self.assertEqual(raised.exception.code,404)

    def test_dji_routes_granted_to_a_pilot_do_not_leak_other_teams(self):
        north,south=self.seed_pilot_reports()
        routes=[]
        for index,team in enumerate((north,south),start=1):
            route=DjiFlightKmlRoute(route_code=f'demo-{index}',original_filename='demo.kml',
                stored_filename='demo.kml',stored_path='demo.kml',file_sha256=str(index)*64,points_json='[]')
            db.session.add(route);db.session.flush()
            solicitation=Solicitacao.query.filter_by(equipe_id=team.id).one()
            solicitation.ordem_servico.dji_kml_route_id=route.id
            routes.append(route)
        db.session.commit()
        self.configure('piloto',['prefeitura.voos.consultar','prefeitura.voos.importar'])
        self.login('piloto')
        self.assertEqual(self.client.get(f'/api/dji-kml-route/{routes[0].id}').status_code,200)
        self.assertEqual(self.client.get(f'/api/dji-kml-route/{routes[1].id}').status_code,403)
        self.assertEqual(self.client.post(f'/relatorios/dji-logs/rota/{routes[0].id}/excluir').status_code,403)
        self.assertEqual(self.client.post(f'/relatorios/dji-logs/rota/{routes[0].id}/vincular-os').status_code,403)
        with self.app.test_request_context():
            from flask_login import login_user
            login_user(self.users['piloto'])
            self.assertEqual([r.id for r in dji_service._build_filtered_kml_query().all()],[routes[0].id])
            self.assertEqual(dji_service._scope_dji_query(dji_service.DjiFlightLogImport.query,dji_service.DjiFlightLogImport).count(),0)

    def test_account_management_cannot_delegate_privileges_above_its_profile(self):
        from app.modules.gestao_ti.permissions import can_delegate_profile
        from app.modules.usuarios.service import can_manage_admin_user
        self.configure('piloto',['sistema.usuarios.consultar','sistema.usuarios.criar','sistema.usuarios.editar'])
        actor=self.users['piloto']
        self.assertFalse(can_delegate_profile(actor,'admin'))
        self.assertFalse(can_delegate_profile(actor,'dev'))
        self.assertFalse(can_delegate_profile(actor,'gestor_ti'))
        self.assertFalse(can_manage_admin_user(actor,self.users['admin']))
        self.assertFalse(can_manage_admin_user(actor,self.users['gestor_ti']))

    def test_denuncias_new_grants_preserve_tenant_and_linked_team(self):
        north,south=self.seed_pilot_reports()
        from app.modules.denuncias.service import _scope_denuncias, can_access_denuncia
        rows=[]
        for index,team in enumerate((north,south),start=1):
            solicitation=Solicitacao.query.filter_by(equipe_id=team.id).one()
            row=Denuncia(protocolo=f'DEMO-{index}',tipo_visita='Denuncia',foco='Teste',
                logradouro='Fictício',numero='1',bairro='Demo',cidade='Demo',uf='SP',
                cidadao_nome='Pessoa fictícia',cidadao_cpf='00000000000',cidadao_rg='000',
                cidadao_telefone='000',prefeitura_id=team.prefeitura_id,solicitacao_id=solicitation.id)
            db.session.add(row);rows.append(row)
        db.session.commit()
        self.configure('piloto',['prefeitura.denuncias.consultar'])
        self.assertEqual([r.id for r in _scope_denuncias(Denuncia.query,self.users['piloto']).all()],[rows[0].id])
        self.assertTrue(can_access_denuncia(self.users['piloto'],rows[0]))
        self.assertFalse(can_access_denuncia(self.users['piloto'],rows[1]))
        self.configure('financeiro',['prefeitura.denuncias.consultar'])
        self.assertEqual(_scope_denuncias(Denuncia.query,self.users['financeiro']).count(),0)

    def test_agro_pilot_flight_grants_do_not_expose_unlinked_foreign_imports(self):
        from app.models import AgroFlightKmlRoute, Usuario
        from app.modules.agro.flight_logs_service import _scope_agro_flights
        user=Usuario(nome_uvis='Piloto Agro fictício',login='test_agro_pilot',senha_hash='test-only',tipo_usuario='piloto_agro')
        db.session.add(user);db.session.flush()
        rows=[]
        for index,owner in enumerate((user,self.users['admin']),start=1):
            route=AgroFlightKmlRoute(route_code=f'agro-demo-{index}',original_filename='demo.kml',
                stored_filename='demo.kml',stored_path='demo.kml',file_sha256=str(index)*64,
                points_json='[]',uploaded_by_id=owner.id)
            db.session.add(route);rows.append(route)
        db.session.commit()
        self.configure('piloto_agro',['agro.voos.consultar'])
        self.assertEqual([r.id for r in _scope_agro_flights(AgroFlightKmlRoute.query,AgroFlightKmlRoute,user).all()],[rows[0].id])

    def test_configured_profiles_keep_csrf_protection(self):
        self.configure('piloto',['sistema.estoque.consultar','sistema.estoque.criar'])
        self.app.config['CSRF_PROTECTION_ENABLED']=True
        self.login('piloto')
        self.assertEqual(self.client.get('/estoque/novo').status_code,200)
        with self.assertLogs(self.app.logger,level='WARNING'):
            self.assertEqual(self.client.post('/estoque/novo',data={'modelo_peca':'Sem token'}).status_code,403)
        self.assertEqual(EstoquePeca.query.count(),0)

    def test_configured_finance_user_stays_in_finance_when_only_that_area_is_selected(self):
        self.configure('financeiro',['financeiro.contas.consultar'])
        self.login('financeiro')
        response=self.client.get('/financeiro')
        self.assertEqual(response.status_code,200)
        self.assertEqual(self.client.get('/agro/admin').status_code,403)
        self.assertEqual(self.client.get('/admin').status_code,403)
        self.assertNotIn('href="/relatorios"',response.get_data(as_text=True))

    def test_login_falls_back_to_allowed_screens_after_home_access_is_removed(self):
        self.configure('piloto',['prefeitura.relatorios.consultar'])
        with self.app.test_request_context():
            self.assertEqual(get_authenticated_redirect_endpoint(self.users['piloto']),'main.relatorios')

    def sidebar(self, response):
        self.assertEqual(response.status_code, 200)
        return response.get_data(as_text=True).split('id="appSidebar"', 1)[1].split('id="appContent"', 1)[0]

    def test_full_permissions_keep_the_three_original_sidebars_separate(self):
        permissions = [code for code in PERMISSION_CODES
                       if code.endswith('.consultar') and code != 'sistema.perfis.consultar']
        self.configure('admin', permissions)
        self.login('admin')
        prefeitura = self.sidebar(self.client.get('/relatorios'))
        agro = self.sidebar(self.client.get('/agro/admin'))
        financeiro = self.sidebar(self.client.get('/financeiro/empresas/ija'))
        for sidebar in (prefeitura, agro, financeiro):
            self.assertNotIn('Seus acessos', sidebar)
            self.assertNotIn('ti-menu-', sidebar)
        self.assertIn('menuPilotos', prefeitura)
        self.assertIn('bi-bar-chart-fill', prefeitura)
        self.assertIn('bi-box-seam-fill', prefeitura)
        self.assertNotIn('href="/agro', prefeitura)
        self.assertNotIn('menuRelacionamentosFinanceiro', prefeitura)
        for group in ('menuRelacionamentosAgro', 'menuComercialAgro', 'menuOperacionalAgro'):
            self.assertIn(group, agro)
            self.assertNotIn(group, prefeitura)
            self.assertNotIn(group, financeiro)
        self.assertIn('bi-briefcase-fill', agro)
        self.assertIn('bi-gear-fill', agro)
        for municipal_url in ('/relatorios', '/admin', '/pilotos', '/mapa-relatorio'):
            self.assertNotIn(f'href="{municipal_url}"', agro)
            self.assertNotIn(f'href="{municipal_url}"', financeiro)
        self.assertIn('menuRelacionamentosFinanceiro', financeiro)
        self.assertIn('menuComercialFinanceiro', financeiro)
        for operational_url in ('/agro/clientes', '/agro/os', '/agro/orcamentos'):
            self.assertNotIn(f'href="{operational_url}"', financeiro)

    def test_partial_agro_permissions_keep_only_the_authorized_original_groups(self):
        self.configure('admin', ['agro.mapeamentos.consultar'])
        self.login('admin')
        response = self.client.get('/agro/admin', follow_redirects=True)
        sidebar = self.sidebar(response)
        self.assertIn('menuComercialAgro', sidebar)
        self.assertIn('bi-briefcase-fill', sidebar)
        self.assertIn('Mapeamentos', sidebar)
        self.assertNotIn('menuRelacionamentosAgro', sidebar)
        self.assertNotIn('menuOperacionalAgro', sidebar)
        self.assertNotIn('href="/relatorios"', sidebar)

    def test_configured_finance_menu_hides_empty_groups_and_write_only_options(self):
        self.configure('financeiro', ['financeiro.configuracoes.consultar'])
        self.login('financeiro')
        sidebar = self.sidebar(self.client.get('/financeiro/empresas/ija'))
        self.assertIn('Configurações', sidebar)
        self.assertIn('Categorias', sidebar)
        self.assertNotIn('menuRelacionamentosFinanceiro', sidebar)
        self.assertNotIn('menuComercialFinanceiro', sidebar)
        self.assertNotIn('Nova Entrada Manual', sidebar)
        self.assertNotIn('Nova Saída Manual', sidebar)
        self.assertEqual(self.client.post('/agro/financeiro/configuracoes').status_code, 403)

    def test_templates_tolerate_an_older_navigation_context_without_relaxing_access(self):
        processors = self.app.template_context_processors[None]
        original = next(processor for processor in processors if processor.__name__ == 'inject_permissions')

        def older_context():
            context = original()
            context.pop('central_ti_area_homes')
            context.pop('central_ti_home_endpoint')
            return context

        compatible_processors = [older_context if processor is original else processor for processor in processors]
        with patch.dict(self.app.template_context_processors, {None: compatible_processors}):
            self.configure('admin', ['prefeitura.solicitacoes.consultar'])
            self.login('admin')
            self.assertEqual(self.client.get('/admin').status_code, 200)
            self.configure('piloto', ['prefeitura.relatorios.consultar'])
            self.login('piloto')
            response = self.client.get('/relatorios')
            self.assertEqual(response.status_code, 200)
            self.assertIn('bi-bar-chart-fill', self.sidebar(response))
            forbidden = self.client.get('/admin', headers={'Accept': 'text/html'})
            self.assertEqual(forbidden.status_code, 403)
            self.assertIn('Acesso negado', forbidden.get_data(as_text=True))
