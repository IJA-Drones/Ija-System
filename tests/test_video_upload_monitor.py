"""Global developer monitoring must be observational, including expired leases."""
from datetime import date, time as daytime
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import time
from types import SimpleNamespace

from flask import Blueprint, Flask
from flask_login import LoginManager
from jinja2 import ChoiceLoader, DictLoader
import pytest
from sqlalchemy import event

from app.extensions import db
from app.models import Equipe, Pilotos, Prefeitura, Solicitacao, Usuario
from app.modules.piloto_os import routes
from app.modules.piloto_os import upload_monitor
from app.modules.piloto_os.upload_queue import LEASE_SECONDS, UploadQueue

ROOT = Path(__file__).resolve().parents[1]
PAGE = '/dev/envios-videos'


@pytest.fixture
def app(tmp_path):
    app = Flask(__name__, instance_path=str(tmp_path / 'instance'),
                template_folder=str(ROOT / 'app/templates'), static_folder=str(ROOT / 'app/static'))
    app.config.update(TESTING=True, SECRET_KEY='isolated-monitor-test-only',
                      SQLALCHEMY_DATABASE_URI='sqlite://', SQLALCHEMY_TRACK_MODIFICATIONS=False)
    db.init_app(app)
    login = LoginManager(app)
    login.login_view = 'login'
    login.user_loader(lambda uid: db.session.get(Usuario, int(uid)))
    app.add_url_rule('/login', 'login', lambda: 'Login')
    bp = Blueprint('main', __name__)
    routes.register_routes(bp)
    bp.add_url_rule('/dev', 'dev_dashboard', lambda: 'Dev')
    app.register_blueprint(bp)
    app.jinja_loader = ChoiceLoader([
        DictLoader({'base.html': '{% block extra_styles %}{% endblock %}{% block content %}{% endblock %}{% block scripts %}{% endblock %}'}),
        app.jinja_loader,
    ])
    with app.app_context():
        db.create_all()
        for n in (1, 2):
            db.session.add(Prefeitura(id=n, nome=f'Município {n}', slug=f'municipio-{n}'))
            db.session.add(Pilotos(id=n, nome_piloto=f'Piloto {n}', prefeitura_id=n))
            db.session.add(Equipe(id=n, nome_equipe=f'Equipe {n}', prefeitura_id=n))
        for n, role in enumerate(('dev', 'piloto', 'equipe_oceano', 'admin', 'diretor', 'gestor_ti', 'uvis'), 1):
            db.session.add(Usuario(id=n, nome_uvis=f'Conta {n}', login=f'conta-{n}', senha_hash='test',
                                   tipo_usuario=role, prefeitura_id=1 if n != 3 else 2,
                                   piloto_id=1 if role == 'piloto' else None))
        for n in range(1, 16):
            tenant = 1 if n % 2 else 2
            db.session.add(Solicitacao(id=n, prefeitura_id=tenant, usuario_id=2,
                piloto_id=tenant, equipe_id=tenant, data_agendamento=date(2026, 12, 9),
                hora_agendamento=daytime(9), foco='Teste', cep='00000000', logradouro='Rua teste',
                bairro='Centro', cidade='Teste', uf='SP'))
        db.session.commit()
    yield app
    with app.app_context():
        db.session.remove()
        db.drop_all()


def client(app, uid=1):
    c = app.test_client()
    with c.session_transaction() as session:
        session['_user_id'] = str(uid)
        session['_fresh'] = True
    return c


def seed(app, count=6):
    ids = []
    with app.app_context():
        for n in range(1, count + 1):
            item = routes._create_video_upload_session(os_id=n, user_id=(2, 3, 4, 5)[(n - 1) % 4],
                file_name=f'video-{n}.mp4', original_name=f'vídeo-{n}.mp4',
                content_type='video/mp4', total_bytes=100, total_chunks=1)
            ids.append(item['id'])
        queue = UploadQueue(app.instance_path)
        queue.poll(ids[0])
    return queue, ids


@pytest.mark.parametrize('path', [PAGE, PAGE + '/data'])
def test_anonymous_requires_login(app, path):
    response = app.test_client().get(path)
    assert response.status_code == 302 and '/login' in response.location


