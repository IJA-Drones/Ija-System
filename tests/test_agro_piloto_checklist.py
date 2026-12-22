import base64
import json
import re
from datetime import datetime, timedelta
from io import BytesIO

import pytest
from flask import Response
from PIL import Image, ImageDraw
from pypdf import PdfReader
from sqlalchemy.exc import SQLAlchemyError

from app import create_app
from app.extensions import db
from app.models import (
    AuditoriaUsuario,
    CentralTiPerfilConfiguracao,
    CentralTiSelecao,
    ChecklistSemanalAgro,
    ChecklistSemanalVeiculo,
    EquipamentoAgro,
    Equipe,
    EquipeAgro,
    PilotoAgro,
    Prefeitura,
    Usuario,
    Veiculos,
)
from app.modules.agro import checklists
from app.modules.piloto_checklists.service import CHECKLIST_DRONE_BOOL_FIELDS, CHECKLIST_VEICULO_BOOL_FIELDS
from app.shared import file_recovery, skybox
from config import Config


URL = "/agro/piloto/checklists/semanais"
HISTORY_URL = "/agro/piloto/checklists/historico"
NOW = datetime(2026, 11, 24, 9)


@pytest.fixture
def app(monkeypatch):
    for name, value in {
        "SQLALCHEMY_DATABASE_URI": "sqlite://",
        "SECRET_KEY": "isolated-agro-checklists-testing-key",
        "DEBUG": True,
        "TESTING": True,
        "CENTRAL_TI_ENABLED": True,
        "CENTRAL_TI_ENFORCE_PERMISSIONS": True,
        "CSRF_PROTECTION_ENABLED": True,
        "SECURITY_CONTROLS_ENABLED": False,
        "CSS_BUNDLE_AUTO_BUILD": False,
        "AUDIT_SKYBOX_ENABLED": False,
        "AUDIT_SYSLOG_ENABLED": False,
    }.items():
        monkeypatch.setattr(Config, name, value, raising=False)
    monkeypatch.setattr("app.load_dotenv", lambda *_: None)
    monkeypatch.setattr("app.modules.backup.routes.start_daily_backup_scheduler", lambda *_: None)
    monkeypatch.setattr(checklists, "agora_brasilia_naive", lambda: NOW)

    app = create_app()
    with app.app_context():
        db.create_all()
        db.session.add_all([
            Prefeitura(id=1, slug="teste", nome="Município fictício"),
            Prefeitura(id=2, slug="outra", nome="Outro município fictício"),
            EquipeAgro(id=1, prefeitura_id=1, nome="Equipe Agro de teste"),
            EquipeAgro(id=2, prefeitura_id=1, nome="Equipe de fora"),
            PilotoAgro(id=1, prefeitura_id=1, equipe_agro_id=1, nome="Piloto Agro de teste"),
            PilotoAgro(id=2, prefeitura_id=1, equipe_agro_id=1, nome="Outro piloto Agro de teste"),
            Usuario(id=1, login="piloto-teste", nome_uvis="Piloto de teste", senha_hash="unused", tipo_usuario="piloto_agro",
                    prefeitura_id=1, piloto_agro_id=1),
            Usuario(id=2, login="admin-teste", nome_uvis="Admin de teste", senha_hash="unused", tipo_usuario="admin", prefeitura_id=1),
            Usuario(id=3, login="outro-piloto", nome_uvis="Outro piloto de teste", senha_hash="unused", tipo_usuario="piloto_agro",
                    prefeitura_id=1, piloto_agro_id=2),
        ])
        for equipment_id, tipo, identifier, equipe, prefeitura, status, funcao in [
            (1, "Veículo", "PLACA-TESTE", 1, None, "Ativo", "Apoio"),
            (2, "Drone Pulverizador", "DRONE-TESTE", 1, 1, "Operacional", "Pulverizacao"),
            (3, "Drone", "DRONE-OUTRA-EQUIPE", 2, 1, "Ativo", "Mapeamento"),
            (4, "Drone", "DRONE-OUTRO-MUNICIPIO", 1, 2, "Ativo", "Mapeamento"),
            (5, "Bateria", "BATERIA-SOLTA", 1, 1, "Ativo", "Pulverizacao"),
            (6, "Drone", "DRONE-MAPEAMENTO", 1, 1, "Ativo", "Mapeamento"),
            (7, "Veículo", "PLACA-INATIVA", 1, 1, "Inativo", None),
        ]:
            db.session.add(EquipamentoAgro(
                id=equipment_id, tipo=tipo, identificacao=identifier, modelo="Modelo fictício",
                equipe_agro_id=equipe, prefeitura_id=prefeitura, status=status, funcao_operacional=funcao,
            ))
        db.session.commit()
    yield app
    with app.app_context():
        db.engine.dispose()


def logged_client(app, user_id=1):
    client = app.test_client()
    with client.session_transaction() as session:
        session.update(_user_id=str(user_id), _fresh=True, _ija_csrf="checklist-test-token")
    return client


