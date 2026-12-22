"""Regras de abertura, conversa e triagem da central interna."""

from datetime import date, timedelta
from functools import wraps
from os import SEEK_END
from urllib.parse import urlsplit
from uuid import uuid4

from flask import current_app, url_for
from requests import RequestException
from sqlalchemy import delete, func, or_, select, text, update
from sqlalchemy.exc import IntegrityError, OperationalError, SQLAlchemyError
from sqlalchemy.orm.attributes import flag_modified
from sqlalchemy.orm.exc import StaleDataError
from werkzeug.datastructures import FileStorage
from werkzeug.utils import secure_filename

from app.extensions import db
from app.models import Notificacao, Usuario
from app.modules.agenda_notificacoes.service import criar_notificacao, visible_board_notifications
from app.shared.access import is_dev_user, normalize_role
from app.shared.file_recovery import FileRecoveryError
from app.shared.skybox import SkyboxError, skybox_enabled, upload_file_to_skybox
from app.shared.timezone import current_brazil_date, now_brazil_naive

from .models import ChamadoInterno, ChamadoInternoEvento, ChamadoInternoImagem, ChamadoInternoRelatorio, SprintEquipe, TarefaEquipe


CATEGORIAS = {'erro': 'Erro', 'ajuste': 'Ajuste', 'sugestao': 'Sugestão'}
PRIORIDADES = {'high': 'High', 'medium': 'Medium', 'low': 'Low'}
STATUS = {
    'em_analise': 'Em análise',
    'em_andamento': 'Em andamento',
    'aguardando_solicitante': 'Aguardando solicitante',
    'planejada': 'Planejada',
    'concluido': 'Concluído',
    'duplicado': 'Duplicado',
}
STATUS_ATIVOS = ('em_analise', 'em_andamento', 'aguardando_solicitante')
ENCERRADOS = ('concluido', 'duplicado')
TRANSICOES = {
    'em_analise': ('em_andamento', 'aguardando_solicitante', 'planejada', 'concluido', 'duplicado'),
    'em_andamento': ('em_analise', 'aguardando_solicitante', 'planejada', 'concluido', 'duplicado'),
    'aguardando_solicitante': ('em_analise', 'em_andamento', 'planejada', 'concluido', 'duplicado'),
    'planejada': ('em_analise', 'em_andamento', 'concluido'),
    'concluido': (), 'duplicado': (),
}
STALE_MESSAGE = 'O chamado foi atualizado por outra pessoa. Recarregue a página para conferir as alterações.'
MAX_REPORT_BYTES = 10 * 1024 * 1024
ETAPAS_QUADRO = {
    'a_fazer': 'A fazer', 'em_andamento': 'Em andamento',
    'em_revisao': 'Em revisão', 'concluido': 'Concluído',
}
TRANSICOES_QUADRO = {
    'a_fazer': ('em_andamento',),
    'em_andamento': ('em_revisao', 'a_fazer'),
    'em_revisao': ('concluido', 'em_andamento'),
    'concluido': ('em_revisao',),
}
PRIORIDADES_QUADRO = {'high': 'Alta', 'medium': 'Média', 'low': 'Baixa'}
CANAIS_TAREFA = {'whatsapp': 'WhatsApp', 'email': 'E-mail', 'ligacao': 'Ligação', 'outro': 'Outro'}
TAREFA_DESATUALIZADA = 'A tarefa foi atualizada por outra pessoa. Confira a versão mais recente antes de salvar.'
MOTIVO_DEVOLUCAO_MAX = 1500


class ConflictError(ValueError):
    """Uma condição observada na tela mudou antes de gravar."""


class ReportStorageError(ValueError):
    """O armazenamento do relatório está temporariamente indisponível."""


def is_member(user):
    return bool(getattr(user, 'is_authenticated', False)
                and getattr(user, 'trabalha_oceano_azul', False)
                and normalize_role(user.tipo_usuario) != 'ortomosaico')


def is_dev(user):
    """Dev e Estagiário Dev da OA têm acesso à triagem e ao quadro."""
    return is_member(user) and is_dev_user(user)


def can_manage_team_board(user):
    return is_dev(user) and not getattr(user, 'estagiario_dev', False)


def visible_team_tasks(user):
    if not is_dev(user):
        raise PermissionError
    query = TarefaEquipe.query
    if not can_manage_team_board(user):
        query = query.filter(or_(
            TarefaEquipe.responsavel_id == user.id,
            TarefaEquipe.responsavel_id.is_(None) & (TarefaEquipe.status != 'concluido'),
        ))
    return query


def _team_members():
    return Usuario.query.filter(
        Usuario.trabalha_oceano_azul.is_(True),
        func.lower(func.trim(Usuario.tipo_usuario)) == Usuario.TIPO_DEV,
    )


