"""Consultas de CEP autenticadas com respostas HTTP simuladas, sem rede ou banco."""
import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import requests
from flask import Blueprint, Flask, g
from flask_login import LoginManager

from app.modules.cep import register_routes
from app.shared.csrf_security import CSRF_SESSION_KEY, register_csrf_security

PATH = "/api/cep/busca-endereco"
ADDRESS = {"uf": "sp", "cidade": "São Paulo", "bairro": "Se", "logradouro": "Praça da Sé"}
RESULT = {"cep": "01001-000", "uf": "SP", "localidade": "São Paulo",
          "logradouro": "Praça da Sé", "bairro": "Sé"}


def upstream(payload, status=200, headers=None):
    response = requests.Response()
    response.status_code = status
    response.headers.update(headers or {})
    response.url = "https://viacep.com.br/ws/SP/cidade/endereco-confidencial/json/"
    response._content = json.dumps(payload).encode()
    return response


@pytest.fixture
def provider(monkeypatch):
    get = Mock()
    monkeypatch.setattr(requests, "get", get)
    return get


@pytest.fixture
def client(provider):
    app = Flask(__name__)
    app.config.update(SECRET_KEY="isolated-cep-tests-without-database", TESTING=True,
                      CSRF_PROTECTION_ENABLED=True)
    LoginManager(app).user_loader(lambda uid: SimpleNamespace(is_authenticated=True, id=uid))
    register_csrf_security(app)
    bp = Blueprint("main", __name__)
    register_routes(bp)
    app.register_blueprint(bp)
    client = app.test_client()
    with client.session_transaction() as session:
        session["_user_id"] = "1"
        session[CSRF_SESSION_KEY] = "test-token"
    client.environ_base["HTTP_X_CSRFTOKEN"] = "test-token"
    return client


def test_login_and_csrf_required_before_query(client, provider):
    assert client.application.test_client().post(PATH, json=ADDRESS).status_code == 401
    client.environ_base.pop("HTTP_X_CSRFTOKEN")
    assert client.post(PATH, json=ADDRESS).status_code == 403
    provider.assert_not_called()


@pytest.mark.parametrize("payload", [
    ["endereço"], {**ADDRESS, "cidade": "SP"}, {**ADDRESS, "logradouro": " x "},
    {**ADDRESS, "uf": "1!"}, {**ADDRESS, "bairro": ""}, {**ADDRESS, "cidade": 1},
])
def test_invalid_search_stops_before_viacep(client, provider, payload):
    response = client.post(PATH, json=payload)
    assert response.status_code == 400 and not response.json["ok"]
    provider.assert_not_called()


def test_empty_list_is_a_completed_search_and_legacy_clients_keep_the_cep(client, provider):
    provider.return_value = upstream([])
    response = client.post(PATH, json=ADDRESS)
    assert response.status_code == 200
    assert response.json["matches"] == 0 and not response.json["ok"]
    assert "Nenhum CEP" in response.json["error"] and "cep" not in response.json
    provider.assert_called_once()


def test_encoded_segments_and_neighborhood_preference(client, provider):
    provider.return_value = upstream([{**RESULT, "bairro": "Outro", "cep": "01000-001"}, RESULT])
    response = client.post(PATH, json={**ADDRESS, "logradouro": "  Praça  da Sé / A "})
    assert response.status_code == 200 and response.json["ok"]
    assert response.json["cep"] == RESULT["cep"] and response.json["matches"] == 1
    assert provider.call_args.args[0] == (
        "https://viacep.com.br/ws/SP/S%C3%A3o%20Paulo/Pra%C3%A7a%20da%20S%C3%A9%20%2F%20A/json/"
    )
    assert provider.call_args.kwargs.get("verify", True)
    assert 0 < provider.call_args.kwargs["timeout"] <= 3


@pytest.mark.parametrize("failure", [requests.Timeout(), requests.ConnectionError(), upstream({}, 503)])
def test_one_retry_can_recover_a_transient_failure(client, provider, failure):
    provider.side_effect = [failure, upstream([RESULT])]
    response = client.post(PATH, json=ADDRESS)
    assert response.status_code == 200 and response.json["cep"] == RESULT["cep"]
    assert provider.call_count == 2


def test_persistent_failure_is_visible_without_logging_address(client, provider, caplog):
    provider.return_value = upstream({}, 502)
    with client:
        response = client.post(PATH, json=ADDRESS)
        assert g.audit_exception["tipo"] == "HTTPError"
        assert "_request_json" in {frame["funcao"] for frame in g.audit_exception["frames"]}
        assert "endereco-confidencial" not in str(g.audit_exception)
    assert response.status_code == 502 and not response.json["ok"]
    assert "matches" not in response.json and provider.call_count == 2
    assert "HTTP 502" in caplog.text
    assert "endereco-confidencial" not in caplog.text + response.text


@pytest.mark.parametrize("failure", [
    upstream({}, 429), upstream({}, 503, {"Retry-After": "120"}),
    upstream({"erro": True}), upstream([{}]), upstream([{"cep": "123"}]),
    requests.exceptions.SSLError(), ValueError("invalid json"),
])
def test_do_not_retry_or_mislabel_invalid_provider_responses(client, provider, failure):
    provider.side_effect = [failure]
    response = client.post(PATH, json=ADDRESS)
    assert response.status_code == 502 and "matches" not in response.json
    provider.assert_called_once()


def test_individual_cep_not_found_still_returns_404(client, provider):
    provider.return_value = upstream({"erro": "true"})
    response = client.get("/api/cep/01001000")
    assert response.status_code == 404 and not response.json["ok"]
    provider.assert_called_once()