@pytest.fixture
def form():
    image = Image.new("RGBA", (640, 160))
    ImageDraw.Draw(image).line(((10, 30), (20, 50), (90, 25)), fill="black", width=3)
    signature = BytesIO()
    image.save(signature, format="PNG")
    return {
        **dict.fromkeys(CHECKLIST_VEICULO_BOOL_FIELDS + CHECKLIST_DRONE_BOOL_FIELDS, "1"),
        "_csrf_token": "checklist-test-token", "veiculo_id": "1", "drone_id": "2",
        "km_leitura": "1234.50", "num_baterias": "3", "num_baterias_wb": "0",
        "nome_responsavel": "Piloto Agro de teste",
        "assinatura_piloto": "data:image/png;base64," + base64.b64encode(signature.getvalue()).decode(),
    }


def rendered_data(response):
    body = response.get_data(as_text=True)
    return json.loads(re.search(r'id="agro-checklist-data">(.*?)</script>', body)[1])


def test_dashboard_and_checklist_show_only_active_team_equipment(app):
    client = logged_client(app)
    dashboard = client.get("/agro/piloto")
    assert dashboard.status_code == 200 and URL in dashboard.get_data(as_text=True)

    response = client.get(URL)
    assert response.status_code == 200
    body = response.get_data(as_text=True)
    assert 'value="1" selected' in body
    assert '23/11/2026 a 29/11/2026' in body
    for excluded in ("DRONE-OUTRA-EQUIPE", "DRONE-OUTRO-MUNICIPIO", "BATERIA-SOLTA", "PLACA-INATIVA"):
        assert excluded not in body
    for field in CHECKLIST_VEICULO_BOOL_FIELDS + CHECKLIST_DRONE_BOOL_FIELDS:
        assert f'name="{field}"' in body
    assert logged_client(app, 2).get(URL).status_code == 403


def test_save_both_and_update_only_the_selected_equipment_in_the_current_week(app, form, monkeypatch):
    client = logged_client(app)
    result = client.post(URL, data={**form, "freio_mao": "0", "condicao_embreagem_freios": "Folga na alavanca"})
    assert result.status_code == 303
    data = rendered_data(client.get(result.location))["saved"]
    assert data["1"]["fields"]["freio_mao"] is False
    assert data["1"]["fields"]["condicao_embreagem_freios"] == "Folga na alavanca"
    assert data["2"]["fields"]["tanque"] is True
    assert rendered_data(logged_client(app, 3).get(URL))["saved"] == {}

    result = client.post(URL, data={**form, "drone_id": "", "km_leitura": "1235.50"})
    assert result.status_code == 303
    with app.app_context():
        records = {record.tipo: record for record in ChecklistSemanalAgro.query.all()}
        assert set(records) == {"veiculo", "drone"}
        assert records["veiculo"].respostas["km_leitura"] == 1235.50
        assert "condicao_embreagem_freios" not in records["veiculo"].respostas
        assert records["drone"].respostas["num_baterias_wb"] == 0
        assert all(record.assinatura_piloto == form["assinatura_piloto"] for record in records.values())

    monkeypatch.setattr(checklists, "agora_brasilia_naive", lambda: NOW + timedelta(days=7))
    assert rendered_data(client.get(URL))["saved"] == {}
    assert client.post(URL, data={**form, "veiculo_id": ""}).status_code == 303
    with app.app_context():
        assert ChecklistSemanalAgro.query.count() == 3


@pytest.mark.parametrize("changes", [
    {"drone_id": "3"}, {"drone_id": "4"}, {"veiculo_id": "2"}, {"veiculo_id": "7"},
    {"freio_mao": "0"}, {"km_leitura": "NaN"}, {"assinatura_piloto": "data:image/png;base64,AAAA"},
    {"num_baterias_wb": "2.5"}, {"cameras": ""},
])
def test_rejects_invalid_partial_saves(app, form, changes):
    result = logged_client(app).post(URL, data={**form, **changes})
    assert result.status_code == 422
    assert rendered_data(result)["draft"] is not None
    with app.app_context():
        assert ChecklistSemanalAgro.query.count() == 0


def test_mapping_drone_ignores_tank_and_unauthenticated_post_is_refused(app, form):
    result = logged_client(app).post(URL, data={**form, "veiculo_id": "", "drone_id": "6", "tanque": "0"})
    assert result.status_code == 303
    with app.app_context():
        record = ChecklistSemanalAgro.query.one()
        assert record.equipamento_agro_id == 6
        assert "tanque" not in record.respostas
    assert app.test_client().post(URL, data=form).status_code == 302
    assert logged_client(app).post(URL, data={**form, "_csrf_token": ""}).status_code == 403


def test_configured_profile_can_consult_without_editing(app, form, admin_records):
    with app.app_context():
        db.session.add(CentralTiPerfilConfiguracao(perfil_codigo="piloto_agro", versao=2))
        for code in ("area:agro", "agro.checklists.consultar"):
            db.session.add(CentralTiSelecao(perfil_codigo="piloto_agro", codigo=code))
        db.session.commit()
    client = logged_client(app)
    result = client.get(URL)
    assert result.status_code == 200
    assert 'data-can-save="false"' in result.get_data(as_text=True)
    assert 'name="imagens_veiculo"' not in result.text and 'name="imagens_drone"' not in result.text
    assert client.post(URL, data=form).status_code == 403
    edit_url = f"/agro/piloto/checklists/{admin_records['veiculo']}/editar"
    history = client.get(HISTORY_URL)
    assert history.status_code == 200 and "PLACA-TESTE" in history.text and edit_url not in history.text
    assert client.get(edit_url).status_code == 403
    assert client.post(edit_url, data=form).status_code == 403


