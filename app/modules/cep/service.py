import re

from app.clients.cep_client import (
    CepLookupError,
    CepNotFoundError,
    lookup_cep,
    lookup_cep_by_address,
)


def only_digits(value: str) -> str:
    return re.sub(r"\D", "", value or "")


def build_cep_response(cep: str, logger=None, debug: bool = False):
    cep_digits = only_digits(cep)

    if len(cep_digits) != 8:
        return {"ok": False, "error": "CEP invalido. Use 8 digitos."}, 400

    try:
        payload = lookup_cep(cep_digits, logger=logger)
        return {
            "ok": True,
            "cep": payload.get("cep", ""),
            "logradouro": payload.get("logradouro", ""),
            "complemento": payload.get("complemento", ""),
            "bairro": payload.get("bairro", ""),
            "cidade": payload.get("cidade", ""),
            "uf": payload.get("uf", ""),
        }, 200
    except CepNotFoundError:
        return {"ok": False, "error": "CEP nao encontrado."}, 404
    except CepLookupError as exc:
        if debug:
            return {"ok": False, "error": f"Falha CEP (debug): {repr(exc)}"}, 502
        return {"ok": False, "error": "Falha ao consultar o servico de CEP."}, 502


def build_cep_by_address_response(payload: dict, logger=None):
    fields = ("logradouro", "bairro", "cidade", "uf")
    if not isinstance(payload, dict) or not all(isinstance(payload.get(k), str) for k in fields):
        return {
            "ok": False,
            "error": "Informe logradouro, bairro, cidade e UF para buscar o CEP.",
        }, 400
    logradouro, bairro, cidade, uf = (" ".join(payload[k].split()) for k in fields)
    uf = uf.upper()
    if len(logradouro) < 3 or len(cidade) < 3 or not bairro or not re.fullmatch("[A-Z]{2}", uf):
        return {
            "ok": False,
            "error": "Informe ao menos 3 caracteres no logradouro e na cidade, o bairro e a UF com 2 letras.",
        }, 400

    try:
        resultado = lookup_cep_by_address(
            logradouro=logradouro,
            bairro=bairro,
            cidade=cidade,
            uf=uf,
            logger=logger,
        )
        return {
            "ok": True,
            "cep": resultado.get("cep", ""),
            "logradouro": resultado.get("logradouro", ""),
            "complemento": resultado.get("complemento", ""),
            "bairro": resultado.get("bairro", ""),
            "cidade": resultado.get("cidade", ""),
            "uf": resultado.get("uf", ""),
            "matches": resultado.get("matches", 1),
        }, 200
    except CepNotFoundError:
        # A busca foi concluída. Clientes antigos usam ok para decidir se preenchem o CEP.
        return {
            "ok": False,
            "matches": 0,
            "error": "Nenhum CEP encontrado. Confira o endereço ou informe o CEP manualmente.",
        }, 200
    except CepLookupError as exc:
        from app.modules.auditoria.diagnostics import record_exception

        # Mantém o tipo e a origem da falha no painel sem registrar a URL com o endereço.
        record_exception(exc.__cause__ or exc)
        return {
            "ok": False,
            "error": "Consulta de CEP indisponível. Tente novamente em instantes ou informe o CEP manualmente.",
        }, 502
