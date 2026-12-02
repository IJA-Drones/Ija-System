import re
from decimal import Decimal


IMPOSTOS = ("PIS", "COFINS", "CSLL", "IR", "ISS", "INSS")


LIMITE_MONETARIO = Decimal("9999999999.99")
_DECIMAL_BR = re.compile(r"(?:[0-9]+|[0-9]{1,3}(?:\.[0-9]{3})+)(?:,[0-9]{1,2})?")


def decimal_br(texto):
    """Quantidade não negativa com até duas casas decimais."""
    texto = (texto or "").strip()
    if re.fullmatch(r"[0-9]+\.[0-9]{1,2}", texto):
        return Decimal(texto)
    if _DECIMAL_BR.fullmatch(texto):
        return Decimal(texto.replace(".", "").replace(",", "."))
    return None


def valor_monetario(texto):
    """Valores não negativos em reais, com até duas casas decimais."""
    return decimal_br((texto or "").strip().removeprefix("R$"))


def total_retido(impostos):
    return sum(
        (Decimal(item["valor"]) for item in (impostos or {}).values() if item["reter"]),
        Decimal("0.00"),
    )


def calcular_baixa(liquido, desconto, juros, multa):
    return liquido - (desconto or 0) + (juros or 0) + (multa or 0)
