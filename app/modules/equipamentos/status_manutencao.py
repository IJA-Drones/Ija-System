"""Equipment stages and elapsed service times for the selected maintenance orders."""
from sqlalchemy import extract, func, select

from app.extensions import db
from app.models import ManutencaoEquipamento, ManutencaoStatusHistorico, STATUS_EQUIPAMENTO, STATUS_FINAL_MANUTENCAO


def registrar_status_equipamento(ordem, status, usuario, instante):
    if status not in STATUS_EQUIPAMENTO:
        raise ValueError("Selecione um status do equipamento válido.")
    if status == ordem.status_equipamento:
        return
    ordem.status_equipamento = status
    ordem.status_equipamento_em = instante
    db.session.add(ManutencaoStatusHistorico(
        manutencao=ordem, status_equipamento=status, alterado_em=instante,
        usuario_id=getattr(usuario, "id", None),
        usuario_nome=getattr(usuario, "nome_uvis", None) or getattr(usuario, "login", None),
    ))


def _duracao(segundos):
    if segundos is None:
        return "Sem dados"
    if segundos < 60:
        return "< 1 min"
    horas, minutos = divmod(int(segundos // 60), 60)
    dias, horas = divmod(horas, 24)
    if dias:
        return f"{dias} d {horas} h" if horas else f"{dias} d"
    if horas:
        return f"{horas} h {minutos} min" if minutos else f"{horas} h"
    return f"{minutos} min"


def tempo_total_manutencao(ordem):
    entrada = ordem.recebido_em or ordem.aberta_em
    fim = ordem.status_equipamento_em
    if ordem.status_equipamento == STATUS_FINAL_MANUTENCAO and entrada and fim and fim >= entrada:
        return _duracao((fim - entrada).total_seconds())
    return None


def indicadores_manutencao(ordens):
    """Average time per OS, summing revisits and omitting still-open stages."""
    evento = ManutencaoStatusHistorico
    ordem = ManutencaoEquipamento
    ids = ordens.with_entities(ordem.id).order_by(None).statement
    intervalos = select(
        evento.manutencao_id, evento.status_equipamento, evento.alterado_em.label("inicio"),
        func.lead(evento.alterado_em).over(
            partition_by=evento.manutencao_id, order_by=(evento.alterado_em, evento.id),
        ).label("fim"),
    ).where(evento.manutencao_id.in_(ids)).subquery()
    i = intervalos.c
    por_ordem = select(
        i.status_equipamento,
        func.sum(extract("epoch", i.fim) - extract("epoch", i.inicio)).label("segundos"),
    ).where(i.status_equipamento != STATUS_FINAL_MANUTENCAO).group_by(
        i.manutencao_id, i.status_equipamento,
    ).having(func.count(i.fim) == func.count()).subquery()
    medias = {
        status: (media, quantidade) for status, media, quantidade in db.session.execute(
            select(por_ordem.c.status_equipamento, func.avg(por_ordem.c.segundos), func.count())
            .group_by(por_ordem.c.status_equipamento)
        )
    }
    entrada = func.coalesce(ordem.recebido_em, ordem.aberta_em)
    fim = ordem.status_equipamento_em
    medias["total"] = ordens.order_by(None).filter(
        ordem.status_equipamento == STATUS_FINAL_MANUTENCAO, fim >= entrada,
    ).with_entities(func.avg(extract("epoch", fim) - extract("epoch", entrada)), func.count()).one()
    indicadores = []
    for chave, rotulo in (
        ("aguardando_avaliacao", "Avaliação dos equipamentos"),
        ("aguardando_orcamento", "Espera por orçamento"),
        ("em_manutencao", "Execução da manutenção"),
        ("total", "Da entrada à conclusão"),
    ):
        media, quantidade = medias.get(chave, (None, 0))
        indicadores.append({"rotulo": rotulo, "duracao": _duracao(media), "quantidade": quantidade})
    return indicadores
