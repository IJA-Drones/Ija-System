from werkzeug.exceptions import NotFound
import json
import unittest
from datetime import date, time
from unittest.mock import patch

from flask import Blueprint, Flask, g
from flask_login import LoginManager
from werkzeug.datastructures import MultiDict

from app.extensions import db
from app.models import Equipe, EquipePiloto, OrdemServico, Pilotos, Prefeitura, Solicitacao, Usuario
from app.modules.dashboard.service import build_uvis_os_form_context
from app.modules.equipe_uvis_dashboard.service import build_equipe_uvis_os_unificado_context
from app.modules.piloto_os import routes as media_routes
from app.modules.piloto_os.service import (
    STATUS_OS_APROVADAS_COM_ACENTO,
    get_os_complementary_image_path_for_user,
    get_os_principal_image_path_for_user,
    get_os_video_path_for_user,
    salvar_piloto_os_form,
)
from app.modules.relatorios.service import (
    build_relatorio_coleta_imagens_export_data,
    registrar_visualizacao_coleta_imagens,
)
from app.shared.retorno_ciclo import build_retorno_ciclo_context


class UvisOsMediaAccessTests(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.config.update(
            TESTING=True,
            SQLALCHEMY_DATABASE_URI="sqlite:///:memory:",
            SQLALCHEMY_TRACK_MODIFICATIONS=False,
            SERVER_NAME="localhost",
            SECRET_KEY="isolated-uvis-media-tests",
            WEBDAV_URL="https://storage.invalid",
            WEBDAV_USER="test",
            WEBDAV_PASS="test",
            WEBDAV_CONNECT_TIMEOUT_SECONDS=15,
            WEBDAV_TRANSFER_TIMEOUT_SECONDS=3600,
            SKYBOX_BASE_DIR="photos",
        )
        self.app.add_url_rule(
            "/uvis/os/<int:os_id>",
            endpoint="main.uvis_os_formulario_view",
            view_func=lambda os_id: "",
        )
        manager = LoginManager(self.app)
        manager.user_loader(lambda uid: db.session.get(Usuario, int(uid)))

        @self.app.before_request
        def clear_cached_user():
            g.pop("_login_user", None)

        bp = Blueprint("main", __name__)
        media_routes.register_routes(bp)
        self.app.register_blueprint(bp)
        db.init_app(self.app)
        self.ctx = self.app.app_context()
        self.ctx.push()
        db.create_all()

        prefeitura = Prefeitura(id=1, nome="Prefeitura Teste", slug="prefeitura-teste")
        self.uvis = Usuario(
            nome_uvis="UVIS Teste",
            regiao="OESTE",
            login="uvis_teste",
            senha_hash="hash",
            tipo_usuario="uvis",
            prefeitura_id=1,
        )
        self.outra_uvis = Usuario(
            nome_uvis="Outra UVIS",
            regiao="LESTE",
            login="outra_uvis",
            senha_hash="hash",
            tipo_usuario="uvis",
            prefeitura_id=1,
        )
        db.session.add_all([prefeitura, self.uvis, self.outra_uvis])
        db.session.flush()

        self.equipe_uvis = Usuario(
            nome_uvis="Equipe Operacional",
            regiao="OESTE",
            login="equipe_uvis_teste",
            senha_hash="hash",
            tipo_usuario="equipe_uvis",
            equipe_uvis_uvis_usuario_id=self.uvis.id,
            prefeitura_id=1,
        )
        self.equipe = Equipe(nome_equipe="PLOA 01", regiao="OESTE", ativa=True, prefeitura_id=1)
        db.session.add_all([self.equipe_uvis, self.equipe])
        db.session.commit()

        self.piloto = Pilotos(nome_piloto="Piloto Oficial", regiao="OESTE", prefeitura_id=1)
        self.auxiliar = Pilotos(nome_piloto="Auxiliar Oficial", regiao="OESTE", prefeitura_id=1)
        db.session.add_all([self.piloto, self.auxiliar])
        db.session.flush()
        db.session.add_all([
            EquipePiloto(equipe_id=self.equipe.id, piloto_id=self.piloto.id, papel="piloto"),
            EquipePiloto(equipe_id=self.equipe.id, piloto_id=self.auxiliar.id, papel="auxiliar"),
        ])
        db.session.commit()

        self.solicitacao = Solicitacao(
            data_agendamento=date(2026, 7, 1),
            hora_agendamento=time(9, 0),
            foco="Terreno com Inserviveis",
            cep="05335120",
            logradouro="Rua Teste",
            bairro="Jaguare",
            cidade="Sao Paulo",
            uf="SP",
            status="CONCLU\u00cdDO",
            usuario_id=self.uvis.id,
            equipe_id=self.equipe.id,
            prefeitura_id=1,
        )
        db.session.add(self.solicitacao)
        db.session.commit()

        self.ordem = OrdemServico(
            solicitacao_id=self.solicitacao.id,
            equipe_id=self.equipe.id,
            imagem_principal="webdav://os/1/principal.jpg",
            outras_imagens=json.dumps(["webdav://os/1/extra-1.jpg"]),
            video="webdav://os/1/video.mp4",
        )
        db.session.add(self.ordem)
        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()

    def test_uvis_owner_can_resolve_os_media_paths(self):
        self.assertEqual(
            get_os_principal_image_path_for_user(self.uvis, self.solicitacao.id),
            "webdav://os/1/principal.jpg",
        )
        self.assertEqual(
            get_os_complementary_image_path_for_user(self.uvis, self.solicitacao.id, 1),
            "webdav://os/1/extra-1.jpg",
        )
        self.assertEqual(
            get_os_video_path_for_user(self.uvis, self.solicitacao.id),
            "webdav://os/1/video.mp4",
        )

    def media_client(self, user):
        client = self.app.test_client()
        with client.session_transaction() as session:
            session["_user_id"] = str(user.id)
            session["_fresh"] = True
        return client

    def assert_media_responses(self, user, expected):
        client = self.media_client(user)
        for suffix, path in (
            ("imagem-principal", "webdav://os/1/principal.jpg"),
            ("imagem-complementar/1", "webdav://os/1/extra-1.jpg"),
            ("video", "webdav://os/1/video.mp4"),
        ):
            with self.subTest(user=user.tipo_usuario, media=suffix), patch.object(
                media_routes, "_send_os_media", return_value="media-test"
            ) as storage:
                response = client.get(f"/os/{self.solicitacao.id}/{suffix}")
                self.assertEqual(response.status_code, expected)
                if expected == 200:
                    self.assertEqual(response.data, b"media-test")
                    self.assertEqual(storage.call_args.args[0], path)
                else:
                    storage.assert_not_called()

    @staticmethod
    def upstream(status):
        response = media_routes.requests.Response()
        response.status_code = status
        response._content = b"photo"
        response._content_consumed = True
        response.headers["ETag"] = '"photo"'
        return response

    def test_webdav_retries_each_image_once_with_same_request_and_bounded_timeouts(self):
        client = self.media_client(self.uvis)
        for suffix in ("imagem-principal", "imagem-complementar/1"):
            for failure in (media_routes.requests.ConnectTimeout(), self.upstream(503)):
                with self.subTest(suffix=suffix, failure=failure), patch.object(
                    media_routes.requests, "get", side_effect=[failure, self.upstream(200)]
                ) as get:
                    response = client.get(f"/os/{self.solicitacao.id}/{suffix}", headers={"If-None-Match": '"old"'})
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(response.data, b"photo")
                    self.assertEqual(response.headers["ETag"], '"photo"')
                    self.assertEqual(get.call_count, 2)
                    self.assertEqual(get.call_args_list[0], get.call_args_list[1])
                    self.assertEqual(get.call_args.kwargs["headers"]["If-None-Match"], '"old"')
                    self.assertEqual(get.call_args.kwargs["timeout"], (8, 30))

    def test_storage_timeouts_and_outages_do_not_masquerade_as_missing_photos(self):
        client = self.media_client(self.uvis)
        for failure, expected, attempts in (
            (media_routes.requests.ConnectTimeout(), 504, 2),
            (media_routes.requests.ConnectionError(), 503, 2),
            (media_routes.requests.exceptions.SSLError(), 503, 1),
            (self.upstream(504), 504, 2),
            (self.upstream(503), 503, 2),
            (self.upstream(403), 503, 1),
            (self.upstream(410), 404, 1),
            (self.upstream(404), 404, 1),
        ):
            with self.subTest(failure=failure), patch.object(
                media_routes.requests, "get", side_effect=[failure] * attempts
            ) as get:
                response = client.get(f"/os/{self.solicitacao.id}/imagem-complementar/1")
                self.assertEqual(response.status_code, expected)
                self.assertEqual(get.call_count, attempts)

    def test_video_keeps_its_transfer_timeout_without_repeating_request(self):
        with patch.object(media_routes.requests, "get", side_effect=media_routes.requests.ReadTimeout()) as get:
            response = self.media_client(self.uvis).get(f"/os/{self.solicitacao.id}/video")
            self.assertEqual(response.status_code, 504)
            self.assertEqual(get.call_count, 1)
            self.assertEqual(get.call_args.kwargs["timeout"], (15, 3600))

    def test_missing_local_image_can_only_use_the_exact_mirror_for_the_authorized_os(self):
        oid = self.solicitacao.id
        self.ordem.imagem_principal = f"uploads/os/{oid}/primary.jpg"
        db.session.commit()
        with patch.object(media_routes, "skybox_enabled", return_value=True), patch.object(
            media_routes, "stream_skybox_file", return_value="mirror"
        ) as stream:
            url = f"/os/{oid}/imagem-principal"
            self.assertEqual(self.media_client(self.outra_uvis).get(url).status_code, 404)
            stream.assert_not_called()
            client = self.media_client(self.uvis)
            self.assertEqual(client.get(url).data, b"mirror")
            self.assertEqual(stream.call_args.args[0], f"skybox://photos/{oid}/primary.jpg")
            stream.side_effect = media_routes.SkyboxFileNotFoundError()
            self.assertEqual(client.get(url).status_code, 404)
            self.ordem.imagem_principal = f"uploads/os/{oid + 1}/primary.jpg"
            db.session.commit()
            self.assertEqual(client.get(url).status_code, 404)
            self.assertEqual(stream.call_count, 2)

    def test_owner_and_linked_team_can_read_media_while_approved_or_completed(self):
        for status in (*STATUS_OS_APROVADAS_COM_ACENTO, "CONCLUIDO", "CONCLUÍDO"):
            self.solicitacao.status = status
            db.session.commit()
            with self.subTest(status=status):
                self.assert_media_responses(self.uvis, 200)
                self.assert_media_responses(self.equipe_uvis, 200)

    def test_pending_cancelled_or_unassigned_approved_os_remains_blocked(self):
        for status in ("PENDENTE", "CANCELADO", "REJEITADO", "APROVADO"):
            self.solicitacao.status = status
            if status == "APROVADO":
                self.solicitacao.equipe_id = None
            db.session.commit()
            with self.subTest(status=status):
                self.assert_media_responses(self.uvis, 403)
                self.assert_media_responses(self.equipe_uvis, 403)
                context = build_uvis_os_form_context(self.uvis, self.solicitacao.id)
                self.assertTrue(context["os_media_restricted"])
                self.assertIsNone(context["imagem_principal_path"])
                self.assertEqual(context["outras_imagens_paths"], [])
                self.assertIsNone(context["video_path"])
                self.assertEqual(context["total_midias_formulario"], 0)
                if status == "APROVADO":
                    team_context = build_equipe_uvis_os_unificado_context(self.equipe_uvis, self.solicitacao.id)
                    self.assertTrue(team_context["os_media_restricted"])
                    self.assertEqual(team_context["total_midias_formulario"], 0)

    def test_cycle_checks_uvis_media_access_for_each_related_os_without_affecting_admin(self):
        child = Solicitacao(
            data_agendamento=date(2026, 7, 8), hora_agendamento=time(9),
            foco="Terreno", cep="05335120", logradouro="Rua Teste", bairro="Jaguare",
            cidade="Sao Paulo", uf="SP", status="PENDENTE",
            usuario_id=self.uvis.id, prefeitura_id=1, origem_retorno_id=self.solicitacao.id,
        )
        admin = Usuario(nome_uvis="Admin", login="admin", tipo_usuario="admin", senha_hash="hash", prefeitura_id=1)
        db.session.add_all([child, admin])
        db.session.flush()
        db.session.add(OrdemServico(solicitacao_id=child.id, equipe_id=self.equipe.id,
                                    imagem_principal="webdav://os/2/child.jpg"))
        db.session.commit()
        for user in (self.uvis, self.equipe_uvis, admin):
            with self.subTest(role=user.tipo_usuario):
                cycle = build_retorno_ciclo_context(user, self.solicitacao.id)
                self.assertTrue(cycle["has_cycle"])
                parent_media, child_media = [node["media"] for node in cycle["nodes"]]
                self.assertEqual(parent_media["total"], 3)
                self.assertEqual(bool(child_media["principal_url"]), user == admin)
                self.assertEqual(cycle["total_midias"], 4 if user == admin else 3)

    def test_approved_media_stays_private_to_owner_and_municipality(self):
        self.solicitacao.status = "APROVADO"
        db.session.commit()
        self.assert_media_responses(self.outra_uvis, 404)
        self.equipe_uvis.equipe_uvis_uvis_usuario_id = self.outra_uvis.id
        db.session.commit()
        self.assert_media_responses(self.equipe_uvis, 404)
        db.session.add(Prefeitura(id=2, nome="Outra prefeitura", slug="outra-prefeitura"))
        self.uvis.prefeitura_id = 2
        self.equipe_uvis.prefeitura_id = 2
        self.equipe_uvis.equipe_uvis_uvis_usuario_id = self.uvis.id
        db.session.commit()
        self.assert_media_responses(self.uvis, 404)
        self.assert_media_responses(self.equipe_uvis, 404)

    def test_approved_os_without_media_returns_not_found(self):
        self.solicitacao.status = "APROVADO"
        self.ordem.imagem_principal = None
        self.ordem.outras_imagens = None
        self.ordem.video = None
        db.session.commit()
        self.assert_media_responses(self.uvis, 404)

    def test_anonymous_cannot_read_media(self):
        with patch.object(media_routes, "_send_os_media") as storage:
            response = self.app.test_client().get(f"/os/{self.solicitacao.id}/imagem-principal")
            self.assertEqual(response.status_code, 401)
            storage.assert_not_called()

    def test_linked_equipe_uvis_can_resolve_owner_os_media_paths(self):
        self.assertEqual(
            get_os_principal_image_path_for_user(self.equipe_uvis, self.solicitacao.id),
            "webdav://os/1/principal.jpg",
        )

    def test_other_uvis_cannot_resolve_os_media_paths(self):
        with self.assertRaises(NotFound):
            get_os_principal_image_path_for_user(self.outra_uvis, self.solicitacao.id)

    def test_uvis_visual_form_context_includes_saved_media(self):
        context = build_uvis_os_form_context(self.uvis, self.solicitacao.id)

        self.assertFalse(context["os_media_restricted"])
        self.assertEqual(context["imagem_principal_path"], "webdav://os/1/principal.jpg")
        self.assertEqual(context["outras_imagens_paths"], ["webdav://os/1/extra-1.jpg"])
        self.assertEqual(context["video_path"], "webdav://os/1/video.mp4")
        self.assertEqual(context["total_midias_formulario"], 3)

    def test_uvis_can_register_media_report_visualization(self):
        registrar_visualizacao_coleta_imagens(self.uvis, self.solicitacao.id)

        db.session.refresh(self.ordem)
        self.assertTrue(self.ordem.uvis_visualizado)
        self.assertIsNotNone(self.ordem.uvis_visualizado_em)
        self.assertEqual(self.ordem.uvis_visualizado_por_id, self.uvis.id)

    def test_other_uvis_cannot_register_media_report_visualization(self):
        with self.assertRaises(ValueError):
            registrar_visualizacao_coleta_imagens(self.outra_uvis, self.solicitacao.id)

        db.session.refresh(self.ordem)
        self.assertFalse(self.ordem.uvis_visualizado)

    def test_media_report_filters_by_uvis_visualization_status(self):
        pendentes = build_relatorio_coleta_imagens_export_data(
            self.uvis,
            MultiDict({"ok_uvis": "pendente"}),
        )
        com_ok_antes = build_relatorio_coleta_imagens_export_data(
            self.uvis,
            MultiDict({"ok_uvis": "ok"}),
        )

        self.assertEqual(pendentes["total_levantamentos"], 1)
        self.assertEqual(com_ok_antes["total_levantamentos"], 0)

        registrar_visualizacao_coleta_imagens(self.uvis, self.solicitacao.id)

        com_ok_depois = build_relatorio_coleta_imagens_export_data(
            self.uvis,
            MultiDict({"ok_uvis": "ok"}),
        )
        pendentes_depois = build_relatorio_coleta_imagens_export_data(
            self.uvis,
            MultiDict({"ok_uvis": "pendente"}),
        )

        self.assertEqual(com_ok_depois["total_levantamentos"], 1)
        self.assertTrue(com_ok_depois["levantamentos"][0]["uvis_visualizado"])
        self.assertEqual(com_ok_depois["total_ok_uvis"], 1)
        self.assertEqual(pendentes_depois["total_levantamentos"], 0)

    def test_piloto_form_ignores_posted_pilot_and_auxiliary_names(self):
        usuario_piloto = Usuario(
            nome_uvis="Usuario Piloto",
            login="usuario_piloto",
            senha_hash="hash",
            tipo_usuario="piloto",
            piloto_id=self.piloto.id,
            prefeitura_id=1,
        )
        db.session.add(usuario_piloto)
        self.solicitacao.status = "APROVADO"
        db.session.commit()

        salvar_piloto_os_form(
            usuario_piloto,
            self.solicitacao.id,
            MultiDict({
                "piloto": "Nome adulterado",
                "auxiliar": "Auxiliar adulterado",
                "respondido_por": "Usuario Piloto",
                "data_aplicacao": "2026-07-01",
                "hora_inicio_aplicacao": "09:00",
                "hora_termino_aplicacao": "10:00",
            }),
            MultiDict(),
            self.app.root_path,
        )

        db.session.refresh(self.ordem)
        self.assertEqual(self.ordem.piloto, "Piloto Oficial")
        self.assertEqual(self.ordem.auxiliar, "Auxiliar Oficial")


if __name__ == "__main__":
    unittest.main()