@pytest.mark.parametrize('uid', range(2, 8))
@pytest.mark.parametrize('path', [PAGE, PAGE + '/data'])
def test_only_dev_can_read_even_when_ti_permissions_are_enabled(app, uid, path, monkeypatch):
    app.config.update(CENTRAL_TI_ENABLED=True, CENTRAL_TI_ENFORCE_PERMISSIONS=True)
    def forbidden(*args, **kwargs):
        pytest.fail('Non-dev request reached upload storage')
    monkeypatch.setattr(UploadQueue, 'snapshot', forbidden)
    assert client(app, uid).get(path).status_code == 403


def test_empty_monitor_does_not_create_upload_storage(app):
    c = client(app)
    response = c.get(PAGE)
    assert response.status_code == 200
    assert b'dev-video-uploads.js' in response.data
    assert b'data-video-url="/os/OS_ID/video"' in response.data
    assert b'data-stop-url="/dev/envios-videos/SESSION_ID/interromper"' in response.data
    assert b'data-resume-url="/dev/envios-videos/SESSION_ID/retomar"' in response.data
    assert 'private, no-store' == response.headers['Cache-Control']
    response = c.get(PAGE + '/data')
    assert response.json['items'] == []
    assert response.json['counts'] == dict(active=0, waiting=0, inactive=0, errors=0, success=0, cancelled=0)
    assert not Path(app.instance_path).exists()


def test_dev_resume_verifies_original_and_only_sends_missing_parts(app, monkeypatch):
    monkeypatch.setattr(routes, '_build_upload_context', lambda os_id: {'os_id': os_id})
    queued_jobs = []
    monkeypatch.setattr(routes, '_submit_video_upload_job', lambda _app, job_id: queued_jobs.append(job_id))
    monkeypatch.setattr(routes, '_validate_uploaded_video_file', lambda *args: None)
    first = b'a' * routes.VIDEO_BROWSER_PART_BYTES
    tail = b'end'
    total = len(first) + len(tail)
    with app.app_context():
        sid = routes._create_video_upload_session(
            os_id=1, user_id=2, file_name='video.mp4', original_name='original.mp4',
            content_type='video/mp4', total_bytes=total, total_chunks=2,
        )['id']
    pilot = client(app, 2)
    dev = client(app, 1)
    session_url = f'/api/video-upload-sessions/{sid}'
    resume_url = f'{PAGE}/{sid}/retomar'
    assert pilot.put(f'{session_url}/chunks/0', data=first).status_code == 200
    proof = {'size': total, 'name': 'original.mp4', 'hashes': {'0': sha256(first).hexdigest()}}
    assert pilot.post(resume_url, json=proof).status_code == 403
    assert dev.post(resume_url, json=proof).status_code == 409

    queue = UploadQueue(app.instance_path)
    with queue.connection() as conn:
        conn.execute('UPDATE tickets SET seen=0 WHERE id=?', (sid,))
    before = queue.get(sid)
    manifest = dev.get(resume_url)
    assert manifest.json['received_chunks'] == [0]
    assert manifest.json['total_bytes'] == total
    assert dev.post(resume_url, json={**proof, 'hashes': {'0': '0' * 64}}).status_code == 409
    assert queue.get(sid) == before

    assert dev.post(resume_url, json=proof).status_code == 200
    assert dev.post(resume_url, json=proof).status_code == 200
    assert pilot.get(f'{session_url}/status').status_code == 403
    assert pilot.post(f'{session_url}/cancel').status_code == 403
    assert pilot.put(f'{session_url}/chunks/1', data=tail).status_code == 403
    assert dev.get(f'{session_url}/status').json['received_chunks'] == [0]
    assert dev.put(f'{session_url}/chunks/1', data=tail).status_code == 200
    assert dev.post(f'{session_url}/complete').status_code == 202
    assert len(queued_jobs) == 1
    with app.app_context():
        job = routes._get_video_upload_job(queued_jobs[0])
        assert job['user_id'] == 1
        assert Path(job['temp_path']).read_bytes() == first + tail
    assert dev.get(resume_url).status_code == 409