def eligible_devs():
    return (_team_members().with_entities(Usuario.id, Usuario.nome_uvis)
            .order_by(Usuario.nome_uvis, Usuario.id).all())


def active_count(user):
    return ChamadoInterno.query.filter_by(solicitante_id=user.id).filter(ChamadoInterno.vaga.isnot(None)).count()


def _transaction(operation):
    @wraps(operation)
    def wrapped(*args, **kwargs):
        try:
            connection = db.session.connection()
            # SQLite ignora FOR UPDATE. Reserve a escrita antes de contar vagas
            # ou conferir vínculos para que as leituras e a gravação sejam atômicas.
            if connection.dialect.name == 'sqlite' and not connection.connection.driver_connection.in_transaction:
                connection.exec_driver_sql('BEGIN IMMEDIATE')
            result = operation(*args, **kwargs)
            db.session.commit()
            return result
        except StaleDataError as exc:
            db.session.rollback()
            raise ConflictError(STALE_MESSAGE) from exc
        except IntegrityError as exc:
            db.session.rollback()
            detail = str(exc.orig)
            if 'uq_chamado_interno_vaga' in detail or 'chamados_internos.solicitante_id, chamados_internos.vaga' in detail:
                raise ConflictError('Outra abertura ocupou a vaga. Atualize a lista de chamados.') from exc
            if 'uq_tarefas_equipe_chamado' in detail or 'tarefas_equipe.chamado_id' in detail:
                raise ConflictError('Este chamado já tem uma tarefa vinculada.') from exc
            raise
        except OperationalError as exc:
            db.session.rollback()
            sqlstate = getattr(exc.orig, 'sqlstate', None) or getattr(exc.orig, 'pgcode', None)
            if sqlstate in {'40P01', '40001', '55P03'} or 'database is locked' in str(exc.orig).lower():
                raise ConflictError('Outra atualização está em curso. Tente novamente em instantes.') from exc
            raise
        except (ValueError, SQLAlchemyError, FileRecoveryError):
            db.session.rollback()
            raise
    return wrapped


def _text(value, label, limit=6000, required=False):
    value = (value or '').strip()
    if required and not value:
        raise ValueError(f'Preencha o campo {label}.')
    if len(value) > limit or '\x00' in value:
        raise ValueError(f'Informe um texto válido de até {limit} caracteres em {label}.')
    return value


def _integer(value, label):
    try:
        return int(value)
    except (TypeError, ValueError):
        raise ValueError(f'Informe um valor válido para {label}.') from None


def sprints_planejaveis(hoje):
    return (SprintEquipe.query.filter(SprintEquipe.fim >= hoje, SprintEquipe.encerrada_em.is_(None))
            .order_by(SprintEquipe.inicio))


def sprint_planejavel(sprint, hoje):
    return sprint.encerrada_em is None and sprint.fim >= hoje


def proxima_sprint_para(sprint, hoje):
    return sprints_planejaveis(hoje).filter(SprintEquipe.inicio > sprint.inicio).first()


def _lock_sprint_calendar():
    if db.session.connection().dialect.name == 'postgresql':
        db.session.execute(text('LOCK TABLE sprints_equipe IN SHARE ROW EXCLUSIVE MODE'))


def _check_sprint_dates(inicio, fim, *, exceto=None):
    if fim < inicio:
        raise ValueError('A data de término deve ser igual ou posterior à data de início.')
    query = SprintEquipe.query.filter(SprintEquipe.inicio <= fim, SprintEquipe.fim >= inicio)
    if exceto is not None:
        query = query.filter(SprintEquipe.id != exceto)
    if query.first():
        raise ConflictError('Já existe uma sprint que ocupa parte desse período. Confira as datas.')


def _create_sprint(form, *, hoje, depois_de=None):
    nome = _text(form.get('nome'), 'nome da sprint', 100, required=True)
    objetivo = _text(form.get('objetivo'), 'objetivo', 280)
    try:
        inicio = date.fromisoformat(form.get('inicio') or '')
        fim = inicio + (SprintEquipe.DURACAO - timedelta(days=1))
    except (ValueError, OverflowError):
        raise ValueError('Informe uma data de início válida.') from None
    if fim < hoje:
        raise ValueError('Escolha uma semana em andamento ou futura.')
    if depois_de is not None and inicio <= depois_de:
        raise ValueError('A próxima sprint deve começar depois do término da sprint que está sendo encerrada.')
    _check_sprint_dates(inicio, fim)
    sprint = SprintEquipe(nome=nome, objetivo=objetivo, inicio=inicio, fim=fim)
    db.session.add(sprint)
    return sprint


@_transaction
def create_team_sprint(user, form):
    if not can_manage_team_board(user):
        raise ValueError('Somente devs podem criar sprints.')
    _lock_sprint_calendar()
    return _create_sprint(form, hoje=current_brazil_date())


