import re
from html import unescape
from urllib.parse import parse_qs, urlsplit

import pytest
from flask import template_rendered

from app.extensions import db
from app.models import EquipamentoAgro, EquipeAgro, PilotoAgro, Usuario
from test_agro_equipamentos_listagem import app, client, inventario  # noqa: F401


@pytest.fixture
def equipes_compostas(app, inventario):
    with app.app_context():
        db.session.get(EquipeAgro, 2).ativa = False
        db.session.add(EquipeAgro(id=4, prefeitura_id=1, nome="Equipe sem alocação", ativa=True))
        for equipment_id in (5, 6, 10):
            db.session.get(EquipamentoAgro, equipment_id).equipe_agro_id = 1
        db.session.add(EquipamentoAgro(
            id=14, tipo="Bateria", modelo="Modelo externo", identificacao="Equipamento externo associado",
            equipe_agro_id=1, prefeitura_id=2,
        ))
        db.session.add_all([
            PilotoAgro(id=1, prefeitura_id=1, equipe_agro_id=1, nome="Ana Campo", ativo=True),
            PilotoAgro(id=2, prefeitura_id=1, equipe_agro_id=1, nome="Bruno Reserva", ativo=False),
            PilotoAgro(id=3, prefeitura_id=2, equipe_agro_id=1, nome="Piloto externo associado", ativo=True),
            PilotoAgro(id=4, prefeitura_id=1, equipe_agro_id=2, nome="Caio Apoio", ativo=True),
            PilotoAgro(id=5, prefeitura_id=2, equipe_agro_id=3, nome="Piloto outra empresa", ativo=True),
        ])
        db.session.commit()


def listar_equipes(app, client, **params):
    contexts = []

    def capture(sender, template, context, **extra):
        if template.name == "agro_equipes_listar.html":
            composicoes = {}
            for team_id, composition in context["composicao_equipes"].items():
                composicoes[team_id] = {
                    "pilotos": {pilot.id for pilot in composition["pilotos"]},
                    "grupos": {
                        group["key"]: {item.id for item in group["equipamentos"]}
                        for group in composition["grupos"]
                    },
                    "total_equipamentos": composition["total_equipamentos"],
                }
            contexts.append({
                "equipes": {team.id for team in context["equipes"]},
                "composicao": composicoes, "filters": context["filters"],
                "is_editable": context["is_editable"],
            })

    with template_rendered.connected_to(capture, app):
        response = client.get("/agro/equipes", query_string=params)
    assert response.status_code == 200
    assert len(contexts) == 1
    return response.get_data(as_text=True), contexts[0]


def test_composicao_agrupa_equipamentos_e_respeita_escopo_dos_membros(app, client, equipes_compostas):
    html, context = listar_equipes(app, client)
    assert context["equipes"] == {1, 2, 4}
    assert context["filters"]["total"] == 3
    assert context["composicao"][1] == {
        "pilotos": {1, 2}, "total_equipamentos": 10,
        "grupos": {
            "drones": {1, 8, 9}, "baterias": {2, 13}, "controles": {3},
            "carregadores": {4}, "geradores": {5}, "misturadores": {6}, "outros": {10},
        },
    }
    assert context["composicao"][2] == {
        "pilotos": {4}, "total_equipamentos": 2, "grupos": {"drones": {12}, "veiculos": {7}},
    }
    assert context["composicao"][4] == {"pilotos": set(), "grupos": {}, "total_equipamentos": 0}
    assert "Ana Campo" in html
    assert "Bruno Reserva" in html
    assert "SERIE-02" in html
    assert "Piloto externo associado" not in html
    assert "Equipamento externo associado" not in html
    assert "Equipe externa" not in html


@pytest.mark.parametrize("busca", ["Ana Campo", "Item 04", "SERIE-04"])
def test_busca_por_integrante_retorna_composicao_completa(app, client, equipes_compostas, busca):
    with app.app_context():
        equipamentos_antes = {item.id: item.equipe_agro_id for item in EquipamentoAgro.query.all()}
        pilotos_antes = {pilot.id: pilot.equipe_agro_id for pilot in PilotoAgro.query.all()}

    html, context = listar_equipes(app, client, q=busca)
    assert context["equipes"] == {1}
    assert context["composicao"][1]["pilotos"] == {1, 2}
    assert context["composicao"][1]["total_equipamentos"] == 10
    assert "Bruno Reserva" in html
    assert "SERIE-13" in html
    for external in ("Piloto externo associado", "Equipamento externo associado"):
        _, unauthorized = listar_equipes(app, client, q=external)
        assert unauthorized["equipes"] == set()

    with app.app_context():
        assert {item.id: item.equipe_agro_id for item in EquipamentoAgro.query.all()} == equipamentos_antes
        assert {pilot.id: pilot.equipe_agro_id for pilot in PilotoAgro.query.all()} == pilotos_antes


def test_status_e_atalho_de_categoria_abrem_inventario_da_equipe(app, client, equipes_compostas):
    _, inativas = listar_equipes(app, client, status="inativa")
    assert inativas["equipes"] == {2}
    _, ativas = listar_equipes(app, client, status="ativa")
    assert ativas["equipes"] == {1, 4}
    html, todos = listar_equipes(app, client, status="desconhecido")
    assert todos["filters"]["status"] == ""
    assert todos["equipes"] == {1, 2, 4}
    links = [unescape(href) for href in re.findall(r'href="([^"]+)"', html)]
    link_baterias = next(
        link for link in links
        if urlsplit(link).path == "/agro/equipamentos"
        and parse_qs(urlsplit(link).query) == {"equipe_id": ["1"], "categoria": ["baterias"]}
    )
    response = client.get(link_baterias)
    assert response.status_code == 200
    inventario_html = response.get_data(as_text=True)
    assert "SERIE-02" in inventario_html
    assert "SERIE-13" in inventario_html
    assert "SERIE-01" not in inventario_html
    assert "SERIE-11" not in inventario_html


def test_visualizador_consulta_composicao_e_piloto_mantem_area_propria(app, client, equipes_compostas):
    with app.app_context():
        db.session.get(Usuario, 1).tipo_usuario = "visualizador"
        db.session.commit()
    html, context = listar_equipes(app, client)
    assert context["is_editable"] is False
    assert "Ana Campo" in html
    assert "/agro/equipes/cadastrar" not in html
    assert "/agro/equipes/1/editar" not in html
    assert "/agro/equipes/1/deletar" not in html

    with app.app_context():
        db.session.get(Usuario, 1).tipo_usuario = "piloto_agro"
        db.session.commit()
    assert client.get("/agro/equipes").status_code == 403
