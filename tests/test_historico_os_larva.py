from datetime import date, time
from types import SimpleNamespace

import pytest
from flask import Flask
from openpyxl import load_workbook
from werkzeug.datastructures import MultiDict

from app.extensions import db
from app.models import (
    Equipe, EquipePiloto, OrdemServico, OrdemServicoEquipeUvis, Pilotos,
    Prefeitura, Solicitacao, Usuario,
)
from app.modules.admin_dashboard.service import (
    build_admin_historico_os_export, build_admin_historico_os_query,
)
from app.modules.dashboard.service import build_uvis_historico_os_context
from app.modules.equipe_uvis_dashboard.service import build_equipe_uvis_os_historico_context
from app.modules.piloto_os.service import build_piloto_os_historico_context
from app.shared.os_history_filters import get_os_history_filters


@pytest.fixture(scope="module")
def history_users():
    app = Flask(__name__)
    app.config.update(TESTING=True, SQLALCHEMY_DATABASE_URI="sqlite:///:memory:")
    db.init_app(app)
    with app.app_context():
        db.create_all()
        for city in (1, 2):
            prefeitura = Prefeitura(id=city, nome=f"Município {city}", slug=f"cidade-{city}")
            unit = Usuario(
                id=city, prefeitura_id=city, nome_uvis=f"UVIS {city}", login=f"uvis{city}",
                senha_hash="hash", tipo_usuario="uvis",
            )
            team = Equipe(id=city, prefeitura_id=city, nome_equipe=f"Equipe {city}")
            db.session.add_all([prefeitura, unit, team])
        pilot = Pilotos(nome_piloto="Piloto do histórico", prefeitura_id=1)
        db.session.add(EquipePiloto(equipe_id=1, piloto=pilot, papel="piloto"))
        db.session.flush()

        def add_request(protocol, city=1, focus="Piscina", answers=()):
            request_row = Solicitacao(
                protocolo=protocol, usuario_id=city, prefeitura_id=city, equipe_id=city,
                equipe_uvis_nome=f"Equipe UVIS {city}", status="CONCLUÍDO",
                data_agendamento=date(2026, 10, 1), hora_agendamento=time(8),
                foco=focus, cep="01000-000", logradouro="Rua A", bairro="Centro",
                cidade="Cidade", uf="SP",
            )
            if answers:
                pilot_answer, team_answer = answers
                request_row.ordem_servico = OrdemServico(equipe_id=city, larva_visualizada=pilot_answer)
                request_row.ordem_servico_equipe_uvis = OrdemServicoEquipeUvis(
                    equipe_uvis_nome=request_row.equipe_uvis_nome, larva_visualizada=team_answer,
                )
            db.session.add(request_row)

        add_request("PILOTO-SIM", answers=(" sim ", " NÃO "))
        add_request("UVIS-SIM", answers=("não", "SIM"))
        add_request("SEM-RESPOSTA", answers=(None, "  "))
        add_request("SEM-FORMULARIO")
        add_request("RESPOSTA-LEGADA", answers=("N/A", "desconhecido"))
        add_request("OUTRO-FOCO", answers=("SIM", "SIM"), focus="Pneu")
        add_request("OUTRA-PREFEITURA", answers=("SIM", "SIM"), city=2)
        db.session.commit()

        yield {
            "uvis": db.session.get(Usuario, 1),
            "piloto": SimpleNamespace(tipo_usuario="piloto", piloto_id=pilot.id, prefeitura_id=1),
            "equipe_uvis": SimpleNamespace(tipo_usuario="equipe_uvis", equipe_uvis_uvis_usuario_id=1, prefeitura_id=1),
            "admin": SimpleNamespace(tipo_usuario="prefeitura_admin", prefeitura_id=1),
        }


UNANSWERED = {"SEM-RESPOSTA", "SEM-FORMULARIO", "RESPOSTA-LEGADA"}
ALL_IN_SCOPE = UNANSWERED | {"PILOTO-SIM", "UVIS-SIM"}


@pytest.mark.parametrize(
    "answer, pilot_expected, team_expected",
    [
        ("SIM", {"PILOTO-SIM"}, {"UVIS-SIM"}),
        ("NAO", {"UVIS-SIM"}, {"PILOTO-SIM"}),
        ("NAO_INFORMADO", UNANSWERED, UNANSWERED),
        ("", ALL_IN_SCOPE, ALL_IN_SCOPE),
        ("valor-invalido", ALL_IN_SCOPE, ALL_IN_SCOPE),
    ],
)
def test_history_filters_by_the_visible_os_and_keeps_scope(history_users, answer, pilot_expected, team_expected):
    args = MultiDict({"larva_visualizada": answer, "foco": "Piscina"})
    for role, context_builder, expected in (
        ("piloto", build_piloto_os_historico_context, pilot_expected),
        ("uvis", build_uvis_historico_os_context, pilot_expected),
        ("equipe_uvis", build_equipe_uvis_os_historico_context, team_expected),
    ):
        context = context_builder(history_users[role], args)
        assert {row.protocolo for row in context["pedidos"]} == expected, role
        assert context["paginacao"].total == len(expected), role

    filters = get_os_history_filters(args, status_key="status_os")
    query = build_admin_historico_os_query(history_users["admin"], filters, "piloto")
    assert {row.protocolo for row in query.all()} == pilot_expected


def test_excel_contains_only_filtered_pilot_orders(history_users):
    args = MultiDict({"larva_visualizada": "SIM", "foco": "Piscina"})
    filters = get_os_history_filters(args, status_key="status_os")
    data, _ = build_admin_historico_os_export(history_users["admin"], filters, "piloto")
    workbook = load_workbook(data, read_only=True)
    try:
        rows = workbook.active.values
        protocol = next(rows).index("Protocolo")
        assert [row[protocol] for row in rows] == ["PILOTO-SIM"]
    finally:
        workbook.close()
