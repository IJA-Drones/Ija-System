"""Custódia física de drones e controles. O último evento define a posição atual.

O vínculo operacional continua no drone. Um controle pode permanecer fisicamente
na Base e manter o vínculo técnico com um drone que saiu para uma equipe.
"""
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.extensions import db
from app.models import (
    ControlesRemotos, Drones, EquipamentoMovimentacao as Movimento, Equipamentos,
    Equipe, EquipePiloto, Pilotos, Prefeitura,
)
from app.modules.equipamentos.controles import (
    control_operators, drone_prefeitura, lock_control_teams, maintenance_controls_query,
    record_control_changes,
)
from app.modules.equipamentos.service import get_manutencao_aberta
from app.modules.equipes.service import supervisores_query
from app.shared.access import apply_prefeitura_scope, get_user_prefeitura_id
from app.shared.timezone import now_brazil_naive


MOTIVOS = ("Substituição", "Manutenção", "Transferência", "Outro")


def equipes_disponiveis(user, prefeitura_id=None):
    query = apply_prefeitura_scope(Equipe.query, user, Equipe.prefeitura_id).filter_by(ativa=True)
    if prefeitura_id is not None:
        query = query.filter_by(prefeitura_id=prefeitura_id)
    equipes = query.options(selectinload(Equipe.membros).joinedload(EquipePiloto.piloto)).order_by(
        Equipe.nome_equipe, Equipe.id,
    ).all()
    supervisores = {}
    if equipes:
        consulta = supervisores_query(user)
        if prefeitura_id is not None:
            consulta = consulta.filter_by(prefeitura_id=prefeitura_id)
        for pessoa in consulta:
            chave = (pessoa.prefeitura_id, (pessoa.codigo_setor or "").strip())
            supervisores.setdefault(chave, []).append(pessoa.nome_uvis or pessoa.login)
    for equipe in equipes:
        partes = [equipe.nome_equipe]
        for papel, piloto in (("Piloto", equipe.piloto_titular), ("Auxiliar", equipe.piloto_auxiliar)):
            if piloto and piloto.prefeitura_id == equipe.prefeitura_id:
                partes.append(f"{papel} · {piloto.nome_piloto}")
        for nome in sorted(supervisores.get((equipe.prefeitura_id, str(equipe.id)), ())):
            partes.append(f"Supervisor · {nome}")
        equipe.rotulo_movimentacao = " — ".join(partes)
    return equipes


def responsaveis_disponiveis(user, prefeitura_id):
    """Inclui quem não tem equipe e evita repetir o cadastro de piloto do supervisor."""
    supervisores = supervisores_query(user).filter_by(prefeitura_id=prefeitura_id).all()
    vinculados = {s.piloto_id for s in supervisores if s.piloto_id}
    pilotos = apply_prefeitura_scope(Pilotos.query, user, Pilotos.prefeitura_id).filter_by(
        prefeitura_id=prefeitura_id,
    )
    pessoas = [dict(valor=f"supervisor:{s.id}", nome=f"{s.nome_uvis or s.login} · Supervisor")
               for s in supervisores]
    pessoas.extend(dict(valor=f"piloto:{p.id}", nome=f"{p.nome_piloto} · Piloto")
                   for p in pilotos if p.id not in vinculados)
    return sorted(pessoas, key=lambda p: (p["nome"].casefold(), p["valor"]))


def prefeituras_base(user):
    return apply_prefeitura_scope(Prefeitura.query, user, Prefeitura.id).filter(Prefeitura.ativa.is_(True))


def prefeitura_base(user, drone, valor):
    atual = get_user_prefeitura_id(user)
    if drone is not None:
        atual = drone.prefeitura_id or (drone.equipe.prefeitura_id if drone.equipe else None)
    if atual is None and not valor:
        raise ValueError("Selecione a prefeitura da Base.")
    if valor and atual is not None and str(atual) != valor:
        raise ValueError("A Base deve pertencer à mesma prefeitura.")
    if atual is None:
        atual = _id(valor)
    if not prefeituras_base(user).filter_by(id=atual).first():
        raise ValueError("Selecione uma Base disponível para sua conta.")
    return atual