@_transaction
def edit_team_sprint(sprint_id, user, form):
    if not can_manage_team_board(user):
        raise ValueError('Somente devs podem editar sprints.')
    nome = _text(form.get('nome'), 'nome da sprint', 100, required=True)
    try:
        fim = date.fromisoformat(form.get('fim') or '')
    except ValueError:
        raise ValueError('Informe uma data de término válida.') from None
    _lock_sprint_calendar()
    sprint = db.session.get(SprintEquipe, sprint_id, with_for_update=True, populate_existing=True)
    if sprint is None or sprint.versao != _integer(form.get('versao'), 'versão da sprint'):
        raise ConflictError('A sprint foi alterada. Confira os dados atuais antes de salvar novamente.')
    if sprint.encerrada_em is not None:
        raise ConflictError('Esta sprint já foi encerrada.')
    _check_sprint_dates(sprint.inicio, fim, exceto=sprint.id)
    sprint.nome, sprint.fim = nome, fim
    return sprint


def _lock_team_sprint(sprint_id):
    return db.session.get(SprintEquipe, sprint_id, with_for_update={'read': True}, populate_existing=True)


def _sprint_for_task(user, sprint_id):
    if not can_manage_team_board(user):
        raise ValueError('Somente devs podem planejar cards em uma sprint.')
    if sprint_id == 'sem':
        return None
    sprint_id = _integer(sprint_id, 'a sprint')
    if not 0 < sprint_id <= 2_147_483_647:
        raise ValueError('Escolha uma sprint em andamento ou futura.')
    sprint = _lock_team_sprint(sprint_id)
    if sprint is None or not sprint_planejavel(sprint, current_brazil_date()):
        raise ValueError('Escolha uma sprint em andamento ou futura.')
    return sprint


@_transaction
def plan_team_task(task_id, user, *, versao, sprint_id):
    sprint = _sprint_for_task(user, sprint_id)
    task = db.session.get(TarefaEquipe, task_id, with_for_update=True, populate_existing=True)
    if task is None or task.versao != _integer(versao, 'versão'):
        raise ConflictError(TAREFA_DESATUALIZADA)
    task.sprint_id = sprint.id if sprint is not None else None
    return task


def _lock_selected_team_tasks(selecao):
    if not selecao:
        return []
    escolhidos = {}
    for valor in selecao:
        card, _, revisao = valor.partition(':')
        tarefa_id = _integer(card, 'o card')
        if not 0 < tarefa_id <= 2_147_483_647 or tarefa_id in escolhidos:
            raise ValueError('A seleção contém um card inválido. Confira e tente novamente.')
        escolhidos[tarefa_id] = _integer(revisao, 'versão do card')
    tarefas = (TarefaEquipe.query.filter(TarefaEquipe.id.in_(escolhidos))
               .order_by(TarefaEquipe.id).with_for_update().populate_existing().all())
    if len(tarefas) != len(escolhidos) or any(tarefa.versao != escolhidos[tarefa.id] for tarefa in tarefas):
        raise ConflictError('A seleção mudou enquanto você escolhia os cards. Confira os cards e tente novamente.')
    return tarefas


@_transaction
def add_team_tasks_to_sprint(sprint_id, user, selecao, *, versao):
    if not can_manage_team_board(user):
        raise ValueError('Somente devs podem planejar cards em uma sprint.')
    if not selecao:
        raise ValueError('Selecione pelo menos um card para adicionar.')
    sprint = _lock_team_sprint(sprint_id)
    hoje = current_brazil_date()
    if sprint is None or sprint.inicio > hoje or not sprint_planejavel(sprint, hoje):
        raise ConflictError('Esta sprint já não é a atual. Confira o quadro antes de escolher os cards.')
    if sprint.versao != _integer(versao, 'versão da sprint'):
        raise ConflictError('A sprint foi alterada. Confira o período antes de adicionar os cards.')
    tarefas = _lock_selected_team_tasks(selecao)
    if any(tarefa.sprint_id == sprint.id for tarefa in tarefas):
        raise ConflictError('A seleção mudou enquanto você escolhia os cards. Confira os cards e tente novamente.')
    for tarefa in tarefas:
        tarefa.sprint_id = sprint.id
    return len(tarefas)


