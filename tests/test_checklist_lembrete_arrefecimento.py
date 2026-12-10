from datetime import date, datetime, timedelta, timezone
import unittest
from unittest.mock import patch

from apscheduler.schedulers.background import BackgroundScheduler

from app.extensions import db
from app.models import Equipe, EquipePiloto, Notificacao, Pilotos, Prefeitura, Usuario
from app.modules.piloto_checklists.lembretes import agendar_lembretes_checklist, sincronizar_lembretes_checklist
from tests import test_central_ti as fixture


SEGUNDA_UTC = datetime(2026, 12, 7, 3, tzinfo=timezone.utc)


class LembreteArrefecimentoTests(unittest.TestCase):
    tearDown = fixture.CentralTiTests.tearDown
    login = fixture.CentralTiTests.login

    def setUp(self):
        with patch("app.modules.backup.routes.start_daily_backup_scheduler"):
            fixture.CentralTiTests.setUp(self)
        db.session.add_all([Prefeitura(id=i, nome=f"Cidade {i}", slug=f"cidade-{i}") for i in (1, 2)])
        self.team = Equipe(nome_equipe="Equipe operacional", prefeitura_id=1, ativa=True)
        pilot = Pilotos(nome_piloto="Piloto titular", prefeitura_id=1)
        self.pilot_user = self.users["piloto"]
        self.pilot_user.prefeitura_id = 1
        self.pilot_user.piloto = pilot
        db.session.add(EquipePiloto(equipe=self.team, piloto=pilot, papel="piloto"))
        db.session.commit()

    def add_pilot(self, login, team, *, role="piloto", tenant=1):
        pilot = Pilotos(nome_piloto=login, prefeitura_id=1)
        user = Usuario(nome_uvis=login, login=login, senha_hash="test-only", tipo_usuario="piloto",
                       prefeitura_id=tenant, piloto=pilot)
        db.session.add(user)
        if team is not None:
            db.session.add(EquipePiloto(equipe=team, piloto=pilot, papel=role))
        return user

    def test_eligible_pilots_receive_one_reminder_per_monday_in_sao_paulo(self):
        auxiliary = self.add_pilot("auxiliar", self.team, role="auxiliar", tenant=None)
        inactive = Equipe(nome_equipe="Equipe inativa", prefeitura_id=1, ativa=False)
        other_tenant = Equipe(nome_equipe="Outra prefeitura", prefeitura_id=2, ativa=True)
        self.add_pilot("inativo", inactive)
        self.add_pilot("sem-equipe", None)
        self.add_pilot("prefeitura-divergente", other_tenant)
        self.users["dev"].piloto = self.pilot_user.piloto
        db.session.commit()

        def sync(now, user=None):
            count = sincronizar_lembretes_checklist(agora=now, usuario_id=user.id if user else None)
            db.session.commit()
            return count

        self.assertEqual(sync(SEGUNDA_UTC - timedelta(seconds=1)), 0)
        self.assertEqual(sync(SEGUNDA_UTC, self.pilot_user), 1)
        self.assertEqual(sync(SEGUNDA_UTC + timedelta(days=1, seconds=-1)), 1)
        reminders = Notificacao.query.filter_by(semana_lembrete_checklist=date(2026, 12, 7))
        self.assertCountEqual([r.usuario_id for r in reminders], [self.pilot_user.id, auxiliary.id])
        first = reminders.filter_by(usuario_id=self.pilot_user.id).one()
        seen_at = datetime(2026, 12, 7, 10, 30)
        first.lida_em = seen_at
        db.session.commit()
        self.assertEqual(sync(SEGUNDA_UTC + timedelta(hours=16)), 0)
        self.assertEqual(sync(SEGUNDA_UTC + timedelta(days=1)), 0)
        self.assertEqual(sync(SEGUNDA_UTC + timedelta(weeks=1)), 2)
        self.assertEqual(first.lida_em, seen_at)
        next_reminders = Notificacao.query.filter_by(semana_lembrete_checklist=date(2026, 12, 14))
        self.assertEqual(next_reminders.filter_by(lida_em=None).count(), 2)
        self.assertEqual(Notificacao.query.count(), 4)

    @patch("app.modules.piloto_checklists.lembretes.now_brazil_naive", return_value=datetime(2026, 12, 7, 0))
    def test_scheduled_job_delivers_to_an_offline_pilot_and_retries_without_duplicates(self, _clock):
        test_scheduler = BackgroundScheduler(timezone="UTC")
        with (
            patch("app.modules.piloto_checklists.lembretes.scheduler", test_scheduler),
            patch.object(test_scheduler, "start"),
        ):
            agendar_lembretes_checklist(self.app)
        job = test_scheduler.get_job("lembrete_arrefecimento_pilotos")
        self.assertIsNotNone(job)
        sunday = SEGUNDA_UTC - timedelta(minutes=1)
        self.assertEqual(job.trigger.get_next_fire_time(None, sunday), SEGUNDA_UTC)
        tuesday = SEGUNDA_UTC + timedelta(days=1)
        self.assertEqual(job.trigger.get_next_fire_time(None, tuesday), SEGUNDA_UTC + timedelta(weeks=1))
        job.func()
        job.func()
        reminder = Notificacao.query.one()
        self.assertEqual(reminder.usuario_id, self.pilot_user.id)
        self.assertEqual(reminder.semana_lembrete_checklist, date(2026, 12, 7))

    @patch("app.modules.piloto_checklists.lembretes.now_brazil_naive", return_value=datetime(2026, 12, 7, 9))
    def test_pilot_finds_the_personal_cold_engine_reminder_and_can_open_the_checklist(self, _clock):
        self.users["auxiliar"] = self.add_pilot("outro-piloto", self.team, role="auxiliar")
        db.session.commit()
        self.login("piloto")
        home = self.client.get("/piloto/os")
        self.assertEqual(home.status_code, 200)
        self.assertIn('href="/notificacoes"', home.text)
        self.assertIn('aria-label="Notificações (1 não lida)"', home.text)
        reminders = Notificacao.query.filter_by(semana_lembrete_checklist=date(2026, 12, 7))
        reminder = reminders.filter_by(usuario_id=self.pilot_user.id).one()
        inbox = self.client.get("/notificacoes")
        self.assertEqual(inbox.status_code, 200)
        content = (reminder.titulo + " " + reminder.mensagem).lower()
        self.assertIn("nível do líquido de arrefecimento", content)
        self.assertIn("motor frio", content)
        open_url = f"/notificacoes/{reminder.id}/ler"
        for page in (home, inbox):
            self.assertIn(reminder.titulo, page.text)
            self.assertIn(reminder.mensagem, page.text)
            self.assertIn(f'href="{open_url}"', page.text)
        for role in ("admin", "auxiliar"):
            self.login(role)
            self.assertEqual(self.client.get(open_url).status_code, 404)
        self.login("piloto")
        clicked = self.client.get(open_url)
        self.assertEqual(clicked.status_code, 302)
        self.assertTrue(clicked.location.startswith("/piloto/checklists/semanais"))
        self.assertEqual(self.client.get(clicked.location).status_code, 200)
        self.assertIsNotNone(reminder.lida_em)
        self.assertNotIn(reminder.mensagem, self.client.get("/piloto/os").text)
        self.assertEqual(reminders.count(), 1)
        self.login("auxiliar")
        self.assertEqual(self.client.get("/notificacoes").status_code, 200)
        self.assertIsNone(reminders.filter_by(usuario_id=self.users["auxiliar"].id).one().lida_em)

    @patch("app.modules.piloto_checklists.lembretes.now_brazil_naive")
    def test_home_hides_dismissed_reminders_and_unread_reminders_from_previous_days(self, clock):
        self.login("piloto")
        clock.return_value = datetime(2026, 12, 7, 10)
        self.client.get("/piloto/os")
        first = Notificacao.query.one()
        self.assertEqual(self.client.post(f"/notificacoes/{first.id}/excluir").status_code, 302)
        self.assertNotIn(first.mensagem, self.client.get("/piloto/os").text)

        clock.return_value += timedelta(weeks=1)
        home = self.client.get("/piloto/os")
        second = Notificacao.query.filter_by(semana_lembrete_checklist=clock.return_value.date()).one()
        self.assertIn(second.mensagem, home.text)
        clock.return_value += timedelta(days=1)
        self.assertNotIn(second.mensagem, self.client.get("/piloto/os").text)
        self.assertIsNone(second.lida_em)