ADMIN_URL = "/agro/checklists/semanais"


@pytest.fixture
def admin_records(app, form):
    result = logged_client(app).post(URL, data={
        **form, "freio_mao": "0", "condicao_embreagem_freios": "Folga na alavanca",
    })
    assert result.status_code == 303
    with app.app_context():
        return {record.tipo: record.id for record in ChecklistSemanalAgro.query.all()}


def test_admin_list_filters_and_group_detail_reuse_the_agro_checklists(app, form, admin_records):
    admin = logged_client(app, 2)
    dashboard = admin.get("/agro/admin")
    assert dashboard.status_code == 200 and ADMIN_URL in dashboard.get_data(as_text=True)
    listing = admin.get(ADMIN_URL, query_string={"q": "Equipe Agro de teste", "data_fim": "2026-11-24"})
    body = listing.get_data(as_text=True)
    assert listing.status_code == 200
    assert "Piloto Agro de teste" in body and "1 veiculo(s) • 1 drone(s)" in body
    assert "Alerta de pendência" in body
    unchanged = admin.get(ADMIN_URL, query_string={"situacao": "urgencia"})
    assert unchanged.status_code == 200 and "Alerta de pendência" in unchanged.text
    assert 'name="situacao"' not in unchanged.text
    assert form["assinatura_piloto"] not in body
    assert "Nenhum checklist semanal encontrado" in admin.get(
        ADMIN_URL, query_string={"data_inicio": "2026-11-25"},
    ).get_data(as_text=True)

    detail = admin.get(f"{ADMIN_URL}/{admin_records['veiculo']}")
    assert detail.status_code == 200
    body = detail.get_data(as_text=True)
    for item in ("PLACA-TESTE", "DRONE-TESTE", "Freio de mão", "Folga na alavanca", "1234.50 km", form["assinatura_piloto"]):
        assert item in body
    assert 'href="/admin/checklists/semanais' not in body
    assert logged_client(app).get(ADMIN_URL).status_code == 403
    assert logged_client(app).get(f"{ADMIN_URL}/{admin_records['veiculo']}").status_code == 403


def test_admin_correction_preserves_original_signature_date_and_author(app, form, admin_records):
    admin = logged_client(app, 2)
    vehicle_id = admin_records["veiculo"]
    edit_url = f"/agro/checklists/{vehicle_id}/editar"
    revision = edit_revision(admin, edit_url, "veiculo")
    corrected = {**form, "checklist_revision": revision, "km_leitura": "1300.25", "assinatura_piloto": "ignored",
                 "nome_responsavel": "Outro nome", "condicao_embreagem_freios": "Ignorada sem defeito"}
    invalid = admin.post(edit_url, data={**corrected, "km_leitura": "-1"})
    assert invalid.status_code == 400
    assert "quilometragem válida" in invalid.get_data(as_text=True)
    assert admin.post(edit_url, data={**corrected, "_csrf_token": ""}).status_code == 403
    saved = admin.post(edit_url, data=corrected)
    assert saved.status_code == 303 and saved.location == f"{ADMIN_URL}/{vehicle_id}"
    detail = admin.get(saved.location).get_data(as_text=True)
    assert "1300.25 km" in detail and "Folga na alavanca" not in detail

    outdated = admin.post(edit_url, data={**corrected, "km_leitura": "1600"})
    assert outdated.status_code == 409
    with app.app_context():
        vehicle = db.session.get(ChecklistSemanalAgro, vehicle_id)
        assert vehicle.data_registro == NOW and vehicle.nome_responsavel == form["nome_responsavel"]
        assert vehicle.piloto_agro_id == vehicle.equipe_agro_id == vehicle.equipamento_agro_id == 1
        assert vehicle.assinatura_piloto == form["assinatura_piloto"]
        assert vehicle.respostas["km_leitura"] == 1300.25 and vehicle.respostas["freio_mao"] is True
        assert "condicao_embreagem_freios" not in vehicle.respostas
        assert db.session.get(ChecklistSemanalAgro, admin_records["drone"]).respostas["num_baterias"] == 3