@_transaction
def close_team_sprint(sprint_id, user, form, selecao):
    if not can_manage_team_board(user):
        raise ValueError('Somente devs podem encerrar sprints.')
    _lock_sprint_calendar()
    sprint = db.session.get(SprintEquipe, sprint_id, with_for_update=True, populate_existing=True)
    hoje = current_brazil_date()
    if sprint is None or sprint.encerrada_em is not None or sprint.inicio > hoje:
        raise ConflictError('Esta sprint não está disponível para encerramento.')
    if sprint.versao != _integer(form.get('versao'), 'versão da sprint'):
        raise ConflictError('A sprint mudou. Confira o período antes de encerrar.')

    proxima = proxima_sprint_para(sprint, hoje)
    nova_sprint = (form.get('nome') or '').strip()
    if selecao or nova_sprint:
        destino = f'{proxima.id}:{proxima.versao}' if proxima else ''
        if (form.get('destino') or '') != destino:
            raise ConflictError('A próxima sprint mudou. Confira o destino dos cards antes de encerrar.')
        if proxima is None:
            if not nova_sprint:
                raise ValueError('Informe o nome da próxima sprint para levar os cards selecionados.')
            proxima = _create_sprint(form, hoje=hoje, depois_de=sprint.fim)

    tarefas = _lock_selected_team_tasks(selecao)
    if any(tarefa.sprint_id != sprint.id or tarefa.status == 'concluido' for tarefa in tarefas):
        raise ConflictError('Só é possível levar cards pendentes desta sprint. Confira a seleção.')
    for tarefa in tarefas:
        tarefa.sprint = proxima

    sprint.encerrada_em = now_brazil_naive()
    return len(tarefas)


def team_task_transitions(task, user):
    transitions = TRANSICOES_QUADRO[task.status]
    if can_manage_team_board(user):
        return transitions
    if task.status == 'concluido' or task.responsavel_id != user.id:
        return ()
    return tuple(status for status in transitions if status != 'concluido')


def _task_details(task, form):
    task.titulo = _text(form.get('titulo'), 'título', 160, required=True)
    task.descricao = _text(form.get('descricao'), 'o que fazer', required=True)
    task.criterios = _text(form.get('criterios'), 'como conferir a entrega')


def can_edit_task_channel(task, user):
    return task.chamado_id is None and (can_manage_team_board(user) or task.criado_por_id == user.id)


def _task_channel(task, form):
    canal = form.get('canal_origem') or None
    if canal is not None and canal not in CANAIS_TAREFA:
        raise ValueError('Selecione uma origem válida para a demanda.')
    task.canal_origem = canal


def _task_priority(task, form):
    prioridade = form.get('prioridade')
    if prioridade not in PRIORIDADES_QUADRO:
        raise ValueError('Escolha uma prioridade para a tarefa.')
    task.prioridade = prioridade


def _task_assignee(task, user, value):
    if value == '' and can_manage_team_board(user):
        task.responsavel_id = None
        return
    responsavel_id = _integer(value, 'responsável')
    if responsavel_id == task.responsavel_id:
        return
    if not 0 < responsavel_id <= 2_147_483_647:
        raise ValueError('Escolha um responsável com acesso ao quadro.')
    membro = (_team_members().with_entities(Usuario.id).filter_by(id=responsavel_id)
              .with_for_update(read=True).first())
    if membro is None:
        raise ValueError('Escolha um responsável com acesso ao quadro.')
    task.responsavel_id = membro.id


def _task_delivery(task, form):
    task.entrega = _text(form.get('entrega', task.entrega), 'entrega e testes')
    link = _text(form.get('link_pr', task.link_pr), 'link do pull request', 2048)
    if link:
        try:
            url = urlsplit(link)
            valid = (url.scheme in {'http', 'https'} and bool(url.hostname) and not url.username
                     and not any(char.isspace() or ord(char) < 32 or char == '\\' for char in link))
        except ValueError:
            valid = False
        if not valid:
            raise ValueError('Informe um link válido começando com http:// ou https://.')
    task.link_pr = link


def unread_board_notifications(user):
    return Notificacao.query.filter(visible_board_notifications(user), Notificacao.lida_em.is_(None))


def read_task_notifications(task, user, *, commit=True):
    avisos = unread_board_notifications(user).filter_by(tarefa_equipe_id=task.id).all()
    for aviso in avisos:
        aviso.lida_em = now_brazil_naive()
    if avisos and commit:
        db.session.commit()


