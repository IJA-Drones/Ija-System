"""Autenticação, isolamento e distribuição dos materiais em SQLite descartável."""

import json

import pytest
import tinyhtml5

from app.extensions import db
from app.models import Usuario, Prefeitura, CentralTiPerfilConfiguracao, CentralTiSelecao
from app.modules.gestao_ti.permissions import validate_route_policy
from app.modules.treinamentos.catalog import ARCHIVED_MATERIALS, MATERIALS, RESOURCE_DIR, TRAINING_VIDEOS
from app.modules.treinamentos.access import POLICIES
from app.modules.vigilancia.sinan_import import parse_cases
from tests import test_central_ti as base


@pytest.fixture
def training():
    setup = base.CentralTiTests()
    setup.setUp()
    setup.app.config.update(CENTRAL_TI_ENFORCE_PERMISSIONS=True,
                            VIGILANCIA_IMPORT_ENABLED=True, SINAN_ENABLED=True,
                            ACOES_PUBLICAS_ENABLED=True)
    prefeitura = Prefeitura(id=14, nome="Pesqueira", slug="pesqueira-treinamento")
    db.session.add(prefeitura)
    for user in setup.users.values():
        user.prefeitura_id = 14
    setup.users["dev"].trabalha_agro = True
    for key, role, regiao in (("covisa", "visualizar", "COVISA"), ("agent", "agente_endemias", "")):
        user = Usuario(login=f"training_{key}", nome_uvis=f"Conta fictícia {key}", senha_hash="unused",
                       tipo_usuario=role, regiao=regiao, prefeitura_id=14)
        db.session.add(user)
        setup.users[key] = user
    db.session.commit()
    # O widget global inicializa sua configuração antes da verificação de leitura.
    from app.modules.chatbot import settings as chatbot_settings
    chatbot_settings.policy()
    try:
        yield setup
    finally:
        setup.tearDown()


def test_training_and_files_require_login(training):
    for path in ("/treinamentos", "/treinamentos/videos", "/agro/treinamentos", "/financeiro/treinamentos",
                 "/treinamentos/arquivos/guia-geral", "/treinamentos/arquivos/csv-territorio"):
        response = training.client.get(path)
        assert response.status_code == 302
        assert "/login" in response.location
        assert response.headers["Cache-Control"] == "private, no-store"


@pytest.mark.parametrize("role", ["dev", "covisa", "agent"])
def test_learning_center_available_without_granting_other_modules(training, role):
    training.login(role)
    # Sem funções de negócio, permanecem apenas os materiais de acesso comum.
    code = "agente_endemias" if role == "agent" else role
    db.session.add(CentralTiPerfilConfiguracao(perfil_codigo=code, versao=2))
    db.session.commit()
    response = training.client.get("/treinamentos")
    assert response.status_code == 200
    assert '<span>Treinamentos</span>' in response.text
    assert "Proteção de login" in response.text
    assert "Cadastro territorial" not in response.text
    assert 'href="/vigilancia/planejamento' not in response.text
    assert 'href="/acoes-realizadas' not in response.text
    assert training.client.get("/treinamentos/arquivos/csv-visitas").status_code == 404
    if role == "agent":
        assert training.client.get("/vigilancia/planejamento").status_code == 403
        assert training.client.get("/admin/usuarios/novo").status_code == 403


def test_agent_does_not_receive_coordination_and_import_guides(training):
    training.login("agent")
    response = training.client.get("/treinamentos")
    assert 'href="/vigilancia/agente?demo=true"' not in response.text
    assert 'href="/vigilancia/planejamento' not in response.text
    assert 'href="/vigilancia/sinan' not in response.text
    assert training.client.get("/treinamentos/arquivos/manual-liraa").status_code == 404


