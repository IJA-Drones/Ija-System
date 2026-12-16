"""Exercise the replay against a disposable database, with no provider or app factory."""
import json
from datetime import date, datetime, time, timedelta
from types import SimpleNamespace

import pytest
from flask import Flask, g
from sqlalchemy import event

from app.extensions import db
from app.models import (
    CentralTiUsuarioConfiguracao, CentralTiUsuarioSelecao, DjiFlightKmlRoute,
    DjiFlightLogImport, DjiFlightRecord, Equipe, OrdemServico, OrdemServicoEquipeUvis,
    Prefeitura, RastreamentoHistorico, Solicitacao, Usuario, Veiculos,
)
from app.modules.mapas import replay


DAY = date(2025, 2, 12)
START = datetime.combine(DAY, time.min)
UTC_START = START + timedelta(hours=3)
POINTS = [{"lat": -23.5, "lng": -46.6, "alt": 50}, {"lat": -23.51, "lng": -46.62}]


@pytest.fixture
def app(monkeypatch):
    app = Flask(__name__)
    app.config.update(TESTING=True, SQLALCHEMY_DATABASE_URI="sqlite://")
    db.init_app(app)
    monkeypatch.setattr(replay, "current_brazil_date", lambda: DAY)
    with app.app_context():
        db.create_all()
        for i in (1, 2):
            db.session.add(Prefeitura(id=i, nome=f"Test {i}", slug=f"test-{i}"))
            db.session.add(Equipe(id=i, nome_equipe=f"Test {i}", prefeitura_id=i))
        db.session.add(Usuario(id=99, nome_uvis="Test", login="test", senha_hash="unused", tipo_usuario="admin"))
        db.session.add(DjiFlightLogImport(id=1, original_filename="test", stored_filename="test",
                                          stored_path="private-file", file_sha256="test"))
        db.session.commit()
        yield app
        db.session.remove()
        db.drop_all()


def actor(tenant=None, role="admin", authenticated=True):
    return SimpleNamespace(id=99, tipo_usuario=role, prefeitura_id=tenant, is_authenticated=authenticated)


def vehicle(key, tenant=1, status="Ativo"):
    db.session.add(Veiculos(id=key, placa=f"TEST{key}", modelo="Test", renomacao="Test", operacao="PMSP",
                            frota="PROPRIA", prefeitura_id=tenant, status=status, responsavel="private-driver"))


def gps(key, second, lat=-23.5, lng=-46.6, tenant=1, demo=False, origin=UTC_START):
    db.session.add(RastreamentoHistorico(
        veiculo_id=key, prefeitura_id=tenant, latitude=lat, longitude=lng, is_demo=demo,
        reportado_em=origin + timedelta(seconds=second),
    ))


def order(key, stamp, tenant=1, route=None, uvis=False, protocol=None, lat="-23.5", lng="-46.6"):
    db.session.add(Solicitacao(
        id=key, prefeitura_id=tenant, data_agendamento=DAY - timedelta(days=1), hora_agendamento=time(9),
        protocolo=protocol, latitude=lat, longitude=lng, status="CONCLUÍDO", usuario_id=99, foco="Test",
        cep="00000-000", logradouro="private-address", bairro="Test", cidade="Test", uf="SP",
    ))
    if uvis:
        row = OrdemServicoEquipeUvis(equipe_uvis_nome="private-team", status="CONCLUIDO")
    else:
        row = OrdemServico(equipe_id=tenant or 1, dji_kml_route_id=route, assinatura_piloto="private-signature")
    row.id = row.solicitacao_id = key
    row.respondido_em = stamp
    db.session.add(row)


def flight(key, stamp=START, duration="01:30", *, points=POINTS, log=None, code=None, area=1.7):
    if log:
        db.session.add(DjiFlightRecord(
            id=key, import_id=1, source_row_number=key, fingerprint=f"test-{key}", flight_window="test",
            flight_start=log[0], flight_end=log[1], sprayed_area_ha=4.5, raw_payload="private-log",
        ))
    db.session.add(DjiFlightKmlRoute(
        id=key, route_code=code or f"KML-{key}", flight_record_id=key if log else None,
        route_timestamp=stamp, flight_time_raw=duration, task_area=area, pilot_name="private-pilot",
        original_filename="private-file", stored_filename="test", stored_path="private-path",
        file_sha256=f"test-{key}", points_json=points if isinstance(points, str) else json.dumps(points),
    ))


