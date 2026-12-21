"""Room placement uses existing page metadata, including background request origins."""
from datetime import datetime, timedelta

import pytest
from flask import Flask

from app.extensions import db
from app.models import Usuario, UsuarioPresenca
from app.modules.dev_dashboard.presence_rooms import presence_room
from app.modules.dev_dashboard.service import _serialize_presence, _user_presence_summary
from app.modules.gestao_ti.catalog import PROFILE_CODES
from app.modules.gestao_ti.navigation import SCREENS
from app.modules.usuarios.service import ADMIN_USER_TYPES


@pytest.mark.parametrize(("screen", "room"), [
    ("dashboard", "hall"),
    ("piloto_os_formulario_view", "reports"),
    ("central_ti_usuario", "tech"),
    ("equipamentos_manutencao", "repair"),
    ("mapa_relatorio", "operations"),
    ("listar_equipes", "team"),
    ("piloto_os", "orders"),
    ("relatorios_dji_logs", "flights"),
    ("veiculos_menu", "fleet"),
    ("agenda", "agenda"),
    ("admin_checklists_semanais", "stock"),
    ("admin_prefeituras", "clients"),
    ("admin_usuario_editar", "admin"),
    ("feedback_listar", "support"),
    ("configuracoes_documentos", "documents"),
    ("treinamentos", "training"),
    ("agro_treinamentos", "agro_team"),
    ("agro_piloto_dashboard", "agro_team"),
    ("admin_agro", "agro_sales"),
    ("agro_root", "agro_sales"),
    ("vigilancia_sinan", "surveillance"),
    ("larvascan_os", "lab"),
    ("relatos_saude_listar", "health"),
    ("uvis_denuncia_detalhe", "complaints"),
    ("acoes_listar", "portal"),
    ("agro_orcamentos_listar", "agro_sales"),
    ("agro_orcamentos_template_mapeamento", "agro_maps"),
    ("agro_checklists_semanais", "agro_fleet"),
    ("agro_logs_voo", "flights"),
    ("agro_relatos_ia", "flights"),
    ("agro_os_listar", "agro_orders"),
    ("agro_pilotos_listar", "agro_team"),
    ("agro_contas_pagar_listar", "accounts"),
    ("agro_bancos_conciliacao", "banking"),
    ("agro_contratos_comprovantes", "receipts"),
    ("agro_contratos_listar", "contracts"),
    ("agro_financeiro_dashboard", "finance"),
])
def test_room_by_screen(screen, room):
    assert presence_room("main." + screen, None, None) == room


def test_every_navigation_screen_has_a_room():
    for screens in SCREENS.values():
        for screen, _ in screens:
            if screen != "admin_dashboard":
                assert presence_room("main." + screen, None, None) != "hall", screen


def test_every_registered_profile_has_a_fallback_room():
    for profile in PROFILE_CODES.union(ADMIN_USER_TYPES):
        assert presence_room(None, None, None, profile) != "hall", profile
    assert presence_room(None, None, None, "perfil_desconhecido") == "hall"


@pytest.mark.parametrize(("role", "region", "room", "avatar"), [
    ("piloto", None, "orders", "pilot"),
    ("piloto_agro", None, "agro_orders", "pilot"),
    ("manutencao", None, "repair", "technician"),
    ("sup_veiculo", None, "fleet", "technician"),
    ("sup_veiculos", None, "fleet", "technician"),
    ("equipe_oceano", None, "team", "team"),
    ("equipe_uvis", None, "team", "team"),
    ("visualizar", "COVISA", "surveillance", "default"),
    ("visualizar", None, "reports", "default"),
    ("ortomosaico", None, "operations", "default"),
    (" Dev ", None, "tech", "default"),
])
def test_profile_fallback_and_avatar_use_existing_role_normalization(role, region, room, avatar):
    now = datetime(2026, 12, 15, 12)
    presence = UsuarioPresenca(
        usuario=Usuario(tipo_usuario=role, regiao=region), ultimo_acesso_em=now,
        ultimo_endpoint="main.feedback_notificacoes_status", ultimo_path="/feedback/notificacoes/status",
    )
    item = _serialize_presence(presence, now)
    assert (item["room"], item["avatar"]) == (room, avatar)
    assert item["type"] == role


@pytest.mark.parametrize(("role", "work_page", "room"), [
    ("piloto", "main.piloto_os", "orders"),
    ("piloto_agro", "main.agro_piloto_os_listar", "agro_orders"),
])
def test_pilots_can_visit_other_screens_and_enter_through_the_hall(role, work_page, room):
    assert presence_room("auth.login", "/login", None, role) == "hall"
    assert presence_room("main.inicio", "/inicio", None, role) == "hall"
    assert presence_room(work_page, None, None, role) == room
    assert presence_room("main.relatorios_dji_logs", None, None, role) == "flights"
    assert presence_room("main.visualizar_dji_kml_route", None, None, role) == "flights"
    assert presence_room("main.agro_logs_voo", None, None, role) == "flights"
    assert presence_room("main.piloto_os_formulario_view", None, None, role) == "reports"
    assert presence_room("main.agro_piloto_mapeamentos_listar", None, None, role) == "agro_maps"
    assert presence_room("main.piloto_veiculos", None, None, role) == "fleet"
    assert presence_room("main.treinamentos", None, None, role) == "training"
    assert presence_room("auth.logout", "/logout", None, role) == "hall"
    assert presence_room("main.piloto_os", None, None, "equipe_oceano") == "orders"