def test_agro_admin_scopes_records_and_honors_read_only_permissions(app, form, admin_records):
    with app.app_context():
        db.session.add(Usuario(
            id=4, login="gestor-externo", nome_uvis="Gestor externo fictício", senha_hash="unused",
            tipo_usuario="prefeitura_admin", prefeitura_id=2, trabalha_agro=True,
        ))
        db.session.add(CentralTiPerfilConfiguracao(perfil_codigo="admin", versao=2))
        for code in ("area:agro", "agro.checklists.consultar"):
            db.session.add(CentralTiSelecao(perfil_codigo="admin", codigo=code))
        db.session.commit()

    record_id = admin_records["veiculo"]
    edit_url = f"/agro/checklists/{record_id}/editar"
    admin = logged_client(app, 2)
    body = admin.get(f"{ADMIN_URL}/{record_id}").get_data(as_text=True)
    assert "PLACA-TESTE" in body and edit_url not in body
    assert admin.get(edit_url).status_code == 403
    assert admin.post(edit_url, data=form).status_code == 403
    outsider = logged_client(app, 4)
    assert "Nenhum checklist semanal encontrado" in outsider.get(ADMIN_URL).get_data(as_text=True)
    assert outsider.get(f"{ADMIN_URL}/{record_id}").status_code == 404
    assert outsider.get(edit_url).status_code == 404

    with app.app_context():
        db.session.add(CentralTiSelecao(perfil_codigo="admin", codigo="agro.checklists.corrigir"))
        db.session.commit()
    assert admin.get(edit_url).status_code == 200


def test_admin_can_open_archived_mapping_drone_without_an_equipment_link(app, form):
    result = logged_client(app).post(URL, data={**form, "veiculo_id": "", "drone_id": "6"})
    assert result.status_code == 303
    with app.app_context():
        record = ChecklistSemanalAgro.query.one()
        record_id = record.id
        record.equipamento_agro_id = record.piloto_agro_id = record.equipe_agro_id = None
        db.session.commit()

    admin = logged_client(app, 2)
    detail = admin.get(f"{ADMIN_URL}/{record_id}")
    assert detail.status_code == 200
    assert "DRONE-MAPEAMENTO" in detail.get_data(as_text=True)
    edit = admin.get(f"/agro/checklists/{record_id}/editar")
    assert edit.status_code == 200
    assert 'name="tanque"' not in edit.get_data(as_text=True)


@pytest.fixture
def skybox_files(app, monkeypatch):
    app.extensions["file_recovery"] = False
    files = {}

    def upload(storage, remote_path, **kwargs):
        marker = skybox.build_skybox_marker(remote_path)
        files[marker] = storage.stream.read()
        return marker

    def stream(marker, range_header=None, **kwargs):
        return Response(files[marker], mimetype="image/jpeg")

    def download(marker, *, max_bytes, **kwargs):
        if marker not in files:
            raise skybox.SkyboxError(f"Foto ausente em {marker}")
        assert len(files[marker]) <= max_bytes
        return files[marker]

    monkeypatch.setattr(skybox, "_request", lambda *a, **kw: pytest.fail("Acesso WebDAV externo inesperado"))
    monkeypatch.setattr(skybox, "skybox_enabled", lambda: True)
    monkeypatch.setattr(skybox, "upload_file_to_skybox", upload)
    monkeypatch.setattr(skybox, "download_skybox_bytes", download)
    monkeypatch.setattr(skybox, "delete_skybox_file", lambda marker, **kwargs: files.pop(marker, None))
    monkeypatch.setattr(skybox, "stream_skybox_file", stream)
    return files


def photo(fmt="PNG", width=12):
    buffer = BytesIO()
    metadata = Image.Exif()
    metadata[270] = "Dados privados"
    Image.new("RGB", (width, 8), "green").save(buffer, format=fmt, exif=metadata)
    buffer.seek(0)
    return buffer, "foto." + fmt.lower()


def edit_revision(client, url, kind):
    page = client.get(url)
    assert page.status_code == 200
    assert 'enctype="multipart/form-data"' in page.text and f'name="imagens_{kind}"' in page.text
    return re.search(r'name="checklist_revision" value="([^"]+)"', page.text)[1]


def assert_edit_audited(app, response, user_id, checklist_id):
    with app.app_context():
        audit = AuditoriaUsuario.query.filter_by(
            requisicao_id=response.headers["X-Request-ID"], tipo_evento="CHECKLIST_AGRO_EDIT",
        ).one()
        assert len(audit.tipo_evento) <= AuditoriaUsuario.tipo_evento.type.length
        assert (audit.usuario_id, audit.objeto_id, audit.resultado) == (user_id, str(checklist_id), "SUCESSO")