def _notify_task_changes(task, user, *, old_owner=None, old_status=None, motivo_devolucao=None):
    # A tarefa já tem ID e passou pela validação de versão. Os avisos participam
    # da mesma transação, inclusive quando a atribuição e a revisão vêm juntas.
    def notify(recipient, event, title, motivo=None):
        mensagem = f'{user.nome_uvis} · {task.titulo}'
        if motivo:
            mensagem += f'\n{motivo}'
        aviso = criar_notificacao(
            recipient, title, mensagem,
            link=url_for('suporte_interno.tarefa', tarefa_id=task.id), commit=False,
        )
        aviso.tarefa_equipe_id = task.id
        aviso.evento_quadro = event

    avisos = Notificacao.query.filter_by(tarefa_equipe_id=task.id, apagada_em=None)
    mudou_responsavel = old_owner != task.responsavel_id
    aprovada = task.status == 'concluido' and old_status != task.status
    if mudou_responsavel and old_owner is not None:
        # Revogue os avisos que davam acesso à tarefa ao antigo responsável.
        for aviso in avisos.filter(
            Notificacao.usuario_id == old_owner,
            Notificacao.evento_quadro.in_(Notificacao.EVENTOS_RESPONSAVEL_QUADRO),
        ):
            aviso.apagada_em = now_brazil_naive()
    if task.responsavel_id not in (None, user.id) and (mudou_responsavel or motivo_devolucao or aprovada):
        estagiario = _team_members().filter_by(id=task.responsavel_id, estagiario_dev=True)
        if estagiario.with_entities(Usuario.id).first():
            if mudou_responsavel:
                notify(task.responsavel_id, 'atribuicao', f'Tarefa #{task.id} atribuída a você')
            if motivo_devolucao:
                notify(task.responsavel_id, 'devolucao', f'Tarefa #{task.id} devolvida para ajustes', motivo_devolucao)
            if aprovada:
                notify(task.responsavel_id, 'aprovacao', f'Tarefa #{task.id} aprovada')

    if old_status == task.status:
        return
    if task.status == 'em_revisao':
        revisores = _team_members().filter(Usuario.estagiario_dev.is_(False), Usuario.id != user.id)
        for (recipient,) in revisores.with_entities(Usuario.id):
            notify(recipient, 'revisao', f'Tarefa #{task.id} pronta para revisão')
    elif old_status == 'em_revisao':
        # Se alguém já avaliou a entrega, ela deixou de exigir a atenção dos demais.
        for aviso in avisos.filter_by(evento_quadro='revisao', lida_em=None):
            aviso.lida_em = now_brazil_naive()


@_transaction
def create_team_task(user, form, *, sprint_id=None):
    if not is_dev(user):
        raise ValueError('Você não tem acesso para criar esta tarefa.')
    manager = can_manage_team_board(user)
    task = TarefaEquipe(criado_por_id=user.id)
    _task_details(task, form)
    _task_channel(task, form)
    if manager:
        _task_priority(task, form)
    if sprint_id:
        task.sprint = _sprint_for_task(user, sprint_id)
    _task_assignee(task, user, form.get('responsavel_id', '' if manager else user.id))
    db.session.add(task)
    db.session.flush()
    _notify_task_changes(task, user)
    return task


def _save_team_task(task, user, *, old_owner, status=None, motivo_devolucao=None):
    """Registra a etapa autorizada e os avisos na transação de quem fez a alteração."""
    old_status = task.status
    if status is not None:
        task.status = status
        task.revisado_por_id = user.id if status == 'concluido' else None
        task.revisado_em = now_brazil_naive() if status == 'concluido' else None
    if motivo_devolucao is not None:
        task.motivo_devolucao = motivo_devolucao
    try:
        db.session.flush()
    except StaleDataError as exc:
        raise ConflictError(TAREFA_DESATUALIZADA) from exc
    _notify_task_changes(task, user, old_owner=old_owner, old_status=old_status, motivo_devolucao=motivo_devolucao)
    read_task_notifications(task, user, commit=False)
    return task


@_transaction
def update_team_task(task, user, form, *, action='edit'):
    # Revalida o acesso após obter a trava: outra pessoa pode ter transferido o cartão.
    task = db.session.get(TarefaEquipe, task.id, with_for_update=True, populate_existing=True)
    if task is None or not is_dev(user):
        raise ConflictError(TAREFA_DESATUALIZADA)
    manager = can_manage_team_board(user)
    if not manager:
        available = action == 'assign' and task.responsavel_id is None
        if task.status == 'concluido' or (task.responsavel_id != user.id and not available):
            raise ConflictError(TAREFA_DESATUALIZADA)
    if task.versao != _integer(form.get('versao'), 'versão'):
        raise ConflictError(TAREFA_DESATUALIZADA)

    old_owner = task.responsavel_id
    if action == 'return' and (not manager or task.status != 'em_revisao'):
        raise ValueError('Só um dev pode devolver uma tarefa que está em revisão.')
    status = 'em_andamento' if action == 'return' else form.get('status')
    moving = action in ('move', 'return') or (action == 'edit' and status)
    if moving and status not in team_task_transitions(task, user):
        raise ValueError('Essa mudança de etapa não está disponível para a tarefa.')
    motivo = None
    if moving and manager and task.status == 'em_revisao' and status == 'em_andamento':
        motivo = _text(form.get('motivo_devolucao'), 'motivo da devolução', MOTIVO_DEVOLUCAO_MAX, required=True)
    if action == 'assign' or (action == 'edit' and 'responsavel_id' in form):
        _task_assignee(task, user, form.get('responsavel_id'))
    if action == 'edit':
        if manager:
            _task_details(task, form)
            _task_priority(task, form)
        if 'canal_origem' in form and can_edit_task_channel(task, user):
            _task_channel(task, form)
        _task_delivery(task, form)

    return _save_team_task(task, user, old_owner=old_owner, status=status if moving else None, motivo_devolucao=motivo)