def test_all_pilots_fifo_progress_and_errors_without_mutating_any_upload(app, monkeypatch):
    queue, ids = seed(app)
    with app.app_context():
        routes._set_video_upload_session(ids[0], uploaded_bytes=40)
    job_id = 'a' * 32
    queue.processing(ids[1], job_id)
    job_dir = Path(app.instance_path) / 'video_upload_jobs'
    job_dir.mkdir()
    job_file = job_dir / f'{job_id}.json'
    job = dict(status='uploading', progress=63, original_name='skybox.mp4', total_bytes=100,
               message='Enviando ao Skybox', temp_path='/private/source', edit_token_hash='secret', media_url='/private/video')
    job_file.write_text(json.dumps(job))
    queue.finish(ids[2], 'error')
    # Don't poll again: a monitoring request must not fill this now-vacant slot.
    before = queue.snapshot()
    files = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in Path(app.instance_path).rglob('*') if p.is_file()}
    def forbidden(*args, **kwargs):
        pytest.fail('Monitor attempted to use the mutating admission connection')
    monkeypatch.setattr(UploadQueue, 'connection', forbidden)
    statements = []
    def capture(connection, cursor, statement, parameters, context, executemany):
        statements.append(statement.lstrip().split()[0].upper())
    with app.app_context():
        engine = db.engine
    event.listen(engine, 'before_cursor_execute', capture)
    try:
        c = client(app)
        response = c.get(PAGE + '/data')
        assert response.status_code == 200
        data = response.json
        assert data['max_active'] == 4
        assert data['counts']['active'] == 3
        assert data['counts']['waiting'] == 2
        assert data['counts']['errors'] == 1
        items = {item['id']: item for item in data['items']}
        assert items[ids[0]]['sender_name'] == 'Conta 2'
        assert items[ids[0]]['sender_pilot'] == 'Piloto 1'
        assert items[ids[0]]['progress'] == 40
        assert items[ids[1]]['sender_name'] == 'Conta 3'
        assert items[ids[1]]['os_pilot'] == 'Piloto 2'
        assert items[ids[1]]['municipality'] == 'Município 2'
        assert items[ids[1]]['team_name'] == 'Equipe 2'
        assert items[ids[1]]['progress'] == 63
        assert items[ids[1]]['progress_label'] == 'Processamento e envio ao Skybox'
        assert items[ids[4]]['queue_position'] == 1
        assert items[ids[5]]['queue_position'] == 2
        assert items[ids[2]]['error']
        assert response.headers['Cache-Control'] == 'private, no-store'
        assert b'secret' not in response.data and b'/private' not in response.data
        assert 'client_id' not in items[ids[0]]
        assert c.get(PAGE + '/data').json['items'] == data['items']
        assert queue.snapshot() == before
        assert {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in Path(app.instance_path).rglob('*') if p.is_file()} == files
        assert set(statements) == {'SELECT'}
    finally:
        event.remove(engine, 'before_cursor_execute', capture)
    # Errors from the worker are preserved, without exposing unrelated job fields.
    job.update(status='error', error='Falha de conexão com o Skybox.')
    job_file.write_text(json.dumps(job))
    result = client(app).get(PAGE + '/data').json
    assert next(item for item in result['items'] if item['id'] == ids[1])['error'] == job['error']


def test_stale_leases_are_only_labelled_never_renewed_expired_or_reordered(app, monkeypatch):
    queue, ids = seed(app)
    queue.processing(ids[0], 'b' * 32)
    now = time.time()
    last_activity = now - LEASE_SECONDS - 5
    monkeypatch.setattr(upload_monitor, 'time', SimpleNamespace(time=lambda: now))
    with app.app_context():
        routes._set_video_upload_session(ids[4], created_at=last_activity - 10, uploaded_bytes=40)
    with queue.connection() as conn:
        conn.execute('UPDATE tickets SET seen=? WHERE id IN (?,?,?)',
                     (last_activity, ids[0], ids[1], ids[4]))
    before = queue.snapshot()
    data = client(app).get(PAGE + '/data').json
    items = {item['id']: item for item in data['items']}
    assert all(items[sid]['status'] == 'inactive' for sid in (ids[0], ids[1], ids[4]))
    assert data['counts']['inactive'] == 3
    assert data['counts']['active'] == 4
    assert items[ids[4]]['queue_position'] is None
    assert items[ids[4]]['message'] == 'Aguardando o aparelho que iniciou o envio. As partes recebidas continuam salvas.'
    assert items[ids[4]]['duration_seconds'] == 10
    assert items[ids[4]]['received_bytes'] == 40
    assert items[ids[4]]['finished_at'] is None
    assert items[ids[0]]['message'] == 'Aguardando uma atualização do processamento no servidor.'
    assert items[ids[5]]['queue_position'] == 1
    assert queue.snapshot() == before