def test_pilot_edits_own_previous_week_without_changing_current_record(app, form, admin_records, skybox_files, monkeypatch):
    pilot, other = logged_client(app), logged_client(app, 3)
    vehicle_id = admin_records["veiculo"]
    edit_url = f"/agro/piloto/checklists/{vehicle_id}/editar"
    monkeypatch.setattr(checklists, "agora_brasilia_naive", lambda: NOW + timedelta(days=7))
    history = pilot.get(HISTORY_URL)
    assert history.status_code == 200 and edit_url in history.text and "PLACA-TESTE" in history.text
    assert "PLACA-TESTE" not in other.get(HISTORY_URL).text
    assert other.get(edit_url).status_code == 404
    assert pilot.get(f"/agro/checklists/{vehicle_id}/editar").status_code == 403
    assert pilot.post(URL, data=form).status_code == 303
    current = rendered_data(pilot.get(URL))["saved"]
    data = {**form, "checklist_revision": edit_revision(pilot, edit_url, "veiculo"),
            "km_leitura": "1350", "assinatura_piloto": "ignored", "nome_responsavel": "Outro nome"}
    assert other.post(edit_url, data={**data, "imagens_veiculo": photo()}).status_code == 404
    saved = pilot.post(edit_url, data={**data, "imagens_veiculo": photo()})
    assert saved.status_code == 303
    assert_edit_audited(app, saved, 1, vehicle_id)
    assert len(skybox_files) == 1 and rendered_data(pilot.get(URL))["saved"] == current
    with app.app_context():
        row = db.session.get(ChecklistSemanalAgro, vehicle_id)
        assert row.respostas["km_leitura"] == 1350 and row.data_registro == NOW
        assert row.nome_responsavel == form["nome_responsavel"] and row.assinatura_piloto == form["assinatura_piloto"]
        assert row.imagens[0].arquivo_path in skybox_files
        photo_url = f"{ADMIN_URL}/{vehicle_id}/imagens/{row.imagens[0].id}"
    assert pilot.get(photo_url).status_code == 200 and other.get(photo_url).status_code == 404
    with app.app_context():
        db.session.get(ChecklistSemanalAgro, vehicle_id).prefeitura_id = 2
        db.session.commit()
    assert pilot.get(edit_url).status_code == 404 and pilot.get(photo_url).status_code == 404
    with app.app_context():
        db.session.get(ChecklistSemanalAgro, vehicle_id).prefeitura_id = 1
        db.session.get(PilotoAgro, 1).equipe_agro_id = 2
        db.session.commit()
    assert pilot.get(edit_url).status_code == 404 and pilot.get(photo_url).status_code == 404
    assert "PLACA-TESTE" not in pilot.get(HISTORY_URL).text


def management_client(app, role):
    with app.app_context():
        db.session.add(Usuario(id=4, login=role, nome_uvis=role, senha_hash="unused", tipo_usuario=role,
                               prefeitura_id=1, trabalha_agro=True))
        db.session.commit()
    return logged_client(app, 4)


def checklist_pdf(client, detail_url):
    response = client.get(f"{detail_url}/pdf")
    assert response.status_code == 200 and response.mimetype == "application/pdf"
    assert response.headers["Content-Disposition"].startswith("attachment;")
    assert response.cache_control.private and response.cache_control.no_store
    pdf = PdfReader(BytesIO(response.data))
    assert pdf.metadata.author == "IJA Drones"
    text = " ".join(" ".join(page.extract_text() for page in pdf.pages).split())
    assert "skybox://" not in text and "/imagens/" not in text
    return text, {image.image.size for page in pdf.pages for image in page.images}


@pytest.mark.parametrize("role", ["diretor", "dev"])
def test_checklist_pdf_contains_only_the_requested_equipment_and_its_photos(app, form, skybox_files, role):
    client = management_client(app, role)
    result = logged_client(app).post(URL, data={
        **form, "freio_mao": "0", "condicao_embreagem_freios": "Folga na alavanca",
        "observacoes_equipamento": "Cabo & trava", "imagens_veiculo": photo(), "imagens_drone": photo(width=16),
    })
    assert result.status_code == 303
    with app.app_context():
        urls = {row.tipo: f"{ADMIN_URL}/{row.id}" for row in ChecklistSemanalAgro.query.all()}
    listing, detail = client.get(ADMIN_URL), client.get(urls["veiculo"])
    assert listing.status_code == detail.status_code == 200
    assert "PDF do veículo" in listing.text and "PDF do drone" in listing.text
    assert detail.text.count("Exportar PDF") >= 2
    for url in urls.values():
        assert f"{url}/pdf" in listing.text and f"{url}/pdf" in detail.text
    vehicle, vehicle_sizes = checklist_pdf(client, urls["veiculo"])
    drone, drone_sizes = checklist_pdf(client, urls["drone"])
    for text, sizes in ((vehicle, vehicle_sizes), (drone, drone_sizes)):
        assert "Checklist semanal" in text and "Foto indisponível" not in text
        assert (640, 160) in sizes and any(width == height for width, height in sizes)
    for value in ("PLACA-TESTE", "Folga na alavanca"):
        assert value in vehicle and value not in drone
    for value in ("DRONE-TESTE", "Cabo & trava"):
        assert value in drone and value not in vehicle
    assert (12, 8) in vehicle_sizes - drone_sizes and (16, 8) in drone_sizes - vehicle_sizes


def test_checklist_pdf_isolates_week_pilot_and_city_and_reports_missing_photo(app, form, skybox_files, monkeypatch):
    client, pilot = management_client(app, "dev"), logged_client(app)
    assert pilot.post(URL, data={**form, "imagens_veiculo": photo()}).status_code == 303
    with app.app_context():
        detail = f"{ADMIN_URL}/{ChecklistSemanalAgro.query.filter_by(tipo='veiculo').one().id}"
        ChecklistSemanalAgro.query.filter_by(tipo="drone").one().prefeitura_id = 2
        db.session.commit()
    other = {**form, "freio_mao": "0", "condicao_embreagem_freios": "Outra inspeção"}
    assert logged_client(app, 3).post(URL, data=other).status_code == 303
    monkeypatch.setattr(checklists, "agora_brasilia_naive", lambda: NOW + timedelta(days=7))
    assert pilot.post(URL, data=other).status_code == 303
    skybox_files.clear()
    text, _ = checklist_pdf(client, detail)
    assert "Foto indisponível" in text and "PLACA-TESTE" in text
    assert "DRONE-TESTE" not in text and "Outra inspeção" not in text