def test_identity_and_date_guards_run_before_reading_records(app):
    for user in [None, actor(authenticated=False), actor(role="piloto"), actor(1, "prefeitura_admin")]:
        assert not replay.can_view_replay(user)
        with pytest.raises(PermissionError):
            replay.build_replay(DAY, user)
    for role in ["admin", "dev", "diretor"]:
        assert replay.can_view_replay(actor(role=role))
    for day in [None, "2025-02-12", START, DAY + timedelta(days=1)]:
        with pytest.raises(ValueError):
            replay.build_replay(day, actor())
    assert replay.build_replay(DAY, actor()) == {
        "date": DAY.isoformat(), "source": "records", "vehicles": [], "flights": [], "orders": [], "notes": [],
    }


@pytest.mark.parametrize("modules,allowed", [
    (["mapas"], None), (["voos", "os"], None), (["mapas", "os"], "orders"),
    (["mapas", "rastreamento_veiculos"], "vehicles"), (["mapas", "voos"], "flights"),
])
def test_central_ti_requires_maps_and_queries_only_authorized_layers(app, modules, allowed):
    app.config.update(CENTRAL_TI_ENABLED=True, CENTRAL_TI_ENFORCE_PERMISSIONS=True,
                      CENTRAL_TI_USER_PERMISSIONS_ENABLED=True)
    db.session.add(CentralTiUsuarioConfiguracao(usuario_id=99))
    for code in ["area:prefeitura", *(f"prefeitura.{key}.consultar" for key in modules)]:
        db.session.add(CentralTiUsuarioSelecao(usuario_id=99, codigo=code))
    vehicle(1)
    gps(1, 0)
    gps(1, 30)
    order(1, START)
    flight(1)
    db.session.commit()
    sql = []
    with app.test_request_context():
        event.listen(db.engine, "before_cursor_execute", lambda conn, cur, stmt, *rest: sql.append(stmt.lower()))
        assert replay.can_view_replay(actor()) == bool(allowed)
        if allowed:
            payload = replay.build_replay(DAY, actor())
            assert payload["notes"]
            assert {k for k in ("vehicles", "flights", "orders") if payload[k]} == {allowed}
        else:
            with pytest.raises(PermissionError):
                replay.build_replay(DAY, actor())
    for layer, table in [("vehicles", "rastreamento_historicos"), ("orders", "ordens_servico"),
                         ("flights", "dji_flight_kml_routes")]:
        assert any(table in query for query in sql) == (layer == allowed)


def test_real_gps_uses_the_local_day_last_reading_per_second_and_active_vehicles(app):
    vehicle(1)
    for second in [-1, 0, .25, 86400]:
        gps(1, second)
    gps(1, .9, lat=-23.51)
    gps(1, 30, lat=92)
    gps(1, 50, lat=0, lng=0)
    gps(1, 60, demo=True)
    gps(1, 86399, lat=-23.55)
    vehicle(2, status=" INATIVO ")
    vehicle(3)
    for second in [15, 30]:
        gps(2, second)
        gps(3, second, demo=True)
    gps(3, 0)
    db.session.commit()
    payload = replay.build_replay(DAY, actor())
    assert payload["vehicles"] == [{"id": "1", "label": "Veículo 01",
                                    "points": [[-23.51, -46.6, 0], [-23.55, -46.6, 86399]]}]
    assert any("inválidas" in note for note in payload["notes"])
    assert any("duas posições" in note for note in payload["notes"])