def test_fresh_signal_without_new_parts_does_not_look_like_receiving(app, monkeypatch):
    now = time.time()
    monkeypatch.setattr(upload_monitor, 'time', SimpleNamespace(time=lambda: now))
    queue, ids = seed(app)
    last_part = now - LEASE_SECONDS - 5
    with app.app_context():
        monkeypatch.setattr(routes, '_now_epoch', lambda: last_part)
        routes._set_video_upload_session(ids[0], uploaded_bytes=40)

    data = client(app).get(PAGE + '/data').json
    items = {item['id']: item for item in data['items']}
    assert items[ids[0]]['status'] == 'stalled'
    assert items[ids[0]]['queue_state'] == 'active'
    assert items[ids[0]]['last_part_at'] == last_part
    assert items[ids[0]]['last_activity'] > last_part
    assert items[ids[0]]['progress'] == 40
    assert items[ids[4]]['message'] == 'Aguardando o envio atual desta conta.'
    assert queue.get(ids[0])['state'] == 'active'

    with app.app_context():
        monkeypatch.setattr(routes, '_now_epoch', lambda: now)
        routes._set_video_upload_session(ids[0], uploaded_bytes=60)
    data = client(app).get(PAGE + '/data').json
    assert data['items'][0]['status'] == 'active'
    assert data['items'][0]['progress'] == 60


def test_queue_entry_time_and_duration_survive_completion_and_session_cleanup(app, monkeypatch):
    queue, ids = seed(app, 1)
    started_at = 1796810400
    clock = [started_at + 45]
    monkeypatch.setattr(upload_monitor, 'time', SimpleNamespace(time=lambda: clock[0]))
    monkeypatch.setattr(routes, '_now_epoch', lambda: clock[0])
    with app.app_context():
        routes._set_video_upload_session(ids[0], created_at=started_at)
    c = client(app)
    item = c.get(PAGE + '/data').json['items'][0]
    assert item['started_at'] == started_at
    assert item['start_label'] == 'Entrada na fila'
    assert item['duration_seconds'] == 45
    assert item['finished_at'] is None
    assert item['duration_scope'] == 'queue'
    clock[0] = started_at + 90
    assert c.get(PAGE + '/data').json['items'][0]['duration_seconds'] == 90
    with app.app_context():
        job_id = routes._create_video_upload_job(os_id=1, user_id=2, file_name='video.mp4',
            original_name='video.mp4', content_type='video/mp4', temp_path='/unused-test-path',
            total_bytes=100, source_session_id=ids[0], upload_started_at=started_at)
        clock[0] = started_at + 135
        routes._set_video_upload_job(job_id, status='success', progress=100)
    # Success metadata can arrive before the worker releases its admission slot.
    clock[0] = started_at + 600
    item = c.get(PAGE + '/data').json['items'][0]
    assert item['duration_seconds'] == 135
    assert item['finished_at'] == started_at + 135
    with app.app_context():
        routes._delete_video_upload_session(ids[0])
    queue.finish(ids[0])
    # A new application sees only the persisted job after source cleanup, as on a
    # subsequent request in another worker; never substitute the last heartbeat.
    clock[0] = started_at + 3600
    item = c.get(PAGE + '/data').json['items'][0]
    assert item['status'] == 'success'
    assert item['started_at'] == started_at
    assert item['start_label'] == 'Entrada na fila'
    assert item['last_activity'] > started_at
    assert item['duration_seconds'] == 135
    assert item['finished_at'] == started_at + 135


