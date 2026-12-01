"""Parse the optional taxes shown on a financial title and distribute them in cents."""

from decimal import Decimal

from app.shared.finance_values import IMPOSTOS, LIMITE_MONETARIO, total_retido, valor_monetario
from app.shared.formatters import format_currency_br


def impostos_para_formulario(impostos):
    return {
        sigla: {"valor": format_currency_br(item["valor"]), "reter": item["reter"]}
        for sigla, item in (impostos or {}).items()
        if sigla in IMPOSTOS
    }


def impostos_do_formulario(form_source, impostos_atuais=None):
    # An editor opened before this feature may submit none of the tax fields.
    if "impostos_presentes" not in form_source and not any(
        f"imposto_{sigla}" in form_source or f"reter_{sigla}" in form_source for sigla in IMPOSTOS
    ):
        return impostos_para_formulario(impostos_atuais)
    return {
        sigla: {
            "valor": (form_source.get(f"imposto_{sigla}") or "").strip(),
            "reter": form_source.get(f"reter_{sigla}") in ("1", "on"),
        }
        for sigla in IMPOSTOS
    }


def preparar_impostos(impostos_form, bruto, errors):
    impostos = {}
    for sigla, item in (impostos_form or {}).items():
        raw = item["valor"]
        if not raw and not item["reter"]:
            continue
        valor = valor_monetario(raw)
        if valor is None or valor > LIMITE_MONETARIO or (item["reter"] and not valor):
            errors[f"imposto_{sigla}"] = f"Informe um valor válido para {sigla} em reais e centavos."
        elif valor:
            impostos[sigla] = {"valor": f"{valor:.2f}", "reter": item["reter"]}
    if bruto is not None and bruto.is_finite() and total_retido(impostos) > bruto:
        errors["impostos"] = "O total dos impostos retidos supera o valor bruto."
    return impostos


def impostos_por_parcela(impostos, quantidade, modo):
    if quantidade == 1 or modo == "repetir":
        return [impostos] * quantidade

    parcelas = [{} for _ in range(quantidade)]
    inicio_retido = 0
    for sigla, item in impostos.items():
        centavos = int(Decimal(item["valor"]) * 100)
        base, resto = divmod(centavos, quantidade)
        # Rotate retained remainders so their sum never exceeds a parcel's gross.
        inicio = inicio_retido if item["reter"] else 0
        for indice, parcela in enumerate(parcelas):
            extra = (indice - inicio) % quantidade < resto
            valor = base + int(extra)
            if valor:
                parcela[sigla] = {"valor": f"{Decimal(valor).scaleb(-2):.2f}", "reter": item["reter"]}
        if item["reter"]:
            inicio_retido = (inicio + resto) % quantidade
    return parcelas
