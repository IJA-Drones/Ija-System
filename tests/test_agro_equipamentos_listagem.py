import pytest
from flask import template_rendered

from app.extensions import db
from app.models import EquipamentoAgro, EquipeAgro, Prefeitura, Usuario
from test_agro_contrato_save import app, client  # noqa: F401


@pytest.fixture
def inventario(app):
    with app.app_context():
        user = db.session.get(Usuario, 1)
        user.tipo_usuario = "operario"
        user.trabalha_agro = True
        db.session.add_all([
            Prefeitura(id=2, nome="Outra empresa", slug="outra"),
            EquipeAgro(id=2, prefeitura_id=1, nome="Equipe de apoio"),
            EquipeAgro(id=3, prefeitura_id=2, nome="Equipe externa"),
        ])
        for equipment_id, tipo, modelo, equipe_id, prefeitura_id, status in [
            (1, "Drone Pulverizador", "T100", 1, 1, "Operacional"),
            (2, " BATERIA de drone ", "T100", 1, 1, "Ativo"),
            (3, "Controle remoto de drone", "RC", 1, 1, "Reserva"),
            (4, "Carregador de bateria", "C10000", 1, 1, "Ativo"),
            (5, "Gerador", "D12000", None, 1, "Manutenção"),
            (6, "Misturador", "200L", None, 1, "Ativo"),
            (7, "Veículo", "Picape", 2, 1, "Ativo"),
            (8, "Pulverização agrícola", "T40", 1, 1, "Ativo"),
            (9, "Mapeamento", "Mavic", 1, 1, "Ativo"),
            (10, "Sensor personalizado", "Sensor de drone T100", None, 1, "Ativo"),
            (11, "Bateria", "T100", 3, 2, "Ativo"),
            (12, "Drone", "T25", 2, 1, "Manutencao"),
            (13, "Bateria", "WB37", 1, 1, "Revisão"),
        ]:
            db.session.add(EquipamentoAgro(
                id=equipment_id, tipo=tipo, modelo=modelo, identificacao=f"Item {equipment_id:02}",
                numero_serie=f"SERIE-{equipment_id:02}", equipe_agro_id=equipe_id,
                prefeitura_id=prefeitura_id, status=status,
                funcao_operacional="Apoio", registro_anac=f"ANAC-{equipment_id:02}",
            ))
        db.session.commit()


def listar(app, client, **params):
    contexts = []

    def capture(sender, template, context, **extra):
        if template.name == "agro_equipamentos_listar.html":
            contexts.append({
                "equipamentos": [item.id for item in context["equipamentos"]],
                "prefeituras": {item.prefeitura_id for item in context["equipamentos"]},
                "grupos": {
                    group["key"]: {item.id for item in group["equipamentos"]}
                    for group in context["grupos"]
                },
                "equipes": {equipe.id for equipe in context["equipes"]},
                "categorias": context["categorias"], "filters": context["filters"],
                "resumo": context["resumo"], "is_editable": context["is_editable"],
            })

    with template_rendered.connected_to(capture, app):
        response = client.get("/agro/equipamentos", query_string=params)
    assert response.status_code == 200
    assert len(contexts) == 1
    return response.get_data(as_text=True), contexts[0]


def test_categorias_respeitam_tipos_legados_e_escopo_da_gestao(app, client, inventario):
    html, context = listar(app, client)
    assert context["grupos"] == {
        "drones": {1, 8, 9, 12}, "baterias": {2, 13}, "controles": {3},
        "carregadores": {4}, "geradores": {5}, "misturadores": {6},
        "veiculos": {7}, "outros": {10},
    }
    assert context["filters"]["total"] == 12
    assert context["resumo"] == {"total": 12, "ativos": 8, "manutencao": 3, "sem_equipe": 3}
    assert context["equipes"] == {1, 2}
    assert context["is_editable"] is True
    assert "SERIE-11" not in html
    assert "Equipe externa" not in html


def test_filtros_combinados_e_contagens_preservam_alocacoes(app, client, inventario):
    with app.app_context():
        alocacoes = {item.id: item.equipe_agro_id for item in EquipamentoAgro.query.all()}

    _, context = listar(app, client, q="T100", equipe_id="1", categoria="baterias")
    assert context["equipamentos"] == [2]
    totals = {categoria["key"]: categoria["total"] for categoria in context["categorias"]}
    assert (totals[""], totals["drones"], totals["baterias"]) == (2, 1, 1)
    assert context["filters"]["q"] == "T100"
    assert context["filters"]["equipe_id"] == "1"
    assert context["filters"]["categoria"] == "baterias"

    _, sem_equipe = listar(app, client, equipe_id="sem_equipe", status="Ativo")
    assert set(sem_equipe["equipamentos"]) == {6, 10}
    assert sem_equipe["resumo"]["sem_equipe"] == 2
    _, anac = listar(app, client, q="ANAC-08", categoria="drones")
    assert anac["equipamentos"] == [8]

    with app.app_context():
        assert {item.id: item.equipe_agro_id for item in EquipamentoAgro.query.all()} == alocacoes
        assert {item.id for item in db.session.get(EquipeAgro, 1).equipamentos} == {1, 2, 3, 4, 8, 9, 13}


def test_filtros_invalidos_nao_expoem_outros_tenants(app, client, inventario):
    _, context = listar(app, client, categoria="inventada", equipe_id="3", status="inventado")
    assert context["filters"]["categoria"] == ""
    assert context["filters"]["equipe_id"] == ""
    assert context["filters"]["status"] == ""
    assert len(context["equipamentos"]) == 12
    assert context["prefeituras"] == {1}


def test_visualizador_consulta_e_piloto_mantem_acesso_proprio(app, client, inventario):
    with app.app_context():
        db.session.get(Usuario, 1).tipo_usuario = "visualizador"
        db.session.commit()
    html, context = listar(app, client, categoria="baterias")
    assert context["is_editable"] is False
    assert "/agro/equipamentos/cadastrar" not in html
    assert "/agro/equipamentos/2/editar" not in html
    assert "/agro/equipamentos/2/deletar" not in html

    with app.app_context():
        db.session.get(Usuario, 1).tipo_usuario = "piloto_agro"
        db.session.commit()
    assert client.get("/agro/equipamentos").status_code == 403
