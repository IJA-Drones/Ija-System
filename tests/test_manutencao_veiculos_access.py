"""Vehicle consultation for maintenance, using disposable SQLite only."""
import re
import unittest
from datetime import datetime
from io import BytesIO

from flask import g
from markupsafe import Markup
from openpyxl import load_workbook

from app.extensions import db
from app.models import Abastecimento, LogVeiculo, Prefeitura, Usuario, Veiculos
from app.modules.gestao_ti.service import save_configurations
from tests import test_central_ti as central_fixture


class ManutencaoVeiculosAccessTests(unittest.TestCase):
    tearDown = central_fixture.CentralTiTests.tearDown
    login = central_fixture.CentralTiTests.login

    def setUp(self):
        central_fixture.CentralTiTests.setUp(self)
        self.app.config.update(CENTRAL_TI_ENFORCE_PERMISSIONS=True, REDGPS_SYNC_ENABLED=False)
        db.session.add_all([
            Prefeitura(id=1, nome='Município teste', slug='municipio-teste'),
            Prefeitura(id=2, nome='Outro município', slug='outro-municipio'),
        ])
        user = Usuario(nome_uvis='Manutenção teste', login='maintenance-test', senha_hash='test-only',
                       tipo_usuario='manutencao', prefeitura_id=1, trabalha_oceano_azul=True)
        db.session.add(user)
        self.users['manutencao'] = user
        self.vehicles = []
        for tenant in (1, 2):
            vehicle = Veiculos(modelo=f'Veículo teste {tenant}', renomacao=f'Veículo teste {tenant}',
                               placa=f'TST{tenant}A11',
                               prefeitura_id=tenant, status='Ativo', operacao='PMSP', frota='PROPRIA')
            db.session.add(vehicle)
            db.session.flush()
            db.session.add(LogVeiculo(veiculo_id=vehicle.id, km_inicial=100,
                                      data_registro=datetime(2026, 11, 24)))
            self.vehicles.append(vehicle)
        db.session.commit()
        self.permissions = ['prefeitura.veiculos.consultar', 'prefeitura.veiculos.exportar',
                            'prefeitura.logs_veiculos.consultar', 'prefeitura.logs_veiculos.exportar',
                            'prefeitura.checklists.consultar']
        self.configure(self.permissions)
        self.login('manutencao')

    def configure(self, permissions):
        from app.models import CentralTiPerfilConfiguracao
        row = db.session.get(CentralTiPerfilConfiguracao, 'manutencao')
        save_configurations(self.users['dev'], {'profiles': [{
            'id': 'manutencao', 'version': row.versao if row else 0,
            'areas': ['prefeitura'], 'permissions': permissions,
        }]})
        g.pop('_central_ti_permissions', None)

    def test_vehicle_menu_shows_all_authorized_admin_consultations(self):
        response = self.client.get('/veiculos/menu')
        self.assertEqual(response.status_code, 200)
        for path in ('/veiculos', '/veiculos/logs', '/veiculos/limpezas', '/veiculos/rastreamento',
                     '/veiculos/limpeza/alertas', '/admin/checklists/semanais'):
            self.assertIn(f'href="{path}"', response.text)

    def test_consultations_and_exports_open_without_admin_identity(self):
        for path in ('/veiculos', '/veiculos/logs', '/veiculos/limpezas', '/veiculos/rastreamento?cached=1',
                     '/veiculos/rastreamento/dados?cached=1', '/veiculos/limpeza/alertas',
                     '/admin/checklists/semanais', '/veiculos?export=xlsx', '/veiculos/logs/exportar'):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 200)

    def test_log_list_shows_shift_opening_and_recorded_closing_in_first_cell(self):
        log = LogVeiculo.query.filter_by(veiculo_id=self.vehicles[0].id).one()
        log.data_registro = datetime(2026, 11, 23, 21, 45)
        log.abastecimentos_detalhados.append(Abastecimento(
            data_hora=datetime(2026, 11, 24, 7), km_registro=123,
            tipo_abastecimento='Gasolina', litros=8, foto_nf_path='teste.jpg'))
        for final_km, closed_at in ((125, datetime(2026, 11, 24, 6, 12)), (125, None), (None, None)):
            with self.subTest(final_km=final_km, closed_at=closed_at):
                log.km_final = final_km
                log.encerrado_em = closed_at
                db.session.commit()
                response = self.client.get('/veiculos/logs')
                self.assertEqual(response.status_code, 200)
                first_cell = re.search(r'<tbody>\s*<tr\b[^>]*>\s*<td\b[^>]*>(.*?)</td>',
                                       response.text, re.DOTALL)
                self.assertIsNotNone(first_cell)
                text = Markup(first_cell.group(1)).striptags()
                self.assertIn('Turno aberto 23/11/2026 21:45', text)
                self.assertIn('Última movimentação 24/11/2026 07:00', text)
                if final_km is None:
                    self.assertNotIn('Turno encerrado', text)
                elif closed_at is None:
                    self.assertIn('Turno encerrado Horário não registrado', text)
                else:
                    self.assertIn('Turno encerrado 24/11/2026 06:12', text)

    def test_log_export_shows_final_odometer_or_open_shift_label(self):
        vehicle_id = self.vehicles[0].id
        db.session.add_all([
            LogVeiculo(veiculo_id=vehicle_id, km_inicial=0, km_final=0),
            LogVeiculo(veiculo_id=vehicle_id, km_inicial=75, km_final=99.75,
                       abastecimentos_detalhados=[Abastecimento(
                           km_registro=80, tipo_abastecimento='Gasolina', litros=8,
                           valor_total=40, foto_nf_path='teste.jpg')]),
        ])
        db.session.commit()

        response = self.client.get('/veiculos/logs/exportar')
        self.assertEqual(response.status_code, 200)
        workbook = load_workbook(BytesIO(response.data))
        sheet = workbook['Detalhamento']
        headers, *rows = sheet.values
        final = headers.index('KM Final')
        total = headers.index('KM Total do Veículo')
        self.assertEqual(total, headers.index('KM Rodado') + 1)
        self.assertCountEqual([(row[final], row[total]) for row in rows],
                              [(None, 'Turno em aberto'), (0, 0), (99.75, 99.75)])
        fuel_row = next(dict(zip(headers, row)) for row in rows if row[final] == 99.75)
        self.assertEqual(fuel_row['Abasteceu'], 'SIM')
        self.assertEqual(fuel_row['Litros'], 8)
        self.assertEqual(fuel_row['Valor Abastecimento (R$)'], 40)
        self.assertEqual(sheet['P2'].value, '=IF(OR(N2="",N2=0),"",O2/N2)')
        self.assertEqual(sheet['Q2'].value, '=IF(OR(I2="",I2=0),"",O2/I2)')
        summary = workbook['Resumo (Médias)']
        self.assertEqual(summary['D5'].value, '=SUM(Detalhamento!O2:O4)')
        self.assertEqual(summary['D13'].value, '=AVERAGEIF(Detalhamento!Q2:Q4,">0")')
        self.assertEqual(summary['D15'].value, '=SUM(Detalhamento!W2:W4)')

    def test_empty_log_export_includes_total_odometer_header(self):
        response = self.client.get('/veiculos/logs/exportar', query_string={'q': 'sem-correspondencia'})
        self.assertEqual(response.status_code, 200)
        sheet = load_workbook(BytesIO(response.data))['Detalhamento']
        self.assertEqual(sheet.max_row, 1)
        self.assertIn('KM Total do Veículo', next(sheet.values))

    def test_vehicle_and_log_details_remain_inside_the_municipality(self):
        response = self.client.get('/veiculos')
        self.assertIn(self.vehicles[0].placa, response.text)
        self.assertNotIn(self.vehicles[1].placa, response.text)
        self.assertEqual(self.client.get(f'/veiculos/logs/veiculo/{self.vehicles[0].id}').status_code, 200)
        self.assertEqual(self.client.get(f'/veiculos/logs/veiculo/{self.vehicles[1].id}').status_code, 403)

    def test_revoked_checklists_disappear_from_vehicle_menu(self):
        self.configure([p for p in self.permissions if p != 'prefeitura.checklists.consultar'])
        response = self.client.get('/veiculos/menu')
        self.assertNotIn('href="/admin/checklists/semanais"', response.text)
        self.assertEqual(self.client.get('/admin/checklists/semanais').status_code, 403)

    def test_revoked_logs_disappear_from_vehicle_menu(self):
        self.configure([p for p in self.permissions if not p.startswith('prefeitura.logs_veiculos.')])
        response = self.client.get('/veiculos/menu')
        self.assertNotIn('href="/veiculos/logs"', response.text)
        self.assertEqual(self.client.get('/veiculos/logs').status_code, 403)

    def test_consultation_does_not_grant_administrative_mutations(self):
        for path in ('/veiculos/cadastrar', f'/veiculos/{self.vehicles[0].id}/editar',
                     '/admin/veiculos/logs-excluidos'):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 403)


if __name__ == '__main__':
    unittest.main()