def test_checklist_pdf_requires_both_role_and_export_permission(app, admin_records):
    detail = f"{ADMIN_URL}/{admin_records['veiculo']}"
    pdf = f"{detail}/pdf"
    assert app.test_client().get(pdf).status_code == 302
    assert logged_client(app).get(pdf).status_code == 403
    director, admin = management_client(app, "diretor"), logged_client(app, 2)
    assert admin.get(pdf).status_code == 403
    assert director.get(f"{ADMIN_URL}/999999/pdf").status_code == 404
    with app.app_context():
        db.session.get(Usuario, 4).trabalha_agro = False
        db.session.commit()
    assert director.get(pdf).status_code == 403
    with app.app_context():
        for role in ("diretor", "admin"):
            db.session.add(CentralTiPerfilConfiguracao(perfil_codigo=role, versao=2))
            for code in ("area:agro", "agro.checklists.consultar"):
                db.session.add(CentralTiSelecao(perfil_codigo=role, codigo=code))
        db.session.add(CentralTiSelecao(perfil_codigo="admin", codigo="agro.checklists.exportar"))
        db.session.commit()
    for client in (director, admin):
        assert client.get(pdf).status_code == 403
        for url in (ADMIN_URL, detail):
            page = client.get(url)
            assert page.status_code == 200 and pdf not in page.text and "Exportar PDF" not in page.text
            assert "PDF do veículo" not in page.text and "PDF do drone" not in page.text
    with app.app_context():
        db.session.add(CentralTiSelecao(perfil_codigo="diretor", codigo="agro.checklists.exportar"))
        db.session.commit()
    assert director.get(pdf).status_code == 200 and pdf in director.get(detail).text


def test_pdf_keeps_identification_and_all_photos_across_pages(app, form, skybox_files):
    note = "Observação <freio> & revisão. " * 60 + "Fim do relato."
    assert logged_client(app).post(URL, data={
        **form, "drone_id": "", "freio_mao": "0", "condicao_embreagem_freios": note,
        "imagens_veiculo": [photo(width=w) for w in range(12, 18)],
    }).status_code == 303
    with app.app_context():
        record_id = ChecklistSemanalAgro.query.one().id
    response = management_client(app, "dev").get(f"{ADMIN_URL}/{record_id}/pdf")
    assert response.status_code == 200
    pdf = PdfReader(BytesIO(response.data))
    assert len(pdf.pages) >= 2
    for i, page in enumerate(pdf.pages, 1):
        text = page.extract_text()
        assert "Checklist semanal do veículo" in text and f"Página {i}" in text
        assert any(image.image.size == (1024, 1024) for image in page.images)
    text = " ".join(" ".join(page.extract_text() for page in pdf.pages).split())
    assert "Fim do relato." in text and "Observação <freio> & revisão." in text
    assert all(f"Foto {i} de 6" in text for i in range(1, 7))


@pytest.mark.parametrize("role", ["diretor", "dev"])
def test_agro_management_can_add_and_replace_photos_with_revision_control(app, form, admin_records, skybox_files, role):
    client = management_client(app, role)
    edit_url = f"/agro/checklists/{admin_records['drone']}/editar"
    data = {**form, "checklist_revision": edit_revision(client, edit_url, "drone")}
    result = client.post(edit_url, data={**data, "imagens_drone": photo()})
    assert result.status_code == 303 and len(skybox_files) == 1
    assert_edit_audited(app, result, 4, admin_records["drone"])
    first = rendered_data(logged_client(app).get(URL))["saved"]["2"]["images"][0]
    assert first["url"] in client.get(edit_url).text
    assert client.post(edit_url, data={**data, "imagens_drone": photo()}).status_code == 409
    data.update(checklist_revision=edit_revision(client, edit_url, "drone"), remover_imagens_drone=str(first["id"]),
                imagens_drone=photo("JPEG"), num_baterias="4")
    assert client.post(edit_url, data=data).status_code == 303
    assert client.get(first["url"]).status_code == 404 and len(skybox_files) == 1
    with app.app_context():
        drone = db.session.get(ChecklistSemanalAgro, admin_records["drone"])
        assert drone.respostas["num_baterias"] == 4 and drone.imagens[0].arquivo_path in skybox_files
        assert drone.assinatura_piloto == form["assinatura_piloto"] and drone.data_registro == NOW