@pytest.mark.parametrize('state', ['success', 'error'])
def test_duration_for_finalized_ticket_without_job_is_fixed_at_last_record(app, state, monkeypatch):
    queue, ids = seed(app, 1)
    started_at = 1796810400
    with app.app_context():
        routes._set_video_upload_session(ids[0], created_at=started_at)
    with queue.connection() as conn:
        conn.execute('UPDATE tickets SET state=?, seen=? WHERE id=?', (state, started_at + 27, ids[0]))
    monkeypatch.setattr(upload_monitor, 'time', SimpleNamespace(time=lambda: started_at + 600))
    c = client(app)
    item = c.get(PAGE + '/data').json['items'][0]
    assert item['status'] == state
    assert item['duration_seconds'] == 27
    assert item['finished_at'] == started_at + 27
    monkeypatch.setattr(upload_monitor, 'time', SimpleNamespace(time=lambda: started_at + 3600))
    assert c.get(PAGE + '/data').json['items'][0]['duration_seconds'] == 27


@pytest.mark.parametrize('created_at, expected', [(1796810400, 1796810400), (None, None), ('invalid', None)])
def test_historical_processing_time_is_explicit_and_missing_time_is_not_invented(app, created_at, expected):
    queue, ids = seed(app, 1)
    job_id = 'c' * 32
    queue.processing(ids[0], job_id)
    job_dir = Path(app.instance_path) / 'video_upload_jobs'
    job_dir.mkdir()
    (job_dir / f'{job_id}.json').write_text(json.dumps(dict(status='success', progress=100, created_at=created_at)))
    with app.app_context():
        routes._delete_video_upload_session(ids[0])
    queue.finish(ids[0])
    item = client(app).get(PAGE + '/data').json['items'][0]
    assert item['started_at'] == expected
    assert item['start_label'] == ('Início do processamento' if expected else 'Horário não registrado')
    assert item['duration_scope'] == ('processing' if expected else None)
    assert (item['duration_seconds'] is None) == (expected is None)


def test_missing_or_broken_metadata_does_not_hide_queue_and_deleted_users_have_fallback(app):
    queue, ids = seed(app, 2)
    path = Path(app.instance_path) / 'video_upload_sessions'
    (path / ids[0] / 'session.json').write_text('{broken')
    (path / ids[1] / 'session.json').unlink()
    with queue.connection() as conn:
        conn.execute('UPDATE tickets SET user_id=999, os_id=999 WHERE id=?', (ids[1],))
    data = client(app).get(PAGE + '/data').json
    assert data['items'][0]['notice']
    assert data['items'][1]['sender_name'] == 'Usuário #999'
    assert data['items'][1]['progress'] is None
    assert data['items'][1]['os_id'] == 999


def test_history_is_bounded_but_all_pending_uploads_are_included(tmp_path):
    queue = UploadQueue(str(tmp_path))
    for n in range(105):
        queue.register(f'{n:032x}', 1, n, str(n))
        queue.finish(f'{n:032x}')
    pending = 'f' * 32
    queue.register(pending, 2, 999, 'pending')
    snapshot = queue.snapshot()
    assert len(snapshot) == 101
    assert snapshot[-1]['id'] == pending
    assert snapshot[0]['id'] == f'{5:032x}'


def test_snapshot_reads_committed_queue_while_worker_holds_a_write_transaction(tmp_path):
    queue = UploadQueue(str(tmp_path))
    sid = 'a' * 32
    queue.register(sid, 1, 1, sid)
    with queue.connection() as conn:
        conn.execute("UPDATE tickets SET state='active' WHERE id=?", (sid,))
        # Read-only observation sees the committed waiting state without blocking
        # on the worker's reserved write lock or promoting the ticket itself.
        assert queue.snapshot()[0]['state'] == 'waiting'
    assert queue.snapshot()[0]['state'] == 'active'


def test_unavailable_queue_reports_retryable_failure_without_leaking_internals(app, monkeypatch):
    def unavailable(*args, **kwargs):
        raise sqlite3.OperationalError('/private/video_admission.sqlite is locked')
    monkeypatch.setattr(UploadQueue, 'snapshot', unavailable)
    response = client(app).get(PAGE + '/data')
    assert response.status_code == 503
    assert 'automaticamente' in response.json['error']
    assert b'/private' not in response.data
    assert response.headers['Cache-Control'] == 'private, no-store'


@pytest.mark.parametrize('method', ['post', 'put', 'patch', 'delete'])
def test_monitor_has_no_mutation_endpoints(app, method):
    c = client(app)
    assert getattr(c, method)(PAGE).status_code == 405
    assert getattr(c, method)(PAGE + '/data').status_code == 405


