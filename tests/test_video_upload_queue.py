"""Global admission, browser retries and long-running work must not exceed four."""
import multiprocessing
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.modules.piloto_os import routes
from app.modules.piloto_os.upload_queue import UploadQueue, QUEUE_MESSAGE, LEASE_SECONDS
from test_video_upload_sessions import make_app, client


def poll_in_process(args):
    root, sid = args
    return UploadQueue(root).poll(sid)['state']


def register(queue, n, user=1):
    sid = f'{n:032x}'
    queue.register(sid, user, n, sid)
    return sid


def test_four_slots_shared_by_separate_processes_and_fifo_positions(tmp_path):
    queue = UploadQueue(str(tmp_path))
    ids = [register(queue, n, user=n) for n in range(1, 11)]
    with multiprocessing.get_context('spawn').Pool(4) as pool:
        pool.map(poll_in_process, [(str(tmp_path), sid) for sid in ids])
    assert sum(queue.get(sid)['state'] == 'active' for sid in ids) == 4
    assert queue.poll(ids[4])['position'] == 1
    assert queue.poll(ids[5])['position'] == 2
    assert QUEUE_MESSAGE.format(position=2) == ('Seu vídeo está na posição 2 da fila. O envio começará automaticamente quando houver uma vaga. '
        'Você pode continuar usando o Sistema. Mantenha o Sistema aberto.')
    queue.finish(ids[0])
    # Even polling the last arrival first admits the oldest ready waiter.
    assert queue.poll(ids[9])['position'] == 5
    assert queue.get(ids[4])['state'] == 'active'


def test_stale_receivers_and_disconnected_waiters_do_not_hold_slots(tmp_path):
    queue = UploadQueue(str(tmp_path))
    ids = [register(queue, n, user=n) for n in range(1, 7)]
    queue.poll(ids[0])
    with queue.connection() as conn:
        conn.execute('UPDATE tickets SET seen=? WHERE id IN (?,?)',
                     (time.time() - LEASE_SECONDS - 1, ids[0], ids[4]))
    assert queue.poll(ids[5])['state'] == 'active'
    assert queue.get(ids[0])['state'] == 'waiting'
    assert queue.get(ids[4])['state'] == 'waiting'


def test_processing_keeps_slot_and_blocks_replacement_until_recovery_finishes(tmp_path):
    queue = UploadQueue(str(tmp_path))
    ids = [register(queue, n, user=n) for n in range(1, 6)]
    queue.poll(ids[0]); queue.processing(ids[0], 'job')
    assert queue.poll(ids[4])['state'] == 'waiting'
    with queue.connection() as conn:
        conn.execute('UPDATE tickets SET seen=? WHERE id=?', (time.time()-LEASE_SECONDS-1, ids[0]))
    assert queue.poll(ids[4])['state'] == 'waiting'
    assert queue.get(ids[0])['state'] == 'processing'
    with pytest.raises(ValueError, match='pendente'):
        queue.register('b' * 32, 2, 1, 'b' * 32)
    queue.finish(ids[0], 'error')
    assert queue.poll(ids[4])['state'] == 'active'


def test_same_os_cannot_have_two_pending_videos(tmp_path):
    queue = UploadQueue(str(tmp_path))
    register(queue, 1)
    with pytest.raises(ValueError, match='pendente'):
        queue.register('b'*32, 2, 1, 'b'*32)


@pytest.fixture
def queued_app(tmp_path, monkeypatch):
    app = make_app(tmp_path/'instance')
    monkeypatch.setattr(routes, '_build_upload_context', lambda oid: {})
    monkeypatch.setattr(routes, '_get_or_create_ordem_for_upload', lambda *a, **k: (None, None))
    monkeypatch.setattr(routes, 'db', SimpleNamespace(session=SimpleNamespace(commit=lambda:None, rollback=lambda:None)))
    return app


def init(c, oid, cid=None):
    return c.post(f'/api/os/{oid}/upload-video-background/init', json=dict(file_name='test.mp4',
        content_type='video/mp4', total_bytes=6, total_chunks=2, client_upload_id=cid or f'{oid:032x}'))