@pytest.mark.parametrize("user_id, prefix", [(1, "/agro/piloto"), (2, "/agro")])
def test_edit_rejects_invalid_images_and_rolls_back_on_upload_failure(app, form, skybox_files, monkeypatch, user_id, prefix):
    pilot, editor = logged_client(app), logged_client(app, user_id)
    assert pilot.post(URL, data={**form, "imagens_veiculo": photo(), "imagens_drone": photo()}).status_code == 303
    saved = rendered_data(pilot.get(URL))["saved"]
    previous = skybox_files.copy()
    with app.app_context():
        vehicle_id = ChecklistSemanalAgro.query.filter_by(tipo="veiculo").one().id
    url = f"{prefix}/checklists/{vehicle_id}/editar"
    data = {**form, "checklist_revision": edit_revision(editor, url, "veiculo"), "km_leitura": "9000"}
    assert editor.post(url, data={**data, "imagens_veiculo": (BytesIO(b"invalid"), "foto.jpg")}).status_code == 400
    foreign_id = str(saved["2"]["images"][0]["id"])
    assert editor.post(url, data={**data, "remover_imagens_veiculo": foreign_id}).status_code == 400

    def fail_upload(*args, **kwargs):
        raise skybox.SkyboxError("Falha no envio")

    monkeypatch.setattr(skybox, "upload_file_to_skybox", fail_upload)
    result = editor.post(url, data={**data, "remover_imagens_veiculo": str(saved["1"]["images"][0]["id"]),
                                    "imagens_veiculo": photo()})
    assert result.status_code == 503 and skybox_files == previous
    assert rendered_data(pilot.get(URL))["saved"] == saved


def test_photos_by_equipment_survive_resubmission_and_admin_correction(app, form, skybox_files):
    pilot, admin = logged_client(app), logged_client(app, 2)
    page = pilot.get(URL).text
    assert 'enctype="multipart/form-data"' in page
    assert 'name="imagens_veiculo"' in page and 'name="imagens_drone"' in page
    result = pilot.post(URL, data={
        **form, "imagens_veiculo": [photo(), photo("JPEG", 14)], "imagens_drone": photo("WEBP", 16),
    })
    assert result.status_code == 303 and len(skybox_files) == 3
    saved = rendered_data(pilot.get(result.location))["saved"]
    assert "skybox://" not in json.dumps(saved)
    with app.app_context():
        vehicle_id = ChecklistSemanalAgro.query.filter_by(tipo="veiculo").one().id
        for row in ChecklistSemanalAgro.query.all():
            images = saved[str(row.equipamento_agro_id)]["images"]
            assert {image["id"] for image in images} == {image.id for image in row.imagens}
            assert all(image.arquivo_path in skybox_files for image in row.imagens)
            assert all(file_recovery._referenced(db.session.connection(), [image.arquivo_path]) for image in row.imagens)

    assert pilot.post(URL, data=form).status_code == 303
    edit_url = f"/agro/checklists/{vehicle_id}/editar"
    revision = edit_revision(admin, edit_url, "veiculo")
    result = admin.post(edit_url, data={**form, "checklist_revision": revision, "km_leitura": "5678"})
    assert result.status_code == 303
    detail = admin.get(result.location).text
    assert "skybox://" not in detail
    updated = rendered_data(pilot.get(URL))["saved"]
    for equipment_id, expected_widths in (("1", [12, 14]), ("2", [16])):
        assert updated[equipment_id]["images"] == saved[equipment_id]["images"]
        widths = []
        for image in saved[equipment_id]["images"]:
            url = image["url"]
            assert url in detail
            response = pilot.get(url)
            assert response.status_code == 200 and response.data == admin.get(url).data
            assert response.cache_control.private and response.cache_control.no_store
            with Image.open(BytesIO(response.data)) as decoded:
                assert decoded.format == "JPEG" and not decoded.getexif()
                widths.append(decoded.width)
        assert sorted(widths) == expected_widths


def test_photos_are_exclusive_to_agro_even_with_matching_municipal_ids(app, form, skybox_files):
    pilot = logged_client(app)
    assert pilot.post(URL, data={**form, "drone_id": "", "imagens_veiculo": photo()}).status_code == 303
    photo_url = rendered_data(pilot.get(URL))["saved"]["1"]["images"][0]["url"]
    with app.app_context():
        db.session.add_all([
            Equipe(id=1, nome_equipe="Equipe municipal", prefeitura_id=1, ativa=True),
            Usuario(id=4, login="municipal", nome_uvis="Equipe municipal", senha_hash="unused",
                    tipo_usuario="equipe_oceano", codigo_setor="1", prefeitura_id=1),
            Veiculos(id=1, tipo_equipamento="veiculos", status="Ativo", modelo="Teste", ano_fabricacao=2024,
                     renomacao="ABC1D23", placa="ABC1D23", frota="PROPRIA", operacao="PMSP", km_atual=1000,
                     equipe_id=1, prefeitura_id=1),
            ChecklistSemanalVeiculo(id=1, equipe_id=1, veiculo_id=1, data_registro=NOW, km_leitura=1000),
        ])
        db.session.commit()
    municipal = logged_client(app, 4)
    page = municipal.get("/piloto/checklists/semanais")
    assert page.status_code == 200 and "ABC1D23" in page.text
    assert "imagens_veiculo" not in page.text and "imagens_drone" not in page.text
    assert municipal.get(photo_url).status_code == 403
    detail = logged_client(app, 2).get("/admin/checklists/semanais/equipe/1/2026-11-23")
    assert detail.status_code == 200 and "ABC1D23" in detail.text
    assert photo_url not in detail.text and "Fotos da inspeção" not in detail.text


