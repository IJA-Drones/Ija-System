from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import pyzipper
import pytest
from flask import Flask

from app.modules.backup import service


@pytest.fixture
def backup(tmp_path, monkeypatch):
    app = Flask(__name__)
    app.config.update(DATABASE_URL='postgresql://test:private%40%3A@localhost:5434/test?sslmode=require',
                      BACKUP_PASSWORD='senha-de-teste-aleatoria-123')
    monkeypatch.setattr(service, 'BACKUP_DIR', tmp_path)
    def dump(args, **kwargs):
        assert 'private' not in str(args)
        assert '--dbname=service=ija_backup' in args
        assert kwargs['env']['PGPASSWORD'] == 'private@:'
        config = Path(kwargs['env']['PGSERVICEFILE'])
        assert config.stat().st_mode & 0o777 == 0o600
        assert set(config.read_text().splitlines()) == {
            '[ija_backup]', 'user=test', 'host=localhost', 'port=5434', 'dbname=test', 'sslmode=require',
        }
        kwargs['stdout'].write(b'CREATE TABLE backup_test (id integer);\n')
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr(service.subprocess, 'run', dump)
    monkeypatch.setattr(service, 'upload_to_dropbox', lambda path: '/backups/' + path.name)
    monkeypatch.setattr(service, 'upload_to_skybox', lambda path: 'skybox://backups/' + path.name)
    with app.app_context():
        yield app


def test_encrypted_snapshot_and_durable_destinations(backup):
    path = service.run_postgres_backup()
    assert path.suffix == '.zip'
    with pyzipper.AESZipFile(str(path)) as archive:
        with pytest.raises(RuntimeError):
            archive.read('database.sql')
        archive.setpassword(b'incorreta')
        with pytest.raises(RuntimeError):
            archive.read('database.sql')
        archive.setpassword(backup.config['BACKUP_PASSWORD'].encode())
        assert b'CREATE TABLE' in archive.read('database.sql')
        assert archive.getinfo('database.sql').wz_aes_strength == 3
    state = service.get_backup_state()
    assert not state['running'] and not state['last_error'] and not state['warnings']
    assert {name: result['status'] for name, result in state['destinations'].items()} == {'Dropbox':'ok', 'Skybox':'ok'}
    assert backup.config['BACKUP_PASSWORD'] not in (service.BACKUP_DIR / '.state.json').read_text()
    assert not list(service.BACKUP_DIR.glob('*.part'))
    assert not list(service.BACKUP_DIR.glob('*.sql'))
    assert not list(service.BACKUP_DIR.glob('pg-dump-*'))
    assert len(state['sha256']) == 64


def test_failure_in_first_destination_still_sends_second(backup, monkeypatch):
    def fail(path):
        raise RuntimeError('sensitive-provider-detail')
    monkeypatch.setattr(service, 'upload_to_dropbox', fail)
    path = service.run_postgres_backup()
    state = service.get_backup_state()
    assert path.exists()
    assert state['destinations']['Skybox']['status'] == 'ok'
    assert state['destinations']['Dropbox']['status'] == 'error'
    assert state['warnings'] and 'sensitive-provider-detail' not in str(state)


@pytest.mark.parametrize('password', ['', 'curta'])
def test_missing_password_prevents_dump_and_uploads(backup, monkeypatch, password):
    backup.config['BACKUP_PASSWORD'] = password
    monkeypatch.delenv('BACKUP_PASSWORD', raising=False)
    monkeypatch.setattr(service.subprocess, 'run', lambda *a, **k: pytest.fail('must not dump without password'))
    with pytest.raises(RuntimeError, match='BACKUP_PASSWORD'):
        service.run_postgres_backup()
    assert service.get_backup_state()['last_error']
    assert not list(service.BACKUP_DIR.glob('*.zip'))


def test_failed_dump_leaves_no_archive(backup, monkeypatch):
    def failed_dump(*args, **kwargs):
        return SimpleNamespace(returncode=1, stderr=b'FATAL: password authentication failed for user secret-value')

    monkeypatch.setattr(service.subprocess, 'run', failed_dump)
    with pytest.raises(RuntimeError, match='rejeitou a autenticação'):
        service.run_postgres_backup()
    assert not list(service.BACKUP_DIR.glob('*.zip'))
    state = service.get_backup_state()
    assert not state['running']
    assert 'secret-value' not in state['last_error']
    with service._lock():
        pass