def _id(raw):
    if not raw or len(raw) > 10 or not raw.isdecimal() or not 0 < int(raw) <= 2147483647:
        raise ValueError("Identificação inválida. Confira os itens selecionados.")
    return int(raw)


def ultimas_movimentacoes(ids):
    """Recebe apenas IDs de equipamentos já autorizados para o usuário."""
    if not ids:
        return {}
    ultimos = select(func.max(Movimento.id)).where(
        Movimento.equipamento_id.in_(ids)
    ).group_by(Movimento.equipamento_id)
    return {m.equipamento_id: m for m in Movimento.query.filter(Movimento.id.in_(ultimos))}


def _identificacao(item):
    return f"{item.renomacao} · {item.numero_serie or 'Sem série'}"


def _posicao(local, *, equipe_id=None, pessoa=None, base=False):
    return dict(local=local, base=base, equipe_id=equipe_id, responsavel=(pessoa or {}).get("nome", ""),
                responsavel_id=(pessoa or {}).get("valor"))


def _origem(item, ultimo):
    if ultimo:
        posicao = dict(ultimo.destino)
        # A ficha usa o nome vigente. Os eventos já registrados conservam o nome da época.
        if isinstance(item, Drones) and item.equipe_id and item.equipe_id == posicao["equipe_id"]:
            if item.equipe and item.equipe.prefeitura_id == item.prefeitura_id:
                posicao["local"] = item.equipe.nome_equipe
        return posicao
    if isinstance(item, ControlesRemotos):
        return _posicao(item.localizacao or "Sem localização", base=(item.localizacao or "").casefold() == "base")
    equipe = item.equipe
    if equipe and item.prefeitura_id in (None, equipe.prefeitura_id):
        return _posicao(equipe.nome_equipe, equipe_id=equipe.id)
    return _posicao("Sem equipe")


def posicoes_atuais(itens):
    ultimos = ultimas_movimentacoes([item.id for item in itens])
    agora = now_brazil_naive()
    resultado = {}
    for item in itens:
        ultimo = ultimos.get(item.id)
        if ultimo and item.prefeitura_id != ultimo.prefeitura_id:
            # Não exibir dados de outro município em vínculos legados inconsistentes.
            ultimo = None
        temporaria = ultimo is not None and ultimo.tipo == "temporaria"
        posicao = _origem(item, ultimo)
        resultado[item.id] = dict(
            **posicao, versao=ultimo.id if ultimo else 0, temporaria=temporaria,
            origem=ultimo.origem["local"] if ultimo else posicao["local"],
            ocorrido_em=ultimo.ocorrido_em if ultimo else None,
            previsto_em=ultimo.previsto_em if temporaria else None,
            vencida=temporaria and ultimo.previsto_em < agora,
            acompanha_drone_id=item.drone_id if temporaria and ultimo.movimento_drone_id else None,
        )
    return resultado


def _conferir_versao(ultimo, versao, *, exigir=True):
    if (exigir or versao is not None) and str(ultimo.id if ultimo else 0) != versao:
        raise ValueError("A posição do equipamento mudou. Recarregue a página e confira a movimentação.")


def _evento(item, user, tipo, origem, destino, ocorrido_em, motivo, *, observacoes=None,
            previsto_em=None, saida_id=None, movimento_drone_id=None):
    identificacao = _identificacao(item)
    evento = Movimento(
        equipamento_id=item.id, prefeitura_id=item.prefeitura_id,
        tipo=tipo, origem=dict(origem, equipamento=identificacao), destino=dict(destino, equipamento=identificacao),
        ocorrido_em=ocorrido_em, previsto_em=previsto_em, motivo=motivo, observacoes=observacoes,
        usuario_id=getattr(user, "id", None),
        usuario_nome=(getattr(user, "nome_uvis", None) or getattr(user, "login", None) or "Sistema")[:200],
        criado_em=now_brazil_naive(), saida_id=saida_id, movimento_drone_id=movimento_drone_id,
    )
    db.session.add(evento)
    return evento


def registrar_posicao_inicial(drone, user, *, base=False, motivo="Cadastro"):
    if not base and not drone.equipe_id:
        return
    db.session.flush()
    destino = _posicao("Base", base=True) if base else _origem(drone, None)
    if drone.prefeitura_id is not None:
        _evento(drone, user, "inicial", _posicao("Cadastro"), destino,
                now_brazil_naive().replace(second=0, microsecond=0), motivo)


