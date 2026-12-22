"""A análise do Kanban usa só o card salvo e respeita o acesso atual."""
from contextlib import nullcontext
import json
from types import SimpleNamespace

from app.extensions import db
from app.modules.suporte_interno import azul
from app.modules.suporte_interno.models import TarefaEquipe
from tests.test_suporte_interno import BASE, TOKEN, app, board_members, logged_in, message, open_ticket


BOARD = BASE + "/quadro"
JSON = {"Accept": "application/json"}
FORM = {"_csrf_token": TOKEN, "versao": "1"}


def create_card(dev, owner="3"):
    result = dev.post(BOARD + "/tarefas/nova", data={
        "_csrf_token": TOKEN, "titulo": "Corrigir a exportação",
        "descricao": "Conferir relatórios. token=valor-privado teste@empresa.com",
        "criterios": "Exportar apenas o município selecionado.", "prioridade": "high",
        "responsavel_id": owner,
    })
    assert result.status_code == 303
    return result.location


def test_analysis_is_scoped_read_only_and_works_locally(app, board_members, monkeypatch):
    app.config["OPENAI_API_KEY"] = ""
    owner, peer, manager = board_members
    task = create_card(manager, "1")
    target = task + "/analise-azul"
    assert "Analisar com a Azul" in owner.get(task).text
    assert "Analisar com a Azul" not in manager.get(BOARD + "/tarefas/nova").text
    assert peer.post(target, data=FORM).status_code == 404
    assert logged_in(app, 4).post(target, data=FORM).status_code == 403
    assert owner.post(target).status_code == 403
    assert manager.get(target, headers=JSON).status_code == 405
    assert owner.post(target, data={**FORM, "versao": "2"}).status_code == 409

    result = owner.post(target, headers=JSON, data={**FORM, "status": "concluido", "descricao": "Forjada"})
    assert result.status_code == 200 and "no-store" in result.cache_control
    assert result.json["modo"] == "local" and result.json["aviso"]
    assert all(result.json[key] for key in ("solucao", "etapas", "impactos", "testes", "prompt"))
    assert "Exportar apenas o município" in result.json["prompt"]
    for private in ("valor-privado", "teste@empresa.com", "Forjada", "Ana Costa"):
        assert private not in result.text
    page = manager.post(target, data=FORM)
    assert page.status_code == 200 and "Prompt para o Codex" in page.text
    assert "Copiar prompt" in page.text and result.json["aviso"] in page.text
    assert "Exporte com e sem filtros" in result.json["testes"]
    assert "Exportar apenas o município" in result.json["testes"]
    with app.app_context():
        card = TarefaEquipe.query.one()
        assert (card.status, card.versao, card.responsavel_id) == ("a_fazer", 1, 1)

    monkeypatch.setattr(azul, "can_access_endpoint", lambda *args, **kwargs: False)
    assert owner.post(target, data=FORM).status_code == 403


def test_task_provider_uses_the_card_only_and_honors_limits(app, monkeypatch):
    app.config["OPENAI_API_KEY"] = "teste"
    dev = logged_in(app, 3)
    ticket = open_ticket(logged_in(app, 1), "Corrigir a busca").location
    assert message(dev, ticket, "Nota interna confidencial", "interna").status_code == 303
    with app.app_context():
        card = TarefaEquipe.query.one()
        card.entrega = "Revisão do filtro"
        card.link_pr = "https://example.org/privado"
        card.motivo_devolucao = "Faltou testar o filtro sem dados."
        db.session.commit()
        target = f"{BOARD}/tarefas/{card.id}/analise-azul"
        form = {**FORM, "versao": card.versao, "incluir_notas": 1, "incluir_imagens": 1}

    calls = []
    fields = {"solucao": "Rever o filtro.", "etapas": "Verificar a consulta.",
              "impactos": "Busca por município.", "testes": "Conferir o resultado sem filtro."}

    def respond(client, **payload):
        calls.append(payload)
        return SimpleNamespace(status="completed", output_text=json.dumps(fields))

    monkeypatch.setattr(azul, "consume_help_quota", lambda uid: uid == 3)
    monkeypatch.setattr(azul, "OpenAI", lambda **kwargs: nullcontext(object()))
    monkeypatch.setattr(azul.metering, "respond", respond)
    config = {"enabled": True, "kanban_model": "gpt-6.1-sol", "max_output_internal": 1800}
    monkeypatch.setattr(azul.settings, "current", lambda: config)
    response = dev.post(target, headers=JSON, data=form)
    assert response.json["modo"] == "ia" and "Rever o filtro." in response.json["prompt"]
    assert len(calls) == 1
    payload = calls[0]
    assert not payload["store"] and "tools" not in payload
    assert payload["model"] == config["kanban_model"] and payload["reasoning"] == {"effort": "medium"}
    assert payload["max_output_tokens"] == 1800
    assert set(payload["text"]["format"]["schema"]["required"]) == set(fields)
    content = payload["input"][0]["content"]
    assert len(content) == 1 and content[0]["type"] == "input_text"
    assert "Revisão do filtro" in content[0]["text"] and "Faltou testar" in content[0]["text"]
    for private in ("Ana Costa", "Nota interna confidencial", "example.org", "Davi Silva"):
        assert private not in content[0]["text"] and private not in response.json["prompt"]

    fields.pop("testes")
    config["max_output_internal"] = 800
    incomplete = dev.post(target, headers=JSON, data=form).json
    assert calls[-1]["reasoning"] == {"effort": "low"}
    assert incomplete["modo"] == "local" and "Ao limpar a busca" in incomplete["testes"]
    assert "Faltou testar o filtro sem dados." in incomplete["etapas"]
    monkeypatch.setattr(azul, "consume_help_quota", lambda uid: False)
    limited = dev.post(target, headers=JSON, data=form)
    assert limited.json["modo"] == "local" and "Limite" in limited.json["aviso"]
    assert len(calls) == 2


def test_scope_is_checked_again_after_analyzing(app, board_members, monkeypatch):
    owner, peer, manager = board_members
    target = create_card(manager, "1") + "/analise-azul"

    def transfer(_task, _user):
        card = TarefaEquipe.query.one()
        card.responsavel_id = 2
        db.session.commit()
        return {"solucao": "Análise reservada"}

    monkeypatch.setattr(azul, "analyze_task", transfer)
    result = owner.post(target, headers=JSON, data=FORM)
    assert result.status_code == 404 and "Análise reservada" not in result.text