def test_historical_gps_uses_sao_paulo_offset_for_that_date(app):
    # São Paulo observed summer time on this date (UTC−02).
    vehicle(1)
    for second in [-1, 0, 3600, 86400]:
        gps(1, second, origin=datetime(2018, 12, 10, 2))
    db.session.commit()
    result = replay.build_replay(date(2018, 12, 10), actor())
    assert [p[2] for p in result["vehicles"][0]["points"]] == [0, 3600]


def test_orders_use_local_response_not_schedule_and_never_include_seeded_records(app):
    order(1, START + timedelta(seconds=86399))
    order(2, START, uvis=True, lat="-23,556", lng="-46,612")
    order(3, START - timedelta(microseconds=1))
    order(4, START + timedelta(days=1), uvis=True)
    order(5, None)
    order(6, START, protocol="DEMO-KML-OS")
    order(7, START, protocol="REAL-KML-R123")
    order(8, START, uvis=True, protocol="DEMO-CONSULTA-PESQ-202610-002")
    order(9, START, lat="nan")
    order(10, START, lng="181")
    db.session.commit()
    data = replay.build_replay(DAY, actor())
    assert data["orders"] == [
        {"id": "uvis-2", "at": 0, "label": "OS #2", "lat": -23.556, "lng": -46.612},
        {"id": "os-1", "at": 86399, "label": "OS #1", "lat": -23.5, "lng": -46.6},
    ]
    assert any("formulário" in note for note in data["notes"])


def test_direct_and_workspace_scopes_apply_to_both_gps_rows_and_every_kml_link(app):
    for key in (1, 2, 3, 4, 5):
        flight(key)
    order(1, START, tenant=1, route=1)
    order(2, START, tenant=2, route=2)
    order(3, None, tenant=1, route=3)
    order(4, None, tenant=2, route=3)
    order(5, START, tenant=1, route=4, protocol="REAL-KML-R4")
    order(6, START, tenant=2, uvis=True)
    for key, own, reported in [(1, 1, 1), (2, 2, 2), (3, 1, 2), (4, 2, 1), (5, None, None)]:
        vehicle(key, tenant=own)
        for second in (0, 300):
            gps(key, second, tenant=reported)
    db.session.commit()

    def ids(user):
        data = replay.build_replay(DAY, user)
        return [{item["id"] for item in data[layer]} for layer in ("vehicles", "flights", "orders")]

    assert ids(actor(1)) == [{"1"}, {"1"}, {"os-1"}]
    assert ids(actor(2)) == [{"2"}, {"2"}, {"os-2", "uvis-6"}]
    assert ids(actor()) == [{"1", "2", "5"}, {"1", "2", "3", "4", "5"}, {"os-1", "os-2", "uvis-6"}]
    with app.test_request_context():
        g.financeiro_empresa = {"prefeitura_id": 2}
        assert ids(actor()) == [{"2"}, {"2"}, {"os-2", "uvis-6"}]
        assert ids(actor(1)) == [set(), set(), set()]


def test_dji_log_is_local_and_precedes_kml_duration_with_a_safe_fallback(app):
    flight(1, stamp=START - timedelta(days=3), duration="70", log=(START, START + timedelta(seconds=60)))
    flight(2, stamp=START + timedelta(hours=13), duration="01:02:03", area=-1)
    flight(3, duration="46")
    flight(4, duration="00:00")
    flight(5, code="DEMO-KML-OS-ROTA-001")
    flight(6, stamp=START + timedelta(days=1))
    flight(7, log=(START - timedelta(minutes=1), START))
    db.session.commit()
    data = replay.build_replay(DAY, actor())
    points = [[-23.5, -46.6], [-23.51, -46.62]]
    assert data["flights"] == [
        {"id": "1", "label": "Drone 01", "start": 0, "end": 60, "areaHa": 4.5, "points": points},
        {"id": "2", "label": "Drone 02", "start": 46800, "end": 50523, "areaHa": 0, "points": points},
    ]
    assert all(any(word in note for note in data["notes"]) for word in ("intervalo", "KML", "interpolado", "0 ha"))


