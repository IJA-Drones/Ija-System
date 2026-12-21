"""Read-only, global developer view of upload admission and persisted progress."""
import json
import math
from pathlib import Path
import re
import time

from sqlalchemy import select

from app.extensions import db
from app.models import Equipe, Pilotos, Prefeitura, Solicitacao, Usuario
from app.modules.piloto_os.upload_queue import LEASE_SECONDS, LIMIT, STOP_MESSAGE, STOP_STATES, UploadQueue

HISTORY_LIMIT = 100
PENDING = {'waiting', 'active', 'processing'}


def _metadata(path):
    try:
        with path.open(encoding='utf-8') as handle:
            data = json.load(handle)
            if isinstance(data, dict):
                return data, None
            return {}, 'Os detalhes deste envio estão temporariamente indisponíveis.'
    except FileNotFoundError:
        return {}, None  # Finalized sessions are routinely removed by the worker.
    except (OSError, ValueError):
        return {}, 'Os detalhes deste envio estão temporariamente indisponíveis.'


def _number(value):
    try:
        number = float(value or 0)
        return max(0, number) if math.isfinite(number) else 0
    except (TypeError, ValueError, OverflowError):
        return 0


def _identities(tickets):
    """Two bounded queries; no lazy relationships or writes on each refresh."""
    if not tickets:
        return {}, {}
    with db.session.no_autoflush:
        senders = db.session.execute(
            select(Usuario.id, Usuario.nome_uvis, Pilotos.nome_piloto)
            .outerjoin(Pilotos, Usuario.piloto_id == Pilotos.id)
            .where(Usuario.id.in_({row['user_id'] for row in tickets}))
        ).all()
        orders = db.session.execute(
            select(Solicitacao.id, Pilotos.nome_piloto, Equipe.nome_equipe, Prefeitura.nome)
            .outerjoin(Pilotos, Solicitacao.piloto_id == Pilotos.id)
            .outerjoin(Equipe, Solicitacao.equipe_id == Equipe.id)
            .outerjoin(Prefeitura, Solicitacao.prefeitura_id == Prefeitura.id)
            .where(Solicitacao.id.in_({row['os_id'] for row in tickets}))
        ).all()
    return {row[0]: row for row in senders}, {row[0]: row for row in orders}


