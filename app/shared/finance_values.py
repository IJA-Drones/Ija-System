import re
from decimal import Decimal


IMPOSTOS = ("PIS", "COFINS", "CSLL", "IR", "ISS", "INSS")


LIMITE_MONETARIO = Decimal("9999999999.99")
_MOEDA_BR = re.compile(r"(?:[0-9]+|[0-9]{1,3}(?:\.[0-9]{3})+)(?:,[0-9]{1,2})?")


def valor_monetario(texto):
    """Valores não negativos em reais, com até duas casas decimais."""
    texto = (texto or "").strip().removeprefix("R$").strip()
    if re.fullmatch(r"[0-9]+\.[0-9]{1,2}", texto):
        return Decimal(texto)
    if _MOEDA_BR.fullmatch(texto):
        return Decimal(texto.replace(".", "").replace(",", "."))
    return None


def total_retido(impostos):
    return sum(
        (Decimal(item["valor"]) for item in (impostos or {}).values() if item["reter"]),
        Decimal("0.00"),
    )


def calcular_baixa(liquido, desconto, juros, multa):
    return liquido - (desconto or 0) + (juros or 0) + (multa or 0)
