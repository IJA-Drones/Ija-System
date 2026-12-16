"""Exercise the registered map routes and Central TI using disposable SQLite only."""
from datetime import date, datetime, timezone
from unittest.mock import patch

import pytest
from sqlalchemy.exc import SQLAlchemyError

from app.extensions import db
from app.modules.dev_dashboard.presence_rooms import presence_room, screen_room
from app.modules.gestao_ti.permissions import route_options, validate_route_policy
from app.modules.mapas import replay, routes
from app.shared.timezone import BRAZIL_TZ
from tests import test_central_ti_permissions as central


PAGE = "/mapas/replay"
API = "/api/mapas/replay"
DAY = "2025-06-01"
DATA = f"{API}?date={DAY}"
MAP = "prefeitura.mapas.consultar"
ORDERS = "prefeitura.os.consultar"


@pytest.fixture
def setup():
    state = central.CentralTiPermissionsTests()
    state.setUp()
    try:
        assert db.engine.url.drivername == "sqlite" and db.engine.url.database == ":memory:"
        yield state
    finally:
        state.tearDown()


def assert_private(response, status):
    assert response.status_code == status
    assert response.cache_control.private and response.cache_control.no_store


def test_replay_uses_the_map_permission_and_only_the_page_counts_as_navigation(setup):
    validate_route_policy(setup.app)
    for endpoint in ("main.replay_operacional", "main.replay_operacional_dados"):
        assert route_options(endpoint) == (MAP,)
    assert presence_room("main.replay_operacional", PAGE, None, "dev") == "operations"
    assert screen_room("main.replay_operacional_dados", API) is None


def test_replay_requires_authentication_and_rejects_non_management_profiles(setup):
    with patch.object(replay, "build_replay") as read:
        for path in (PAGE, DATA):
            response = setup.client.get(path)
            assert_private(response, 302)
            assert "/login" in response.location
        for role in ("piloto", "uvis", "financeiro", "prefeitura_admin", "operario"):
            setup.login(role)
            for path in (PAGE, DATA):
                assert_private(setup.client.get(path), 403)
        read.assert_not_called()


def test_map_button_and_both_routes_follow_grants_and_revocations(setup):
    setup.login("admin")
    link = f'href="{PAGE}"'
    setup.configure("admin", [MAP])
    assert link not in setup.client.get("/mapa-relatorio").text
    for path in (PAGE, DATA):
        assert_private(setup.client.get(path), 403)

    setup.configure("admin", [MAP, ORDERS])
    page = setup.client.get("/mapa-relatorio")
    assert page.status_code == 200 and link in page.text and "Replay do dia" in page.text
    assert_private(setup.client.get(DATA), 200)

    setup.configure("admin", [ORDERS])
    for path in (PAGE, DATA):
        assert_private(setup.client.get(path), 403)

    setup.configure("uvis", [MAP, ORDERS])
    setup.login("uvis")
    page = setup.client.get("/mapa-relatorio")
    assert page.status_code == 200 and link not in page.text
    for path in (PAGE, DATA):
        assert_private(setup.client.get(path), 403)


def test_page_and_api_use_sao_paulo_day_at_the_utc_boundary(setup):
    setup.login("diretor")
    instant = datetime(2025, 6, 2, 2, 59, tzinfo=timezone.utc)
    with patch("app.shared.timezone.datetime") as clock:
        clock.now.side_effect = lambda tz: instant.astimezone(tz)
        with patch.object(routes, "render_template", return_value="Replay") as render:
            assert_private(setup.client.get(PAGE), 200)
            render.assert_called_once_with("replay_operacional.html", today_iso=DAY)
        clock.now.assert_called_with(BRAZIL_TZ)
        assert_private(setup.client.get(f"{API}?date=2025-06-02"), 400)
        response = setup.client.get(DATA)
        assert_private(response, 200)
        assert response.json["date"] == DAY


def test_empty_day_returns_empty_record_layers_without_demo_data(setup):
    setup.login("dev")
    with setup.client, patch.object(replay, "build_replay", wraps=replay.build_replay) as read:
        response = setup.client.get(DATA)
        read.assert_called_once()
        assert read.call_args.args[0] == date.fromisoformat(DAY)
        assert read.call_args.args[1].id == setup.users["dev"].id
    assert_private(response, 200)
    assert response.json == {
        "date": DAY, "source": "records", "orders": [], "flights": [], "vehicles": [], "notes": [],
    }


def test_replay_only_accepts_one_calendar_day_in_iso_format(setup):
    setup.login("admin")
    with patch.object(replay, "build_replay") as read:
        for query in ("", "date=", "date=20250201", "date=2025-02-29", "date=2025-W05-2",
                      "date=9999-12-31", f"date={DAY}&date={DAY}", f"date={DAY}&source=demo"):
            response = setup.client.get(f"{API}?{query}")
            assert_private(response, 400)
            assert set(response.json) == {"message"}
        read.assert_not_called()


def test_failures_never_leak_internal_details_or_replace_the_day_with_empty_data(setup):
    setup.login("dev")
    for error, status in ((PermissionError, 403), (ValueError, 400), (SQLAlchemyError, 503)):
        with patch.object(replay, "build_replay", side_effect=error("private-details")):
            response = setup.client.get(DATA)
        assert_private(response, status)
        assert set(response.json) == {"message"}
        assert "private-details" not in response.text
