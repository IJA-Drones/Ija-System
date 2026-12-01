"""Vehicle worksheets, weekly defects and preventive plans in a disposable database."""
from datetime import datetime, timedelta
from io import BytesIO
import unittest

from openpyxl import load_workbook
from pypdf import PdfReader
from werkzeug.datastructures import MultiDict

from app.extensions import db
from app.models import (
    CentralTiUsuarioConfiguracao, ChecklistSemanalVeiculo, Equipe, EstoquePeca, ManutencaoEquipamento, ManutencaoPecaUso,
    Notificacao, PreventivaPlano, PreventivaRegistro, Usuario, Veiculos,
)
from app.modules.equipamentos.preventivas import today_local
from app.modules.piloto_checklists.service import save_piloto_checklist
from tests import test_manutencao_os as fixture
from tests.maintenance_helpers import worksheet_data


OPEN = "/equipamentos/manutencoes/nova"
HISTORY = "/equipamentos/manutencoes/historico"


class VehicleMaintenanceTests(unittest.TestCase):
    configure = fixture.ManutencaoOsTests.configure
    login = fixture.ManutencaoOsTests.login
    tearDown = fixture.ManutencaoOsTests.tearDown

    def setUp(self):
        fixture.ManutencaoOsTests.setUp(self)
        self.configure(self.permissions + ["prefeitura.veiculos.consultar", "prefeitura.veiculos.editar"])
        self.team = Equipe(nome_equipe="Oficina da frota", prefeitura_id=1)
        self.vehicle = Veiculos(
            modelo="Fiorino", renomacao="Frota teste", placa="OSV1A26", frota="PROPRIA",
            operacao="PMSP", prefeitura_id=1, equipe=self.team, km_atual=12345,
        )
        self.foreign = Veiculos(
            modelo="Fiorino", renomacao="Frota de outro município", placa="OSV2A26",
            frota="PROPRIA", operacao="PMSP", prefeitura_id=2,
        )
        self.part = EstoquePeca(
            prefeitura_id=1, modelo_peca="Pastilha", codigo_dji="FREIO-FIORINO",
            modelos_compativeis="FIORINO", quantidade=3,
        )
        db.session.add_all([self.vehicle, self.foreign, self.part])
        db.session.flush()
        self.checklist_user = Usuario(
            login="equipe.os", senha_hash="test-only", nome_uvis="Equipe Checklist",
            tipo_usuario="equipe_oceano", prefeitura_id=1, codigo_setor=str(self.team.id),
        )
        db.session.add(self.checklist_user)
        db.session.commit()

    def open_vehicle_os(self, **form):
        fields = {"equipamento_id": self.vehicle.id, "avarias_identificadas": "Ruído ao frear", **form}
        return self.client.post(OPEN, data=fields)

    def save_weekly_checklist(self, **fields):
        with self.app.test_request_context():
            save_piloto_checklist(self.checklist_user, MultiDict({
                "veiculo_id": str(self.vehicle.id), "assinatura_piloto": "assinatura de teste", **fields,
            }))
        return ChecklistSemanalVeiculo.query.filter_by(veiculo_id=self.vehicle.id).one()

    def test_manual_os_tracks_fleet_stock_and_exports_with_vehicle_scope(self):
        page = self.client.get(OPEN).text
        self.assertIn('label="Veículos"', page)
        self.assertIn(self.vehicle.placa, page)
        self.assertNotIn(self.foreign.placa, page)
        self.assertEqual(self.open_vehicle_os(equipamento_id=self.foreign.id).status_code, 404)

        response = self.open_vehicle_os(tipo_manutencao="corretiva")
        self.assertEqual(response.status_code, 302)
        path = response.location
        order = ManutencaoEquipamento.query.one()
        self.assertEqual(order.veiculo_id, self.vehicle.id)
        self.assertIsNone(order.drone_id)
        self.assertEqual(order.km_recebimento, 12345)
        self.assertEqual(self.vehicle.status, "Em Manutenção")
        self.assertIn("Dados do veículo", self.client.get(path).text)
        self.assertIn(path, self.client.get(f"/equipamentos/em-manutencao?q={self.vehicle.placa}").text)

        repaired = [(self.part, 2, "Par de pastilhas substituído")]
        self.assertEqual(self.client.post(path, data=worksheet_data(
            order, repaired, km_recebimento="12350",
        )).status_code, 302)
        self.assertEqual(self.part.quantidade, 3)
        self.assertEqual(ManutencaoPecaUso.query.count(), 0)
        invalid = self.client.post(path, data=worksheet_data(order, repaired, complete=True, km_recebimento="-1"))
        self.assertIn("quilometragem válida", invalid.text)
        self.assertEqual(self.part.quantidade, 3)

        completion = worksheet_data(order, repaired, complete=True, km_recebimento="12350")
        response = self.client.post(path, data=completion)
        self.assertEqual(response.status_code, 302)
        detail_path = response.location
        self.assertEqual(self.part.quantidade, 1)
        self.assertEqual(ManutencaoPecaUso.query.one().veiculo_id, self.vehicle.id)
        self.assertEqual(order.status, "encerrada")
        self.assertIsNotNone(self.vehicle.ultima_manutencao)
        self.assertEqual(self.vehicle.km_atual, 12345)
        self.assertIn("12350.0 km", self.client.get(detail_path).text)
        self.assertEqual(self.client.post(path, data=completion).location, detail_path)
        self.assertEqual(self.part.quantidade, 1)
        pdf = self.client.get(f"{detail_path}/pdf")
        self.assertEqual(pdf.mimetype, "application/pdf")
        pdf_text = " ".join(page.extract_text() for page in PdfReader(BytesIO(pdf.data)).pages)
        self.assertIn(self.vehicle.placa, pdf_text)
        self.assertIn("12350.0", pdf_text)
        pdf.close()
        export = self.client.get(f"{HISTORY}/excel?equipamento_id={self.vehicle.id}")
        workbook = load_workbook(BytesIO(export.data))
        row = list(workbook.active.values)[2]
        self.assertIn(self.vehicle.placa, row)
        self.assertIn(12350, row)
        workbook.close()

        self.configure(self.permissions)
        self.assertNotIn(self.vehicle.placa, self.client.get(OPEN).text)
        self.assertNotIn(order.numero_os, self.client.get(HISTORY).text)
        self.assertEqual(self.client.get(detail_path).status_code, 404)
        self.assertEqual(self.client.get(detail_path + "/pdf").status_code, 404)

    def test_weekly_defect_notifies_only_maintenance_and_prefills_os_once(self):
        other_maintenance = Usuario(
            nome_uvis="Outra oficina", login="manutencao.outro.municipio", senha_hash="test-only",
            tipo_usuario="manutencao", prefeitura_id=2,
        )
        db.session.add(other_maintenance)
        db.session.commit()
        fields = {"freio_pe": "0", "condicao_embreagem_freios": "Pedal baixo"}
        checklist = self.save_weekly_checklist(**fields)
        self.assertEqual(ManutencaoEquipamento.query.count(), 0)
        alert = Notificacao.query.filter_by(checklist_veiculo_id=checklist.id).one()
        self.assertEqual(alert.usuario_id, self.user.id)
        self.assertIn(self.vehicle.placa, alert.titulo)
        alert_url = f"/notificacoes/{alert.id}/ler"

        self.login("dev")
        self.assertEqual(self.client.get(alert_url).status_code, 404)
        self.login("manutencao")
        self.assertIn(alert.titulo, self.client.get("/notificacoes").text)
        response = self.client.get(alert_url, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn("Freio do pé", response.text)
        self.assertIn("Pedal baixo", response.text)
        self.assertEqual(ManutencaoEquipamento.query.count(), 0)
        self.save_weekly_checklist(**fields)
        self.assertEqual(Notificacao.query.filter_by(checklist_veiculo_id=checklist.id).count(), 1)
        self.assertIsNotNone(alert.lida_em)

        self.assertEqual(self.open_vehicle_os(
            equipamento_id=self.drones[0].id, checklist_veiculo_id=checklist.id,
        ).status_code, 404)
        order_form = {
            "checklist_veiculo_id": checklist.id, "tipo_manutencao": "corretiva",
            "avarias_identificadas": alert.mensagem,
        }
        self.vehicle.km_atual += 500
        db.session.commit()
        first = self.open_vehicle_os(**order_form)
        self.assertEqual(first.status_code, 302)
        self.assertEqual(self.open_vehicle_os(**order_form).location, first.location)
        order = ManutencaoEquipamento.query.one()
        self.assertEqual(order.checklist_veiculo_id, checklist.id)
        self.assertEqual(order.km_recebimento, 12345)
        self.assertIn("Pedal baixo", order.avarias_identificadas)
        self.save_weekly_checklist()
        self.assertIsNotNone(alert.apagada_em)
        self.assertNotIn(alert.titulo, self.client.get("/notificacoes").text)

    def test_urgent_vehicle_checklist_notifies_maintenance_and_dev_until_corrected(self):
        db.session.add(Usuario(
            nome_uvis="Outra oficina", login="manutencao.outra", senha_hash="test-only",
            tipo_usuario="manutencao", prefeitura_id=2,
        ))
        db.session.commit()
        self.users["equipe_oceano"] = self.checklist_user
        self.login("equipe_oceano")
        response = self.client.post("/piloto/checklists/semanais", data={
            "veiculo_id": self.vehicle.id, "assinatura_piloto": "assinatura de teste",
            "pneus": "0", "condicao_pneus_estepe": "Pneu dianteiro furado",
        })
        self.assertEqual(response.status_code, 302)
        with self.client.session_transaction() as session:
            self.assertTrue(any(
                category == "danger" and "urgência" in message.lower() and "Pneus" in message
                for category, message in session["_flashes"]
            ))

        checklist = ChecklistSemanalVeiculo.query.one()
        alerts = Notificacao.query.filter_by(checklist_veiculo_id=checklist.id)
        by_user = {alert.usuario_id: alert for alert in alerts}
        self.assertEqual(set(by_user), {self.user.id, self.users["dev"].id})
        self.assertEqual(Notificacao.query.filter_by(usuario_id=self.users["dev"].id, apagada_em=None).count(), 1)
        for role in ("manutencao", "dev"):
            self.login(role)
            alert = by_user[self.users[role].id]
            self.assertIn("urgência", alert.titulo.lower())
            self.assertIn(self.vehicle.placa, alert.titulo)
            self.assertIn("Pneus", alert.mensagem)
            self.assertIn(alert.titulo, self.client.get("/notificacoes").text)
            self.assertEqual(self.client.get(f"/notificacoes/{alert.id}/ler", follow_redirects=True).status_code, 200)
        maintenance_alert = by_user[self.user.id]
        self.assertEqual(self.client.get(f"/notificacoes/{maintenance_alert.id}/ler").status_code, 404)

        self.save_weekly_checklist(pneus="0", condicao_pneus_estepe="Pneu dianteiro furado")
        self.assertEqual(alerts.count(), 2)
        self.assertTrue(all(alert.lida_em for alert in alerts))

        self.login("admin")
        edit_url = f"/admin/checklists/veiculo/{checklist.id}/editar"
        response = self.client.post(edit_url, data={"pneus": "1", "freio_pe": "0"})
        self.assertEqual(response.status_code, 302)
        self.assertIsNotNone(by_user[self.users["dev"].id].apagada_em)
        regular = alerts.filter_by(apagada_em=None).one()
        self.assertEqual(regular.usuario_id, self.user.id)
        self.assertIn("pendência", regular.titulo.lower())
        self.assertIn("Freio do pé", regular.mensagem)

        response = self.client.post(edit_url, data={"pneus": "0"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(alerts.filter_by(apagada_em=None).count(), 2)
        self.assertTrue(all(alert.lida_em is None for alert in alerts))
        for url in (response.location, "/admin/checklists/semanais"):
            page = self.client.get(url)
            self.assertEqual(page.status_code, 200)
            self.assertIn("urgência", page.text.lower())
            self.assertIn("alert-danger", page.text)

    def test_coolant_level_labels_and_alert_delivery_on_weekly_checklist_submission(self):
        self.users["equipe_oceano"] = self.checklist_user
        self.login("equipe_oceano")
        path = "/piloto/checklists/semanais"
        page = self.client.get(path)
        self.assertEqual(page.status_code, 200)
        item = "Nível do líquido de arrefecimento (com o motor frio)"
        self.assertIn(f">{item}<", page.text)
        self.assertIn(f'aria-label="{item}"', page.text)
        for radio, value, label in (("ok", "1", "Nível normal"), ("na", "0", "Nível baixo")):
            self.assertRegex(page.text, rf'name="agua_radiador"\s+id="agua_radiador_{radio}"\s+value="{value}"')
            self.assertIn(f'for="agua_radiador_{radio}">{label}</label>', page.text)

        data = {"veiculo_id": self.vehicle.id, "assinatura_piloto": "assinatura de teste"}
        low = self.client.post(path, data={
            **data, "agua_radiador": "0", "condicao_itens_manutencao": "Abaixo do mínimo",
        })
        self.assertEqual(low.status_code, 302)
        checklist = ChecklistSemanalVeiculo.query.one()
        self.assertIs(checklist.agua_radiador, False)
        alerts = Notificacao.query.filter_by(checklist_veiculo_id=checklist.id, apagada_em=None)
        self.assertCountEqual([n.usuario_id for n in alerts], [self.users["dev"].id, self.user.id])
        for alert in alerts:
            self.assertTrue(alert.urgencia_checklist)
            self.assertIn(item, alert.mensagem)

        self.login("admin")
        edit = self.client.get(f"/admin/checklists/veiculo/{checklist.id}/editar")
        self.assertIn(f'for="agua_radiador">{item}</label>', edit.text)
        self.assertIn('value="0" selected>Nível baixo</option>', edit.text)
        week = checklist.data_registro.date() - timedelta(days=checklist.data_registro.weekday())
        detail_path = f"/admin/checklists/semanais/equipe/{self.team.id}/{week.isoformat()}"
        self.assertIn(f"{item} · Nível baixo · URGÊNCIA", self.client.get(detail_path).text)

        self.login("equipe_oceano")
        normal = self.client.post(path, data={**data, "agua_radiador": "1"})
        self.assertEqual(normal.status_code, 302)
        self.assertIs(ChecklistSemanalVeiculo.query.one().agua_radiador, True)
        self.assertEqual(alerts.count(), 0)
        self.login("admin")
        self.assertIn(f"{item} · Nível normal", self.client.get(detail_path).text)

    def test_maintenance_with_checklist_consultation_can_open_urgent_alert(self):
        self.configure(["prefeitura.checklists.consultar"])
        checklist = self.save_weekly_checklist(luz_painel="0")
        alert = Notificacao.query.filter_by(checklist_veiculo_id=checklist.id, usuario_id=self.user.id).one()
        open_alert = f"/notificacoes/{alert.id}/ler"
        response = self.client.get(open_alert, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn(self.vehicle.placa, response.text)
        self.assertIn("Luz do painel", response.text)

        self.configure(["prefeitura.equipamentos.consultar"])
        self.save_weekly_checklist(oleo_motor="0")
        self.assertIsNone(alert.lida_em)
        response = self.client.get(open_alert)
        self.assertEqual((response.status_code, response.location), (302, "/notificacoes"))
        self.assertIsNotNone(alert.lida_em)
        for path in (OPEN, "/admin/checklists/semanais", "/veiculos"):
            self.assertEqual(self.client.get(path).status_code, 403)

    def test_notification_center_recovers_missing_and_legacy_urgent_checklist_alerts(self):
        self.app.config["CENTRAL_TI_USER_PERMISSIONS_ENABLED"] = True
        db.session.add(CentralTiUsuarioConfiguracao(usuario_id=self.users["dev"].id, versao=2))
        local = ChecklistSemanalVeiculo(veiculo=self.vehicle, equipe=self.team, km_leitura=1000, pneus=False)
        foreign = ChecklistSemanalVeiculo(veiculo=self.foreign, km_leitura=2000, estepe=False)
        db.session.add_all([local, foreign])
        db.session.flush()
        legacy = Notificacao(
            usuario_id=self.user.id, checklist_veiculo_id=local.id,
            titulo=f"Pendências no checklist · {self.vehicle.placa}", mensagem="Pneus",
            lida_em=datetime(2026, 1, 1),
        )
        reminder = Notificacao(usuario_id=self.user.id, titulo="Lembrete comum de teste",
                               criada_em=datetime.now() + timedelta(days=1))
        db.session.add_all([legacy, reminder])
        db.session.commit()
        local_title = f"URGÊNCIA no checklist · {self.vehicle.placa}"
        foreign_title = f"URGÊNCIA no checklist · {self.foreign.placa}"

        for role in ("manutencao", "dev"):
            with self.subTest(role=role):
                self.login(role)
                page = self.client.get("/notificacoes")
                self.assertEqual(page.status_code, 200)
                self.assertIn(local_title, page.text, "A central deve mostrar a urgência já salva.")
                self.assertIn("Pneus", page.text)
                self.assertLess(page.text.index(local_title), page.text.index(reminder.titulo))
                own_alerts = Notificacao.query.filter_by(usuario_id=self.users[role].id)
                if role == "manutencao":
                    self.assertNotIn(foreign_title, page.text)
                    self.assertIsNone(own_alerts.filter_by(checklist_veiculo_id=foreign.id).first())
                else:
                    self.assertIn(foreign_title, page.text)

                linked = own_alerts.filter_by(checklist_veiculo_id=local.id)
                alert = linked.one()
                if role == "manutencao":
                    self.assertEqual(alert.id, legacy.id)
                self.assertIsNone(alert.lida_em)
                clicked = self.client.get(f"/notificacoes/{alert.id}/ler")
                self.assertEqual(clicked.status_code, 302)
                if role == "dev":
                    self.assertEqual(clicked.location, "/notificacoes")
                    self.assertEqual(self.client.get(OPEN).status_code, 403)
                seen = alert.lida_em
                self.assertIsNotNone(seen)
                self.assertIn(local_title, self.client.get("/notificacoes").text)
                self.assertEqual(linked.one().lida_em, seen)

        self.login("admin")
        response = self.client.post(f"/admin/checklists/veiculo/{local.id}/editar", data={"pneus": "1"})
        self.assertEqual(response.status_code, 302)
        for role in ("dev", "manutencao"):
            self.login(role)
            self.assertNotIn(local_title, self.client.get("/notificacoes").text)
        alerts = Notificacao.query.filter_by(checklist_veiculo_id=local.id)
        self.assertEqual(alerts.count(), 2)
        self.assertEqual(alerts.filter_by(apagada_em=None).count(), 0)

    def test_notification_center_skips_superseded_checklists_and_preserves_dismissal(self):
        current_time = datetime.now()
        old = ChecklistSemanalVeiculo(veiculo=self.vehicle, equipe=self.team, km_leitura=1000,
                                      luz_painel=False, data_registro=current_time - timedelta(weeks=1))
        latest = ChecklistSemanalVeiculo(veiculo=self.vehicle, equipe=self.team, km_leitura=1100,
                                         data_registro=current_time)
        db.session.add_all([old, latest])
        db.session.commit()
        self.assertEqual(self.client.get("/notificacoes").status_code, 200)
        self.assertEqual(Notificacao.query.filter_by(checklist_veiculo_id=old.id).count(), 0)

        latest.luz_painel = False
        db.session.commit()
        bell = self.client.get("/veiculos/menu")
        self.assertEqual(bell.status_code, 200)
        self.assertIn('aria-label="Notificações (1 não lida)"', bell.text,
                      "O sino deve indicar a urgência antes da abertura da central.")
        self.assertEqual(self.client.get("/notificacoes").status_code, 200)
        own_alerts = Notificacao.query.filter_by(checklist_veiculo_id=latest.id, usuario_id=self.user.id)
        alert = own_alerts.one()
        self.assertEqual(self.client.post(f"/notificacoes/{alert.id}/excluir").status_code, 302)
        self.assertNotIn(alert.titulo, self.client.get("/notificacoes").text)
        self.assertIsNotNone(own_alerts.one().apagada_em)
        self.assertEqual(Notificacao.query.filter_by(checklist_veiculo_id=old.id).count(), 0)

    def test_preventive_alert_starts_a_vehicle_or_drone_os_after_confirmation(self):
        today = today_local()
        for equipment in (self.vehicle, self.drones[0]):
            detail = f"/equipamentos/preventivas/{equipment.id}"
            response = self.client.post(detail, data={
                "acao": "configurar", "versao": "0", "intervalo": "60",
                "ultima_realizada_em": (today - timedelta(days=60)).isoformat(),
            })
            self.assertEqual(response.status_code, 302)
            self.client.get("/notificacoes")
            alert = Notificacao.query.filter_by(link=detail, apagada_em=None, usuario_id=self.user.id).one()
            page = self.client.get(f"/notificacoes/{alert.id}/ler", follow_redirects=True)
            self.assertIn("Abrir OS preventiva", page.text)
            self.assertIn(f"{OPEN}?equipamento_id={equipment.id}&amp;tipo_manutencao=preventiva", page.text)
            form = self.client.get(f"{OPEN}?equipamento_id={equipment.id}&tipo_manutencao=preventiva")
            self.assertIn('value="preventiva" selected', form.text)
            self.assertIn("Manutenção preventiva programada.", form.text)
            plan = PreventivaPlano.query.filter_by(equipamento_id=equipment.id).one()
            self.assertEqual(plan.ultima_realizada_em, today - timedelta(days=60))

            order_key = {"veiculo_id": equipment.id} if equipment is self.vehicle else {"drone_id": equipment.id}
            self.assertIsNone(ManutencaoEquipamento.query.filter_by(**order_key).first())
            opened = self.client.post(OPEN, data={
                "equipamento_id": equipment.id, "avarias_identificadas": "Revisão programada",
                "tipo_manutencao": "preventiva",
            })
            self.assertEqual(opened.status_code, 302)
            order = ManutencaoEquipamento.query.filter_by(**order_key).one()
            self.assertEqual(order.tipo_manutencao, "preventiva")
            self.assertEqual(self.client.post(opened.location, data=worksheet_data(
                order, complete=True, tipo_manutencao="preventiva",
            )).status_code, 302)
            self.assertIn(order.numero_os, self.client.get(detail).text)
            response = self.client.post(detail, data={
                "acao": "concluir", "versao": str(plan.versao), "realizada_em": today.isoformat(),
                "descricao": "Revisão programada realizada", "manutencao_id": str(order.id),
            })
            self.assertEqual(response.status_code, 302)
            self.assertEqual(plan.ultima_realizada_em, today)
            self.assertIsNotNone(PreventivaRegistro.query.filter_by(manutencao_id=order.id).first())