def test_midnight_cuts_follow_distance_along_the_track_not_vertex_count(app):
    # The first segment covers only one tenth of the total distance.
    points = [{"lat": lat, "lng": -46} for lat in (-23, -22.999, -22.99)]
    flight(1, START - timedelta(minutes=5), "10:00", points=points)
    flight(2, START + timedelta(hours=23, minutes=55), "10:00", points=points)
    db.session.commit()
    data = replay.build_replay(DAY, actor())
    a, b = data["flights"]
    assert (a["start"], a["end"], b["start"], b["end"]) == (0, 300, 86100, 86400)
    assert a["points"][0] == pytest.approx([-22.995, -46])
    assert a["points"][1:] == [[-22.99, -46]]
    assert b["points"][:-1] == [[-23, -46], [-22.999, -46]]
    assert b["points"][-1] == pytest.approx([-22.995, -46])
    assert a["areaHa"] == b["areaHa"] == 1.7
    assert any("área total" in note for note in data["notes"])


def test_invalid_or_oversized_gis_routes_are_omitted_instead_of_bridging_gaps(app, monkeypatch):
    monkeypatch.setattr(replay, "MAX_KML_CHARS", 180)
    for i, points in enumerate([
        "{", "null", POINTS[:1], [POINTS[0]] * 2, [POINTS[0], {"lat": False, "lng": 1}, POINTS[1]],
        [POINTS[0], {"lat": 0, "lng": 0}], [POINTS[0], {"lat": 1, "lng": "inf"}],
        [POINTS[0], {"lat": 91, "lng": -46}], POINTS * 5,
    ], 1):
        flight(i, points=points)
    db.session.commit()
    data = replay.build_replay(DAY, actor())
    assert data["flights"] == []
    assert any("Trajetos DJI" in note for note in data["notes"])


def test_limits_preserve_endpoints_and_ignore_yesterdays_unrelated_kml(app, monkeypatch):
    for key, limit in [("MAX_FLIGHTS", 1), ("MAX_TRACK_POINTS", 3), ("MAX_ORDERS", 1)]:
        monkeypatch.setattr(replay, key, limit)
    vehicle(1)
    for second in range(10):
        gps(1, second, lat=-23 + second / 100)
    flight(1, START - timedelta(hours=9))
    flight(2, START, points=[{"lat": -23 + i / 100, "lng": -46} for i in range(10)])
    flight(3, START + timedelta(minutes=5))
    order(1, START + timedelta(minutes=1))
    order(2, START, uvis=True)
    db.session.commit()
    data = replay.build_replay(DAY, actor())
    assert [f["id"] for f in data["flights"]] == ["2"]
    assert [o["id"] for o in data["orders"]] == ["uvis-2"]
    for layer in ("vehicles", "flights"):
        path = data[layer][0]["points"]
        assert len(path) == 3 and path[0][0] == -23 and path[-1][0] == -22.91
    assert sum("limitada" in note for note in data["notes"]) == 2


def test_build_reads_only_required_fields_without_flushing_or_calling_providers(app, monkeypatch):
    vehicle(1)
    gps(1, 0)
    gps(1, 60)
    order(1, START, route=1)
    flight(1)
    db.session.commit()
    pending = Prefeitura(nome="private-pending", slug="pending")
    db.session.add(pending)
    statements = []

    def capture(conn, cursor, statement, *args):
        statements.append(statement.lower())
        assert statement.lstrip().upper().startswith("SELECT")

    def reject_network(*args, **kwargs):
        pytest.fail("Replay must not contact external providers")

    monkeypatch.setattr("socket.socket.connect", reject_network)
    event.listen(db.engine, "before_cursor_execute", capture)
    try:
        data = replay.build_replay(DAY, actor(1))
    finally:
        event.remove(db.engine, "before_cursor_execute", capture)
    assert pending in db.session.new and pending.id is None
    assert all(data[key] for key in ("vehicles", "flights", "orders"))
    assert "private-" not in json.dumps(data, allow_nan=False)
    sql = " ".join(statements)
    for field in ("assinatura_piloto", "raw_payload", "pilot_name", "stored_path", "logradouro", "placa"):
        assert field not in sql
