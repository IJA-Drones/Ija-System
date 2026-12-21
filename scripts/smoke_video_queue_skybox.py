"""Technical smoke test: real video pipeline/WebDAV, no business database.

Run as a separate process in the deployed checkout. This does NOT exercise the
public Gunicorn HTTP ingress, browser persistence, pilot permissions, or OS
binding. It reuses the actual upload routes/queue/processing with only business
persistence replaced by memory, and confines remote writes to a unique test dir.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--confirm-isolated-skybox-test', action='store_true')
    parser.add_argument('--count', type=int, default=6, choices=range(5, 11))
    parser.add_argument('--size-mb', type=int, default=8, choices=range(1, 121))
    parser.add_argument('--queue-root', type=Path, required=True,
                        help='The deployed VIDEO_UPLOAD_TEMP_DIR, or its instance directory.')
    parser.add_argument('--report', type=Path, default=Path('/tmp/video-queue-smoke-report.json'))
    return parser.parse_args()


def generate_video(path, size_mb):
    ffmpeg = shutil.which('ffmpeg')
    if not ffmpeg:
        raise RuntimeError('ffmpeg não encontrado; nenhum upload foi iniciado.')
    subprocess.run([ffmpeg, '-hide_banner', '-loglevel', 'error', '-f', 'lavfi',
                    '-i', 'testsrc2=size=320x240:rate=24', '-t', '3', '-c:v', 'libx264',
                    '-threads', '1', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p',
                    '-movflags', '+faststart', '-y', str(path)], check=True, timeout=60)
    # A legal MP4 free atom produces the requested wire size without encoding
    # minutes of footage. This is a transport test, not realistic conversion load.
    remaining = size_mb * 1024 * 1024 - path.stat().st_size
    if remaining >= 8:
        with path.open('ab') as stream:
            stream.write(struct.pack('>I4s', remaining, b'free'))
            stream.truncate(size_mb * 1024 * 1024)


def run(args):
    if not args.confirm_isolated_skybox_test:
        raise RuntimeError('Use --confirm-isolated-skybox-test para autorizar os arquivos técnicos.')
    from flask import Blueprint, Flask
    from flask_login import LoginManager, UserMixin
    import requests
    from app.modules.piloto_os import routes

    # Do not call create_app(), load SQLAlchemy or connect to DATABASE_URL.
    app = Flask('video_queue_technical_smoke', instance_path=str(args.queue_root.resolve()))
    app.config.update(SECRET_KEY=uuid.uuid4().hex, TESTING=True,
                      VIDEO_UPLOAD_TEMP_DIR=str(args.queue_root.resolve()),
                      WEBDAV_TRANSFER_TIMEOUT_SECONDS=120)
    user_id = 900000000 + int(uuid.uuid4().hex[:6], 16)

    class TechnicalUser(UserMixin):
        tipo_usuario = 'piloto'

        def __init__(self, uid):
            self.id = int(uid)

    login = LoginManager(app)
    login.user_loader(TechnicalUser)
    orders = {}
    no_database = SimpleNamespace(info={}, get=lambda model, oid: SimpleNamespace(id=oid),
                                  flush=lambda: None, commit=lambda: None, rollback=lambda: None)
    routes.db = SimpleNamespace(session=no_database)
    routes._build_upload_context = lambda oid: {'solicitacao': SimpleNamespace(id=oid)}

    def memory_only_order(context, **_):
        oid = context['solicitacao'].id
        return orders.setdefault(oid, SimpleNamespace(video=None, quantidade_videos_registradas=0,
                                                       versao_edicao=1)), None

    routes._get_or_create_ordem_for_upload = memory_only_order
    run_id = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + uuid.uuid4().hex[:12]
    prefix = '_testes_tecnicos/fila_videos/' + run_id
    remote_paths = {}

    def test_destination(oid, name):
        destination = f'{prefix}/teste-{oid - user_id}.mp4'
        remote_paths[oid] = destination
        return destination

    routes.build_os_video_remote_path = test_destination
    bp = Blueprint('main', __name__)
    routes.register_routes(bp)
    app.register_blueprint(bp)
    with app.app_context():
        _, auth = routes._webdav_config()  # Fail before making files if misconfigured.
    # Bound peak disk needs for source + four sets of parts/assembled files.
    needed = (args.size_mb * 9 + 128) * 1024 * 1024
    free_before = shutil.disk_usage(args.queue_root.parent).free
    if free_before < needed:
        raise RuntimeError('Espaço temporário insuficiente para o teste; nenhum upload iniciado.')

    report = {'run_id':run_id, 'remote_test_directory':prefix, 'count':args.count,
              'size_mb':args.size_mb, 'business_database_used':False,
              'limitations':['No public HTTP ingress', 'No browser or T10 validation',
                             'No OS binding', 'Synthetic MP4; no conversion load'],
              'results':[], 'max_active_observed':0, 'queue_observed':False,
              'disk_free_before':free_before}
    sync = threading.Lock()
    started = time.monotonic()

    def client(n):
        # Each account can receive only one file at a time. Use independent
        # technical users to exercise the four global slots deterministically.
        c = app.test_client()
        with c.session_transaction() as session:
            session['_user_id'] = str(user_id + n)
            session['_fresh'] = True
        return c

    def checked(response):
        data = response.get_json(silent=True) or {}
        if response.status_code >= 400 or not data.get('success'):
            raise RuntimeError(f'HTTP {response.status_code}: {data.get("error") or data.get("code") or "resposta inválida"}')
        return data

    with tempfile.TemporaryDirectory(prefix='video-queue-smoke-source-') as temporary:
        source = Path(temporary)/'video-sintetico.mp4'
        generate_video(source, args.size_mb)
        size = source.stat().st_size
        with source.open('rb') as video:
            digest = hashlib.file_digest(video, 'sha256').hexdigest()
        chunk_size = 16 * 1024 * 1024
        sessions = []
        # Register first so there are waiters even on a fast server.
        for n in range(1, args.count+1):
            oid = user_id + n
            data = checked(client(n).post(f'/api/os/{oid}/upload-video-background/init', json={
                'file_name':f'teste-{n}.mp4', 'content_type':'video/mp4', 'total_bytes':size,
                'total_chunks':(size+chunk_size-1)//chunk_size, 'client_upload_id':uuid.uuid4().hex}))
            sessions.append((n, oid, data['session_id']))
            if data['status'] == 'waiting':
                report['queue_observed'] = True
                print(json.dumps({'test':n,'state':'waiting','position':data['queue_position']}, ensure_ascii=False), flush=True)

        def one_video(n, oid, sid):
            c = client(n)
            then = time.monotonic()
            deadline = then + 600
            complete_requested = False
            try:
                while time.monotonic() < deadline:
                    state = checked(c.get(f'/api/video-upload-sessions/{sid}/status'))
                    with app.app_context(), routes._upload_queue().connection() as conn:
                        active = conn.execute("SELECT COUNT(*) FROM tickets WHERE state IN ('active','processing','cancelling')").fetchone()[0]
                    with sync:
                        report['max_active_observed'] = max(report['max_active_observed'], active)
                    if active > 4:
                        raise RuntimeError('Mais de quatro vagas ativas.')
                    if state['status'] == 'error':
                        raise RuntimeError(state.get('error') or 'Falha no processamento.')
                    if state['status'] == 'success':
                        # Verify stored bytes, not just an accepted upload response.
                        remote_hash = hashlib.sha256()
                        with app.app_context():
                            url = routes._webdav_url_for_remote_path(remote_paths[oid])
                        with requests.get(url, auth=auth, stream=True, timeout=(30,120)) as download:
                            if download.status_code != 200:
                                raise RuntimeError(f'Verificação remota HTTP {download.status_code}')
                            for part in download.iter_content(1024*1024):
                                remote_hash.update(part)
                        if remote_hash.hexdigest() != digest:
                            raise RuntimeError('Checksum remoto diferente do arquivo original.')
                        result = {'test':n,'status':'success','bytes':size,'seconds':round(time.monotonic()-then,2),'sha256_verified':True}
                        print(json.dumps(result), flush=True)
                        return result
                    if state['status'] == 'waiting' or state.get('job_id'):
                        time.sleep(0.5)
                        continue
                    received = set(state.get('received_chunks', []))
                    with source.open('rb') as video:
                        for index in range((size+chunk_size-1)//chunk_size):
                            if index in received:
                                continue
                            video.seek(index*chunk_size)
                            checked(c.put(f'/api/video-upload-sessions/{sid}/chunks/{index}',
                                          data=video.read(chunk_size), content_type='video/mp4'))
                    checked(c.post(f'/api/video-upload-sessions/{sid}/complete'))
                    complete_requested = True
                raise RuntimeError('Tempo limite do teste.')
            except Exception as exc:
                # Only cancel a receiving/waiting ticket. Never abort a real worker.
                if not complete_requested:
                    c.post(f'/api/video-upload-sessions/{sid}/cancel')
                return {'test':n,'status':'error','error':str(exc),'seconds':round(time.monotonic()-then,2)}

        with ThreadPoolExecutor(max_workers=args.count) as executor:
            futures = [executor.submit(one_video, *entry) for entry in sessions]
            report['results'] = [future.result() for future in futures]
    report['seconds_total'] = round(time.monotonic()-started,2)
    report['disk_free_after'] = shutil.disk_usage(args.queue_root).free
    report['success'] = (report['queue_observed'] and report['max_active_observed'] <= 4
                         and all(item['status']=='success' for item in report['results']))
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print('REPORT=' + str(args.report), flush=True)
    print(json.dumps(report, ensure_ascii=False), flush=True)
    # Keep the uniquely named remote samples for inspection. Do not perform
    # permanent deletion in a technical test without a separate cleanup request.
    return 0 if report['success'] else 1


if __name__ == '__main__':
    raise SystemExit(run(arguments()))