def test_stop_requires_dev_post_and_csrf(app):
    from app.shared.csrf_security import CSRF_SESSION_KEY, register_csrf_security

    app.config.update(CSRF_PROTECTION_ENABLED=True, SECRET_KEY='isolated-monitor-csrf-test-only-secret')
    register_csrf_security(app)
    queue, (sid,) = seed(app, 1)
    url = f'{PAGE}/{sid}/interromper'
    before = queue.get(sid)
    assert app.test_client().post(url).status_code == 302
    dev = client(app)
    assert dev.get(url).status_code == 405
    assert dev.post(url).status_code == 403
    for uid in range(2, 8):
        other = client(app, uid)
        with other.session_transaction() as session:
            session[CSRF_SESSION_KEY] = 'isolated'
        assert other.post(url, headers={'X-CSRFToken': 'isolated'}).status_code == 403
    with dev.session_transaction() as session:
        session[CSRF_SESSION_KEY] = 'isolated'
    headers = {'X-CSRFToken': 'isolated'}
    for unknown in ('invalid', '0' * 32):
        assert dev.post(f'{PAGE}/{unknown}/interromper', headers=headers).status_code == 404
    assert queue.get(sid) == before
    assert dev.post(url, headers=headers).json['status'] == 'cancelled'


@pytest.mark.parametrize('index', [0, 4])
def test_stop_receiving_or_waiting_is_durable_and_scoped_to_one_ticket(app, monkeypatch, index):
    queue, ids = seed(app)
    sid = ids[index]
    pilot, dev = client(app, 2), client(app)
    stop = f'{PAGE}/{sid}/interromper'
    session = f'/api/video-upload-sessions/{sid}'
    if index == 0:
        assert pilot.put(f'{session}/chunks/0', data=b'x' * 100).status_code == 200
    others = [t for t in queue.snapshot() if t['id'] != sid]
    result = dev.post(stop)
    assert result.status_code == 200 and result.json['status'] == 'cancelled'
    stopped = queue.get(sid)
    assert stopped['state'] == 'cancelled'
    assert dev.post(stop).json == result.json
    assert [t for t in queue.snapshot() if t['id'] != sid] == others
    data = dev.get(PAGE + '/data').json
    assert data['counts']['cancelled'] == 1 and data['counts']['errors'] == 0
    item = next(i for i in data['items'] if i['id'] == sid)
    assert item['file_name'] == f'vídeo-{index + 1}.mp4'
    assert item['status'] == 'cancelled' and item['finished_at'] == stopped['seen']
    assert dev.get(f'{PAGE}/{sid}/retomar').status_code == 409
    with app.app_context():
        assert not Path(routes._video_upload_chunk_file_path(sid, 0)).exists()
        routes._delete_video_upload_session(sid)
    # A 404 for discarded temporary parts would cause browsers to restart automatically.
    monkeypatch.setattr(routes, '_build_upload_context', lambda oid: {})
    for response in (
        pilot.get(f'{session}/status'),
        pilot.post(f'/api/os/{index + 1}/upload-video-background/init', json={'client_upload_id': sid}),
    ):
        assert response.json['status'] == 'error' and response.json['code'] == 'video_upload_cancelled'
    for response in (pilot.put(f'{session}/chunks/0', data=b'x'), pilot.post(f'{session}/complete')):
        assert response.status_code == 409 and response.json['code'] == 'video_upload_cancelled'
    assert pilot.post(f'{session}/cancel').status_code == 200
    assert queue.get(sid) == stopped
    if index == 0:
        assert queue.poll(ids[4])['state'] == 'active'
    queue.register('f' * 32, 2, index + 1, 'new-attempt')


def processing_video(app, sid, payload=b'original'):
    with app.app_context():
        source = Path(routes._video_upload_jobs_dir()) / f'{sid}_video.mp4'
        source.write_bytes(payload)
        job_id = routes._create_video_upload_job(
            os_id=1, user_id=2, file_name='video.mp4', original_name='original.mp4',
            content_type='video/mp4', temp_path=str(source), total_bytes=len(payload),
            source_session_id=sid,
        )
    return job_id, source