def test_fifth_cannot_send_parts_until_slot_is_free_and_other_user_cannot_poll(queued_app):
    clients = [client(queued_app, n) for n in range(1, 7)]
    ids = [init(c, n).json['session_id'] for n, c in enumerate(clients, 1)]
    fifth = clients[4].get(f'/api/video-upload-sessions/{ids[4]}/status')
    assert fifth.json['queue_position'] == 1
    assert clients[5].get(f'/api/video-upload-sessions/{ids[5]}/status').json['queue_position'] == 2
    refused = clients[4].put(f'/api/video-upload-sessions/{ids[4]}/chunks/0', data=b'abc')
    assert refused.status_code == 409 and refused.json['code'] == 'video_upload_queued'
    with queued_app.app_context():
        assert not Path(routes._video_upload_chunk_file_path(ids[4], 0)).exists()
    outsider = client(queued_app, 2)
    for method, suffix in [('get','status'), ('post','cancel'), ('post','complete'), ('put','chunks/0')]:
        assert getattr(outsider, method)(f'/api/video-upload-sessions/{ids[0]}/{suffix}').status_code == 403
    assert clients[0].post(f'/api/video-upload-sessions/{ids[0]}/cancel').status_code == 200
    assert clients[4].get(f'/api/video-upload-sessions/{ids[4]}/status').json['status'] == 'active'
    assert clients[4].put(f'/api/video-upload-sessions/{ids[4]}/chunks/0', data=b'abc').status_code == 200


def test_receiving_slots_are_shared_across_accounts_and_processing_can_overlap(queued_app):
    sender = client(queued_app, 1)
    first, second, third, fourth = [init(sender, n).json for n in range(1, 5)]
    assert first['status'] == 'active'
    assert [second['status'], third['status'], fourth['status']] == ['waiting'] * 3
    assert 'envio atual desta conta' in second['message']
    assert sender.put(f"/api/video-upload-sessions/{second['session_id']}/chunks/0", data=b'abc').status_code == 409

    another_account = client(queued_app, 2)
    fifth = init(another_account, 5).json
    assert fifth['status'] == 'active'

    UploadQueue(queued_app.instance_path).processing(first['session_id'], 'a' * 32)
    assert sender.get(f"/api/video-upload-sessions/{second['session_id']}/status").json['status'] == 'active'
    assert sender.get(f"/api/video-upload-sessions/{third['session_id']}/status").json['status'] == 'waiting'


def test_navigation_recovers_parts_and_complete_retry_does_not_create_second_job(queued_app, monkeypatch):
    c = client(queued_app)
    first = init(c, 1)
    sid = first.json['session_id']
    with queued_app.app_context():
        started_at = routes._get_video_upload_session(sid)['created_at']
    assert init(c, 1).json['session_id'] == sid  # An init response lost on navigation.
    assert c.put(f'/api/video-upload-sessions/{sid}/chunks/0', data=b'abc').status_code == 200
    other_page = client(queued_app)
    snapshot = other_page.get(f'/api/video-upload-sessions/{sid}/status')
    assert snapshot.headers['Cache-Control'] == 'no-store'
    assert snapshot.json['received_chunks'] == [0]
    assert other_page.put(f'/api/video-upload-sessions/{sid}/chunks/1', data=b'def').status_code == 200
    submitted = []
    monkeypatch.setattr(routes, '_validate_uploaded_video_file', lambda *a: None)
    monkeypatch.setattr(routes, '_submit_video_upload_job', lambda *args: submitted.append(args))
    done = other_page.post(f'/api/video-upload-sessions/{sid}/complete')
    assert done.status_code == 202
    again = other_page.post(f'/api/video-upload-sessions/{sid}/complete')
    assert again.json['job_id'] == done.json['job_id']
    assert len(submitted) == 1
    assert other_page.post(f'/api/video-upload-sessions/{sid}/cancel').status_code == 409
    # OS fallback must never label a replacement upload successful because an old video exists.
    with queued_app.app_context():
        job = routes._get_video_upload_job(done.json['job_id'])
        assert job['upload_started_at'] == started_at
        Path(routes._video_upload_job_meta_path(job['id'])).unlink()
    assert other_page.get(f'/api/video-upload-sessions/{sid}/status').json['status'] == 'error'