@_transaction
def delete_team_task(task_id, user, *, versao, confirmada):
    if not can_manage_team_board(user):
        raise ValueError('Somente devs podem apagar tarefas internas.')
    if not confirmada:
        raise ValueError('Confirme que deseja apagar a tarefa interna.')
    task = db.session.get(TarefaEquipe, task_id, with_for_update=True, populate_existing=True)
    if task is None or task.chamado_id is not None or task.versao != _integer(versao, 'versão'):
        raise ConflictError('Esta tarefa mudou ou já foi apagada. Confira o quadro antes de tentar novamente.')
    # A exclusão também vale onde o banco não aplica a cascata de chaves estrangeiras.
    db.session.execute(delete(Notificacao).where(Notificacao.tarefa_equipe_id == task.id))
    db.session.delete(task)


def _confirm_linked_task(ticket, user, choice, version):
    if choice is None and version is None:
        return
    if not can_manage_team_board(user):
        raise ValueError('Somente um dev pode concluir o card no Quadro da equipe.')
    if choice not in ('sim', 'nao'):
        raise ValueError('Escolha se deseja concluir também o card no Quadro da equipe.')
    if choice == 'nao':
        return

    # A confirmação vale apenas para o card e a versão que o dev viu na triagem.
    task = (TarefaEquipe.query.filter_by(chamado_id=ticket.id)
            .with_for_update().populate_existing().one_or_none())
    if task is None or task.status == 'concluido' or task.versao != _integer(version, 'a versão da tarefa'):
        raise ConflictError(TAREFA_DESATUALIZADA)
    _save_team_task(task, user, old_owner=task.responsavel_id, status='concluido')


def _free_slot(owner_id):
    if owner_id is None:
        # Uma conta excluída não compartilha a cota com os outros chamados sem solicitante.
        return 1
    # A trava cobre inclusive a primeira abertura, quando não há chamados para travar.
    db.session.execute(select(Usuario.id).where(Usuario.id == owner_id).with_for_update())
    slots = set(db.session.scalars(select(ChamadoInterno.vaga).where(
        ChamadoInterno.solicitante_id == owner_id, ChamadoInterno.vaga.isnot(None))))
    for slot in (1, 2):
        if slot not in slots:
            return slot
    raise ConflictError('O solicitante já tem 2 chamados ativos. É preciso liberar uma vaga.')


def _lock_tickets(ids):
    rows = db.session.scalars(select(ChamadoInterno).where(ChamadoInterno.id.in_(ids))
                              .order_by(ChamadoInterno.id).with_for_update().execution_options(populate_existing=True))
    return {row.id: row for row in rows}


def _event(ticket, user, text, *, kind='historico', internal=False):
    db.session.add(ChamadoInternoEvento(chamado_id=ticket.id, autor_id=user.id, autor_nome=user.nome_uvis,
                                        autor_tipo=user.tipo_perfil or '', texto=text, tipo=kind, interno=internal))
    if not internal:
        ticket.atualizado_em = now_brazil_naive()
        if ticket.solicitante_id != user.id:
            ticket.atualizacoes_nao_lidas = ticket.nao_lidas + 1
            ticket.novidade = True
            # A leitura concorrente pode limpar o indicador sem alterar a versão da triagem.
            flag_modified(ticket, 'novidade')


@_transaction
def create_ticket(user, *, titulo, categoria, descricao, tela='', impacto='', images=()):
    if not is_member(user):
        raise ValueError('O suporte interno é exclusivo para colaboradores da Oceano Azul.')
    if categoria not in CATEGORIAS:
        raise ValueError('Escolha Erro, Ajuste ou Sugestão.')
    if categoria != 'erro':
        impacto = ''
    if impacto not in ('', 'bloqueia', 'contornavel'):
        raise ValueError('Escolha um impacto válido para o erro.')
    if len(images) > 2:
        raise ValueError('Cada chamado aceita até duas imagens.')
    ticket = ChamadoInterno(
        solicitante_id=user.id, solicitante_nome=user.nome_uvis, solicitante_tipo=user.tipo_perfil or '',
        titulo=_text(titulo, 'título', 160, True), tela=_text(tela, 'tela', 160),
        descricao=_text(descricao, 'descrição', required=True), categoria=categoria, impacto=impacto,
        vaga=_free_slot(user.id),
    )
    for position, (name, mimetype, content) in enumerate(images, 1):
        ticket.imagens.append(ChamadoInternoImagem(nome=name, mimetype=mimetype, dados=content, posicao=position))
    db.session.add(ticket)
    db.session.flush()
    _event(ticket, user, 'Chamado aberto e encaminhado à triagem.')
    # O cartão nasce na mesma transação. Depois, atendimento e trabalho interno
    # têm responsáveis, etapas e prioridades independentes.
    db.session.add(TarefaEquipe(
        chamado_id=ticket.id, titulo=ticket.titulo, descricao=ticket.descricao,
        prioridade=ticket.prioridade, status='a_fazer', criado_em=ticket.criado_em,
        atualizado_em=ticket.atualizado_em,
    ))
    return ticket


