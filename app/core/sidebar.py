"""Atalhos pessoais. As chaves apenas ordenam links já liberados no menu."""

import json
import re
from time import time

from flask import current_app, jsonify, request
from flask_login import current_user, login_required
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import SQLAlchemyError

from app.extensions import db
from app.models import PreferenciasMenu
from app.shared.password_expiration import valid_csrf


CENTRAIS = ("prefeitura", "agro", "financeiro")
CHAVE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,95}")
MAX_FAVORITOS = 8
MAX_ATALHOS = 128
MAX_CORPO = 16 * 1024  # Comporta 128 chaves de 96 caracteres e a estrutura JSON.
MEIA_VIDA = 14 * 86400
INTERVALO_ACESSO = 60


def _chave_valida(chave):
    return isinstance(chave, str) and ".." not in chave and bool(CHAVE.fullmatch(chave))


def _organizacao_valida(valor):
    if not isinstance(valor, dict) or valor.keys() != {"agrupar", "mostrar_frequentes", "ordem"}:
        return False
    ordem = valor["ordem"]
    return (
        isinstance(valor["agrupar"], bool)
        and isinstance(valor["mostrar_frequentes"], bool)
        and isinstance(ordem, list)
        and len(ordem) <= MAX_ATALHOS
        and all(_chave_valida(chave) for chave in ordem)
        and len(set(ordem)) == len(ordem)
    )


def _pontos(registro, agora):
    # Só persistimos o total ponderado e o instante do último acesso aceito.
    pontos, ultimo = registro
    return pontos * 2 ** (-max(0, agora - ultimo) / MEIA_VIDA)


def _ordenados(acessos, agora):
    return sorted(acessos, key=lambda k: (-_pontos(acessos[k], agora), -acessos[k][1], k))


def _registrar_acesso(preferencias, chave, agora):
    acessos = preferencias.acessos.copy()
    anterior = acessos.get(chave)
    if anterior and agora - anterior[1] < INTERVALO_ACESSO:
        return
    acessos[chave] = [1 + (_pontos(anterior, agora) if anterior else 0), agora]
    if len(acessos) > MAX_ATALHOS:
        acessos = {k: acessos[k] for k in _ordenados(acessos, agora)[:MAX_ATALHOS]}
    preferencias.acessos = acessos


def _resposta(preferencias, agora):
    favoritos = preferencias.favoritos if preferencias else []
    acessos = preferencias.acessos if preferencias else {}
    organizacao = preferencias.organizacao if preferencias else None
    if not _organizacao_valida(organizacao):
        organizacao = {"agrupar": False, "mostrar_frequentes": False, "ordem": []}
    # Na primeira visita o total salvo é exatamente 1. O menu pode filtrar
    # atalhos indisponíveis sem expor datas, contagens ou dados do usuário.
    frequentes = [
        k for k in _ordenados(acessos, agora)
        if k not in favoritos and acessos[k][0] > 1
    ]
    resposta = jsonify(
        favoritos=favoritos, frequentes=frequentes, limite_favoritos=MAX_FAVORITOS, organizacao=organizacao,
    )
    resposta.headers["Cache-Control"] = "private, no-store"
    return resposta


def _para_edicao(usuario_id, contexto):
    # ON CONFLICT também cobre duas primeiras visitas simultâneas. O INSERT
    # serializa os escritores no SQLite e FOR UPDATE protege a linha no Postgres.
    insert = sqlite_insert if db.engine.dialect.name == "sqlite" else pg_insert
    db.session.execute(
        insert(PreferenciasMenu).values(
            usuario_id=usuario_id, contexto=contexto, favoritos=[], acessos={},
        ).on_conflict_do_nothing(index_elements=["usuario_id", "contexto"])
    )
    return db.session.get(
        PreferenciasMenu, (usuario_id, contexto), populate_existing=True, with_for_update=True,
    )


def _alterar(usuario_id):
    token = request.headers.get("X-CSRFToken") or request.headers.get("X-CSRF-Token")
    if not valid_csrf(token):
        return jsonify(error="Recarregue a página e tente novamente."), 403
    if not request.is_json:
        return jsonify(error="Envie as preferências em JSON."), 415
    corpo = request.stream.read(MAX_CORPO + 1)
    if len(corpo) > MAX_CORPO:
        return jsonify(error="Preferência muito longa."), 413
    try:
        dados = json.loads(corpo)
    except (ValueError, RecursionError):
        dados = None
    if not isinstance(dados, dict) or dados.get("contexto") not in CENTRAIS or request.args:
        return jsonify(error="Central ou preferência inválida."), 400
    if "organizacao" in dados:
        if dados.keys() != {"contexto", "organizacao"} or not _organizacao_valida(dados["organizacao"]):
            return jsonify(error="Organização do menu inválida."), 400
    else:
        if len(corpo) > 1024:
            return jsonify(error="Preferência muito longa."), 413
        if dados.keys() == {"contexto", "acesso"}:
            chave = dados["acesso"]
        elif dados.keys() == {"contexto", "favorito", "ativo"} and isinstance(dados["ativo"], bool):
            chave = dados["favorito"]
        else:
            return jsonify(error="Preferência inválida."), 400
        if not _chave_valida(chave):
            return jsonify(error="Atalho inválido."), 400

    preferencias = _para_edicao(usuario_id, dados["contexto"])
    agora = time()
    if "organizacao" in dados:
        preferencias.organizacao = dados["organizacao"]
    elif "acesso" in dados:
        _registrar_acesso(preferencias, chave, agora)
    elif not dados["ativo"]:
        preferencias.favoritos = [k for k in preferencias.favoritos if k != chave]
    elif chave not in preferencias.favoritos:
        if len(preferencias.favoritos) >= MAX_FAVORITOS:
            db.session.rollback()
            return jsonify(error=f"Você pode manter até {MAX_FAVORITOS} favoritos nesta central."), 409
        preferencias.favoritos = [*preferencias.favoritos, chave]
    resposta = _resposta(preferencias, agora)
    db.session.commit()
    return resposta


@login_required
def sidebar_preferences():
    try:
        if request.method == "POST":
            return _alterar(current_user.id)
        contexto = request.args.get("contexto")
        if contexto not in CENTRAIS or len(request.args) != 1 or len(request.args.getlist("contexto")) != 1:
            return jsonify(error="Central inválida."), 400
        return _resposta(db.session.get(PreferenciasMenu, (current_user.id, contexto)), time())
    except SQLAlchemyError as exc:
        db.session.rollback()
        current_app.logger.warning("Preferências do menu indisponíveis (%s).", type(exc).__name__)
        return jsonify(error="Preferências do menu temporariamente indisponíveis."), 503
