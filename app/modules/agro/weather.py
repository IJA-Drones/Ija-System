"""Previsão municipal para as cidades atendidas pelo Agro."""

import math
import unicodedata
from datetime import date
from functools import lru_cache
from itertools import chain
from time import time

import requests
from flask import current_app, make_response, render_template, request
from sqlalchemy import case, func, null

from app.extensions import db
from app.models import OrcamentoAgro, OrdemServicoAgro
from app.modules.painel_operacional.service import OPEN_METEO_URL, WEATHER_CACHE_TTL_SECONDS, WEATHER_CODES
from app.shared.access import apply_prefeitura_scope
from app.shared.municipality_visibility import municipality_visible
from app.shared.timezone import current_brazil_date

SEDE = ("Itajubá", "MG")
UF_NAMES = {
    "AC": "Acre", "AL": "Alagoas", "AP": "Amapá", "AM": "Amazonas", "BA": "Bahia",
    "CE": "Ceará", "DF": "Distrito Federal", "ES": "Espírito Santo", "GO": "Goiás",
    "MA": "Maranhão", "MT": "Mato Grosso", "MS": "Mato Grosso do Sul", "MG": "Minas Gerais",
    "PA": "Pará", "PB": "Paraíba", "PR": "Paraná", "PE": "Pernambuco", "PI": "Piauí",
    "RJ": "Rio de Janeiro", "RN": "Rio Grande do Norte", "RS": "Rio Grande do Sul",
    "RO": "Rondônia", "RR": "Roraima", "SC": "Santa Catarina", "SP": "São Paulo",
    "SE": "Sergipe", "TO": "Tocantins",
}
DAILY_FIELDS = (
    "weather_code", "temperature_2m_min", "temperature_2m_max",
    "precipitation_probability_max", "wind_speed_10m_max",
)


def _city_key(cidade):
    return "".join(c for c in unicodedata.normalize("NFKD", cidade.casefold())
                   if not unicodedata.combining(c))


def forecast_cities(user):
    """Primeira opção é a cidade da próxima OS ativa; a sede atende painéis sem agenda."""
    hoje = current_brazil_date()
    os = OrdemServicoAgro
    proxima_data = func.min(case((
        os.status.in_((os.STATUS_PLANEJADA, os.STATUS_EM_EXECUCAO)) & (os.data_aplicacao >= hoje),
        os.data_aplicacao,
    )))
    operacoes = apply_prefeitura_scope(
        db.session.query(os.cidade_operacao, os.uf_operacao, proxima_data),
        user, os.prefeitura_id,
    ).group_by(os.cidade_operacao, os.uf_operacao).order_by(
        proxima_data.asc().nullslast(), os.cidade_operacao, os.uf_operacao,
    )
    orcamentos = apply_prefeitura_scope(
        db.session.query(OrcamentoAgro.cidade, OrcamentoAgro.uf, null()), user, OrcamentoAgro.prefeitura_id,
    ).distinct().order_by(OrcamentoAgro.cidade, OrcamentoAgro.uf)
    cidades = {(_city_key(SEDE[0]), SEDE[1]): SEDE}
    primeira = None
    for cidade, uf, data in chain(operacoes, orcamentos):
        cidade = (cidade or "").strip()
        uf = (uf or "").strip().upper()
        if not cidade or uf not in UF_NAMES or not municipality_visible(cidade):
            continue
        chave = (_city_key(cidade), uf)
        local = cidades.setdefault(chave, (cidade, uf))
        if primeira is None and data:
            primeira = local
    primeira = primeira or SEDE
    return [primeira, *(local for _, local in sorted(cidades.items()) if local != primeira)]


def _provider_data(url, params, api_key):
    if api_key:
        url = url.replace("https://", "https://customer-", 1)
        params = {**params, "apikey": api_key}
    response = requests.get(url, params=params, timeout=(2, 4))
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict):
        raise ValueError("Resposta meteorológica inválida")
    return payload


@lru_cache(maxsize=512)
def _coordinates(cidade, uf, api_key):
    locais = _provider_data("https://geocoding-api.open-meteo.com/v1/search", {
        "name": f"{cidade}, {uf}", "countryCode": "BR", "language": "pt", "count": 20,
    }, api_key).get("results") or []
    for local in locais:
        if not isinstance(local, dict) or local.get("country_code") != "BR":
            continue
        if _city_key(str(local.get("admin1"))) != _city_key(UF_NAMES[uf]):
            continue
        if _city_key(str(local.get("name"))) != _city_key(cidade):
            continue
        if not str(local.get("feature_code")).startswith("PPL"):
            continue
        lat, lon = float(local["latitude"]), float(local["longitude"])
        if -90 <= lat <= 90 and -180 <= lon <= 180:
            return lat, lon
    raise ValueError("Município sem coordenadas")


def _condition_icon(code):
    if code in (0, 1):
        return "bi-sun"
    if code == 2:
        return "bi-cloud-sun"
    if code in (45, 48):
        return "bi-cloud-fog2"
    if code in (95, 96, 99):
        return "bi-cloud-lightning-rain"
    if code in (71, 73, 75, 77, 85, 86):
        return "bi-cloud-snow"
    if isinstance(code, int) and 51 <= code <= 82:
        return "bi-cloud-rain"
    return "bi-cloud"


def _daily_value(daily, field, index):
    values = daily.get(field)
    if isinstance(values, list) and index < len(values):
        value = values[index]
        if isinstance(value, (int, float)) and math.isfinite(value):
            return round(value)
    return None


@lru_cache(maxsize=256)
def _cached_forecast(cidade, uf, api_key, cache_period):
    lat, lon = _coordinates(cidade, uf, api_key)
    daily = _provider_data(OPEN_METEO_URL, {
        "latitude": lat, "longitude": lon, "daily": ",".join(DAILY_FIELDS),
        "timezone": "auto", "forecast_days": 5, "wind_speed_unit": "kmh",
    }, api_key).get("daily")
    if not isinstance(daily, dict) or not isinstance(daily.get("time"), list):
        raise ValueError("Previsão sem datas")
    days = []
    for i, iso in enumerate(daily["time"][:5]):
        code, minimum, maximum, rain, wind = (_daily_value(daily, field, i) for field in DAILY_FIELDS)
        if all(value is None for value in (code, minimum, maximum, rain, wind)):
            continue
        days.append({
            "date": date.fromisoformat(iso), "min": minimum, "max": maximum, "rain": rain, "wind": wind,
            "condition": WEATHER_CODES.get(code, "Condição indisponível"), "icon": _condition_icon(code),
        })
    if not days:
        raise ValueError("Previsão sem dados")
    return days


def daily_forecast(cidade, uf):
    return _cached_forecast(cidade, uf, current_app.config.get("OPEN_METEO_API_KEY", ""),
                            int(time() // WEATHER_CACHE_TTL_SECONDS))


def forecast_response(user):
    cidade = request.args.get("cidade", "").strip()
    uf = request.args.get("uf", "").strip().upper()
    if (cidade, uf) not in forecast_cities(user):
        return "", 404
    try:
        days = daily_forecast(cidade, uf)
    except (requests.RequestException, ValueError, TypeError, KeyError):
        current_app.logger.warning("Previsão Agro indisponível para %s/%s.", cidade, uf)
        return "", 503
    response = make_response(render_template("agro/_previsao_dias.html", dias=days))
    response.headers["X-Agro-Previsao"] = "1"
    response.cache_control.no_store = True
    return response
