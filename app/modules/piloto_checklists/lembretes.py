"""Aviso pessoal de segunda-feira para pilotos da frota operacional."""

from datetime import datetime

from sqlalchemy.dialects.postgresql import insert as insert_postgres
from sqlalchemy.dialects.sqlite import insert as insert_sqlite

from app.extensions import db, scheduler
from app.models import Equipe, EquipePiloto, Notificacao, Pilotos, Usuario
from app.shared.timezone import BRAZIL_TZ, now_brazil_naive


def sincronizar_lembretes_checklist(*, usuario_id=None, agora: datetime | None = None) -> int:
    """Insere os lembretes devidos na transação do chamador e retorna quantos foram criados."""
    agora = agora or now_brazil_naive()
    if agora.tzinfo is not None:
        agora = agora.astimezone(BRAZIL_TZ).replace(tzinfo=None)
    if agora.weekday() != 0:
        return 0

    semana = agora.date()
    # O checklist usa a prefeitura da conta ou, nos cadastros antigos, a do piloto.
    equipe_ativa = db.select(EquipePiloto.id).join(Equipe).where(
        EquipePiloto.piloto_id == Pilotos.id,
        Equipe.ativa.is_(True),
        Equipe.prefeitura_id == db.func.coalesce(Usuario.prefeitura_id, Pilotos.prefeitura_id),
    ).exists()
    ja_recebeu = db.select(Notificacao.id).where(
        Notificacao.usuario_id == Usuario.id,
        Notificacao.semana_lembrete_checklist == semana,
    ).exists()
    destinatarios = (
        db.select(
            Usuario.id,
            db.literal(semana),
            db.literal("Confira o líquido de arrefecimento do veículo"),
            db.literal(
                "Com o motor frio, verifique o nível do líquido de arrefecimento antes do primeiro deslocamento. "
                f"Registre o resultado no checklist da semana de {semana:%d/%m/%Y}."
            ),
            db.literal(agora),
        )
        .select_from(Usuario)
        .join(Pilotos, Pilotos.id == Usuario.piloto_id)
        .where(db.func.lower(db.func.trim(Usuario.tipo_usuario)) == Usuario.TIPO_PILOTO, equipe_ativa, ~ja_recebeu)
        .order_by(Usuario.id)
    )
    if usuario_id is not None:
        destinatarios = destinatarios.where(Usuario.id == usuario_id)

    insert = insert_postgres if db.session.get_bind().dialect.name == "postgresql" else insert_sqlite
    statement = insert(Notificacao.__table__).from_select(
        ["usuario_id", "semana_lembrete_checklist", "titulo", "mensagem", "criada_em"],
        destinatarios,
    ).on_conflict_do_nothing(index_elements=["usuario_id", "semana_lembrete_checklist"])
    return db.session.execute(statement).rowcount


def agendar_lembretes_checklist(app):
    def enviar_lembretes():
        with app.app_context():
            sincronizar_lembretes_checklist()
            db.session.commit()

    # A primeira execução cobre reinícios durante a segunda. As demais incluem
    # quem entrou em uma equipe depois do envio e recuperam falhas transitórias.
    scheduler.add_job(
        enviar_lembretes,
        "cron",
        day_of_week="mon",
        minute=0,
        timezone=BRAZIL_TZ,
        next_run_time=datetime.now(BRAZIL_TZ),
        id="lembrete_arrefecimento_pilotos",
        replace_existing=True,
        coalesce=True,
        max_instances=1,
        misfire_grace_time=3600,
    )
    if not scheduler.running:
        scheduler.start()


def lembrete_pendente_na_home(usuario_id):
    agora = now_brazil_naive()
    if agora.weekday() != 0:
        return None

    consulta = Notificacao.query.filter_by(usuario_id=usuario_id, semana_lembrete_checklist=agora.date())
    lembrete = consulta.one_or_none()
    if lembrete is None:
        sincronizar_lembretes_checklist(usuario_id=usuario_id, agora=agora)
        db.session.commit()
        lembrete = consulta.one_or_none()
    if lembrete and lembrete.lida_em is None and lembrete.apagada_em is None:
        return lembrete
    return None
