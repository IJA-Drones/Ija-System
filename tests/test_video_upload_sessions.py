import shutil
from datetime import date, time as daytime
from pathlib import Path
from types import SimpleNamespace

import pytest
from flask import Blueprint, Flask
from flask_login import LoginManager, UserMixin

from app.extensions import db
from app.modules.ortomosaicos.storage import register_storage
from app.modules.piloto_os import routes
from app.modules.piloto_os.upload_queue import UploadQueue
from app.models import Equipe, OrdemServico, Prefeitura, Solicitacao


class User(UserMixin):
    tipo_usuario = 'equipe_oceano'
    def __init__(self, uid):
        self.id = int(uid)


def make_app(path, storage=None):
    app=Flask(__name__,instance_path=str(path))
    app.config.update(TESTING=True,SECRET_KEY='upload-test-only',VIDEO_UPLOAD_TEMP_DIR=str(storage) if storage else '')
    register_storage(app)  # Same request class installed by the application factory.
    login=LoginManager(app);login.user_loader(User)
    bp=Blueprint('main',__name__);routes.register_routes(bp);app.register_blueprint(bp)
    return app


def client(app,uid=1):
    c=app.test_client()
    with c.session_transaction() as s:s['_user_id']=str(uid);s['_fresh']=True
    return c


def create_session(app):
    with app.app_context():
        return routes._create_video_upload_session(os_id=1,user_id=1,file_name='test.mp4',
            original_name='test.mp4',content_type='video/mp4',total_bytes=6,total_chunks=2)['id']


@pytest.mark.parametrize('stage',['chunk','complete'])
def test_lost_session_is_machine_readable_and_does_not_recreate_folders(tmp_path,stage):
    app=make_app(tmp_path/'instance');c=client(app);sid=create_session(app)
    shutil.rmtree(app.instance_path)
    if stage=='chunk':r=c.put(f'/api/video-upload-sessions/{sid}/chunks/0',data=b'abc')
    else:r=c.post(f'/api/video-upload-sessions/{sid}/complete')
    assert r.status_code==404
    assert r.json['code']=='video_upload_session_missing'
    assert not Path(app.instance_path).exists()


def test_new_application_can_continue_session_on_configured_persistent_storage(tmp_path,monkeypatch):
    storage=tmp_path/'persistent'
    first=make_app(tmp_path/'old-instance',storage);sid=create_session(first)
    assert client(first).put(f'/api/video-upload-sessions/{sid}/chunks/0',data=b'abc').status_code==200
    with UploadQueue(str(storage)).connection() as connection:
        connection.execute('UPDATE tickets SET seen=0 WHERE id=?', (sid,))
    second=make_app(tmp_path/'new-instance',storage);c=client(second)
    assert c.get(f'/api/video-upload-sessions/{sid}/status').json['received_chunks'] == [0]
    r=c.put(f'/api/video-upload-sessions/{sid}/chunks/1',data=b'def')
    assert r.status_code==200 and r.json['progress']==100
    assembled=[];submitted=[]
    def validate(path,name):assembled.append(Path(path).read_bytes())
    monkeypatch.setattr(routes,'_validate_uploaded_video_file',validate)
    monkeypatch.setattr(routes,'_create_video_upload_job',lambda **kwargs:'job-test')
    monkeypatch.setattr(routes,'_submit_video_upload_job',lambda *args:submitted.append(args))
    r=c.post(f'/api/video-upload-sessions/{sid}/complete')
    assert r.status_code==202 and r.json['job_id']=='job-test'
    assert assembled==[b'abcdef'] and len(submitted)==1


def test_session_still_requires_owner_and_valid_chunk(tmp_path):
    app=make_app(tmp_path/'instance');sid=create_session(app)
    other=client(app,2)
    assert other.put(f'/api/video-upload-sessions/{sid}/chunks/0',data=b'abc').status_code==403
    assert other.post(f'/api/video-upload-sessions/{sid}/complete').status_code==403
    owner=client(app)
    assert owner.put(f'/api/video-upload-sessions/{sid}/chunks/2',data=b'abc').status_code==400
    assert owner.post(f'/api/video-upload-sessions/{sid}/complete').status_code==400


def test_session_disappearing_during_chunk_does_not_report_success(tmp_path,monkeypatch):
    app=make_app(tmp_path/'instance');sid=create_session(app)
    monkeypatch.setattr(routes,'_set_video_upload_session',lambda *args,**kwargs:None)
    r=client(app).put(f'/api/video-upload-sessions/{sid}/chunks/0',data=b'abc')
    assert r.status_code==404 and r.json['code']=='video_upload_session_missing'