@_transaction
def add_message(ticket, user, *, texto, interna=False):
    if not is_member(user) or (ticket.solicitante_id != user.id and not is_dev(user)):
        raise ValueError('Você não pode acessar este chamado.')
    if interna and not is_dev(user):
        raise ValueError('Somente devs podem registrar notas internas.')
    ticket = _lock_tickets([ticket.id])[ticket.id]
    if ticket.status in ENCERRADOS and not interna:
        raise ValueError('A conversa pública deste chamado já foi encerrada.')
    text = _text(texto, 'mensagem', required=True)
    _event(ticket, user, text, kind='nota' if interna else 'mensagem', internal=interna)
    if ticket.status == 'aguardando_solicitante' and ticket.solicitante_id == user.id and not interna:
        ticket.status = 'em_analise'
        _event(ticket, user, 'O solicitante respondeu. O chamado voltou para análise.')
    return ticket


@_transaction
def publish_report(ticket, user, file):
    if not is_dev(user):
        raise ValueError('Somente devs podem publicar o relatório do chamado.')
    ticket = _lock_tickets([ticket.id])[ticket.id]
    if ticket.status != 'concluido':
        raise ValueError('Conclua o chamado antes de publicar o relatório.')

    if not file or not file.filename.lower().endswith('.pdf'):
        raise ValueError('Selecione um arquivo PDF.')
    stream = file.stream
    size = stream.seek(0, SEEK_END)
    if size > MAX_REPORT_BYTES:
        raise ValueError('O PDF deve ter no máximo 10 MB.')
    stream.seek(0)
    header = stream.read(5)
    stream.seek(max(0, size - 1024))
    if header != b'%PDF-' or not stream.read().rstrip().endswith(b'%%EOF'):
        raise ValueError('Selecione um PDF válido.')
    stream.seek(0)

    stem = secure_filename(file.filename[:-4])[:176] or 'relatorio'
    report = ChamadoInternoRelatorio(chamado_id=ticket.id, nome=f'{stem}.pdf')
    if skybox_enabled():
        path = f'suporte-interno/chamados/{ticket.id}/{uuid4().hex}.pdf'
        pdf = FileStorage(stream=stream, filename=report.nome, content_type='application/pdf')
        try:
            report.arquivo_path = upload_file_to_skybox(pdf, path, timeout=(5, 30))
        except (SkyboxError, RequestException, FileRecoveryError):
            current_app.logger.exception('Falha ao publicar PDF do chamado %s no Skybox.', ticket.id)
            raise ReportStorageError('O Skybox está indisponível. Tente publicar o PDF novamente.') from None
    else:
        report.dados = stream.read()
    db.session.add(report)
    _event(ticket, user, f'Relatório de conclusão publicado: {report.nome}.')


def _deadline(days):
    day = current_brazil_date()
    if day.weekday() < 5:
        days -= 1
    while days:
        day += timedelta(days=1)
        if day.weekday() < 5:
            days -= 1
    return day


def _record_estimate(ticket, user, value, reason):
    if value in ('', None):
        return
    days = _integer(value, 'a estimativa')
    if not 1 <= days <= 365:
        raise ValueError('A estimativa deve estar entre 1 e 365 dias úteis.')
    if days == ticket.estimativa_dias and not reason:
        return
    if ticket.previsao and not reason:
        raise ValueError('Descreva o motivo da alteração do prazo para o solicitante.')
    date = _deadline(days)
    if days == ticket.estimativa_dias and date == ticket.previsao:
        return
    ticket.estimativa_dias, ticket.previsao = days, date
    unit = 'dia útil' if days == 1 else 'dias úteis'
    message = f'Previsão de conclusão em {date:%d/%m/%Y} ({days} {unit}).'
    _event(ticket, user, f'{message} {reason}'.strip())


def _link_duplicate(ticket, main, user):
    if (not main or main.id == ticket.id or main.categoria != 'erro' or main.status not in STATUS_ATIVOS
            or main.duplicado_de_id or ChamadoInterno.query.filter_by(duplicado_de_id=ticket.id).count()):
        raise ValueError('Informe o protocolo de outro erro ativo e principal. Os vínculos não podem formar uma cadeia.')
    ticket.duplicado_de_id = main.id
    _event(ticket, user, f'Vinculado ao chamado principal #{main.id}.', internal=True)
    _event(ticket, user, 'Este erro já está em atendimento. Você receberá a confirmação da correção aqui.')
    _event(main, user, f'O chamado #{ticket.id} acompanha a correção deste erro.', internal=True)