def _atribuir_equipe(drone, nova_id, prefeitura_id, user):
    """Único ponto de sincronização com OS, checklist e histórico técnico dos controles."""
    anterior = drone.equipe_id
    lock_control_teams(anterior, nova_id)
    if nova_id:
        equipe = apply_prefeitura_scope(Equipe.query, user, Equipe.prefeitura_id).filter_by(
            id=nova_id, ativa=True, prefeitura_id=prefeitura_id,
        ).populate_existing().first()
        if not equipe:
            raise ValueError("Equipe indisponível. Confira a prefeitura ou selecione a Base.")
    drone.prefeitura_id = prefeitura_id
    if anterior == nova_id:
        return
    antes = control_operators(anterior, prefeitura_id)
    depois = control_operators(nova_id, prefeitura_id)
    drone.equipe_id = nova_id
    for controle in drone.controles_remotos:
        if controle.prefeitura_id in (None, prefeitura_id):
            record_control_changes(controle, antes, depois, user=user, tipo="equipe", prefeitura_id=prefeitura_id)


def atualizar_vinculo_cadastro(drone, dados, user):
    """Preserva a edição de cadastros legados até a primeira movimentação."""
    ultimo = ultimas_movimentacoes([drone.id]).get(drone.id)
    _conferir_versao(ultimo, dados.get("versao"), exigir=False)
    nova_id = dados["equipe_id"]
    base = dados.get("base", False)
    if drone.equipe_id == nova_id and not base:
        return
    if ultimo:
        raise ValueError("Use Movimentar ou Devolver para alterar a posição deste drone.")
    if nova_id:
        _validar_saida_operacional(drone)
        if dados["status"] != "Ativo":
            raise ValueError("Somente drones ativos podem sair com uma equipe.")
    origem = _origem(drone, None)
    equipe = db.session.get(Equipe, nova_id) if nova_id else None
    prefeitura_id = (drone.prefeitura_id or (drone.equipe.prefeitura_id if drone.equipe else None)
                     or dados.get("prefeitura_base_id") or (equipe.prefeitura_id if equipe else None))
    if prefeitura_id is None:
        raise ValueError("Defina a prefeitura do drone antes de alterar o vínculo.")
    destino = (_posicao("Base", base=True) if base else
               _posicao(equipe.nome_equipe, equipe_id=nova_id) if equipe else _posicao("Sem equipe"))
    _atribuir_equipe(drone, nova_id, prefeitura_id, user)
    _evento(drone, user, "definitiva", origem, destino, now_brazil_naive().replace(second=0, microsecond=0),
            "Alteração de vínculo no cadastro")


def validar_edicao_controle(controle, dados):
    ultimo = ultimas_movimentacoes([controle.id]).get(controle.id)
    _conferir_versao(ultimo, dados.get("versao"), exigir=False)
    if ultimo is None:
        return
    if ultimo.tipo == "temporaria" and controle.drone_id != dados["drone"].id:
        raise ValueError("Devolva o controle antes de alterar o drone vinculado.")
    if "localizacao" in dados and (dados["localizacao"] or None) != controle.localizacao:
        raise ValueError("Use Movimentar ou Devolver para alterar a localização do controle.")


def registrar_mudanca_local_controle(controle, anterior, user):
    """Integra a primeira correção de localização pelo cadastro de um controle legado."""
    destino = controle.localizacao or "Sem localização"
    _evento(controle, user, "definitiva", _posicao(anterior or "Sem localização"),
            _posicao(destino, base=destino.casefold() == "base"),
            now_brazil_naive().replace(second=0, microsecond=0), "Alteração de localização no cadastro")


def equipamento_autorizado(user, equipamento_id):
    drone = apply_prefeitura_scope(Drones.query, user, Drones.prefeitura_id).filter_by(
        id=equipamento_id,
    ).populate_existing().first()
    return drone or maintenance_controls_query(user).filter_by(id=equipamento_id).populate_existing().first_or_404()