def test_navigation_waits_for_an_inflight_part_before_sending_next(queued_app):
    c = client(queued_app)
    sid = init(c, 1).json['session_id']
    queue = UploadQueue(queued_app.instance_path)
    base = f'/api/video-upload-sessions/{sid}'
    assert c.put(base + '/chunks/0', data=b'abc').status_code == 200
    with queue.operation(sid):
        status = c.get(base + '/status')
        assert status.json['operation_in_progress'] is True
        assert status.json['received_chunks'] == [0]
        assert c.put(base + '/chunks/1', data=b'def').json['code'] == 'video_upload_busy'
        assert client(queued_app, 2).get(base + '/status').status_code == 403
    assert not c.get(base + '/status').json.get('operation_in_progress')
    assert c.put(base + '/chunks/1', data=b'def').status_code == 200


def test_status_checks_for_a_ticket_lost_while_loading_the_manifest(queued_app, monkeypatch):
    c = client(queued_app)
    sid = init(c, 1).json['session_id']
    monkeypatch.setattr(UploadQueue, 'poll', lambda *args, **kwargs: None)
    response = c.get(f'/api/video-upload-sessions/{sid}/status')
    assert response.status_code == 404 and response.json['code'] == 'video_upload_session_missing'


def test_missing_session_on_chunk_releases_ticket_for_a_confirmed_restart(queued_app):
    c = client(queued_app)
    sid = init(c, 1).json['session_id']
    queue = UploadQueue(queued_app.instance_path)
    with queued_app.app_context():
        routes._delete_video_upload_session(sid)
    url = f'/api/video-upload-sessions/{sid}/chunks/0'
    assert client(queued_app, 2).put(url, data=b'abc').status_code == 403
    assert queue.get(sid)['state'] == 'active'
    response = c.put(url, data=b'abc')
    assert response.status_code == 404 and response.json['code'] == 'video_upload_session_missing'
    assert queue.get(sid)['state'] == 'error'
    assert init(c, 1, 'b' * 32).status_code == 201


def test_late_chunk_after_assembly_reuses_the_job_without_restarting(queued_app):
    c = client(queued_app)
    sid = init(c, 1).json['session_id']
    queue = UploadQueue(queued_app.instance_path)
    queue.processing(sid, 'a' * 32)
    with queued_app.app_context():
        routes._delete_video_upload_session(sid)
    base = f'/api/video-upload-sessions/{sid}'
    assert client(queued_app, 2).put(base + '/chunks/0', data=b'abc').status_code == 403
    late = c.put(base + '/chunks/0', data=b'abc')
    assert late.status_code == 409 and late.json['code'] == 'video_upload_processing'
    again = c.post(base + '/complete')
    assert again.status_code == 202 and again.json['job_id'] == 'a' * 32
    assert queue.get(sid)['state'] == 'processing'


def test_wrong_assembled_size_is_not_submitted(queued_app, monkeypatch):
    c = client(queued_app); sid = init(c, 1).json['session_id']
    c.put(f'/api/video-upload-sessions/{sid}/chunks/0', data=b'ab')
    c.put(f'/api/video-upload-sessions/{sid}/chunks/1', data=b'cd')
    assert c.post(f'/api/video-upload-sessions/{sid}/complete').status_code == 400


def test_long_operation_is_locked_across_instances(tmp_path):
    queue = UploadQueue(str(tmp_path)); sid = register(queue, 1); queue.poll(sid)
    other = UploadQueue(str(tmp_path))
    with queue.operation(sid):
        with pytest.raises(RuntimeError, match='video_upload_busy'):
            with other.operation(sid):
                pytest.fail('A second writer must not enter')