def _finish_duplicates(ticket, user):
    duplicates = ChamadoInterno.query.filter_by(duplicado_de_id=ticket.id, status='duplicado').with_for_update().all()
    for related in duplicates:
        related.status = 'concluido'
        related.concluido_em = ticket.concluido_em
        _event(related, user, 'A correção do erro vinculado foi concluída pela equipe de desenvolvimento.')


@_transaction
def update_ticket(ticket, user, *, categoria, prioridade, responsavel_id, status, estimativa_dias=None,
                  motivo='', texto='', duplicado_de_id=None, versao, concluir_card=None, versao_card=None):
    if not is_dev(user):
        raise ValueError('Somente devs da Oceano Azul podem fazer a triagem.')
    if categoria not in CATEGORIAS or prioridade not in PRIORIDADES or status not in STATUS:
        raise ValueError('Escolha categoria, prioridade e status válidos.')
    ids = [ticket.id]
    if status == 'duplicado':
        ids.append(_integer(duplicado_de_id, 'o chamado principal'))
    locked = _lock_tickets(ids)
    ticket = locked[ticket.id]
    if _integer(versao, 'a versão') != ticket.versao:
        raise ConflictError(STALE_MESSAGE)
    if ticket.status in ENCERRADOS:
        raise ValueError('A triagem deste chamado já foi encerrada.')
    changed_status = status != ticket.status
    if changed_status and status not in TRANSICOES[ticket.status]:
        raise ValueError('Esta mudança de status não está disponível.')
    if status == 'planejada' and categoria != 'sugestao':
        raise ValueError('Somente sugestões podem ficar como Planejadas.')
    if status == 'duplicado' and categoria != 'erro':
        raise ValueError('Somente erros podem ser vinculados como duplicados.')
    text = _text(texto, 'retorno ao solicitante')
    if changed_status and status == 'aguardando_solicitante' and not text:
        raise ValueError('Escreva a pergunta que o solicitante precisa responder.')
    if changed_status and status == 'concluido' and not text:
        raise ValueError('Descreva o que foi resolvido antes de concluir.')

    owner = None
    if responsavel_id not in ('', None):
        owner = db.session.get(Usuario, _integer(responsavel_id, 'o responsável'))
        if not is_dev(owner):
            raise ValueError('O responsável deve ser um dev da Oceano Azul.')
    if status != 'em_analise' and not owner:
        raise ValueError('Selecione um dev responsável pelo atendimento.')
    if status == 'concluido':
        _confirm_linked_task(ticket, user, concluir_card, versao_card)
    owner_id = owner.id if owner else None
    if owner_id != ticket.responsavel_id:
        ticket.responsavel_id = owner_id
        _event(ticket, user, f'{owner.nome_uvis} assumiu o atendimento.' if owner else 'O chamado aguarda um novo responsável.')
    if categoria != ticket.categoria:
        if ChamadoInterno.query.filter_by(duplicado_de_id=ticket.id).count():
            raise ValueError('Este erro tem chamados vinculados à sua correção.')
        ticket.categoria = categoria
        if categoria != 'erro':
            ticket.impacto = ''
        _event(ticket, user, f'O chamado foi classificado como {CATEGORIAS[categoria]}.')
    if prioridade != ticket.prioridade:
        ticket.prioridade = prioridade
        _event(ticket, user, f'Prioridade definida como {PRIORIDADES[prioridade]}.', internal=True)
    _record_estimate(ticket, user, estimativa_dias, _text(motivo, 'motivo da alteração'))
    if status == 'em_andamento' and not ticket.previsao:
        raise ValueError('Informe a estimativa em dias úteis para iniciar o atendimento.')
    if changed_status:
        if status == 'duplicado':
            _link_duplicate(ticket, locked.get(ids[-1]), user)
        if status in STATUS_ATIVOS and ticket.vaga is None:
            ticket.vaga = _free_slot(ticket.solicitante_id)
        elif status not in STATUS_ATIVOS:
            ticket.vaga = None
        ticket.status = status
        _event(ticket, user, f'Status alterado para {STATUS[status]}.')
        if status == 'concluido':
            ticket.concluido_em = now_brazil_naive()
            _finish_duplicates(ticket, user)
    if text:
        _event(ticket, user, text, kind='mensagem')
    return ticket


def mark_read(ticket, user):
    if not is_member(user) or ticket.solicitante_id != user.id or not ticket.novidade:
        return
    # A leitura de uma página antiga não apaga uma resposta recebida em paralelo.
    db.session.execute(update(ChamadoInterno).where(
        ChamadoInterno.id == ticket.id, ChamadoInterno.solicitante_id == user.id,
        ChamadoInterno.versao == ticket.versao, ChamadoInterno.novidade.is_(True),
    ).values(novidade=False, atualizacoes_nao_lidas=0))
    db.session.commit()