def test_stale_processing_stop_releases_slot_and_prevents_recovery(app, monkeypatch):
    queue, ids = seed(app)
    sid = ids[0]
    job_id, source = processing_video(app, sid)
    with app.app_context():
        routes._set_video_upload_job(job_id, status='uploading', progress=94, remote_path='video/1.mp4')
    with queue.connection() as conn:
        conn.execute('UPDATE tickets SET seen=0 WHERE id=?', (sid,))
    dev = client(app)
    assert dev.get(PAGE + '/data').json['items'][0]['status'] == 'inactive'
    assert dev.post(f'{PAGE}/{sid}/interromper').json['status'] == 'cancelled'
    assert not source.exists()
    monkeypatch.setattr(routes, '_submit_video_upload_job', lambda *args: pytest.fail('Cancelled job resubmitted'))
    monkeypatch.setattr(routes, '_send_video_upload_job', lambda *args: pytest.fail('Cancelled job transferred'))
    routes._recover_video_upload_jobs(app)
    routes._run_video_upload_job(app, job_id, sid)
    assert queue.get(sid)['state'] == 'cancelled'
    assert queue.poll(ids[4])['state'] == 'active'
    pilot = client(app, 2)
    assert pilot.get(f'/api/video-upload-jobs/{job_id}').json['code'] == 'video_upload_cancelled'
    assert pilot.post(f'/api/video-upload-sessions/{sid}/complete').json['code'] == 'video_upload_cancelled'


def test_stop_while_busy_survives_lost_worker_and_concurrent_assembly(app):
    queue, ids = seed(app)
    sid = ids[0]
    dev = client(app)
    with queue.operation(sid):
        response = dev.post(f'{PAGE}/{sid}/interromper')
        assert response.status_code == 202 and response.json['status'] == 'cancelling'
        job_id, source = processing_video(app, sid)
        queue.finish(sid, 'error')
        routes._recover_video_upload_jobs(app)
        assert source.exists()
        assert dev.get(PAGE + '/data').json['items'][0]['status'] == 'cancelling'
        assert queue.poll(ids[4])['state'] == 'waiting'
    routes._recover_video_upload_jobs(app)
    assert queue.get(sid)['state'] == 'cancelled'
    assert not source.exists()
    assert queue.poll(ids[4])['state'] == 'active'
    with app.app_context():
        assert routes._get_video_upload_job(job_id)['code'] == 'video_upload_cancelled'


@pytest.mark.parametrize('during_stream', [True, False])
def test_stop_during_transfer_or_before_link_never_modifies_os(app, monkeypatch, during_stream):
    queue, (sid,) = seed(app, 1)
    job_id, _ = processing_video(app, sid)
    sent = []
    dev = client(app)

    def put(url, *, data, **kwargs):
        stream = iter(data)
        sent.append(next(stream))
        if not during_stream:
            sent.extend(stream)
        assert dev.post(f'{PAGE}/{sid}/interromper').status_code == 202
        if during_stream:
            sent.extend(stream)
        return SimpleNamespace(status_code=201)

    monkeypatch.setattr(routes, 'VIDEO_BACKGROUND_UPLOAD_CHUNK_SIZE_BYTES', 4)
    monkeypatch.setattr(routes, '_webdav_config', lambda: ('https://skybox.invalid', ('test', 'test')))
    monkeypatch.setattr(routes, '_webdav_url_for_remote_path', lambda path: f'https://skybox.invalid/{path}')
    monkeypatch.setattr(routes.requests, 'request', lambda *args, **kwargs: None)
    monkeypatch.setattr(routes.requests, 'put', put)
    monkeypatch.setattr(routes, '_link_video_upload_job', lambda *args: pytest.fail('Linked after stop'))
    routes._run_video_upload_job(app, job_id)
    assert b''.join(sent) == (b'orig' if during_stream else b'original')
    assert queue.get(sid)['state'] == 'cancelled'


def test_stop_cannot_override_final_commit_or_completed_work(app, monkeypatch):
    queue, (sid,) = seed(app, 1)
    job_id, source = processing_video(app, sid)
    url = f'{PAGE}/{sid}/interromper'
    dev = client(app)
    with queue.operation('link-' + sid, renew=False):
        assert dev.post(url).status_code == 409
    with app.app_context():
        routes._set_video_upload_job(job_id, status='uploading', progress=97, remote_path='video/1.mp4')
    monkeypatch.setattr(routes, '_video_job_is_linked', lambda job, marker: marker == 'skybox://video/1.mp4')
    assert dev.post(url).status_code == 409
    with app.app_context():
        routes._set_video_upload_job(job_id, status='success', progress=100)
    assert dev.post(url).status_code == 409
    assert source.exists()
    queue.finish(sid)
    assert dev.post(url).status_code == 409
    assert queue.get(sid)['state'] == 'success'


