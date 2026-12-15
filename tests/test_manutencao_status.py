"""Stages, control worksheets and elapsed times in a disposable maintenance database."""
from datetime import datetime, timedelta
from io import BytesIO
from pathlib import Path
import unittest

from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from openpyxl import load_workbook
from pypdf import PdfReader
import sqlalchemy as sa

from app.extensions import db
from app.models import ControlesRemotos, ManutencaoEquipamento, ManutencaoPecaUso, ManutencaoStatusHistorico
from app.modules.equipamentos.service import consulta_historico_manutencoes
from app.modules.equipamentos.status_manutencao import indicadores_manutencao, registrar_status_equipamento
from tests import test_manutencao_os as fixture
from tests.maintenance_helpers import worksheet_data


OPEN = "/equipamentos/manutencoes/nova"
HISTORY = "/equipamentos/manutencoes/historico"
QUEUE = "/equipamentos/em-manutencao"


class MaintenanceStageTests(unittest.TestCase):
    setUp = fixture.ManutencaoOsTests.setUp
    tearDown = fixture.ManutencaoOsTests.tearDown
    login = fixture.ManutencaoOsTests.login
    configure = fixture.ManutencaoOsTests.configure
    open_os = fixture.ManutencaoOsTests.open_os

    def test_transitions_use_authenticated_actor_and_only_committed_changes(self):
        self.assertIn("Selecione um status", self.open_os(status_equipamento="invalido").text)
        self.assertEqual(ManutencaoStatusHistorico.query.count(), 0)
        path = self.open_os().location
        order = ManutencaoEquipamento.query.one()
        self.assertEqual(order.status_equipamento, "aguardando_avaliacao")
        self.assertEqual(order.status_equipamento_em, order.aberta_em)
        self.assertEqual(order.historico_status[0].usuario_id, self.user.id)
        self.open_os(status_equipamento="em_manutencao")
        self.assertEqual(len(order.historico_status), 1)
        self.login("admin")
        data = worksheet_data(order, status_equipamento="aguardando_orcamento", usuario_nome="Outro nome")
        self.assertEqual(self.client.post(path, data=data).status_code, 302)
        self.assertIn("outra aba", self.client.post(path, data=data).text)
        self.assertIn("status do equipamento válido", self.client.post(path, data=worksheet_data(
            order, status_equipamento="invalido", complete=True,
        )).text)
        budget_at = order.status_equipamento_em
        for extra in ({"status_equipamento": "aguardando_orcamento"}, {}):
            self.assertEqual(self.client.post(path, data=worksheet_data(order, **extra)).status_code, 302)
        self.assertEqual(order.status_equipamento_em, budget_at)
        self.assertEqual([e.usuario_id for e in order.historico_status], [self.user.id, self.users["admin"].id])

        self.users["admin"].nome_uvis = "Nome atualizado"
        db.session.commit()
        self.assertEqual(order.historico_status[1].usuario_nome, "admin")
        self.login("manutencao")
        for etapa in ("em_manutencao", "concluida"):
            self.assertEqual(self.client.post(path, data=worksheet_data(order, status_equipamento=etapa)).status_code, 302)
        final_at = order.status_equipamento_em
        self.assertEqual((order.status, self.drones[0].status), ("aberta", "Em Manutenção"))
        completion = worksheet_data(order, complete=True, condicao_final="inapto", drone_testado="0")
        detail = self.client.post(path, data=completion).location
        self.assertEqual(self.client.post(path, data=completion).location, detail)
        self.assertEqual((order.status, self.drones[0].status), ("encerrada", "Inativo"))
        self.assertEqual([e.status_equipamento for e in order.historico_status],
                         ["aguardando_avaliacao", "aguardando_orcamento", "em_manutencao", "concluida"])
        self.assertEqual(order.status_equipamento_em, final_at)
        page = self.client.get(detail).text
        self.assertIn("Histórico de status", page)
        self.assertIn("text-bg-success", page)
        self.assertIn("Inapto para operação", page)

    def test_control_os_is_independent_and_filter_applies_to_history_and_export(self):
        local, foreign = [
            ControlesRemotos(drone_id=drone.id, prefeitura_id=drone.prefeitura_id, modelo="RC Plus",
                             renomacao=f"RC da oficina {drone.id}", numero_serie=f"RC-OFICINA-{drone.id}")
            for drone in self.drones
        ]
        self.peca.modelos_compativeis = "RC Plus"
        db.session.add_all([local, foreign])
        db.session.commit()
        opening = self.client.get(OPEN).text
        self.assertIn(local.renomacao, opening)
        self.assertNotIn(foreign.renomacao, opening)
        self.assertEqual(self.client.post(OPEN, data={"equipamento_id": foreign.id}).status_code, 404)
        self.assertEqual(self.client.get(f"{HISTORY}?equipamento_id={foreign.id}").status_code, 404)
        data = {"equipamento_id": local.id, "avarias_identificadas": "Joystick travado", "status_equipamento": "aguardando_orcamento"}
        path = self.client.post(OPEN, data=data).location
        control_order = ManutencaoEquipamento.query.one()
        self.assertEqual((control_order.controle_id, control_order.drone_id, self.drones[0].status), (local.id, None, "Ativo"))
        self.assertIn("Aguardando orçamento", self.client.get("/equipamentos/controles").text)
        self.assertIn(f"{HISTORY}?equipamento_id={local.id}", self.client.get(f"/equipamentos/controles/{local.id}/historico").text)
        self.assertIn("Dados do controle remoto", self.client.get(path).text)
        detail = f"/equipamentos/manutencoes/{control_order.id}"
        self.assertIn(path, self.client.get(detail).text)

        # Editing identification while a control is in the workshop must keep its OS accessible.
        cadastro = dict(modelo=local.modelo, renomacao="RC em reparo", numero_serie=local.numero_serie, drone_id=local.drone_id)
        self.assertEqual(self.client.post(f"/controles/{local.id}/editar", data=cadastro).status_code, 302)
        self.assertEqual(local.status, "Em Manutenção")
        self.open_os()
        drone_order = ManutencaoEquipamento.query.filter_by(drone_id=self.drones[0].id).one()
        for url in (QUEUE, HISTORY):
            page = self.client.get(f"{url}?status_equipamento=aguardando_orcamento").text.split("<tbody>", 1)[1].split("</tbody>", 1)[0]
            self.assertIn(control_order.numero_os, page)
            self.assertNotIn(drone_order.numero_os, page)
        response = self.client.post(path, data=worksheet_data(control_order, [(self.peca, 1)], complete=True))
        self.assertEqual(response.location, detail)
        self.assertEqual((local.status, self.drones[0].status), ("Ativo", "Em Manutenção"))
        self.assertEqual(ManutencaoPecaUso.query.one().controle_id, local.id)
        self.assertEqual(control_order.status_equipamento, "concluida")
        self.assertEqual(control_order.status_equipamento_em, control_order.encerrada_em)
        page = self.client.get(QUEUE + "?status_equipamento=concluida&q=RC+em+reparo")
        self.assertIn(detail, page.text)
        filtros = f"?equipamento_id={local.id}&status_equipamento=concluida"
        self.assertIn(control_order.numero_os, self.client.get(HISTORY + filtros).text)
        self.assertNotIn(control_order.numero_os, self.client.get(HISTORY + "?status_equipamento=em_manutencao").text)
        wb = load_workbook(BytesIO(self.client.get(HISTORY + "/excel" + filtros).data))
        self.assertEqual(wb.active.max_row, 3)
        self.assertIn("Controle remoto", list(wb.active.values)[2])
        events = list(wb["Histórico de status"].values)[2:]
        self.assertEqual([(row[0], row[2], row[4]) for row in events], [
            (control_order.numero_os, label, self.user.nome_uvis) for label in ("Aguardando orçamento", "Manutenção concluída")
        ])
        wb.close()
        pdf = self.client.get(detail + "/pdf")
        pdf_text = " ".join(page.extract_text() for page in PdfReader(BytesIO(pdf.data)).pages)
        pdf.close()
        self.assertIn("Controle remoto", pdf_text)
        self.assertIn("Histórico de status", pdf_text)

    def test_first_update_of_an_existing_order_starts_history_at_the_observed_stage(self):
        drone = self.drones[0]
        drone.status = "Em Manutenção"
        order = ManutencaoEquipamento(drone_id=drone.id, prefeitura_id=1, status="aberta", aberta_em=datetime(2025, 6, 2))
        db.session.add(order)
        db.session.commit()
        path = f"/equipamentos/{drone.id}/manutencao/pecas"
        self.assertIn("Nenhuma alteração de status registrada", self.client.get(path).text)
        self.assertEqual(self.client.post(path, data=worksheet_data(order)).status_code, 302)
        self.assertIsNone(order.status_equipamento)
        self.assertEqual(self.client.post(path, data=worksheet_data(order, status_equipamento="em_manutencao")).status_code, 302)
        event = ManutencaoStatusHistorico.query.one()
        self.assertEqual((event.status_equipamento, event.usuario_id), ("em_manutencao", self.user.id))
        self.assertGreater(event.alterado_em, order.aberta_em)
        self.configure(["prefeitura.equipamentos.consultar"])
        self.assertEqual(self.client.post(path, data=worksheet_data(order, status_equipamento="concluida")).status_code, 403)
        self.assertEqual(order.status_equipamento, "em_manutencao")
        self.assertEqual(ManutencaoStatusHistorico.query.count(), 1)

    def test_elapsed_times_sum_revisits_and_ignore_unfinished_or_unobserved_stages(self):
        base = datetime(2026, 12, 1, 8)

        def timeline(drone, stages, received=None):
            order = ManutencaoEquipamento(prefeitura_id=drone.prefeitura_id, drone_id=drone.id,
                aberta_em=base + timedelta(hours=stages[0][1]), recebido_em=received)
            db.session.add(order)
            for stage, hour in stages:
                registrar_status_equipamento(order, stage, self.user, base + timedelta(hours=hour))
            if order.status_equipamento == "concluida":
                order.status, order.encerrada_em = "encerrada", order.status_equipamento_em
            return order

        timeline(self.drones[0], [
            ("aguardando_avaliacao", 1), ("aguardando_orcamento", 3), ("em_manutencao", 6),
            ("aguardando_orcamento", 7), ("em_manutencao", 8), ("concluida", 10),
        ], base)
        timeline(self.drones[0], [("em_manutencao", 24), ("concluida", 28)])
        timeline(self.drones[0], [("aguardando_avaliacao", 32), ("aguardando_orcamento", 33), ("aguardando_avaliacao", 35)])
        timeline(self.drones[1], [("aguardando_avaliacao", 0), ("concluida", 100)])
        db.session.commit()
        result = indicadores_manutencao(consulta_historico_manutencoes(self.user))
        self.assertEqual([(m["duracao"], m["quantidade"]) for m in result],
                         [("2 h", 1), ("3 h", 2), ("3 h 30 min", 2), ("7 h", 2)])
        page = self.client.get(HISTORY + "?status_equipamento=aguardando_avaliacao").text
        self.assertIn("Sem dados", page)
        self.assertNotIn("3 h 30 min", page)