def test_lock_can_be_handed_to_background_thread(backup):
    lock = service._lock()
    lock.acquire()
    assert service.trigger_backup_async() is False
    def release():
        lock.release()
    with ThreadPoolExecutor() as pool:
        pool.submit(release).result()
    with service._lock():
        pass


def test_interrupted_status_is_not_reported_as_running(backup):
    service._write_json(service.BACKUP_DIR / '.state.json', service._initial_state())
    state = service.get_backup_state()
    assert not state['running'] and 'interrompido' in state['last_error']


def test_list_keeps_local_even_when_dropbox_is_empty_and_paginates(backup, monkeypatch):
    path = service.run_postgres_backup()
    calls = []
    class Client:
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def files_list_folder(self, path):
            return SimpleNamespace(entries=[], has_more=True, cursor='next')
        def files_list_folder_continue(self, cursor):
            calls.append(cursor)
            return SimpleNamespace(entries=[], has_more=False)
    monkeypatch.setattr(service, '_dropbox_client', Client)
    entries = service.list_backups()
    assert entries[0]['name'] == path.name
    assert len(entries[0]['copies']) == 3
    assert calls == ['next']


def test_skybox_upload_is_standalone_and_checks_size(backup, monkeypatch):
    path = service.BACKUP_DIR / 'test.zip'
    path.write_bytes(b'encrypted')
    def upload(storage, remote, **kwargs):
        assert kwargs['recoverable'] is False
        assert storage.stream.read() == b'encrypted'
        return 'skybox://' + remote
    class Response:
        status_code = 200
        headers = {'Content-Length': str(path.stat().st_size)}
        def __enter__(self): return self
        def __exit__(self, *args): pass
    monkeypatch.setattr(service.skybox, 'upload_file_to_skybox', upload)
    monkeypatch.setattr(service.skybox, '_request', lambda *a, **k: Response())
    # Fixture replaces public upload functions, so call saved implementation below.
    assert ORIGINAL_SKYBOX(path).endswith('test.zip')
    Response.headers = {'Content-Length': '1'}
    with pytest.raises(RuntimeError, match='tamanho'):
        ORIGINAL_SKYBOX(path)


ORIGINAL_SKYBOX = service.upload_to_skybox


def test_dropbox_large_upload_finishes_session_and_preserves_local(backup, monkeypatch):
    path = service.BACKUP_DIR / 'large.zip'
    path.write_bytes(b'0123456789')
    monkeypatch.setattr(service, 'DROPBOX_UPLOAD_CHUNK_SIZE', 3)
    chunks = []
    class Client:
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def files_upload_session_start(self, chunk):
            chunks.append(chunk)
            return SimpleNamespace(session_id='session')
        def files_upload_session_append_v2(self, chunk, cursor):
            assert cursor.offset == sum(map(len, chunks))
            chunks.append(chunk)
        def files_upload_session_finish(self, chunk, cursor, commit):
            assert cursor.offset == sum(map(len, chunks))
            chunks.append(chunk)
            return SimpleNamespace(size=10, path_display='/backups/large.zip')
    monkeypatch.setattr(service, '_dropbox_client', Client)
    assert ORIGINAL_DROPBOX(path) == '/backups/large.zip'
    assert b''.join(chunks) == path.read_bytes()


ORIGINAL_DROPBOX = service.upload_to_dropbox


def test_manual_backup_requires_post_and_retains_access_guard(backup, monkeypatch):
    from flask import Blueprint
    from flask_login import LoginManager
    from app.modules.backup import routes
    bp = Blueprint('main', __name__)
    monkeypatch.setattr(routes, 'start_daily_backup_scheduler', lambda: None)
    monkeypatch.setattr(routes, 'is_admin_global_user', lambda user: True)
    monkeypatch.setattr(routes, 'is_dev_user', lambda user: True)
    monkeypatch.setattr(routes, 'route_access', lambda *args: True)
    monkeypatch.setattr(routes, 'render_template', lambda *args, **kwargs: 'backup page')
    calls = []
    monkeypatch.setattr(routes, 'trigger_backup_async', lambda: calls.append('started'))
    backup.config['LOGIN_DISABLED'] = True
    LoginManager(backup)
    routes.register_routes(bp)
    backup.register_blueprint(bp)
    client = backup.test_client()
    assert client.get('/backup').status_code == 302
    assert calls == []
    assert client.post('/backup').status_code == 200
    assert calls == ['started']
    monkeypatch.setattr(routes, 'is_admin_global_user', lambda user: False)
    assert client.post('/backup').status_code == 403
    assert client.get('/backup/status').status_code == 403
    assert client.get('/backups').status_code == 403
    assert calls == ['started']
