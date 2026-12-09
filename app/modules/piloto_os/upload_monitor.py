"""Read-only, global developer view of upload admission and persisted progress."""
import json
import math
from pathlib import Path
import re
import time

from sqlalchemy import select

from app.extensions import db
from app.models import Equipe, Pilotos, Prefeitura, Solicitacao, Usuario
from app.modules.piloto_os.upload_queue import LEASE_SECONDS, LIMIT, UploadQueue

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
    counts = dict(active=0, waiting=0, inactive=0, errors=0, success=0)
    for ticket in tickets:
        sid = ticket['id']
        # Persisted identifiers must never be treated as arbitrary file paths.
        valid_sid = bool(re.fullmatch(r'[a-f0-9]{32}', sid))
        session, notice = _metadata(Path(root) / 'video_upload_sessions' / sid / 'session.json') if valid_sid else ({}, None)
        job_id = ticket.get('job_id')
        valid_job = isinstance(job_id, str) and bool(re.fullmatch(r'[a-f0-9]{32}', job_id))
        job, job_notice = _metadata(Path(root) / 'video_upload_jobs' / (job_id + '.json')) if valid_job else ({}, None)
        state = ticket['state']
        stale = state in PENDING and ticket['seen'] < now - LEASE_SECONDS
        if state in {'active', 'processing'}:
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
        status = state
        error = None
        progress = None
        progress_label = 'Recebimento no servidor'
        message = ''
        if state == 'waiting':
            message = 'Aguardando uma vaga na fila.'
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
        if state == 'error':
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
            last_activity=ticket['seen'],
            stale=stale,
        ))
    return dict(items=items, counts=counts, max_active=LIMIT, generated_at=now,
                history_limit=HISTORY_LIMIT)