def prefeitura_equipamento(item):
    if isinstance(item, Drones):
        return drone_prefeitura(item)
    prefeitura_id = drone_prefeitura(item.drone_vinculado)
    if item.prefeitura_id not in (None, prefeitura_id):
        raise ValueError("Revise o vínculo entre o drone e o controle antes de movimentar.")
    return prefeitura_id


def controles_vinculados(user, drone, *, saida_id=None):
    query = maintenance_controls_query(user).filter_by(drone_id=drone.id)
    if saida_id is not None:
        query = query.filter(ControlesRemotos.id.in_(
            select(Movimento.equipamento_id).where(Movimento.movimento_drone_id == saida_id)
        ))
    return query.order_by(ControlesRemotos.renomacao, ControlesRemotos.id).all()


def _ler_horario(raw, campo):
    try:
        return datetime.strptime(raw or "", "%Y-%m-%dT%H:%M")
    except ValueError:
        raise ValueError(f"Informe data e hora válidas para {campo}.") from None


def _dados_evento(form, devolucao):
    ocorrido = _ler_horario(form.get("ocorrido_em"), "a devolução" if devolucao else "a saída")
    if ocorrido > now_brazil_naive():
        raise ValueError("O horário da movimentação não pode estar no futuro.")
    notas = form.get("observacoes", "").strip().replace("\r\n", "\n")
    if len(notas) > 2000:
        raise ValueError("Use até 2.000 caracteres nas observações.")
    tipo = "devolucao" if devolucao else form.get("tipo")
    motivo = "Devolução" if devolucao else form.get("motivo", "").strip()
    previsao = None
    if not devolucao:
        if tipo not in ("temporaria", "definitiva"):
            raise ValueError("Escolha uma movimentação temporária ou definitiva.")
        if motivo not in MOTIVOS:
            raise ValueError("Selecione o motivo da movimentação.")
        if tipo == "temporaria":
            previsao = _ler_horario(form.get("previsto_em"), "a previsão de retorno")
            if previsao <= ocorrido:
                raise ValueError("A previsão de retorno deve ser posterior à saída.")
    return dict(tipo=tipo, ocorrido_em=ocorrido, previsto_em=previsao, motivo=motivo,
                observacoes=notas or None)


def _destino(form, user, prefeitura_id):
    destino = form.get("destino", "")
    valor = form.get("responsavel", "")
    pessoa = None
    if valor:
        pessoa = next((p for p in responsaveis_disponiveis(user, prefeitura_id) if p["valor"] == valor), None)
        if not pessoa:
            raise ValueError("Escolha um responsável disponível na prefeitura do equipamento.")
    if destino == "base":
        return _posicao("Base", base=True, pessoa=pessoa)
    if not pessoa:
        raise ValueError("Selecione o piloto ou supervisor responsável pela retirada.")
    if destino == "responsavel":
        return _posicao("Com responsável", pessoa=pessoa)
    if destino.startswith("equipe:"):
        equipe = apply_prefeitura_scope(Equipe.query, user, Equipe.prefeitura_id).filter_by(
            id=_id(destino[7:]), ativa=True, prefeitura_id=prefeitura_id,
        ).first()
        if equipe:
            return _posicao(equipe.nome_equipe, equipe_id=equipe.id, pessoa=pessoa)
    raise ValueError("Selecione um destino válido na prefeitura do equipamento.")


def _bloquear(ids):
    if ids:
        rows = db.session.execute(select(Equipamentos.id).where(Equipamentos.id.in_(ids))
                                  .order_by(Equipamentos.id).with_for_update()).all()
        if len(rows) != len(ids):
            raise ValueError("Um dos equipamentos mudou. Confira os itens antes de prosseguir.")


def _validar_saida_operacional(item):
    if item.status != "Ativo" or get_manutencao_aberta(item):
        raise ValueError(f"{item.renomacao} precisa estar ativo e sem manutenção aberta para sair com uma equipe.")


