from unittest.mock import Mock

import pytest
import requests
from flask import Flask

from app.modules.agro import weather


@pytest.fixture(autouse=True)
def clear_forecasts():
    weather._coordinates.cache_clear()
    weather._cached_forecast.cache_clear()
    yield
    weather._coordinates.cache_clear()
    weather._cached_forecast.cache_clear()


def test_previsao_comercial_seleciona_uf_e_preserva_chuva_zero_e_dados_ausentes(monkeypatch):
    geocoding = Mock()
    cidade = {"country_code": "BR", "feature_code": "PPL", "name": "Viçosa", "admin1": "Alagoas",
              "latitude": -9.37, "longitude": -36.24}
    geocoding.json.return_value = {"results": [{**cidade, "admin1": "Minas Gerais", "latitude": -20.75}, cidade]}
    forecast = Mock()
    forecast.json.return_value = {"daily": {
        "time": ["2026-12-14", "2026-12-15"], "weather_code": [2, 53], "temperature_2m_min": [17.5, 18],
        "temperature_2m_max": [24, 25], "precipitation_probability_max": [0, None], "wind_speed_10m_max": [11],
    }}
    get = Mock(side_effect=[geocoding, forecast])
    monkeypatch.setattr(weather.requests, "get", get)
    app = Flask(__name__)
    app.config["OPEN_METEO_API_KEY"] = "chave-de-teste"
    with app.app_context():
        dias = weather.daily_forecast("Viçosa", "AL")
        assert weather.daily_forecast("Viçosa", "AL") == dias
    assert get.call_count == 2
    geocode_request, forecast_request = get.call_args_list
    assert geocode_request.args == ("https://customer-geocoding-api.open-meteo.com/v1/search",)
    assert forecast_request.args == ("https://customer-api.open-meteo.com/v1/forecast",)
    params = forecast_request.kwargs["params"]
    assert (params["latitude"], params["longitude"], params["apikey"]) == (-9.37, -36.24, "chave-de-teste")
    assert params["forecast_days"] == 5
    assert [dia["rain"] for dia in dias] == [0, None]
    assert [dia["wind"] for dia in dias] == [11, None]


def test_erro_de_previsao_fica_restrito_ao_fragmento(monkeypatch):
    app = Flask(__name__)
    monkeypatch.setattr(weather, "forecast_cities", lambda user: [("Itajubá", "MG")])
    external = Mock(side_effect=requests.Timeout)
    monkeypatch.setattr(weather, "daily_forecast", external)
    with app.test_request_context("/agro/admin?painel=previsao&cidade=Viçosa&uf=MG"):
        assert weather.forecast_response(None) == ("", 404)
    external.assert_not_called()
    with app.test_request_context("/agro/admin?painel=previsao&cidade=Itajubá&uf=MG"):
        assert weather.forecast_response(None) == ("", 503)