def test_resources_are_fixed_private_and_correctly_served(training):
    training.login()
    legacy_guide = "guia-reporte-acompanhamento-bugs"
    assert legacy_guide in MATERIALS
    for material_id, (relative, mimetype) in MATERIALS.items():
        with training.client.get(f"/treinamentos/arquivos/{material_id}") as response:
            assert response.headers["Cache-Control"] == "private, no-store"
            assert response.headers["X-Content-Type-Options"] == "nosniff"
            if material_id == legacy_guide:
                # O módulo antigo de bugs está desativado inclusive para dev.
                assert response.status_code == 403
                assert "Content-Disposition" not in response.headers
                assert response.mimetype != mimetype
            else:
                assert response.status_code == 200, material_id
                assert response.mimetype == mimetype
                assert response.data == (RESOURCE_DIR / relative).read_bytes()
                expected = "inline" if mimetype in {"application/pdf", "video/mp4"} else "attachment"
                assert response.headers["Content-Disposition"].startswith(expected)
    response = training.client.get("/treinamentos/arquivos/guia-protecao-login?baixar=1")
    assert response.headers["Content-Disposition"].startswith("attachment")
    for path in ("inexistente", "kit-testes", "kit-testes-sp", "..%2F..%2F.env", "guia-geral/../../.env"):
        assert training.client.get("/treinamentos/arquivos/" + path).status_code == 404


def configure(training, role, codes):
    profile = "covisa" if role == "covisa" else training.users[role].tipo_usuario
    db.session.add(CentralTiPerfilConfiguracao(perfil_codigo=profile, versao=2))
    for code in codes:
        db.session.add(CentralTiSelecao(perfil_codigo=profile, codigo=code))
    db.session.commit()


def test_every_material_has_an_explicit_valid_access_policy():
    from app.modules.gestao_ti.catalog import PERMISSION_CODES, AREA_CODES
    assert set(POLICIES) == set(MATERIALS) | set(ARCHIVED_MATERIALS) | {video["id"] for video in TRAINING_VIDEOS}
    for policy in POLICIES.values():
        assert policy.area in {"prefeitura", "agro", "financeiro", "common"}
        assert all(code in PERMISSION_CODES or code.removeprefix("area:") in AREA_CODES
                   for code in policy.permissions)


@pytest.mark.parametrize('key', ['guia-importacao-pecas-excel', 'guia-busca-equipamentos-responsaveis', 'guia-controles-remotos', 'guia-gestao-baterias', 'guia-manutencao-preventiva'])
@pytest.mark.parametrize('enforce', [True, False])
def test_excel_guide_is_visible_and_downloadable_for_maintenance(training, enforce, key):
    user = Usuario(login='training_maintenance', nome_uvis='Manutenção teste', senha_hash='unused',
                   tipo_usuario='manutencao', prefeitura_id=14)
    db.session.add(user)
    db.session.commit()
    training.users['manutencao'] = user
    training.app.config['CENTRAL_TI_ENFORCE_PERMISSIONS'] = enforce
    training.login('manutencao')
    path = '/treinamentos/arquivos/' + key
    assert path in training.client.get('/treinamentos').text
    response = training.client.get(path)
    assert response.status_code == 200
    assert response.mimetype == 'application/pdf'
    assert response.data == (RESOURCE_DIR / MATERIALS[key][0]).read_bytes()
    assert response.headers['Cache-Control'] == 'private, no-store'
    download = training.client.get(path + '?baixar=1')
    assert download.status_code == 200
    assert download.headers['Content-Disposition'].startswith('attachment')
    response.close()
    download.close()


@pytest.mark.parametrize('key', ['guia-importacao-pecas-excel', 'guia-busca-equipamentos-responsaveis', 'guia-controles-remotos', 'guia-gestao-baterias'])
def test_excel_guide_follows_stock_permission_for_listing_and_direct_download(training, key):
    path = '/treinamentos/arquivos/' + key
    for role in ('uvis', 'piloto', 'financeiro', 'agent'):
        training.login(role)
        assert path not in training.client.get('/treinamentos', follow_redirects=True).text
        for method in ('GET', 'HEAD'):
            denied = training.client.open(path + '?baixar=1', method=method, headers={'Range': 'bytes=0-99'})
            assert denied.status_code == 403
            assert denied.headers['Cache-Control'] == 'private, no-store'
    training.login('uvis')
    configure(training, 'uvis', ['area:sistema', 'sistema.estoque.consultar'])
    assert path in training.client.get('/treinamentos').text
    allowed = training.client.get(path)
    assert allowed.status_code == 200
    allowed.close()
    # Removing the capability also removes the PDF, including a previously copied URL.
    CentralTiSelecao.query.filter_by(perfil_codigo='uvis', codigo='sistema.estoque.consultar').delete()
    db.session.commit()
    assert path not in training.client.get('/treinamentos').text
    assert training.client.get(path).status_code == 403