class MaintenanceStageMigrationTests(unittest.TestCase):
    def test_only_evidenced_closures_are_imported_and_existing_links_survive(self):
        cfg = Config()
        cfg.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "migrations"))
        migration = ScriptDirectory.from_config(cfg).get_revision("ab73e9c2105f").module
        engine = sa.create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        with engine.begin() as conn:
            sql = conn.exec_driver_sql
            sql("PRAGMA foreign_keys=ON")
            for table in ("drones", "veiculos", "controles_remotos"):
                sql(f"CREATE TABLE {table} (id INTEGER PRIMARY KEY)")
                sql(f"INSERT INTO {table} VALUES (1)")
            sql("CREATE TABLE usuarios (id INTEGER PRIMARY KEY, nome_uvis VARCHAR, login VARCHAR)")
            sql("INSERT INTO usuarios VALUES (1, 'Oficina', 'oficina')")
            single_equipment = (
                "(CASE WHEN drone_id IS NULL THEN 0 ELSE 1 END + "
                "CASE WHEN veiculo_id IS NULL THEN 0 ELSE 1 END + "
                "CASE WHEN controle_id IS NULL THEN 0 ELSE 1 END) = 1"
            )
            sql(f"""CREATE TABLE manutencoes_equipamentos (
                id INTEGER PRIMARY KEY, drone_id INTEGER REFERENCES drones, veiculo_id INTEGER REFERENCES veiculos,
                controle_id INTEGER REFERENCES controles_remotos,
                status VARCHAR, encerrada_em DATETIME, encerrada_por_id INTEGER REFERENCES usuarios,
                CONSTRAINT ck_manutencao_equipamento CHECK ({single_equipment})
            )""")
            sql(f"""CREATE TABLE manutencao_pecas_usadas (
                id INTEGER PRIMARY KEY, manutencao_id INTEGER REFERENCES manutencoes_equipamentos,
                drone_id INTEGER REFERENCES drones, veiculo_id INTEGER REFERENCES veiculos,
                controle_id INTEGER REFERENCES controles_remotos,
                CONSTRAINT ck_manutencao_peca_equipamento CHECK ({single_equipment})
            )""")
            sql("""INSERT INTO manutencoes_equipamentos VALUES
                (1, 1, NULL, NULL, 'aberta', NULL, NULL),
                (2, NULL, 1, NULL, 'encerrada', '2026-11-24 14:30:00', 1),
                (3, 1, NULL, NULL, 'encerrada', NULL, NULL),
                (4, NULL, NULL, 1, 'encerrada', '2026-11-25 14:30:00', 1)""")
            sql("INSERT INTO manutencao_pecas_usadas VALUES (1, 2, NULL, 1, NULL), (2, 4, NULL, NULL, 1)")
            with Operations.context(MigrationContext.configure(conn)):
                migration.upgrade()
                self.assertEqual(sql("SELECT id, status_equipamento FROM manutencoes_equipamentos ORDER BY id").all(),
                                 [(1, None), (2, "concluida"), (3, "concluida"), (4, "concluida")])
                self.assertEqual(sql("SELECT manutencao_id, alterado_em, usuario_nome FROM manutencao_status_historico ORDER BY manutencao_id").all(),
                                 [(2, "2026-11-24 14:30:00", "Oficina"), (4, "2026-11-25 14:30:00", "Oficina")])
                with self.assertRaises(sa.exc.IntegrityError):
                    sql("UPDATE manutencoes_equipamentos SET controle_id=1 WHERE id=1")
                with self.assertRaises(sa.exc.IntegrityError):
                    sql("UPDATE manutencoes_equipamentos SET status_equipamento='invalido' WHERE id=1")
                self.assertEqual(sql("SELECT manutencao_id, veiculo_id, controle_id FROM manutencao_pecas_usadas ORDER BY id").all(),
                                 [(2, 1, None), (4, None, 1)])
                self.assertEqual(sql("PRAGMA foreign_key_check").all(), [])
                migration.downgrade()
                ordem_columns = {col["name"] for col in sa.inspect(conn).get_columns("manutencoes_equipamentos")}
                self.assertNotIn("status_equipamento", ordem_columns)
                self.assertIn("controle_id", ordem_columns)
                self.assertEqual(sql("PRAGMA foreign_key_check").all(), [])
                self.assertEqual(sql("SELECT manutencao_id, veiculo_id, controle_id FROM manutencao_pecas_usadas ORDER BY id").all(),
                                 [(2, 1, None), (4, None, 1)])