def _itens_movimento(item, form, user, devolucao):
    """Trava controles antes do drone, na mesma ordem de save_controle.

    Na devolução os itens são determinados pela saída, nunca pelo navegador.
    Revalida permissões e vínculos após a espera pelos locks.
    """
    controle = isinstance(item, ControlesRemotos)
    drone_id = item.drone_id if controle else item.id
    ids = set()
    if devolucao:
        saida = ultimas_movimentacoes([item.id]).get(item.id)
        _conferir_versao(saida, form.get("versao"))
        if not saida or saida.tipo != "temporaria":
            raise ValueError("Este equipamento não tem uma saída pendente.")
        if saida.movimento_drone_id:
            raise ValueError("Devolva este controle junto com o drone da saída.")
        ids = {row.equipamento_id for row in Movimento.query.filter_by(movimento_drone_id=saida.id)}
    else:
        ids = {_id(raw) for raw in form.getlist("controles_ids")}
    if ids and (controle or len(ids) != maintenance_controls_query(user).filter(
        ControlesRemotos.drone_id == drone_id, ControlesRemotos.id.in_(ids),
    ).count()):
        raise ValueError("Confira os controles vinculados ao drone desta movimentação.")
    _bloquear({item.id} if controle else ids)
    _bloquear({drone_id})
    item = equipamento_autorizado(user, item.id)
    if controle and item.drone_id != drone_id:
        raise ValueError("O vínculo do controle mudou. Confira o drone e tente novamente.")
    vinculados = []
    if ids:
        vinculados = maintenance_controls_query(user).filter(
            ControlesRemotos.drone_id == drone_id, ControlesRemotos.id.in_(ids),
        ).populate_existing().order_by(ControlesRemotos.id).all()
        if len(vinculados) != len(ids):
            raise ValueError("O vínculo dos controles mudou. Confira os equipamentos selecionados.")
    return [item, *vinculados]


def registrar_movimentacao(item, form, *, user, devolucao=False):
    dados = _dados_evento(form, devolucao)
    itens = _itens_movimento(item, form, user, devolucao)
    principal = itens[0]
    prefeitura_id = prefeitura_equipamento(principal)
    ultimos = ultimas_movimentacoes([i.id for i in itens])
    destino = None if devolucao else _destino(form, user, prefeitura_id)
    evento_principal = None
    for atual in itens:
        ultimo = ultimos.get(atual.id)
        if prefeitura_equipamento(atual) != prefeitura_id or (ultimo and ultimo.prefeitura_id != prefeitura_id):
            raise ValueError("Confira a prefeitura dos equipamentos desta movimentação.")
        if atual is principal or not devolucao:
            chave = "versao" if atual is principal else f"versao_controle_{atual.id}"
            _conferir_versao(ultimo, form.get(chave))
        if ultimo and dados["ocorrido_em"] < ultimo.ocorrido_em:
            raise ValueError("O horário informado é anterior à última movimentação do equipamento.")
        if devolucao:
            if not ultimo or ultimo.tipo != "temporaria" or (
                atual is not principal and ultimo.movimento_drone_id != ultimos[principal.id].id
            ):
                raise ValueError("Confira os itens da saída antes de confirmar a devolução.")
            destino = _posicao("Base", base=True) if form.get("retorno_base") == "1" else dict(ultimo.origem)
        elif ultimo and ultimo.tipo == "temporaria":
            raise ValueError(f"{atual.renomacao} já tem uma saída em aberto. Registre a devolução primeiro.")
        if destino["equipe_id"]:
            _validar_saida_operacional(atual)
        origem = _origem(atual, ultimo)
        if isinstance(atual, Drones):
            _atribuir_equipe(atual, destino["equipe_id"], prefeitura_id, user)
            if destino["equipe_id"]:
                destino["local"] = db.session.get(Equipe, destino["equipe_id"]).nome_equipe
        else:
            local = None if destino["local"] == "Sem localização" else destino["local"]
            record_control_changes(atual, {"localizacao": atual.localizacao}, {"localizacao": local},
                                   user=user, tipo="movimentacao", prefeitura_id=prefeitura_id)
            atual.localizacao = local
            atual.prefeitura_id = prefeitura_id
        evento = _evento(atual, user, origem=origem, destino=destino, **dados,
                         saida_id=ultimo.id if devolucao else None,
                         movimento_drone_id=evento_principal.id if evento_principal else None)
        if atual is principal:
            evento_principal = evento
            db.session.flush()
    db.session.commit()