@pytest.mark.parametrize('interruption', ['before_worker', 'conversion', 'transfer', 'after_commit'])
def test_deploy_resumes_processing_without_browser_or_second_job(tmp_path, monkeypatch, interruption):
    class WorkerStopped(BaseException):
        pass

    storage = tmp_path / 'persistent'
    database_uri = f'sqlite:///{tmp_path / "business.sqlite"}'

    def start_app(name):
        app = make_app(tmp_path / name, storage)
        app.config['SQLALCHEMY_DATABASE_URI'] = database_uri
        db.init_app(app)
        return app

    first = start_app('before-deploy')
    converts = interruption == 'conversion'
    name = 'test.mov' if converts else 'test.mp4'
    with first.app_context():
        db.create_all()
        db.session.add(Prefeitura(id=1, nome='Município teste', slug='municipio-teste'))
        db.session.add(Equipe(id=1, nome_equipe='Equipe teste', prefeitura_id=1))
        db.session.add(Solicitacao(
            id=1, usuario_id=1, equipe_id=1, prefeitura_id=1, data_agendamento=date(2026, 12, 9),
            hora_agendamento=daytime(9), foco='Teste', cep='00000000',
            logradouro='Rua teste', bairro='Centro', cidade='Teste', uf='SP',
        ))
        db.session.commit()
        sid = routes._create_video_upload_session(
            os_id=1, user_id=1, file_name=name, original_name=name,
            content_type='video/quicktime' if converts else 'video/mp4', total_bytes=6, total_chunks=2,
        )['id']

    monkeypatch.setattr(routes, '_validate_uploaded_video_file', lambda *args: None)
    monkeypatch.setattr(routes, '_submit_video_upload_job', lambda *args: None)
    c = client(first)
    for index, payload in enumerate((b'abc', b'def')):
        assert c.put(f'/api/video-upload-sessions/{sid}/chunks/{index}', data=payload).status_code == 200
    completed = c.post(f'/api/video-upload-sessions/{sid}/complete')
    assert completed.status_code == 202
    job_id = completed.json['job_id']

    stopping = interruption != 'before_worker'
    transfers = []

    def convert(source, destination, lock_fd, ticket_id):
        assert ticket_id == sid
        if stopping:
            Path(destination).write_bytes(b'incomplete')
            raise WorkerStopped
        Path(destination).write_bytes(Path(source).read_bytes())

    def put(url, *, data, headers, **kwargs):
        transfers.append((url, b''.join(data), headers['Content-Type']))
        if stopping and interruption == 'transfer':
            raise WorkerStopped
        return SimpleNamespace(status_code=201)

    set_job = routes._set_video_upload_job

    def update_job(job, **values):
        if stopping and interruption == 'after_commit' and values.get('status') == 'success':
            raise WorkerStopped
        return set_job(job, **values)

    monkeypatch.setattr(routes, '_convert_video_to_mp4', convert)
    monkeypatch.setattr(routes, '_set_video_upload_job', update_job)
    monkeypatch.setattr(routes, '_webdav_config', lambda: ('https://skybox.invalid', ('test', 'test')))
    monkeypatch.setattr(routes, '_webdav_url_for_remote_path', lambda path: f'https://skybox.invalid/{path}')
    monkeypatch.setattr(routes.requests, 'request', lambda *args, **kwargs: None)
    monkeypatch.setattr(routes.requests, 'put', put)

    if stopping:
        with pytest.raises(WorkerStopped):
            routes._run_video_upload_job(first, job_id)
    stopping = False
    with first.app_context():
        job = routes._get_video_upload_job(job_id)
        assert Path(job['temp_path']).read_bytes() == b'abcdef'
        ordem = OrdemServico.query.filter_by(solicitacao_id=1).first()
        previous_version = ordem.versao_edicao if ordem else None

    second = start_app('after-deploy')
    queue = UploadQueue(str(storage))
    with queue.connection() as connection:
        connection.execute('UPDATE tickets SET seen=0 WHERE id=?', (sid,))
    assert queue.poll(sid)['state'] == 'processing'

    monkeypatch.setattr(routes, '_submit_video_upload_job', routes._run_video_upload_job)
    # A worker starting alongside the one already holding the session cannot replay it.
    with queue.operation(sid):
        routes._recover_video_upload_jobs(second)
        assert queue.get(sid)['state'] == 'processing'
    routes._recover_video_upload_jobs(second)
    routes._recover_video_upload_jobs(second)

    assert queue.get(sid)['state'] == 'success'
    assert len(transfers) == (2 if interruption == 'transfer' else 1)
    assert len(set(transfers)) == 1
    assert transfers[0][1:] == (b'abcdef', 'video/mp4')
    with second.app_context():
        ordem = OrdemServico.query.filter_by(solicitacao_id=1).one()
        job = routes._get_video_upload_job(job_id)
        assert ordem.video == routes.build_skybox_marker(job['remote_path'])
        if previous_version is not None:
            assert ordem.versao_edicao == previous_version
        assert not Path(job['temp_path']).exists()
        assert not Path(routes._video_job_conversion_path(job)).exists()

    status = client(second).get(f'/api/video-upload-sessions/{sid}/status').json
    assert (status['job_id'], status['status'], status['media_url']) == (job_id, 'success', '/os/1/video')