def test_history_includes_old_session_stopped_after_newer_completions(tmp_path):
    queue = UploadQueue(str(tmp_path))
    old = 'a' * 32
    queue.register(old, 1, 1, old)
    queue.register('b' * 32, 2, 2, 'new')
    queue.finish('b' * 32)
    queue.request_stop(old)
    assert [item['id'] for item in queue.snapshot(0)] == [old]
    queue.finish_stop(old)
    assert [item['id'] for item in queue.snapshot(1)] == [old]


def test_recovery_skips_damaged_stop_but_processes_other_jobs(app, monkeypatch):
    queue, ids = seed(app, 2)
    queue.processing(ids[0], 'a' * 32)
    queue.request_stop(ids[0])
    queue.processing(ids[1], 'b' * 32)
    jobs = Path(app.instance_path) / 'video_upload_jobs'
    jobs.mkdir()
    (jobs / ('a' * 32 + '.json')).write_text('{broken')
    submitted = []
    monkeypatch.setattr(routes, '_submit_video_upload_job', lambda app, jid, sid: submitted.append(sid))
    routes._recover_video_upload_jobs(app)
    assert submitted == [ids[1]]
    assert queue.get(ids[0])['state'] == 'cancelling'


def test_queue_read_error_during_transfer_retains_source_for_recovery(app, monkeypatch):
    queue, (sid,) = seed(app, 1)
    job_id, source = processing_video(app, sid)

    def locked(*args):
        raise sqlite3.OperationalError('database is locked')

    monkeypatch.setattr(UploadQueue, 'stop_requested', locked)
    with pytest.raises(sqlite3.OperationalError):
        routes._run_video_upload_job(app, job_id)
    assert queue.get(sid)['state'] == 'processing'
    assert source.read_bytes() == b'original'


def test_stop_while_reading_chunk_aborts_and_frees_only_this_session(app, monkeypatch):
    queue, ids = seed(app, 2)
    sid = ids[0]
    other = queue.get(ids[1])
    original = routes._save_video_chunk_request

    def stop_during_read(session_id, index):
        assert queue.request_stop(session_id) == 'cancelling'
        return original(session_id, index)

    monkeypatch.setattr(routes, '_save_video_chunk_request', stop_during_read)
    result = client(app, 2).put(f'/api/video-upload-sessions/{sid}/chunks/0', data=b'partial')
    assert result.status_code == 409 and result.json['code'] == 'video_upload_cancelled'
    assert queue.get(sid)['state'] == 'cancelled'
    assert queue.get(ids[1]) == other
    assert not list(Path(app.instance_path).rglob('*.part'))


def test_stop_during_conversion_kills_only_its_converter(app, monkeypatch):
    queue, (sid,) = seed(app, 1)
    job_id, source = processing_video(app, sid)
    with app.app_context():
        routes._set_video_upload_job(job_id, source_file_name='input.mov')
    calls = []

    class Converter:
        returncode = None

        def __init__(self, *args, **kwargs):
            assert kwargs['pass_fds']
        def __enter__(self):
            return self
        def __exit__(self, *args):
            assert self.returncode is not None
        def communicate(self, timeout=None):
            calls.append('communicate')
            if self.returncode is None:
                assert queue.request_stop(sid) == 'cancelling'
                raise routes.subprocess.TimeoutExpired('ffmpeg', timeout)
            return '', ''
        def poll(self):
            return self.returncode
        def kill(self):
            calls.append('kill')
            self.returncode = -9

    monkeypatch.setattr(routes, '_ffmpeg_path', lambda: 'mock-ffmpeg')
    monkeypatch.setattr(routes.subprocess, 'Popen', Converter)
    monkeypatch.setattr(routes.requests, 'put', lambda *a, **kw: pytest.fail('Transfer after stop'))
    routes._run_video_upload_job(app, job_id)
    assert calls == ['communicate', 'kill', 'communicate']
    assert not source.exists()
    assert queue.get(sid)['state'] == 'cancelled'