@pytest.mark.parametrize('key', ['guia-importacao-pecas-excel', 'guia-busca-equipamentos-responsaveis', 'guia-controles-remotos', 'guia-gestao-baterias'])
def test_excel_guide_requires_authentication(training, key):
    response = training.client.get('/treinamentos/arquivos/' + key)
    assert response.status_code == 302
    assert '/login' in response.location


@pytest.mark.parametrize('enforce', [True, False])
def test_preventive_guide_restricted_audience_even_with_equipment_permissions(training, enforce):
    training.app.config['CENTRAL_TI_ENFORCE_PERMISSIONS'] = enforce
    path = '/treinamentos/arquivos/guia-manutencao-preventiva'
    assert training.client.get(path).status_code == 302
    for role in ('admin', 'diretor', 'uvis', 'piloto', 'prefeitura_admin'):
        configure(training, role, ['area:prefeitura', 'prefeitura.equipamentos.consultar'])
        training.login(role)
        assert path not in training.client.get('/treinamentos').text
        for method in ('GET', 'HEAD'):
            response = training.client.open(path, method=method, headers={'Range': 'bytes=0-99'})
            assert response.status_code == 403
    training.login('dev')
    response = training.client.get(path)
    assert response.status_code == 200
    response.close()


def test_preventive_guide_follows_type_specific_consultation_permissions(training):
    user = Usuario(login='training_preventive', nome_uvis='Manutenção teste', senha_hash='unused',
                   tipo_usuario='manutencao', prefeitura_id=14)
    db.session.add(user)
    db.session.commit()
    training.users['manutencao'] = user
    configure(training, 'manutencao', ['area:prefeitura', 'prefeitura.veiculos.consultar'])
    training.login('manutencao')
    path = '/treinamentos/arquivos/guia-manutencao-preventiva'
    assert path in training.client.get('/treinamentos').text
    response = training.client.get(path)
    assert response.status_code == 200
    response.close()
    CentralTiSelecao.query.filter_by(perfil_codigo='manutencao', codigo='prefeitura.veiculos.consultar').delete()
    db.session.commit()
    assert path not in training.client.get('/treinamentos').text
    assert training.client.get(path).status_code == 403


@pytest.mark.parametrize("enforce", [True, False])
def test_uvis_sees_own_guides_and_cannot_download_pilot_agro_or_finance(training, enforce):
    training.app.config["CENTRAL_TI_ENFORCE_PERMISSIONS"] = enforce
    training.login("uvis")
    page = training.client.get("/treinamentos")
    assert page.status_code == 200
    for key in ("guia-equipes-acesso-uvis", "guia-agenda-notificacoes", "guia-mapas-operacionais"):
        assert f'/treinamentos/arquivos/{key}' in page.text
        response = training.client.get(f'/treinamentos/arquivos/{key}')
        assert response.status_code == 200
        response.close()
    for key in ("guia-checklists-semanais", "guia-frota-turnos", "guia-central-financeiro", "guia-banco-talentos-agro", "guia-agro-comercial-operacao", "guia-geral"):
        assert f'/treinamentos/arquivos/{key}' not in page.text
        for method in ("get", "head"):
            response = getattr(training.client, method)(f'/treinamentos/arquivos/{key}', headers={"Range": "bytes=0-99"})
            assert response.status_code == 403, key
            assert response.headers["Cache-Control"] == "private, no-store"
    assert training.client.get('/agro/treinamentos').status_code == 403
    assert training.client.get('/financeiro/treinamentos').status_code == 403


def test_pilot_can_read_operational_guides(training):
    training.login("piloto")
    page = training.client.get('/treinamentos')
    for key in ("guia-checklists-semanais", "guia-frota-turnos"):
        assert f'/treinamentos/arquivos/{key}' in page.text
        response = training.client.get(f'/treinamentos/arquivos/{key}')
        assert response.status_code == 200
        response.close()
    assert '/treinamentos/arquivos/guia-equipes-acesso-uvis' not in page.text


