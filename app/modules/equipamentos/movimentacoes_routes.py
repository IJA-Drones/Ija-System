from flask import abort, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy.exc import SQLAlchemyError

from app.extensions import db
from app.models import Drones, EquipamentoMovimentacao as Movimento
from app.modules.equipamentos.movimentacoes import (
    MOTIVOS, controles_vinculados, equipamento_autorizado, equipes_disponiveis, posicoes_atuais,
    prefeitura_equipamento, prefeituras_base, registrar_movimentacao, responsaveis_disponiveis,
)
from app.modules.equipamentos.service import maintenance_legacy_access
from app.modules.gestao_ti.permissions import can_access_endpoint, route_access
from app.shared.access import get_user_prefeitura_id
from app.shared.timezone import datetime_local_input_value, now_brazil_naive


def _permissoes():
    legacy = maintenance_legacy_access(current_user)
    return dict(
        pode_movimentar=can_access_endpoint(current_user, "main.movimentar_equipamento", "POST", legacy=legacy),
        pode_ver_movimentacoes=can_access_endpoint(current_user, "main.historico_movimentacoes", legacy=legacy),
    )


def contexto_lista(itens):
    permissoes = _permissoes()
    filtro = request.args.get("movimentacao", "")
    if not any(permissoes.values()):
        return itens, dict(**permissoes, posicoes={}, movimentacao="")
    posicoes = posicoes_atuais(itens)
    if filtro in ("pendentes", "vencidas"):
        campo = "vencida" if filtro == "vencidas" else "temporaria"
        itens = [item for item in itens if posicoes[item.id][campo]]
    return itens, dict(**permissoes, posicoes=posicoes, movimentacao=filtro)


def contexto_item(item, controles=()):
    posicoes = posicoes_atuais([item, *controles])
    return dict(**_permissoes(), equipamento=item, eh_drone=isinstance(item, Drones),
                posicoes=posicoes, posicao=posicoes[item.id])


def contexto_cadastro_drone(drone=None):
    prefeitura_id = get_user_prefeitura_id(current_user)
    if drone is not None:
        prefeitura_id = drone.prefeitura_id or (drone.equipe.prefeitura_id if drone.equipe else None)
    opcoes = prefeituras_base(current_user).order_by("nome").all() if prefeitura_id is None else []
    return dict(**(contexto_item(drone) if drone else {}), pode_base=bool(prefeitura_id or opcoes),
                prefeituras_base=opcoes, equipes=equipes_disponiveis(current_user, prefeitura_id))


def _obter(equipamento_id):
    if not route_access(current_user, maintenance_legacy_access(current_user)):
        abort(403)
    if equipamento_id > 2147483647:
        abort(404)
    return equipamento_autorizado(current_user, equipamento_id)


def _formulario(equipamento_id, devolucao):
    item = _obter(equipamento_id)
    erros = []
    if request.method == "POST":
        try:
            registrar_movimentacao(item, request.form, user=current_user, devolucao=devolucao)
        except ValueError as exc:
            db.session.rollback()
            erros.append(str(exc))
        except SQLAlchemyError:
            db.session.rollback()
            current_app.logger.exception("Falha ao movimentar equipamento %s", equipamento_id)
            erros.append("Não foi possível salvar. Recarregue e confira a última movimentação.")
        else:
            flash("Devolução registrada." if devolucao else "Movimentação registrada.", "success")
            if _permissoes()["pode_ver_movimentacoes"]:
                return redirect(url_for("main.historico_movimentacoes", equipamento_id=equipamento_id))
            return redirect(url_for("main.listar_drones" if isinstance(item, Drones) else "main.listar_controles"))
        item = _obter(equipamento_id)
    try:
        prefeitura_id = prefeitura_equipamento(item)
    except ValueError as exc:
        flash(str(exc), "warning")
        return redirect(url_for("main.listar_drones" if isinstance(item, Drones) else "main.listar_controles"))

    controles = []
    if isinstance(item, Drones):
        saida_id = posicoes_atuais([item])[item.id]["versao"] if devolucao else None
        controles = controles_vinculados(current_user, item, saida_id=saida_id)
    contexto = contexto_item(item, controles)
    posicao = contexto["posicao"]
    if request.method == "GET" and (posicao["temporaria"] != devolucao or posicao["acompanha_drone_id"]):
        endpoint = "main.devolver_equipamento" if posicao["temporaria"] else "main.movimentar_equipamento"
        return redirect(url_for(endpoint, equipamento_id=posicao["acompanha_drone_id"] or item.id))
    form = request.form.to_dict()
    form["controles_ids"] = request.form.getlist("controles_ids")
    return render_template(
        "equipamento_movimentar.html", **contexto, devolucao=devolucao, controles=controles,
        motivos=MOTIVOS, agora=datetime_local_input_value(now_brazil_naive()), form=form, erros=erros,
        equipes=[] if devolucao else equipes_disponiveis(current_user, prefeitura_id),
        responsaveis=[] if devolucao else responsaveis_disponiveis(current_user, prefeitura_id),
    )


def register_movimentacao_routes(bp):
    @bp.route("/equipamentos/<int:equipamento_id>/movimentar", methods=["GET", "POST"])
    @login_required
    def movimentar_equipamento(equipamento_id):
        return _formulario(equipamento_id, False)

    @bp.route("/equipamentos/<int:equipamento_id>/devolver", methods=["GET", "POST"])
    @login_required
    def devolver_equipamento(equipamento_id):
        return _formulario(equipamento_id, True)

    @bp.route("/equipamentos/<int:equipamento_id>/movimentacoes")
    @login_required
    def historico_movimentacoes(equipamento_id):
        item = _obter(equipamento_id)
        try:
            prefeitura_id = prefeitura_equipamento(item)
        except ValueError:
            prefeitura_id = None
        registros = Movimento.query.filter_by(
            equipamento_id=item.id, prefeitura_id=prefeitura_id,
        ).order_by(Movimento.id.desc()).paginate(per_page=25)
        itens = {}
        if isinstance(item, Drones) and registros.items:
            for evento in Movimento.query.filter(
                Movimento.prefeitura_id == prefeitura_id,
                Movimento.movimento_drone_id.in_([m.id for m in registros.items]),
            ).order_by(Movimento.id):
                itens.setdefault(evento.movimento_drone_id, []).append(evento.destino["equipamento"])
        return render_template("equipamento_movimentacoes.html", **contexto_item(item),
                               registros=registros, itens_por_movimento=itens)
