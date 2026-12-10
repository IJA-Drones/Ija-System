"""Exercise the no-OS smoke runner against a local WebDAV server only."""
import importlib.util
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import threading
import time
from types import SimpleNamespace

import pytest

from app.modules.piloto_os import routes

spec = importlib.util.spec_from_file_location('video_queue_smoke', Path(__file__).parents[1]/'scripts/smoke_video_queue_skybox.py')
smoke = importlib.util.module_from_spec(spec)
spec.loader.exec_module(smoke)


def test_smoke_never_uses_business_database_and_confines_real_http_writes(tmp_path, monkeypatch):
    files = {}
    class WebDAV(BaseHTTPRequestHandler):
        def log_message(self, *_): pass
        def do_MKCOL(self):
            self.send_response(201); self.end_headers()
        def do_PUT(self):
            assert self.path.startswith('/_testes_tecnicos/fila_videos/')
            files[self.path] = self.rfile.read(int(self.headers['Content-Length']))
            time.sleep(0.03)
            self.send_response(201); self.end_headers()
        def do_GET(self):
            content = files.get(self.path)
            self.send_response(200 if content is not None else 404)
            self.end_headers()
            if content is not None: self.wfile.write(content)
    server = ThreadingHTTPServer(('127.0.0.1',0), WebDAV)
    thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
    for attr in ['db', '_build_upload_context', '_get_or_create_ordem_for_upload', 'build_os_video_remote_path', 'Solicitacao']:
        monkeypatch.setattr(routes, attr, getattr(routes, attr))  # Restore modifications made inside the isolated runner.
    monkeypatch.setenv('WEBDAV_URL', f'http://127.0.0.1:{server.server_port}')
    monkeypatch.setenv('WEBDAV_USER','local-test-only')
    monkeypatch.setenv('WEBDAV_PASS','local-test-only')
    monkeypatch.setattr(smoke, 'generate_video', lambda path,size: path.write_bytes(b'local technical fixture moov' + b'\0' * 1024))
    monkeypatch.setattr(routes,'_validate_uploaded_video_file',lambda *a:None)
    args=SimpleNamespace(confirm_isolated_skybox_test=True,count=6,size_mb=1,queue_root=tmp_path/'queue',report=tmp_path/'report.json')
    try:
        assert smoke.run(args) == 0
    finally:
        server.shutdown();server.server_close();thread.join()
    report=json.loads(args.report.read_text())
    assert report['business_database_used'] is False
    assert report['max_active_observed'] == 4
    assert report['queue_observed'] is True
    assert len(files) == 6
    assert len({row['test'] for row in report['results']}) == 6
    assert all(row['sha256_verified'] for row in report['results'])
    assert all(path.startswith('/'+report['remote_test_directory']+'/') for path in files)


def test_smoke_requires_explicit_remote_test_flag(tmp_path):
    with pytest.raises(RuntimeError,match='confirm-isolated'):
        smoke.run(SimpleNamespace(confirm_isolated_skybox_test=False))