def test_photo_access_and_removal_require_the_correct_pilot_and_equipment(app, form, skybox_files, monkeypatch):
    pilot, other = logged_client(app), logged_client(app, 3)
    assert pilot.post(URL, data={**form, "imagens_drone": [photo(), photo()]}).status_code == 303
    images = rendered_data(pilot.get(URL))["saved"]["2"]["images"]
    url, ids = images[0]["url"], [str(image["id"]) for image in images]
    with app.app_context():
        db.session.add(Usuario(id=4, login="externo", nome_uvis="Externo", senha_hash="unused",
                               tipo_usuario="prefeitura_admin", prefeitura_id=2, trabalha_agro=True))
        db.session.commit()
    assert app.test_client().get(url).status_code == 302
    assert other.get(url).status_code == 404
    assert logged_client(app, 4).get(url).status_code == 404
    with monkeypatch.context() as patch:
        patch.setattr(checklists, "agora_brasilia_naive", lambda: NOW + timedelta(days=7))
        assert pilot.get(url).status_code == 200
        assert logged_client(app, 2).get(url).status_code == 200
    assert other.post(URL, data={**form, "remover_imagens_drone": ids}).status_code == 422
    assert pilot.post(URL, data={**form, "remover_imagens_veiculo": ids}).status_code == 422
    assert len(skybox_files) == 2
    assert pilot.post(URL, data={**form, "remover_imagens_drone": ids}).status_code == 303
    assert not skybox_files and pilot.get(url).status_code == 404
    assert rendered_data(pilot.get(URL))["saved"]["2"]["images"] == []


def test_invalid_photos_and_missing_equipment_reject_the_whole_submission(app, form, skybox_files):
    pilot = logged_client(app)
    oversized = photo()[0].getvalue() + bytes(10 * 1024 * 1024)
    animated = BytesIO()
    Image.new("RGB", (8, 8)).save(animated, "PNG", save_all=True, append_images=[Image.new("RGB", (8, 8), "red")])
    animated.seek(0)
    too_many_pixels = BytesIO()
    Image.new("1", (5001, 5000)).save(too_many_pixels, "PNG")
    too_many_pixels.seek(0)
    for invalid in (
        {"imagens_drone": (BytesIO(b"not a photo"), "foto.jpg")},
        {"imagens_drone": (BytesIO(oversized), "foto.png")},
        {"imagens_drone": (animated, "foto.png")},
        {"imagens_drone": (too_many_pixels, "foto.png")},
        {"imagens_drone": photo(), "drone_id": ""},
    ):
        result = pilot.post(URL, data={**form, "imagens_veiculo": photo(), **invalid})
        assert result.status_code == 422 and not skybox_files
    with app.app_context():
        assert ChecklistSemanalAgro.query.count() == 0


def test_photo_limit_includes_already_saved_images(app, form, skybox_files):
    pilot = logged_client(app)
    assert pilot.post(URL, data={**form, "imagens_drone": [photo() for _ in range(6)]}).status_code == 303
    assert pilot.post(URL, data={**form, "imagens_drone": photo()}).status_code == 422
    assert len(skybox_files) == 6
    first = rendered_data(pilot.get(URL))["saved"]["2"]["images"][0]
    result = pilot.post(URL, data={**form, "remover_imagens_drone": str(first["id"]), "imagens_drone": photo()})
    assert result.status_code == 303 and len(skybox_files) == 6
    assert pilot.get(first["url"]).status_code == 404


@pytest.mark.parametrize("failure", ["disabled", "second_upload", "commit"])
def test_photo_failures_roll_back_both_checklists_and_preserve_previous_files(app, form, skybox_files, monkeypatch, failure):
    pilot = logged_client(app)
    assert pilot.post(URL, data={**form, "imagens_drone": photo()}).status_code == 303
    previous = skybox_files.copy()
    saved = rendered_data(pilot.get(URL))["saved"]
    upload = skybox.upload_file_to_skybox

    def fail_second_upload(*args, **kwargs):
        if len(skybox_files) > len(previous):
            raise skybox.SkyboxError("Falha no envio")
        return upload(*args, **kwargs)

    def fail_commit():
        raise SQLAlchemyError("Falha ao gravar")

    with monkeypatch.context() as patch:
        if failure == "disabled":
            patch.setattr(skybox, "skybox_enabled", lambda: False)
        elif failure == "second_upload":
            patch.setattr(skybox, "upload_file_to_skybox", fail_second_upload)
        else:
            patch.setattr(db.session, "commit", fail_commit)
        result = pilot.post(URL, data={
            **form, "km_leitura": "5000", "num_baterias": "7", "imagens_veiculo": photo(), "imagens_drone": photo(),
            "remover_imagens_drone": str(saved["2"]["images"][0]["id"]),
        })
    assert result.status_code == 503
    assert skybox_files == previous
    assert rendered_data(pilot.get(URL))["saved"] == saved