@pytest.mark.parametrize(("role", "avatar"), [
    ("piloto", "pilot"),
    ("piloto_agro", "pilot"),
    ("admin", "default"),
    ("equipe_oceano", "team"),
])
def test_flight_page_preserves_avatar_for_yard_or_control_room(role, avatar):
    now = datetime(2026, 12, 15, 12)
    activity = UsuarioPresenca(
        usuario=Usuario(tipo_usuario=role), ultimo_acesso_em=now,
        ultimo_endpoint="main.visualizar_dji_kml_route", ultimo_path="/relatorios/dji-logs/rota/17",
    )
    item = _serialize_presence(activity, now)
    assert (item["room"], item["avatar"]) == ("flights", avatar)


def test_farm_and_standalone_finance_have_distinct_destinations():
    endpoint = "main.agro_financeiro_dashboard"
    assert presence_room(endpoint, "/agro/financeiro", None) == "agro_sales"
    assert presence_room(endpoint, "/financeiro/painel", None) == "finance"


def test_shared_agro_and_finance_supplier_routes():
    assert presence_room("main.agro_fornecedores_listar", "/agro/fornecedores", None) == "agro_sales"
    assert presence_room("main.agro_fornecedores_listar", "/financeiro/fornecedores", None) == "contracts"


@pytest.fixture
def dashboard_request():
    app = Flask(__name__)
    app.add_url_rule("/dev", endpoint="main.dev_dashboard")
    app.add_url_rule("/dev/data", endpoint="main.dev_dashboard_data")
    app.add_url_rule("/piloto/os", endpoint="main.piloto_os")
    app.add_url_rule("/relatorios/dji-logs", endpoint="main.relatorios_dji_logs")
    app.add_url_rule("/piloto/os/<int:os_id>/formulario", endpoint="main.piloto_os_formulario_view")
    with app.test_request_context("/dev/data", base_url="https://example.test"):
        yield


def test_last_page_takes_priority_and_login_and_logout_use_hall(dashboard_request):
    previous = "https://example.test/dev"
    assert presence_room("main.agenda", "/agenda", previous) == "agenda"
    assert presence_room("auth.login", "/login", previous) == "hall"
    assert presence_room("auth.logout", "/logout", previous) == "hall"
    assert presence_room(None, "/dev", None) == "tech"
    assert presence_room("main.dev_dashboard_data", "/dev/data", previous, "piloto") == "tech"
    assert presence_room(None, None, "https://example.test/piloto/os", "piloto") == "orders"
    assert presence_room(None, None, "https://example.test/relatorios/dji-logs", "piloto") == "flights"
    assert presence_room(None, None, "https://other.test/relatorios/dji-logs", "piloto") == "orders"


@pytest.mark.parametrize("endpoint", ["main.agro_ia_ao_vivo", "main.agro_ia_imagem"])
def test_agro_media_requests_keep_the_referring_room(dashboard_request, endpoint):
    assert presence_room(endpoint, None, "https://example.test/dev") == "tech"
    assert presence_room(endpoint, None, None) == "hall"


def test_polling_uses_referring_page_without_changing_recorded_activity(dashboard_request):
    now = datetime.utcnow()
    activity = UsuarioPresenca(
        usuario_id=1, ultimo_acesso_em=now, ultimo_endpoint="main.feedback_notificacoes_status",
        ultimo_path="/feedback/notificacoes/status",
        referrer="https://example.test/piloto/os/72/formulario?next=/dev#tab",
    )
    item = _serialize_presence(activity, now)
    assert item["room"] == "reports"
    assert item["endpoint"] == activity.ultimo_endpoint
    assert item["path"] == activity.ultimo_path
    assert item["status"] == "online"


@pytest.mark.parametrize("referrer", [
    None, "https://example.test.invalid/dev", "http://example.test/dev",
    "https://example.test:8080/dev", "https://[invalid", "https://example.test/unknown",
    "https://example.test/dev/data",
])
def test_background_activity_without_a_known_local_page_uses_hall(dashboard_request, referrer):
    assert presence_room("main.dev_dashboard_data", "/dev/data", referrer) == "hall"


def test_all_online_and_away_users_are_included_even_above_history_limit():
    app = Flask(__name__)
    app.config.update(TESTING=True, SQLALCHEMY_DATABASE_URI="sqlite://")
    db.init_app(app)
    now = datetime(2026, 12, 15, 12)
    with app.app_context():
        db.create_all()
        for i in range(100):
            user = Usuario(login=f"conta{i}", nome_uvis=f"Pessoa {i}", tipo_usuario="piloto", senha_hash="dummy")
            if i == 99:
                db.session.add(user)  # An account that has never visited must not appear.
                continue
            if i < 45:
                age = 5
            elif i < 54:
                age = 30
            else:
                age = i
            db.session.add(UsuarioPresenca(
                usuario=user, ultimo_acesso_em=now - timedelta(minutes=age),
                ultimo_endpoint="main.relatorios_dji_logs", ultimo_path="/relatorios/dji-logs",
                logout_em=now - timedelta(minutes=age) if i == 0 else None,
            ))
        db.session.commit()
        db.session.remove()

        summary = _user_presence_summary(now)
        by_login = {row["login"]: row for row in summary["users"]}
        assert summary["online_count"] == 44
        assert summary["away_count"] == 9
        assert summary["offline_count"] == 41  # 40 older entries plus the recent explicit logout.
        assert summary["tracked_count"] == len(by_login) == 94
        assert by_login["conta0"]["status"] == "offline"
        assert by_login["conta53"]["status"] == "away"
        assert "conta99" not in by_login
        assert all(row["room"] == "flights" and row["avatar"] == "pilot" for row in by_login.values())