def test_uvis_drive_video_follows_creation_permission_without_local_downloads(training):
    training.login('uvis')
    page=training.client.get('/treinamentos').text
    assert 'Central de vídeos</h2>' in page
    assert '/treinamentos/videos?video=video-quadra' in page
    assert '1 vídeo disponível' in page
    player=training.client.get('/treinamentos/videos?video=video-quadra')
    assert player.status_code==200
    assert 'https://drive.google.com/file/d/1TZNoxL-kYwHFet3P_JHw06ioDK-lgvsb/preview' in player.text
    assert player.text.count('class="video-playlist-item"')==1
    assert player.headers['Cache-Control']=='private, no-store'
    assert 'video-novidades' not in player.text
    for removed in ('Demonstração · Pesqueira', 'Demonstração · UVIS Sé', 'Kit Pesqueira', 'Kit UVIS Sé'):
        assert removed not in page
    for retired in ('video-quadra', 'legendas-quadra'):
        assert training.client.get('/treinamentos/arquivos/'+retired,headers={'Range':'bytes=0-1023'}).status_code==404
    configure(training,'uvis',['area:prefeitura','prefeitura.solicitacoes.consultar'])
    assert 'video-quadra' not in training.client.get('/treinamentos').text
    assert '1TZNoxL-kYwHFet3P_JHw06ioDK-lgvsb' not in training.client.get('/treinamentos').text
    assert training.client.get('/treinamentos/videos').status_code==403
    assert training.client.get('/treinamentos/arquivos/video-quadra').status_code==404
    assert training.client.get('/treinamentos/arquivos/legendas-quadra').status_code==404


def test_video_library_plays_each_registered_drive_file_and_filters_direct_links(training):
    training.login()
    home=training.client.get('/treinamentos')
    assert '3 vídeos disponíveis' in home.text
    for video in TRAINING_VIDEOS:
        page=training.client.get('/treinamentos/videos',query_string={'video':video['id']})
        assert page.status_code==200
        assert page.text.count('class="video-playlist-item"')==3
        assert page.text.count('<iframe ')==1
        assert f'https://drive.google.com/file/d/{video["drive_id"]}/preview' in page.text
        assert 'Abrir no Drive' not in page.text
    assert training.client.get('/treinamentos/videos?video=inexistente').status_code==404
    assert training.client.get('/treinamentos/videos?video=https://example.com').status_code==404
    training.login('uvis')
    for video_id in ('video-novidades','video-apresentacao-prefeitura'):
        for method in ('get','head'):
            response=getattr(training.client,method)('/treinamentos/videos',query_string={'video':video_id})
            assert response.status_code==403
            assert response.headers['Cache-Control']=='private, no-store'
    for role in ('piloto','financeiro','agent'):
        training.login(role)
        assert training.client.get('/treinamentos/videos').status_code==403


def test_finance_pdfs_and_azul_tutorials_keep_separate_catalogs(training):
    training.login("dev")
    page = training.client.get("/financeiro/treinamentos")
    assert page.status_code == 200
    document = tinyhtml5.parse(page.text, namespace_html_elements=False)
    library = document.find('.//section[@class="training-library"]')
    links = {link.get("href") for link in library.findall(".//a")}
    assert "/treinamentos/arquivos/guia-central-financeiro" in links
    assert "/treinamentos/arquivos/guia-azul-agro" not in links
    config = json.loads(document.find(".//script[@data-screen-guide-config]").text)
    assert any(group["id"] == "financeiro.contas" and group["functions"] for group in config["groups"])
    assert all(group["area"] == "financeiro" for group in config["groups"])


def test_finance_and_agro_are_separate_tabs_and_contexts(training):
    training.login("financeiro")
    response = training.client.get('/treinamentos')
    assert response.status_code == 302 and response.location.endswith('/financeiro/treinamentos')
    page = training.client.get(response.location)
    assert page.status_code == 200
    assert '/treinamentos/arquivos/guia-central-financeiro' in page.text
    assert '/treinamentos/arquivos/guia-banco-talentos-agro' not in page.text
    assert 'href="/agro/treinamentos"' not in page.text
    assert 'href="/treinamentos"' not in page.text
    training.login("admin")
    page = training.client.get('/agro/treinamentos')
    assert page.status_code == 200
    assert '/treinamentos/arquivos/guia-agro-comercial-operacao' in page.text
    assert '/treinamentos/arquivos/guia-central-financeiro' not in page.text
    assert '/treinamentos/arquivos/guia-checklists-semanais' not in page.text
    assert training.client.get('/financeiro/treinamentos').status_code == 403