def build_upload_monitor(root):
    tickets = UploadQueue(root).snapshot(HISTORY_LIMIT)
    now = time.time()
    senders, orders = _identities(tickets)
    items = []
    position = 0
    counts = dict(active=0, waiting=0, inactive=0, errors=0, success=0, cancelled=0)
    receiving_accounts = {ticket['user_id'] for ticket in tickets
                          if ticket['state'] == 'active' and ticket['seen'] >= now - LEASE_SECONDS}
    for ticket in tickets:
        sid = ticket['id']
        # Persisted identifiers must never be treated as arbitrary file paths.
        valid_sid = bool(re.fullmatch(r'[a-f0-9]{32}', sid))
        session, notice = _metadata(Path(root) / 'video_upload_sessions' / sid / 'session.json') if valid_sid else ({}, None)
        job_id = ticket.get('job_id')
        valid_job = isinstance(job_id, str) and bool(re.fullmatch(r'[a-f0-9]{32}', job_id))
        job, job_notice = _metadata(Path(root) / 'video_upload_jobs' / (job_id + '.json')) if valid_job else ({}, None)
        # Preserve queue entry time across session cleanup. Older jobs only know
        # when processing was registered, which is explicitly labelled in the UI.
        started_at = _number(session.get('created_at')) or _number(job.get('upload_started_at')) or None
        start_label = 'Entrada na fila'
        if started_at is None:
            started_at = _number(job.get('created_at')) or None
            start_label = 'Início do processamento' if started_at else 'Horário não registrado'
        state = ticket['state']
        stale = state in PENDING and ticket['seen'] < now - LEASE_SECONDS
        if state in {'active', 'processing', 'cancelling'}:
            counts['active'] += 1
        queue_position = None
        if state == 'waiting' and not stale:
            position += 1
            queue_position = position
            counts['waiting'] += 1
        if stale:
            counts['inactive'] += 1
        total = int(_number(job.get('total_bytes') or session.get('total_bytes')))
        received = min(total, int(_number(session.get('uploaded_bytes')))) if session else None
        last_part_at = None
        if received and session.get('status') != 'assembled':
            last_part_at = _number(session.get('updated_at')) or None
        status = state
        error = None
        progress = None
        progress_label = 'Recebimento no servidor'
        message = ''
        if state in STOP_STATES and not job_id:
            progress = round(100 * (received or 0) / total, 1) if total and session else None
        elif state == 'waiting':
            message = ('Aguardando o envio atual desta conta.' if ticket['user_id'] in receiving_accounts
                       else 'Aguardando uma vaga na fila.')
            progress = round(100 * (received or 0) / total, 1) if total else None
        elif state == 'active':
            message = 'Recebendo o vídeo do piloto.'
            progress = round(100 * (received or 0) / total, 1) if total and session else None
        if state == 'processing' or job:
            progress_label = 'Processamento e envio ao Skybox'
            if job:
                progress = min(100, _number(job.get('progress')))
                message = job.get('message') or 'Processando o vídeo.'
                if job.get('status') in {'success', 'error'}:
                    status = job['status']
                error = job.get('error')
            else:
                message = 'Processamento registrado; detalhes indisponíveis.'
        if state in STOP_STATES:
            status = state
            error = None
            if state == 'cancelled':
                counts['cancelled'] += 1
                message = STOP_MESSAGE
            else:
                message = 'Aguardando o servidor encerrar a operação em andamento.'
        elif state == 'error':
            status = 'error'
        elif state == 'success':
            status = 'success'
        if status == 'success':
            progress = 100
            message = 'Vídeo enviado com sucesso.'
        elif status == 'error':
            error = error or 'Envio encerrado com erro ou cancelado. Não há mais detalhes registrados.'
            message = ''
        if status == 'error':
            counts['errors'] += 1
        elif status == 'success':
            counts['success'] += 1
        if stale and status in PENDING:
            status = 'inactive'
            if state == 'processing':
                message = 'Aguardando uma atualização do processamento no servidor.'
            elif received:
                message = 'Aguardando o aparelho que iniciou o envio. As partes recebidas continuam salvas.'
            else:
                message = 'Aguardando o aparelho que iniciou o envio.'
        elif status == 'active' and last_part_at and received < total and last_part_at < now - LEASE_SECONDS:
            status = 'stalled'
            message = 'O aparelho continua enviando sinal. A última parte foi confirmada há mais de 2 minutos.'
        terminal = status in {'success', 'error', 'cancelled'}
        finished_at = None
        if terminal:
            # Worker metadata records the terminal result before admission is
            # released. A finalized ticket also covers cancellations/old jobs.
            if job.get('status') == status:
                finished_at = _number(job.get('updated_at')) or None
            if finished_at is None and state == status:
                finished_at = _number(ticket['seen']) or None
        end = now
        if terminal:
            end = finished_at
        elif status == 'inactive':
            end = ticket['seen']
        duration_seconds = int(max(0, end - started_at)) if started_at and end else None
        duration_scope = ('queue' if start_label == 'Entrada na fila' else 'processing') if started_at else None
        sender = senders.get(ticket['user_id'])
        order = orders.get(ticket['os_id'])
        items.append(dict(
            id=sid, sequence=ticket['sequence'], user_id=ticket['user_id'], os_id=ticket['os_id'],
            sender_name=sender[1] if sender else f"Usuário #{ticket['user_id']}",
            sender_pilot=sender[2] if sender else None,
            os_pilot=order[1] if order else None, team_name=order[2] if order else None,
            municipality=order[3] if order else None,
            file_name=job.get('original_name') or session.get('original_name') or job.get('file_name') or session.get('file_name'),
            total_bytes=total, received_bytes=received, status=status, queue_state=state,
            queue_position=queue_position, progress=progress, progress_label=progress_label,
            message=message, error=error, notice=job_notice or notice,
            started_at=started_at, start_label=start_label,
            finished_at=finished_at, duration_seconds=duration_seconds, duration_scope=duration_scope,
            last_activity=ticket['seen'], last_part_at=last_part_at,
            stale=stale,
        ))
    return dict(items=items, counts=counts, max_active=LIMIT, generated_at=now,
                history_limit=HISTORY_LIMIT)