def test_central_ti_grants_and_revokes_guides_without_borrowing_operations(training):
    training.login("uvis")
    assert training.client.get('/treinamentos/arquivos/guia-agenda-notificacoes').status_code == 200
    configure(training, "uvis", ["area:prefeitura", "prefeitura.veiculos.consultar"])
    page = training.client.get('/treinamentos')
    assert '/treinamentos/arquivos/guia-rastreamento-veiculos' in page.text
    assert '/treinamentos/arquivos/guia-frota-turnos' not in page.text
    assert '/treinamentos/arquivos/guia-agenda-notificacoes' not in page.text
    assert training.client.get('/treinamentos/arquivos/guia-agenda-notificacoes').status_code == 403
    assert training.client.get('/treinamentos/arquivos/guia-frota-turnos').status_code == 403


def test_orthomosaic_fixed_access_is_preserved(training):
    user = Usuario(login='training_mapping', nome_uvis='Mapeamento fictício', senha_hash='unused',
                   tipo_usuario='ortomosaico', prefeitura_id=14)
    db.session.add(user)
    db.session.commit()
    training.users['mapping'] = user
    training.login('mapping')
    page = training.client.get('/treinamentos')
    assert page.status_code == 200
    assert '/treinamentos/arquivos/guia-ortomosaicos' in page.text
    response = training.client.get('/treinamentos/arquivos/guia-ortomosaicos')
    assert response.status_code == 200
    response.close()
    assert training.client.get('/treinamentos/arquivos/guia-checklists-semanais').status_code == 403
    assert training.client.get('/admin/usuarios/novo').status_code == 403


def test_page_and_downloads_do_not_write_database(training):
    training.login()
    from sqlalchemy import event
    def reject_write(conn, cursor, statement, *args):
        assert statement.lstrip().split()[0].upper() not in {"INSERT", "UPDATE", "DELETE", "ALTER", "CREATE", "DROP"}
    event.listen(db.engine, "before_cursor_execute", reject_write)
    try:
        assert training.client.get("/treinamentos").status_code == 200
        assert training.client.get("/treinamentos/videos").status_code == 200
        assert training.client.get("/treinamentos/arquivos/guia-protecao-login").status_code == 200
    finally:
        event.remove(db.engine, "before_cursor_execute", reject_write)
    validate_route_policy(training.app)


def test_linked_sinan_example_is_valid():
    content = (RESOURCE_DIR / ARCHIVED_MATERIALS["csv-sinan"][0]).read_bytes()
    assert len(parse_cases(content, dict(disease="dengue", ibge="2610905", year=2026), True)) == 6



def test_azul_agro_manual_pilot_access_and_revocation(training):
    from app.models import EquipeAgro, PilotoAgro
    team = EquipeAgro(nome='Equipe DEMO', prefeitura_id=14)
    db.session.add(team)
    db.session.flush()
    pilot = PilotoAgro(nome='Piloto DEMO', prefeitura_id=14, equipe_agro_id=team.id, ativo=True)
    db.session.add(pilot)
    db.session.flush()
    user = Usuario(login='piloto_guia_demo', nome_uvis='Piloto DEMO', senha_hash='unused',
                   tipo_usuario='piloto_agro', prefeitura_id=14, piloto_agro_id=pilot.id)
    db.session.add(user)
    db.session.commit()
    training.users['piloto_agro'] = user
    training.login('piloto_agro')
    page = training.client.get('/agro/treinamentos')
    assert page.status_code == 200
    assert 'Azul no Agro: segundo pacote' in page.text
    assert training.client.get('/treinamentos/arquivos/guia-azul-agro').status_code == 200
    pilot.ativo = False
    db.session.commit()
    assert training.client.get('/treinamentos/arquivos/guia-azul-agro').status_code == 403


def test_equipment_guide_accepts_maintenance_capability_without_stock_access(training):
    path = '/treinamentos/arquivos/guia-busca-equipamentos-responsaveis'
    training.login('uvis')
    configure(training, 'uvis', ['area:prefeitura', 'prefeitura.equipamentos.consultar', 'prefeitura.equipamentos.editar'])
    assert path in training.client.get('/treinamentos').text
    response = training.client.get(path)
    assert response.status_code == 200
    response.close()
    assert training.client.get('/estoque').status_code == 403
    CentralTiSelecao.query.filter_by(perfil_codigo='uvis', codigo='prefeitura.equipamentos.editar').delete()
    db.session.commit()
    assert training.client.get(path).status_code == 403
