"""Fluxos HTTP da central interna com usuários fictícios e banco descartável."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from datetime import date
from io import BytesIO
import json
from pathlib import Path
from threading import Barrier
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

from PIL import Image
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from pypdf import PdfWriter
import pytest
from sqlalchemy import create_engine

from app import create_app
from app.extensions import db
from app.models import AuditoriaUsuario, FeedbackTopico, Notificacao, Usuario, UsuarioPresenca
from app.modules.suporte_interno import azul, routes, service
from app.modules.suporte_interno.models import (
    ChamadoInterno, ChamadoInternoEvento, ChamadoInternoImagem, ChamadoInternoRelatorio, SprintEquipe, TarefaEquipe,
)
from app.shared import skybox
from config import Config


BASE = "/suporte-interno"
TOKEN = "token-do-formulario-de-teste"


@pytest.fixture
def app(monkeypatch, tmp_path):
    for name, value in {
        "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / 'suporte.sqlite'}",
        "SECRET_KEY": "chave-apenas-para-testes-locais-da-central",
        "DEBUG": True, "TESTING": True, "CSRF_PROTECTION_ENABLED": True,
        "CENTRAL_TI_ENABLED": True, "CENTRAL_TI_ENFORCE_PERMISSIONS": True,
        "SECURITY_CONTROLS_ENABLED": False, "CSS_BUNDLE_AUTO_BUILD": False,
        "AUDIT_SKYBOX_ENABLED": False, "AUDIT_SYSLOG_ENABLED": False,
    }.items():
        monkeypatch.setattr(Config, name, value, raising=False)
    monkeypatch.setattr("app.modules.backup.routes.start_daily_backup_scheduler", lambda *_: None)
    application = create_app()
    with application.app_context():
        db.create_all()
        for user_id, name, role, member in [
            (1, "Ana Costa", "operario", True), (2, "Bia Lima", "admin", True),
            (3, "Davi Silva", "dev", True), (4, "Dev externo", "dev", False),
            (5, "Ester Santos", "dev", True),
        ]:
            db.session.add(Usuario(id=user_id, nome_uvis=name, login=f"teste-{user_id}",
                                   senha_hash="unused", tipo_usuario=role, trabalha_oceano_azul=member))
        db.session.commit()
    yield application
    with application.app_context():
        db.engine.dispose()


def logged_in(app, user_id):
    client = app.test_client()
    with client.session_transaction() as session:
        session.update(_user_id=str(user_id), _fresh=True, _ija_csrf=TOKEN)
    return client


def open_ticket(client, title, category="erro", **fields):
    form = {"titulo": title, "categoria": category, "descricao": "Descrição do caso de teste.",
            "tela": "Relatórios", "_csrf_token": TOKEN}
    if category == "erro":
        form["impacto"] = "bloqueia"
    return client.post(BASE + "/novo", data={**form, **fields})


def triage(app, dev, path, **changes):
    with app.app_context():
        ticket = db.session.get(ChamadoInterno, int(path.rsplit("/", 1)[1]))
        form = {"versao": ticket.versao, "status": ticket.status, "categoria": ticket.categoria,
                "prioridade": ticket.prioridade, "estimativa_dias": ticket.estimativa_dias or "",
                "responsavel_id": 3, "_csrf_token": TOKEN}
    return dev.post(path + "/triagem", data={**form, **changes})


def message(client, path, body, visibility="publica"):
    return client.post(path + "/mensagens",
                       data={"corpo": body, "visibilidade": visibility, "_csrf_token": TOKEN})


def image_upload():
    file = BytesIO()
    Image.new("RGB", (16, 16), color="blue").save(file, format="PNG")
    file.seek(0)
    return file, "evidencia.png"


@pytest.fixture
def dev_intern(app):
    dev = logged_in(app, 3)
    form = {'nome': 'Iara Reis', 'login': 'iara-reis', 'tipo_usuario': 'estagiario_dev',
            'senha': 'Cadastro!Teste-2026', 'senha2': 'Cadastro!Teste-2026', '_csrf_token': TOKEN}
    assert dev.post('/admin/usuarios/novo', data=form).status_code == 302
    with app.app_context():
        user = Usuario.query.filter_by(login=form['login']).one()
        assert (user.tipo_usuario, user.estagiario_dev, user.tipo_perfil) == ('dev', True, 'estagiario_dev')
        assert user.trabalha_oceano_azul
        user_id = user.id
    intern = app.test_client()
    with intern.session_transaction() as session:
        session['_ija_csrf'] = TOKEN
    login = intern.post('/login', data={'login': form['login'], 'senha': form['senha'], '_csrf_token': TOKEN})
    assert login.status_code == 302 and urlsplit(login.location).path == '/dev'
    with intern.session_transaction() as session:
        token = session['_ija_csrf']
    return intern, user_id, token, form


def test_estagiario_dev_cadastro_gestao_e_permissoes(app, dev_intern):
    from app.modules.auditoria.recorder import actor_snapshot
    from app.modules.gestao_ti.service import save_configurations
    from app.modules.gestao_ti.user_permissions import search_users

    intern, user_id, token, form = dev_intern
    admin, dev = logged_in(app, 2), logged_in(app, 3)
    users = '/admin/usuarios'
    edit = f'{users}/{user_id}/editar'
    assert 'value="estagiario_dev"' in dev.get(users + '/novo').text
    listed = dev.get(users + '?tipo=estagiario_dev').text
    assert form['login'] in listed and 'teste-5' not in listed
    assert '>Estagiário Dev</span>' in listed
    assert 'title="Estagiário de Desenvolvimento de Hardware e Software"' in listed
    assert form['login'] not in dev.get(users + '?tipo=dev').text
    assert 'value="estagiario_dev" selected' in dev.get(edit).text
    update = {'nome_uvis': 'Iara Reis Silva', 'login': form['login'],
              'tipo_usuario': 'estagiario_dev', '_csrf_token': TOKEN}
    assert dev.post(edit, data=update).status_code == 302
    assert intern.post(edit, data={**update, 'tipo_usuario': 'dev', '_csrf_token': token}).status_code == 302
    assert admin.get(edit).status_code == 403
    assert admin.post(edit, data=update).status_code == 403
    assert admin.post(users + '/1/editar', data={**update, 'login': 'teste-1'}).status_code == 403
    denied = admin.post(users + '/novo', data={**form, 'login': 'outra-conta'})
    assert denied.status_code in (200, 403)
    assert intern.get('/dev').status_code == 200
    assert intern.get('/central-ti?modo=perfis').status_code == 200
    app.config['CENTRAL_TI_USER_PERMISSIONS_ENABLED'] = True
    with app.app_context():
        assert Usuario.query.filter_by(login='outra-conta').first() is None
        user = db.session.get(Usuario, user_id)
        assert user.nome_uvis == update['nome_uvis'] and user.tipo_perfil == 'estagiario_dev'
        assert user.trabalha_oceano_azul
        assert actor_snapshot(user)['tipo_usuario'] == 'estagiario_dev'
        directory = search_users(db.session.get(Usuario, 3), profile='estagiario_dev')
        assert [(row['id'], row['role_label']) for row in directory['users']] == [(user_id, 'Estagiário Dev')]
        save_configurations(db.session.get(Usuario, 3), {'profiles': [
            {'id': 'dev', 'version': 0, 'areas': [], 'permissions': []},
        ]})
    assert intern.get('/dev').status_code == dev.get('/dev').status_code == 403


def test_quadro_acesso_por_perfil_sem_concessao_manual(app, dev_intern):
    intern, intern_id, intern_token, _ = dev_intern
    with app.app_context():
        director = Usuario(nome_uvis='Rui Melo', login='diretor', senha_hash='unused',
                           tipo_usuario='diretor', trabalha_oceano_azul=True)
        external = Usuario(nome_uvis='Lia Melo', login='estagio-externo', senha_hash='unused',
                           tipo_usuario='dev', estagiario_dev=True, trabalha_oceano_azul=False)
        db.session.add_all([director, external])
        db.session.commit()
        director_id, external_id = director.id, external.id
    dev = logged_in(app, 3)
    create, edit = '/admin/usuarios/novo', '/admin/usuarios/1/editar'
    new_user = {'nome': 'Clara Maia', 'login': 'clara-maia', 'tipo_usuario': 'operario',
                'trabalha_oceano_azul': '1', 'senha': 'Cadastro!Teste-2026', 'senha2': 'Cadastro!Teste-2026'}
    update = {'nome_uvis': 'Ana Costa Silva', 'login': 'teste-1', 'tipo_usuario': 'operario',
              'trabalha_oceano_azul': '1'}
    editors = [dev, intern, logged_in(app, 2), logged_in(app, 4), logged_in(app, director_id)]
    for path, data in ((create, new_user), (edit, update)):
        for actor in editors:
            page = actor.get(path)
            assert page.status_code == 200
            assert 'Acesso ao Quadro da equipe' not in page.text and 'participa_quadro_equipe' not in page.text
        for profile in ('estagiario_dev', 'dev'):
            assert intern.post(path, data={**data, 'tipo_usuario': profile, '_csrf_token': intern_token}).status_code == 403
        legacy = {**data, 'participa_quadro_equipe': '1', '_csrf_token': TOKEN}
        assert dev.post(path, data=legacy).status_code == 302
    with app.app_context():
        created = Usuario.query.filter_by(login=new_user['login']).one()
        edited = db.session.get(Usuario, 1)
        assert edited.nome_uvis == update['nome_uvis']
        for user in (created, edited):
            assert user.trabalha_oceano_azul and user.tipo_perfil == 'operario'
            assert not service.is_dev(user)
        assert {row.id for row in service.eligible_devs()} == {3, 5, intern_id}

    board = BASE + '/quadro'
    assert dev.get(board).status_code == intern.get(board).status_code == 200
    task_form = {'titulo': 'Conferir planilha', 'descricao': 'Checar os valores.',
                 'prioridade': 'medium', '_csrf_token': TOKEN}
    response = dev.post(board + '/tarefas/nova', data=task_form)
    assert response.status_code == 303
    task = response.location
    for user_id in (1, 2, 4, director_id, external_id):
        assert logged_in(app, user_id).get(board).status_code == 403
        assert dev.post(board + '/tarefas/nova', data={**task_form, 'responsavel_id': user_id}).status_code == 422
        assert dev.post(task + '/responsavel', data={
            'versao': '1', 'responsavel_id': user_id, '_csrf_token': TOKEN,
        }).status_code == 422
    with app.app_context():
        assert TarefaEquipe.query.one().responsavel_id is None


def test_estagiario_dev_faz_triagem_mas_segue_regras_do_quadro(app, dev_intern):
    intern, user_id, token, _ = dev_intern
    member, dev = logged_in(app, 1), logged_in(app, 3)
    board = BASE + '/quadro'
    ticket = open_ticket(member, 'Relatório em branco').location
    assert ticket in intern.get(BASE + '/fila').text
    assert triage(app, intern, ticket, status='em_andamento', estimativa_dias=1, prioridade='high',
                  responsavel_id=user_id, _csrf_token=token).status_code == 303
    with app.app_context():
        linked = TarefaEquipe.query.one()
        assert linked.chamado_id == ChamadoInterno.query.one().id
        assert (linked.status, linked.responsavel_id, linked.prioridade) == ('a_fazer', None, 'medium')
        history = ChamadoInternoEvento.query.count()
        task = f'{board}/tarefas/{linked.id}'
    assert task in intern.get(board + '?minhas=sem').text
    assert task in intern.get(ticket).text
    assert ticket in intern.get(task).text
    assert intern.post(task + '/responsavel', data={
        'versao': '1', 'responsavel_id': user_id, '_csrf_token': token,
    }).status_code == 303
    assert task in intern.get(board + '?minhas=1').text
    assert 'name="prioridade"' not in intern.get(task).text
    move = task + '/mover'
    assert intern.post(move, data={'versao': '2', 'status': 'em_andamento', '_csrf_token': token}).status_code == 303
    assert intern.post(task, data={
        'versao': '3', 'status': 'em_revisao', 'entrega': 'Teste reservado da equipe',
        'prioridade': 'low', '_csrf_token': token,
    }).status_code == 303
    approve = {'versao': '4', 'status': 'concluido', '_csrf_token': token}
    assert intern.post(move, data=approve).status_code == 422
    assert intern.post(task, data=approve).status_code == 422
    detail = intern.get(ticket).text
    assert 'name="concluir_card"' not in detail and 'name="versao_card"' not in detail
    assert triage(app, intern, ticket, status='concluido', resumo='Entregue.', responsavel_id=user_id,
                  concluir_card='sim', versao_card='4', _csrf_token=token).status_code == 422
    assert dev.post(move, data={**approve, '_csrf_token': TOKEN}).status_code == 303
    with app.app_context():
        linked, case = TarefaEquipe.query.one(), ChamadoInterno.query.one()
        assert (linked.status, linked.prioridade) == ('concluido', 'medium')
        assert (case.status, case.responsavel_id, case.prioridade) == ('em_andamento', user_id, 'high')
        assert ChamadoInternoEvento.query.count() == history
    for actor in (member, dev):
        detail = actor.get(ticket).text
        assert 'Teste reservado da equipe' not in detail
        assert 'name="concluir_card"' not in detail and 'name="versao_card"' not in detail

    other = open_ticket(member, 'Falha no filtro').location
    other_create = other + '/tarefas/nova'
    hidden = dev.get(other_create).location
    assert dev.post(hidden, data={
        'titulo': 'Tarefa da Ester', 'descricao': 'Conferir o filtro.', 'prioridade': 'high',
        'responsavel_id': '5', 'versao': '1', '_csrf_token': TOKEN,
    }).status_code == 303
    assert hidden not in intern.get(board).text
    assert intern.get(hidden).status_code == 404
    detail = intern.get(other)
    assert detail.status_code == 200 and hidden not in detail.text and 'Tarefa da Ester' not in detail.text
    for response in (intern.get(other_create), intern.post(other_create, data={'_csrf_token': token})):
        assert response.status_code == 404 and 'Tarefa da Ester' not in response.text


def test_quadro_atribuicao_entrega_revisao_e_acesso_limitado(app):
    dev, intern, admin = [logged_in(app, i) for i in (3, 1, 2)]
    board = BASE + '/quadro'
    user_edit = '/admin/usuarios/1/editar'
    user_form = {
        'nome_uvis': 'Ana Costa', 'login': 'teste-1', 'tipo_usuario': 'estagiario_dev',
        'trabalha_oceano_azul': '1', '_csrf_token': TOKEN,
    }
    assert intern.get(board).status_code == 403
    assert 'Quadro da equipe' not in intern.get(BASE + '/').text
    assert dev.post(user_edit, data=user_form).status_code == 302
    assert f'href="{board}"' in intern.get(BASE + '/').text
    assert intern.get(BASE + '/fila').status_code == 200
    assert admin.get(board).status_code == 403
    assert logged_in(app, 4).get(board).status_code == 403

    create = board + '/tarefas/nova'
    data = {'titulo': 'Guia para estagiários', 'descricao': 'Documente o ambiente local.', 'criterios': 'Rode os testes.',
            'prioridade': 'medium', 'responsavel_id': '1', '_csrf_token': TOKEN}
    assert admin.post(create, data=data).status_code == 403
    assert create in intern.get(board).text
    new_form = intern.get(create).text
    assert 'Responsável' in new_form
    assert all(label in new_form for label in ('Origem da demanda', 'WhatsApp', 'E-mail', 'Ligação', 'Outro'))
    assert intern.post(create, data={**data, 'canal_origem': 'invalido'}).status_code == 422
    for invalid in ('', '2'):
        assert intern.post(create, data={**data, 'responsavel_id': invalid}).status_code == 422
    external = intern.post(create, data={'titulo': 'Demanda recebida por e-mail', 'descricao': data['descricao'],
                                         'prioridade': 'high', 'chamado_id': '1', 'canal_origem': 'email',
                                         '_csrf_token': TOKEN})
    assert external.status_code == 303
    intern_board = intern.get(board).text
    assert external.location in intern_board
    assert 'class="sup-canal" data-canal="email"' in intern_board
    assert external.location in dev.get(board).text
    assert external.location in intern.get(board + '?canal=email').text
    assert external.location not in intern.get(board + '?canal=ligacao').text
    with app.app_context():
        record = TarefaEquipe.query.filter_by(titulo='Demanda recebida por e-mail').one()
        assert (record.status, record.responsavel_id, record.prioridade, record.chamado_id) == ('a_fazer', 1, 'medium', None)
        assert record.canal_origem == 'email'
    assert intern.post(external.location, data={
        'canal_origem': 'ligacao', 'versao': '1', '_csrf_token': TOKEN,
    }).status_code == 303
    moved = intern.post(external.location + '/mover?canal=ligacao', data={
        'status': 'em_andamento', 'versao': '2', '_csrf_token': TOKEN,
    })
    assert moved.status_code == 303 and '?canal=ligacao#tarefa-' in moved.location
    assert external.location in dev.get(board + '?canal=ligacao').text
    assert dev.post(create, data={**data, 'responsavel_id': '4'}).status_code == 422
    response = dev.post(create, data=data)
    assert response.status_code == 303
    task = response.location
    assert dev.post(create, data={**data, 'titulo': 'Tarefa de outra pessoa', 'responsavel_id': '5'}).status_code == 303
    assert 'Tarefa de outra pessoa' not in intern.get(board).text
    assert 'Guia para estagiários' in intern.get(board + '?origem=internas').text
    assert 'Guia para estagiários' not in dev.get(board + '?minhas=1').text
    assert 'Rode os testes.' in intern.get(task).text
    assert admin.get(task).status_code == 403

    move = task + '/mover'
    assert intern.post(move, data={'status': 'em_andamento', 'versao': '1'}).status_code == 403
    assert dev.post(move, data={'status': 'concluido', 'versao': '1', '_csrf_token': TOKEN}).status_code == 422
    assert intern.post(move, data={'status': 'em_andamento', 'versao': '1', '_csrf_token': TOKEN}).status_code == 303
    entrega = {'entrega': 'Testei em ambiente local.', 'link_pr': 'https://example.com/pull/42',
               'versao': '2', 'status': 'em_revisao', '_csrf_token': TOKEN}
    assert intern.post(task, data={**entrega, 'link_pr': 'javascript:alert(1)'}).status_code == 422
    assert intern.post(task, data={**entrega, 'responsavel_id': '2'}).status_code == 422
    assert intern.post(task, data={**entrega, 'titulo': 'Título alterado', 'canal_origem': 'outro'}).status_code == 303
    assert 'Testei em ambiente local.' in dev.get(task).text
    assert 'Guia para estagiários' in dev.get(task).text
    assert 'Revisão aprovada' not in dev.get(task).text
    assert intern.post(move, data={'status': 'concluido', 'versao': '3', '_csrf_token': TOKEN}).status_code == 422
    assert dev.post(move, data={'status': 'concluido', 'versao': '2', '_csrf_token': TOKEN}).status_code == 409
    assert dev.post(move, data={'status': 'concluido', 'versao': '3', '_csrf_token': TOKEN}).status_code == 303
    assert 'Revisão aprovada' in intern.get(task).text
    assert intern.post(task + '/responsavel', data={
        'versao': '4', 'responsavel_id': '3', '_csrf_token': TOKEN,
    }).status_code == 403
    with app.app_context():
        record = db.session.get(TarefaEquipe, int(task.rsplit('/', 1)[1]))
        assert (record.status, record.responsavel_id, record.revisado_por_id) == ('concluido', 1, 3)
        assert record.canal_origem is None
    assert dev.post(user_edit, data={**user_form, 'tipo_usuario': 'operario'}).status_code == 302
    assert intern.get(BASE + '/').status_code == 200
    assert intern.get(board).status_code == 403
    assert intern.get(task).status_code == 403
    with app.app_context():
        assert 1 not in {member.id for member in service.eligible_devs()}


@pytest.fixture
def board_members(app):
    with app.app_context():
        for user_id in (1, 2):
            user = db.session.get(Usuario, user_id)
            user.tipo_usuario = 'dev'
            user.estagiario_dev = True
        db.session.commit()
    return [logged_in(app, i) for i in (1, 2, 3)]


def test_quadro_avisos_de_atribuicao_sao_privados_e_abrem_o_cartao(app, board_members):
    owner, peer, dev = board_members
    board = BASE + '/quadro'
    notices = board + '/avisos'
    filtered = board + '/atualizacoes?origem=chamados'
    etag = owner.get(filtered).headers['ETag']
    task = dev.post(board + '/tarefas/nova', data={
        'titulo': 'Revisar planilha', 'descricao': 'Checar fórmulas.', 'prioridade': 'medium',
        'responsavel_id': '1', '_csrf_token': TOKEN,
    }).location
    with app.app_context():
        notice = Notificacao.query.filter_by(tarefa_equipe_id=TarefaEquipe.query.one().id).one()
        assert (notice.usuario_id, notice.evento_quadro, notice.link) == (1, 'atribuicao', task)
        read = f'/notificacoes/{notice.id}/ler'
        expected = {'id': notice.id, 'titulo': notice.titulo, 'mensagem': notice.mensagem, 'url': read}
    assert read in owner.get('/notificacoes').text
    for other in (peer, dev):
        center = other.get('/notificacoes')
        assert center.status_code == 200 and read not in center.text
        assert other.get(read).status_code == 404
        assert other.get(notices).json['total'] == 0
    assert dev.post('/notificacoes/limpar', data={'_csrf_token': TOKEN}).status_code == 302
    assert owner.head(task).status_code == 200
    unread = owner.get(notices)
    assert unread.status_code == 200 and unread.cache_control.no_store
    assert unread.json['total'] == 1 and unread.json['ultimo'] == expected
    # O filtro de chamados não exibe a nova tarefa interna, mas ela deve gerar um aviso.
    unchanged = owner.get(filtered, headers={'If-None-Match': etag})
    assert unchanged.status_code == 304
    assert unchanged.headers['X-Quadro-Avisos'] == f"1:{expected['id']}"
    assert owner.get(task).status_code == 200
    seen = owner.get(notices).json
    assert seen['total'] == 0 and seen['ultimo'] is None
    assert owner.get(filtered, headers={'If-None-Match': etag}).headers['X-Quadro-Avisos'] == '0:0'

    assert owner.post(task + '/responsavel', data={
        'versao': '1', 'responsavel_id': '2', '_csrf_token': TOKEN,
    }).status_code == 303
    assert owner.get(read).status_code == 404
    received = peer.get(notices).json
    assert received['total'] == 1
    opened = peer.get(received['ultimo']['url'])
    assert opened.status_code == 302 and opened.location == task
    assert peer.get(notices).json['total'] == 0
    with app.app_context():
        db.session.get(Usuario, 2).trabalha_oceano_azul = False
        db.session.commit()
    assert peer.get(received['ultimo']['url']).status_code == 404
    assert peer.get(notices).status_code == 403


def test_quadro_avisa_gestores_a_cada_envio_para_revisao_sem_duplicar(app, board_members):
    intern, peer, dev = board_members
    other_dev = logged_in(app, 5)
    board = BASE + '/quadro'
    notices = board + '/avisos'
    assert logged_in(app, 4).get(notices).status_code == 403
    task = intern.post(board + '/tarefas/nova', data={
        'titulo': 'Testar exportação', 'descricao': 'Verificar o arquivo.', '_csrf_token': TOKEN,
    }).location
    move = task + '/mover'
    assert intern.post(move, data={'versao': '1', 'status': 'em_andamento', '_csrf_token': TOKEN}).status_code == 303
    delivery = {'versao': '2', 'status': 'em_revisao', 'entrega': 'Arquivo validado.', '_csrf_token': TOKEN}
    assert intern.post(task, data=delivery).status_code == 303
    assert intern.post(task, data=delivery).status_code == 409
    assert intern.post(task, data={'versao': '3', 'entrega': 'Teste repetido.', '_csrf_token': TOKEN}).status_code == 303
    with app.app_context():
        notices_for_task = Notificacao.query.filter_by(tarefa_equipe_id=TarefaEquipe.query.one().id).all()
        assert sorted((n.usuario_id, n.evento_quadro) for n in notices_for_task) == [(3, 'revisao'), (5, 'revisao')]
    for client in (intern, peer):
        assert client.get(notices).json['total'] == 0
    for manager in (dev, other_dev):
        assert manager.get(notices).json['total'] == 1
        assert manager.get(task).status_code == 200
        assert manager.get(notices).json['total'] == 0
    for version, status in ((4, 'em_andamento'), (5, 'em_revisao')):
        assert dev.post(move, data={
            'versao': version, 'status': status, '_csrf_token': TOKEN,
            'motivo_devolucao': 'Repita o teste com o arquivo completo.',
        }).status_code == 303
    assert dev.get(notices).json['total'] == 0
    assert other_dev.get(notices).json['total'] == 1


def test_quadro_devolucao_exige_motivo_e_notifica_responsavel_ate_a_aprovacao(app, board_members):
    intern, peer, dev = board_members
    board = BASE + '/quadro'
    notices = board + '/avisos'
    task = intern.post(board + '/tarefas/nova', data={
        'titulo': 'Validar a exportação', 'descricao': 'Conferir os totais.', '_csrf_token': TOKEN,
    }).location
    move, send_back = task + '/mover', task + '/devolver'
    for version, status in enumerate(('em_andamento', 'em_revisao'), 1):
        assert intern.post(move, data={'versao': version, 'status': status, '_csrf_token': TOKEN}).status_code == 303
    assert f'href="{send_back}"' in dev.get(task).text
    assert send_back + '?pendencia=revisao' in dev.get(board + '?pendencia=revisao').text
    assert 'name="motivo_devolucao"' in dev.get(send_back).text
    assert intern.get(send_back).status_code == 403
    reason = 'Inclua a validação com filtros ativos.\nConfira os totais na segunda página.'
    form = {'versao': 3, 'motivo_devolucao': reason, '_csrf_token': TOKEN}
    assert intern.post(send_back, data=form).status_code == 403
    assert dev.post(move, data={'versao': 3, 'status': 'em_andamento', '_csrf_token': TOKEN}).status_code == 422
    for invalid in ('  ', 'a' * (service.MOTIVO_DEVOLUCAO_MAX + 1)):
        assert dev.post(send_back, data={**form, 'motivo_devolucao': invalid}).status_code == 422
    assert dev.post(send_back, data={**form, 'versao': 2}).status_code == 409
    assert intern.get(notices).json['total'] == 0

    returned = dev.post(send_back + '?pendencia=revisao', data=form)
    assert returned.status_code == 303 and returned.location == board + '?pendencia=revisao'
    assert dev.post(send_back, data=form).status_code == 409
    notice = intern.get(notices).json['ultimo']
    assert 'devolvida para ajustes' in notice['titulo'] and reason in notice['mensagem']
    assert dev.get(notice['url']).status_code == peer.get(notice['url']).status_code == 404
    assert intern.get(notice['url']).location == task
    assert reason in intern.get(task).text and peer.get(task).status_code == 404
    with app.app_context():
        card = TarefaEquipe.query.one()
        assert (card.status, card.versao, card.motivo_devolucao) == ('em_andamento', 4, reason)
        assert Notificacao.query.filter_by(evento_quadro='devolucao').count() == 1
        assert not Notificacao.query.filter_by(evento_quadro='revisao', lida_em=None).first()

    assert intern.post(move, data={'versao': 4, 'status': 'em_revisao', '_csrf_token': TOKEN}).status_code == 303
    assert dev.post(move, data={'versao': 5, 'status': 'concluido', '_csrf_token': TOKEN}).status_code == 303
    approved = intern.get(notices).json['ultimo']
    assert 'aprovada' in approved['titulo'] and peer.get(approved['url']).status_code == 404
    assert reason in intern.get(task).text
    assert dev.post(task + '/responsavel', data={
        'versao': 6, 'responsavel_id': 2, '_csrf_token': TOKEN,
    }).status_code == 303
    assert all(intern.get(event['url']).status_code == 404 for event in (notice, approved))
    assert 'atribuída a você' in peer.get(notices).json['ultimo']['titulo']


def test_quadro_so_apaga_tarefa_interna_confirmada_por_dev_e_atualiza_as_abas(app, board_members):
    intern, requester, dev = board_members
    board = BASE + '/quadro'
    updates = board + '/atualizacoes?origem=internas'
    task = dev.post(board + '/tarefas/nova', data={
        'titulo': 'Tarefa interna de teste', 'descricao': 'Tarefa criada para a conferência.',
        'prioridade': 'medium', 'responsavel_id': '1', '_csrf_token': TOKEN,
    }).location
    ticket = open_ticket(requester, 'Falha na exportação').location
    linked = dev.get(ticket + '/tarefas/nova').location
    page = dev.get(board).text
    assert f'data-url="{task}/apagar"' in page and 'Apagar tarefa interna?' in page
    assert linked + '/apagar' not in page
    assert 'data-sup-apagar' not in intern.get(board).text
    assert dev.get(task + '/apagar').status_code == 405

    confirm = {'_csrf_token': TOKEN, 'versao': 1, 'confirmar': 'sim'}
    assert dev.post(task + '/apagar', data={**confirm, '_csrf_token': 'inválido'}).status_code == 403
    assert dev.post(task + '/apagar', data={**confirm, 'confirmar': ''}).status_code == 422
    assert dev.post(linked + '/apagar', data=confirm).status_code == 404
    for other in (intern, logged_in(app, 4)):
        assert other.post(task + '/apagar', data=confirm).status_code == 403
    assert dev.post(task + '/mover', data={**confirm, 'status': 'em_andamento'}).status_code == 303
    assert dev.post(task + '/apagar', data=confirm).status_code == 409
    initial = intern.get(updates)
    assert f'href="{task}"' in initial.json['colunas'] and initial.headers['X-Quadro-Avisos'].startswith('1:')

    removed = dev.post(task + '/apagar?origem=internas', data={**confirm, 'versao': 2})
    assert removed.status_code == 303 and removed.location == board + '?origem=internas'
    assert dev.post(task + '/apagar', data=confirm).status_code == 404
    assert dev.get(linked).status_code == requester.get(ticket).status_code == 200
    refreshed = intern.get(updates, headers={'If-None-Match': initial.headers['ETag']})
    assert refreshed.status_code == 200 and f'href="{task}"' not in refreshed.json['colunas']
    assert refreshed.headers['X-Quadro-Avisos'] == '0:0'
    with app.app_context():
        assert TarefaEquipe.query.one().chamado_id == ChamadoInterno.query.one().id
        assert not Notificacao.query.filter_by(tarefa_equipe_id=int(task.rsplit('/', 1)[1])).first()


def test_sprint_semanal_permanece_filtravel_e_so_dev_pode_planejar_cards(app, dev_intern, monkeypatch):
    intern, intern_id, token, _ = dev_intern
    dev, requester = logged_in(app, 3), logged_in(app, 1)
    hoje = date(2026, 12, 17)
    monkeypatch.setattr(service, 'current_brazil_date', lambda: hoje)
    monkeypatch.setattr(routes, 'current_brazil_date', lambda: hoje)
    board = BASE + '/quadro'
    create = board + '/sprints/nova'
    current = board + '/atualizacoes?sprint=atual'
    backlog = board + '/atualizacoes?sprint=sem'
    internal = dev.post(board + '/tarefas/nova', data={
        'titulo': 'Conferir anexos', 'descricao': 'Validar os arquivos.', 'prioridade': 'medium',
        'responsavel_id': intern_id, '_csrf_token': TOKEN,
    }).location
    ticket = open_ticket(requester, 'Corrigir exportação').location
    linked = dev.get(ticket + '/tarefas/nova').location
    initial = intern.get(current)
    assert 'Nenhuma sprint em andamento' in initial.json['sprints']
    form = {'nome': 'Exportação', 'objetivo': 'Conferir os relatórios.', 'inicio': '2026-12-15', '_csrf_token': TOKEN}
    assert intern.get(create).status_code == 403
    assert intern.post(create, data={**form, '_csrf_token': token}).status_code == 403
    assert dev.post(create, data=form).status_code == 303
    assert dev.post(create, data={**form, 'inicio': '2026-12-21'}).status_code == 409
    assert dev.post(create, data={**form, 'inicio': '2026-12-01'}).status_code == 422
    assert dev.post(create, data={**form, 'nome': 'Organização', 'inicio': '2026-12-22'}).status_code == 303
    with app.app_context():
        now, next_week = SprintEquipe.query.order_by(SprintEquipe.inicio).all()
        assert now.fim == date(2026, 12, 21)
        now_id, next_id = now.id, next_week.id
    refreshed = intern.get(current, headers={'If-None-Match': initial.headers['ETag']})
    assert refreshed.status_code == 200 and '15/12 a 21/12' in refreshed.json['sprints']
    assert 'Próxima sprint em 22/12' in refreshed.json['sprints']
    assert f'href="{internal}"' not in refreshed.json['colunas']
    assert 'Adicionar à sprint' not in intern.get(board).text

    plan = {'sprint_id': now_id, 'versao': 1, '_csrf_token': TOKEN}
    assert intern.post(internal + '/sprint', data={**plan, '_csrf_token': token}).status_code == 403
    assert requester.post(linked + '/sprint', data=plan).status_code == 403
    moved = dev.post(internal + '/sprint?sprint=sem&origem=internas', data=plan)
    assert moved.status_code == 303 and moved.location == board + '?origem=internas&sprint=sem'
    assert dev.post(linked + '/sprint', data=plan).status_code == 303
    assert dev.post(internal + '/sprint', data={**plan, 'sprint_id': 'sem'}).status_code == 409
    view = intern.get(current, headers={'If-None-Match': refreshed.headers['ETag']})
    assert view.status_code == 200
    assert all(f'href="{item}"' in view.json['colunas'] for item in (internal, linked))
    assert all(f'href="{item}"' not in intern.get(backlog).json['colunas'] for item in (internal, linked))
    assert f'href="{internal}"' not in intern.get(current + '&origem=chamados').json['colunas']
    assert dev.post(internal + '/sprint', data={**plan, 'versao': 2, 'sprint_id': 'sem'}).status_code == 303
    assert f'href="{internal}"' in intern.get(backlog).json['colunas']
    assert dev.post(internal + '/sprint', data={**plan, 'versao': 3, 'sprint_id': next_id}).status_code == 303

    hoje = date(2026, 12, 22)
    rollover = intern.get(current, headers={'If-None-Match': view.headers['ETag']})
    assert rollover.status_code == 200 and 'Organização' in rollover.json['sprints']
    assert f'href="{internal}"' in rollover.json['colunas'] and f'href="{linked}"' not in rollover.json['colunas']
    assert dev.post(linked + '/sprint', data={**plan, 'versao': 2}).status_code == 422
    assert requester.get(ticket).status_code == 200
    with app.app_context():
        assert ChamadoInterno.query.one().status == 'em_analise'


def test_dev_adiciona_cards_em_lote_e_edita_sprint_atual(app, dev_intern, monkeypatch):
    intern, _, token, _ = dev_intern
    dev, member = logged_in(app, 3), logged_in(app, 1)
    hoje = date(2026, 12, 17)
    monkeypatch.setattr(service, 'current_brazil_date', lambda: hoje)
    monkeypatch.setattr(routes, 'current_brazil_date', lambda: hoje)
    board = BASE + '/quadro'
    view = board + '/atualizacoes?sprint=atual'
    create = board + '/sprints/nova'
    for nome, inicio in (('Sprint atual', '2026-12-14'), ('Próxima', '2026-12-24')):
        assert dev.post(create, data={'nome': nome, 'inicio': inicio, '_csrf_token': TOKEN}).status_code == 303
    with app.app_context():
        atual, proxima = SprintEquipe.query.order_by(SprintEquipe.inicio).all()
        sprint_path = board + f'/sprints/{atual.id}'
        atual_id, proxima_id = atual.id, proxima.id
        assert atual.fim == date(2026, 12, 20)
    add, edit = sprint_path + '/cards', sprint_path + '/editar'
    initial = dev.get(board + '?sprint=atual').text
    assert 'Adicionar cards' in initial and 'Editar sprint' in initial
    assert intern.get(add).status_code == intern.get(edit).status_code == 403

    ticket = open_ticket(member, 'Validar equipamentos').location
    linked = dev.get(ticket + '/tarefas/nova').location
    task = dev.post(board + '/tarefas/nova', data={
        'titulo': 'Conferir relatórios', 'descricao': 'Checar os filtros.', 'prioridade': 'medium', '_csrf_token': TOKEN,
    }).location
    assert dev.post(task + '/sprint', data={'sprint_id': proxima_id, 'versao': 1, '_csrf_token': TOKEN}).status_code == 303
    id_linked, id_task = (int(path.rsplit('/', 1)[1]) for path in (linked, task))
    assert 'Validar equipamentos' in dev.get(add).text and 'Sprint · Próxima' in dev.get(add).text

    bulk = {'versao': 1, 'cards': [f'{id_linked}:1', f'{id_task}:2'], '_csrf_token': TOKEN}
    assert intern.post(add, data={**bulk, '_csrf_token': token}).status_code == 403
    assert dev.post(add, data={**bulk, 'cards': []}).status_code == 422
    assert dev.post(add, data={**bulk, 'cards': [f'{id_linked}:1', f'{id_task}:1']}).status_code == 409
    with app.app_context():
        assert db.session.get(TarefaEquipe, id_linked).sprint_id is None
        assert db.session.get(TarefaEquipe, id_task).sprint_id == proxima_id
    added = dev.post(add, data=bulk)
    assert added.status_code == 303 and added.location == board + '?sprint=atual'
    assert 'Conferir relatórios' not in dev.get(add).text
    previous = intern.get(view)
    assert f'href="{linked}"' in previous.json['colunas'] and f'href="{task}"' in previous.json['colunas']

    renamed = {'versao': 1, 'nome': 'Revisão dos equipamentos', 'fim': '2026-12-23', '_csrf_token': TOKEN}
    assert intern.post(edit, data={**renamed, '_csrf_token': token}).status_code == 403
    assert dev.post(edit, data={**renamed, 'fim': '2026-12-13'}).status_code == 422
    assert dev.post(edit, data={**renamed, 'fim': '2026-12-24'}).status_code == 409
    assert dev.post(edit, data=renamed).status_code == 303
    assert dev.post(edit, data={**renamed, 'nome': 'Edição concorrente'}).status_code == 409
    refreshed = intern.get(view, headers={'If-None-Match': previous.headers['ETag']})
    assert refreshed.status_code == 200 and '14/12 a 23/12' in refreshed.json['sprints']
    assert 'Revisão dos equipamentos' in refreshed.json['sprints']
    with app.app_context():
        sprint = db.session.get(SprintEquipe, atual_id)
        assert (sprint.nome, sprint.inicio, sprint.fim, sprint.versao) == (
            renamed['nome'], date(2026, 12, 14), date(2026, 12, 23), 2,
        )
        assert TarefaEquipe.query.filter_by(sprint_id=sprint.id).count() == 2
    hoje = date(2026, 12, 22)
    assert 'Revisão dos equipamentos' in intern.get(view).json['sprints']
    hoje = date(2026, 12, 24)
    assert dev.get(add).status_code == 409


def test_encerrar_sprint_move_so_pendentes_selecionados_e_preserva_historico(app, dev_intern, monkeypatch):
    intern, intern_id, token, _ = dev_intern
    dev, requester = logged_in(app, 3), logged_in(app, 1)
    hoje = date(2026, 12, 17)
    monkeypatch.setattr(routes, 'current_brazil_date', lambda: hoje)
    monkeypatch.setattr(service, 'current_brazil_date', lambda: hoje)
    with app.app_context():
        atual = SprintEquipe(nome='Operação de dezembro', inicio=date(2026, 12, 14), fim=date(2026, 12, 20))
        proxima = SprintEquipe(nome='Operação de fim de ano', inicio=date(2026, 12, 21), fim=date(2026, 12, 27))
        db.session.add_all([atual, proxima])
        db.session.flush()
        cards = [
            TarefaEquipe(titulo='Levar para próxima', descricao='Teste', sprint=atual, status='em_revisao',
                         responsavel_id=intern_id),
            TarefaEquipe(titulo='Manter na origem', descricao='Teste', sprint=atual),
            TarefaEquipe(titulo='Entrega aprovada', descricao='Teste', sprint=atual, status='concluido',
                         responsavel_id=intern_id),
            TarefaEquipe(titulo='Demanda avulsa', descricao='Teste', responsavel_id=3),
        ]
        db.session.add_all(cards)
        db.session.commit()
        atual_id, proxima_id = atual.id, proxima.id
        levar, manter, concluido, avulso = (card.id for card in cards)

    board = BASE + '/quadro'
    close = board + f'/sprints/{atual_id}/encerrar'
    updates = board + '/atualizacoes'
    current = intern.get(updates + '?sprint=atual')
    assert 'Encerrar sprint' in dev.get(board).text and 'Encerrar sprint' not in intern.get(board).text
    page = dev.get(close)
    assert page.status_code == 200
    for titulo in ('Operação de fim de ano', 'Levar para próxima', 'Manter na origem'):
        assert titulo in page.text
    for titulo in ('Entrega aprovada', 'Demanda avulsa'):
        assert titulo not in page.text

    form = {'versao': 1, 'destino': f'{proxima_id}:1', 'cards': [f'{levar}:1'], '_csrf_token': TOKEN}
    assert intern.get(close).status_code == requester.get(close).status_code == 403
    assert intern.post(close, data={**form, '_csrf_token': token}).status_code == 403
    assert dev.post(close, data={**form, 'destino': f'{proxima_id}:2'}).status_code == 409
    assert dev.post(close, data={**form, 'cards': [f'{levar}:1', f'{concluido}:1']}).status_code == 409
    assert dev.post(close, data={**form, 'cards': [f'{levar}:1', f'{avulso}:1']}).status_code == 409
    assert dev.post(close, data={**form, 'cards': [f'{levar}:2']}).status_code == 409
    with app.app_context():
        assert db.session.get(SprintEquipe, atual_id).encerrada_em is None
        assert db.session.get(TarefaEquipe, levar).sprint_id == atual_id

    result = dev.post(close, data=form)
    assert result.status_code == 303 and result.location == board + f'?sprint={atual_id}'
    assert dev.post(close, data=form).status_code == 409
    assert dev.post(board + f'/tarefas/{avulso}/sprint', data={
        'versao': 1, 'sprint_id': atual_id, '_csrf_token': TOKEN,
    }).status_code == 422
    with app.app_context():
        sprint = db.session.get(SprintEquipe, atual_id)
        assert sprint.encerrada_em is not None and sprint.fim == date(2026, 12, 20)
        tarefa = db.session.get(TarefaEquipe, levar)
        assert (tarefa.sprint_id, tarefa.status, tarefa.responsavel_id) == (proxima_id, 'em_revisao', intern_id)
        assert db.session.get(TarefaEquipe, manter).sprint_id == atual_id
        assert db.session.get(TarefaEquipe, concluido).sprint_id == atual_id

    refreshed = intern.get(updates + '?sprint=atual', headers={'If-None-Match': current.headers['ETag']})
    assert refreshed.status_code == 200 and 'Nenhuma sprint em andamento' in refreshed.json['sprints']
    assert 'Levar para próxima' not in refreshed.json['colunas']
    historico = dev.get(result.location).text
    assert all(s in historico for s in ('Encerrada em', 'Manter na origem', 'Entrega aprovada'))
    assert 'Levar para próxima' not in historico
    assert 'Levar para próxima' in intern.get(updates + f'?sprint={proxima_id}').json['colunas']
    assert 'Demanda avulsa' not in intern.get(updates + '?sprint=sem').json['colunas']
    all_cards = dev.get(updates).json['colunas']
    assert all(s in all_cards for s in ('Levar para próxima', 'Manter na origem', 'Entrega aprovada', 'Demanda avulsa'))


def test_encerrar_sprint_anterior_cria_destino_so_ao_confirmar(app, monkeypatch):
    dev = logged_in(app, 3)
    hoje = date(2026, 12, 17)
    monkeypatch.setattr(routes, 'current_brazil_date', lambda: hoje)
    monkeypatch.setattr(service, 'current_brazil_date', lambda: hoje)
    with app.app_context():
        anterior = SprintEquipe(nome='Semana anterior', inicio=date(2026, 12, 7), fim=date(2026, 12, 13))
        pendente = TarefaEquipe(titulo='Revisar drones', descricao='Teste', sprint=anterior)
        db.session.add(pendente)
        db.session.commit()
        sprint_id, card_id = anterior.id, pendente.id

    board = BASE + '/quadro'
    close = board + f'/sprints/{sprint_id}/encerrar'
    assert 'Encerrar esta sprint' in dev.get(board + f'?sprint={sprint_id}').text
    assert 'Criar próxima sprint' in dev.get(close).text
    form = {'versao': 1, 'destino': '', 'cards': [f'{card_id}:1'], '_csrf_token': TOKEN}
    assert dev.post(close, data=form).status_code == 422
    form.update(nome='Semana seguinte', inicio='2026-12-17')
    assert dev.post(close, data={**form, 'cards': [f'{card_id}:2']}).status_code == 409
    with app.app_context():
        assert SprintEquipe.query.count() == 1
        assert db.session.get(SprintEquipe, sprint_id).encerrada_em is None
    assert dev.post(close, data=form).status_code == 303
    with app.app_context():
        proxima = SprintEquipe.query.filter_by(nome='Semana seguinte').one()
        assert proxima.inicio == hoje and proxima.fim == date(2026, 12, 23)
        assert db.session.get(TarefaEquipe, card_id).sprint_id == proxima.id
        proxima_id = proxima.id
    # Também é possível encerrar uma sprint sem levar nenhum card.
    assert dev.post(board + f'/sprints/{proxima_id}/encerrar', data={'versao': 1, '_csrf_token': TOKEN}).status_code == 303
    with app.app_context():
        assert db.session.get(TarefaEquipe, card_id).sprint_id == proxima_id


def test_migracao_de_termino_preserva_relacao_de_sprint_no_sqlite():
    revision = ScriptDirectory(str(Path(__file__).resolve().parents[1] / 'migrations')).get_revision('ac5fb3dc7e22')
    engine = create_engine('sqlite://')
    try:
        with engine.begin() as conn:
            conn.exec_driver_sql('PRAGMA foreign_keys=ON')
            conn.exec_driver_sql('CREATE TABLE sprints_equipe (id INTEGER PRIMARY KEY, inicio DATE NOT NULL)')
            conn.exec_driver_sql('''
                CREATE TABLE tarefas_equipe (id INTEGER PRIMARY KEY,
                    sprint_id INTEGER REFERENCES sprints_equipe(id) ON DELETE SET NULL)
            ''')
            conn.exec_driver_sql("INSERT INTO sprints_equipe VALUES (1, '2026-12-14')")
            conn.exec_driver_sql("INSERT INTO tarefas_equipe VALUES (1, 1)")
            with Operations.context(MigrationContext.configure(conn)):
                revision.module.upgrade()
                assert conn.exec_driver_sql('SELECT fim, versao FROM sprints_equipe').one() == ('2026-12-20', 1)
                assert conn.exec_driver_sql('SELECT sprint_id FROM tarefas_equipe').scalar_one() == 1
                revision.module.downgrade()
                assert conn.exec_driver_sql('SELECT sprint_id FROM tarefas_equipe').scalar_one() == 1
    finally:
        engine.dispose()


def test_quadro_consulta_automatica_nao_simula_atividade(app):
    dev = logged_in(app, 3)
    updates = BASE + '/quadro/atualizacoes'
    response = dev.get(updates)
    assert response.status_code == 200
    assert dev.get(updates, headers={'If-None-Match': response.headers['ETag']}).status_code == 304
    assert dev.get(BASE + '/quadro/avisos').status_code == 200
    with app.app_context():
        assert not UsuarioPresenca.query.filter_by(usuario_id=3).first()
        assert not AuditoriaUsuario.query.filter_by(path=updates).first()
        assert not AuditoriaUsuario.query.filter_by(path=BASE + '/quadro/avisos').first()
    assert logged_in(app, 1).get(updates).status_code == 403
    assert logged_in(app, 2).get(BASE + '/quadro/avisos').status_code == 403
    with app.app_context():
        assert AuditoriaUsuario.query.filter_by(path=updates, status_code=403).first()


def test_quadro_atualizacoes_respeitam_escopo_filtros_e_transferencia(app, board_members):
    owner, peer, dev = board_members
    board = BASE + '/quadro'
    updates = board + '/atualizacoes'
    filters = '?origem=internas&canal=email&minhas=1'
    task = dev.post(board + '/tarefas/nova', data={
        'titulo': 'Revisar cadastro', 'descricao': 'Conferir contatos.', 'prioridade': 'medium',
        'canal_origem': 'email', 'responsavel_id': '1', '_csrf_token': TOKEN,
    }).location
    initial = owner.get(updates + filters)
    assert initial.status_code == 200 and initial.is_json
    assert task in initial.json['colunas'] and '<progress' in initial.json['progresso']
    assert 'sup-quadro-status' not in initial.json['colunas'] and '#triagem-chamado' not in initial.json['colunas']
    assert '<html' not in (initial.json['colunas'] + initial.json['progresso']).lower()
    assert initial.cache_control.private and initial.cache_control.no_store
    etag = initial.headers['ETag']
    assert etag.startswith('"') and etag.endswith('"')
    assert f'data-revisao={etag}' in owner.get(board + filters).text
    unchanged = owner.get(updates + filters, headers={'If-None-Match': etag})
    assert unchanged.status_code == 304 and not unchanged.data and unchanged.headers['ETag'] == etag
    for excluded in ('?origem=chamados', '?canal=whatsapp', '?minhas=sem'):
        assert task not in owner.get(updates + excluded).json['colunas']
    hidden = peer.get(updates)
    assert task not in hidden.json['colunas']
    previous = {'If-None-Match': hidden.headers['ETag']}
    assert owner.post(task + '/mover', data={
        'versao': '1', 'status': 'em_andamento', '_csrf_token': TOKEN,
    }).status_code == 303
    assert peer.get(updates, headers=previous).status_code == 304
    assert owner.post(task + '/responsavel', data={
        'versao': '2', 'responsavel_id': '2', '_csrf_token': TOKEN,
    }).status_code == 303
    sent = owner.get(updates + filters, headers={'If-None-Match': etag})
    received = peer.get(updates, headers=previous)
    assert sent.status_code == 200 and task not in sent.json['colunas']
    assert received.status_code == 200 and task in received.json['colunas']
    with app.app_context():
        user = db.session.get(Usuario, 2)
        user.tipo_usuario, user.estagiario_dev = 'operario', False
        db.session.commit()
    for denied in (peer, logged_in(app, 4)):
        assert denied.get(updates, headers={'If-None-Match': received.headers['ETag']}).status_code == 403


def test_quadro_atualizacoes_refletem_equipe_revisao_e_aprovacao(app, board_members):
    intern, _, dev = board_members
    board = BASE + '/quadro'
    updates = board + '/atualizacoes'
    task = dev.post(board + '/tarefas/nova', data={
        'titulo': 'Testar importação', 'descricao': 'Validar dados.', 'prioridade': 'medium',
        'responsavel_id': '1', '_csrf_token': TOKEN,
    }).location
    snapshot = dev.get(updates)
    with app.app_context():
        db.session.get(Usuario, 2).nome_uvis = 'Bia Almeida'
        db.session.commit()
    snapshot = dev.get(updates, headers={'If-None-Match': snapshot.headers['ETag']})
    assert snapshot.status_code == 200 and 'Bia Almeida' in snapshot.json['colunas']
    for version, stage in enumerate(('em_andamento', 'em_revisao'), start=1):
        assert intern.post(task + '/mover', data={
            'versao': version, 'status': stage, '_csrf_token': TOKEN,
        }).status_code == 303
        snapshot = dev.get(updates, headers={'If-None-Match': snapshot.headers['ETag']})
        assert snapshot.status_code == 200
        column = snapshot.json['colunas'].split(f'data-etapa="{stage}"', 1)[1].split('</section>', 1)[0]
        assert task in column and f'name="versao" value="{version + 1}"' in column
    review = intern.get(updates)
    assert 'value="concluido"' in column and 'value="concluido"' not in review.json['colunas']
    assert dev.post(task + '/mover', data={
        'versao': '3', 'status': 'concluido', '_csrf_token': TOKEN,
    }).status_code == 303
    done = intern.get(updates, headers={'If-None-Match': review.headers['ETag']})
    assert done.status_code == 200 and task in done.json['colunas'].split('data-etapa="concluido"', 1)[1]
    assert 'value="1"' in done.json['progresso'] and task + '/mover' not in done.json['colunas']


def test_quadro_atalhos_contam_pendencias_visiveis_e_preservam_filtros(app, board_members):
    intern, peer, dev = board_members
    board = BASE + '/quadro'
    updates = board + '/atualizacoes'
    review = dev.post(board + '/tarefas/nova', data={
        'titulo': 'Revisar relatório', 'descricao': 'Conferir resultados.', 'prioridade': 'medium',
        'responsavel_id': '1', 'canal_origem': 'email', '_csrf_token': TOKEN,
    }).location
    ticket = open_ticket(peer, 'Erro no cadastro').location
    linked = dev.get(ticket + '/tarefas/nova').location
    other = dev.post(board + '/tarefas/nova', data={
        'titulo': 'Guardar os equipamentos', 'descricao': 'Organizar o estoque.', 'prioridade': 'low',
        'responsavel_id': '2', '_csrf_token': TOKEN,
    }).location
    for task in (review, linked, other):
        for version, status in enumerate(('em_andamento', 'em_revisao'), 1):
            assert dev.post(task + '/mover', data={
                'versao': version, 'status': status, '_csrf_token': TOKEN,
            }).status_code == 303
    assert dev.post(linked + '/responsavel', data={
        'versao': 3, 'responsavel_id': 2, '_csrf_token': TOKEN,
    }).status_code == 303
    for task, version in [(linked, 4), (other, 3)]:
        assert dev.post(task + '/mover', data={
            'versao': version, 'status': 'concluido', '_csrf_token': TOKEN,
        }).status_code == 303

    for client, totals in ((dev, (1, 1)), (intern, (1, 0)), (peer, (0, 1))):
        counters = client.get(updates).json['pendencias']
        assert counters == dict(zip(('revisao', 'encerrar'), totals))

    pending_path = updates + '?pendencia=encerrar'
    pending = dev.get(pending_path)
    assert pending.json['pendencias'] == {'revisao': 1, 'encerrar': 1}
    assert f'href="{linked}"' in pending.json['colunas']
    assert all(f'href="{task}"' not in pending.json['colunas'] for task in (review, other))

    review_path = updates + '?pendencia=revisao'
    awaiting_review = dev.get(review_path)
    assert f'href="{review}"' in awaiting_review.json['colunas']
    assert f'href="{linked}"' not in awaiting_review.json['colunas']
    assert dev.get(review_path + '&origem=chamados').json['pendencias'] == {'revisao': 0, 'encerrar': 1}
    filtered = dev.get(board + '?pendencia=revisao&canal=email').text
    assert 'name="pendencia" value="revisao"' in filtered
    assert 'data-sup-contagem-pendencia="revisao" aria-live="polite">1<' in filtered
    assert parse_qs(urlsplit(dev.post(review + '/mover?pendencia=revisao&canal=email', data={
        'versao': 3, 'status': 'concluido', '_csrf_token': TOKEN,
    }).location).query) == {'pendencia': ['revisao'], 'canal': ['email']}

    changed = dev.get(pending_path, headers={'If-None-Match': pending.headers['ETag']})
    assert changed.status_code == 200 and changed.json['pendencias'] == {'revisao': 0, 'encerrar': 1}
    assert triage(app, dev, ticket, status='concluido', resumo='Cadastro corrigido.').status_code == 303
    done = dev.get(pending_path, headers={'If-None-Match': changed.headers['ETag']})
    assert done.status_code == 200 and done.json['pendencias'] == {'revisao': 0, 'encerrar': 0}
    assert f'href="{linked}"' not in done.json['colunas']
    assert dev.get(pending_path, headers={'If-None-Match': done.headers['ETag']}).status_code == 304


def test_quadro_transferencia_no_formulario_e_no_cartao(app, board_members):
    creator, peer, dev = board_members
    board = BASE + '/quadro'
    form = {'titulo': 'Verificar planilha', 'descricao': 'Validar os totais.', 'canal_origem': 'email',
            'responsavel_id': '2', '_csrf_token': TOKEN}
    created = creator.post(board + '/tarefas/nova', data=form)
    assert created.status_code == 303 and urlsplit(created.location).path == board
    with app.app_context():
        record = TarefaEquipe.query.one()
        assert (record.criado_por_id, record.responsavel_id) == (1, 2)
        task = f'{board}/tarefas/{record.id}'
    assign = task + '/responsavel'
    assert creator.get(task).status_code == 404
    assert assign in peer.get(board).text
    assert 'Responsável' in peer.get(task).text
    delivery = {'entrega': 'Totais conferidos.', 'link_pr': 'https://example.com/pull/5',
                'versao': '1', 'status': 'em_andamento', '_csrf_token': TOKEN}
    assert peer.post(task, data=delivery).status_code == 303
    change = {'versao': '2', 'responsavel_id': '1', '_csrf_token': TOKEN}
    assert creator.post(assign, data=change).status_code == 404
    assert peer.post(assign, data={**change, '_csrf_token': ''}).status_code == 403
    assert peer.post(assign, data={**change, 'versao': '1'}).status_code == 409
    for invalid in ('', '4', '999'):
        assert peer.post(assign, data={**change, 'responsavel_id': invalid}).status_code == 422
    transfer = peer.post(assign + '?origem=internas&canal=email', data=change)
    assert transfer.status_code == 303 and urlsplit(transfer.location).path == board
    assert parse_qs(urlsplit(transfer.location).query) == {'origem': ['internas'], 'canal': ['email']}
    assert peer.get(task).status_code == 404
    assert task in creator.get(board).text
    with app.app_context():
        record = TarefaEquipe.query.one()
        assert (record.responsavel_id, record.status) == (1, 'em_andamento')
        assert (record.entrega, record.link_pr) == (delivery['entrega'], delivery['link_pr'])
    edited = creator.post(task, data={**delivery, 'status': '', 'versao': '3', 'responsavel_id': '3'})
    assert edited.status_code == 303 and urlsplit(edited.location).path == board
    assert creator.get(task).status_code == 404
    assert task in dev.get(board + '?minhas=1').text
    assert dev.post(assign, data={**change, 'versao': '4', 'responsavel_id': ''}).status_code == 303
    with app.app_context():
        assert TarefaEquipe.query.one().responsavel_id is None


@pytest.mark.parametrize('assignee_id', [1, 2])
def test_quadro_estagiario_distribui_tarefa_sem_responsavel(app, board_members, assignee_id):
    intern, peer, dev = board_members
    board = BASE + '/quadro'
    created = dev.post(board + '/tarefas/nova', data={
        'titulo': 'Conferir relatório', 'descricao': 'Validar os dados de dezembro.',
        'prioridade': 'medium', 'responsavel_id': '', '_csrf_token': TOKEN,
    })
    assert created.status_code == 303
    task = created.location
    assign = task + '/responsavel'
    assert assign in intern.get(board).text
    assert task not in intern.get(board + '?minhas=1').text
    assert intern.get(task).status_code == 200
    form = {'versao': '1', '_csrf_token': TOKEN}
    assert intern.post(task, data={**form, 'entrega': 'Conferido.'}).status_code == 403
    assert intern.post(task + '/mover', data={**form, 'status': 'em_andamento'}).status_code == 403
    assert intern.post(assign, data={**form, 'responsavel_id': assignee_id}).status_code == 303
    assignee, colleague = (intern, peer) if assignee_id == 1 else (peer, intern)
    assert task in assignee.get(board + '?minhas=1').text
    assert task not in colleague.get(board).text
    assert colleague.get(task).status_code == 404
    assert colleague.post(assign, data={**form, 'responsavel_id': '3'}).status_code == 404
    with app.app_context():
        record = TarefaEquipe.query.one()
        assert (record.responsavel_id, record.status, record.entrega) == (assignee_id, 'a_fazer', '')
        notices = Notificacao.query.filter_by(tarefa_equipe_id=record.id, evento_quadro='atribuicao').all()
        assert [notice.usuario_id for notice in notices] == ([] if assignee_id == 1 else [2])


def test_quadro_vinculo_com_chamado_fica_interno_e_nao_duplica(app):
    member, dev = logged_in(app, 1), logged_in(app, 3)
    board = BASE + '/quadro'
    updates = board + '/atualizacoes?origem=chamados'
    before = dev.get(updates).headers['ETag']
    path = open_ticket(member, 'Erro na exportação').location
    with app.app_context():
        ticket, linked = ChamadoInterno.query.one(), TarefaEquipe.query.one()
        assert linked.chamado_id == ticket.id and linked.canal_origem is None
        assert (linked.status, linked.responsavel_id) == ('a_fazer', None)
        assert (linked.titulo, linked.descricao, linked.prioridade) == (ticket.titulo, ticket.descricao, ticket.prioridade)
        task = f'{board}/tarefas/{linked.id}'
    changed = dev.get(updates, headers={'If-None-Match': before})
    assert changed.status_code == 200 and task in changed.json['colunas']
    assert changed.headers['X-Quadro-Avisos'] == '0:0'
    assert task not in dev.get(board + '?origem=internas').text
    legacy = path + '/tarefas/nova'
    detail = dev.get(path).text
    assert task in detail and legacy not in detail and 'Criar tarefa vinculada' not in detail
    assert path in dev.get(task).text
    assert task not in member.get(path).text
    form = {'titulo': 'Alteração indevida', 'descricao': 'Texto enviado pelo formulário antigo.',
            'prioridade': 'high', 'responsavel_id': '3', '_csrf_token': TOKEN}
    for response in (dev.get(legacy), dev.post(legacy, data=form)):
        assert response.status_code == 303 and response.location == task
    assert member.get(legacy).status_code == member.post(legacy, data=form).status_code == 403
    assert dev.get(updates, headers={'If-None-Match': changed.headers['ETag']}).status_code == 304
    assert dev.post(task, data={**form, 'versao': '1', 'status': 'em_andamento'}).status_code == 303
    with app.app_context():
        ticket, linked = ChamadoInterno.query.one(), TarefaEquipe.query.one()
        assert (linked.status, linked.responsavel_id, linked.prioridade) == ('em_andamento', 3, 'high')
        assert (ticket.status, ticket.responsavel_id, ticket.prioridade) == ('em_analise', None, 'medium')
        assert ticket.titulo == 'Erro na exportação' and not ticket.novidade
        assert ChamadoInternoEvento.query.count() == 1
        assert not Notificacao.query.filter_by(tarefa_equipe_id=linked.id).first()
    assert form['titulo'] not in member.get(path).text
    assert form['descricao'] not in dev.get(path).text


def test_quadro_mostra_etapa_e_situacao_do_chamado_e_atualiza_atalho(app, dev_intern):
    intern, intern_id, _, _ = dev_intern
    member, dev, peer = logged_in(app, 1), logged_in(app, 3), logged_in(app, 5)
    path = open_ticket(member, 'Erro na importação').location
    shortcut = f'{path}#triagem-chamado'
    board = BASE + '/quadro'
    updates = board + '/atualizacoes?origem=chamados'
    task = dev.get(path + '/tarefas/nova').location
    assert dev.post(task + '/responsavel', data={
        'responsavel_id': intern_id, 'versao': 1, '_csrf_token': TOKEN,
    }).status_code == 303
    for version, status in enumerate(('em_andamento', 'em_revisao', 'concluido'), 2):
        assert dev.post(task + '/mover', data={
            'status': status, 'versao': version, '_csrf_token': TOKEN,
        }).status_code == 303

    cards = intern.get(board).text
    assert '<dt>Kanban</dt>' in cards and 'data-status="concluido">Concluído</span>' in cards
    assert '<dt>Chamado</dt>' in cards and 'data-status="em_analise">Em análise</span>' in cards
    assert f'href="{shortcut}"' in cards and 'Dar retorno ao solicitante' in cards
    assert 'id="triagem-chamado"' in intern.get(path).text
    assert member.get(board).status_code == 403
    assert 'id="triagem-chamado"' not in member.get(path).text

    previous = peer.get(updates)
    assert f'href="{shortcut}"' in previous.json['colunas']
    assert triage(app, dev, path, status='concluido', resumo='Importação corrigida.').status_code == 303
    refreshed = peer.get(updates, headers={'If-None-Match': previous.headers['ETag']})
    assert refreshed.status_code == 200 and refreshed.headers['ETag'] != previous.headers['ETag']
    assert refreshed.json['colunas'].count('data-status="concluido">Concluído</span>') == 2
    assert shortcut not in refreshed.json['colunas']
    assert f'href="{path}"' in refreshed.json['colunas']
    assert peer.get(updates, headers={'If-None-Match': refreshed.headers['ETag']}).status_code == 304


def test_triagem_conclui_card_em_revisao_somente_com_escolha_e_versao_atuais(app, dev_intern):
    intern, user_id, token, _ = dev_intern
    member, dev = logged_in(app, 1), logged_in(app, 3)
    path = open_ticket(member, 'Exportação incompleta').location
    task = dev.get(path + '/tarefas/nova').location
    details = {'titulo': 'Corrigir consulta', 'descricao': 'Checar as linhas.', 'criterios': 'Validar totais.',
               'prioridade': 'high', 'responsavel_id': user_id}
    assert dev.post(task, data={**details, 'status': 'em_andamento', 'versao': '1', '_csrf_token': TOKEN}).status_code == 303
    delivery = {'entrega': 'Totais conferidos.', 'link_pr': 'https://example.com/pull/10'}
    assert intern.post(task, data={**delivery, 'status': 'em_revisao', 'versao': '2', '_csrf_token': token}).status_code == 303
    form = dev.get(path).text
    assert form.count('name="concluir_card"') == 2 and 'value="sim"' in form and 'value="nao"' in form
    assert 'name="versao_card" value="3"' in form
    close = {'status': 'concluido', 'resumo': 'Exportação corrigida.'}
    assert triage(app, dev, path, **close, versao_card='3').status_code == 422
    stale = triage(app, dev, path, **close, versao_card='2', concluir_card='sim')
    assert stale.status_code == 409 and close['resumo'] in stale.text
    assert 'name="versao_card" value="3"' in stale.text and 'value="sim" checked' not in stale.text
    invalid = triage(app, dev, path, **close, versao_card='3', concluir_card='sim', estimativa_dias='0')
    assert invalid.status_code == 422 and 'value="sim" checked' in invalid.text
    with app.app_context():
        ticket, card = ChamadoInterno.query.one(), TarefaEquipe.query.one()
        assert (ticket.status, ticket.responsavel_id, ticket.novidade) == ('em_analise', None, False)
        assert ChamadoInternoEvento.query.count() == 1 and ticket.vaga is not None
        assert (card.status, card.versao, card.revisado_por_id) == ('em_revisao', 3, None)
        assert Notificacao.query.filter_by(evento_quadro='revisao', lida_em=None).count() == 2
    assert triage(app, dev, path, **close, versao_card='3', concluir_card='sim').status_code == 303
    assert 'aprovada' in intern.get(BASE + '/quadro/avisos').json['ultimo']['titulo']
    with app.app_context():
        card = TarefaEquipe.query.one()
        assert ChamadoInterno.query.one().status == card.status == 'concluido'
        assert card.revisado_por_id == 3 and card.revisado_em is not None and card.versao == 4
        assert all(getattr(card, key) == value for key, value in {**details, **delivery}.items())
        assert not Notificacao.query.filter_by(evento_quadro='revisao', lida_em=None).first()
        assert Notificacao.query.filter_by(evento_quadro='atribuicao').count() == 1


@pytest.mark.parametrize('choice', ['nao', 'legado', 'sem_card'])
def test_triagem_pode_fechar_so_o_chamado(app, choice):
    member, dev = logged_in(app, 1), logged_in(app, 3)
    path = open_ticket(member, 'Revisar relatório').location
    if choice == 'sem_card':
        with app.app_context():
            db.session.delete(TarefaEquipe.query.one())
            db.session.commit()
        form = dev.get(path).text
        assert 'name="concluir_card"' not in form and 'name="versao_card"' not in form
    fields = {'concluir_card': 'nao', 'versao_card': '1'} if choice == 'nao' else {}
    assert triage(app, dev, path, status='concluido', resumo='Relatório validado.', **fields).status_code == 303
    with app.app_context():
        assert ChamadoInterno.query.one().status == 'concluido'
        card = TarefaEquipe.query.one_or_none()
        if choice == 'sem_card':
            assert card is None
        else:
            assert (card.status, card.versao, card.revisado_por_id, card.revisado_em) == ('a_fazer', 1, None, None)


def test_migracao_quadro_importa_a_fila_sem_sobrescrever_trabalho_da_equipe(app):
    migration = ScriptDirectory(str(Path(__file__).resolve().parents[1] / 'migrations')).get_revision('f860ab236ea1')
    with app.app_context():
        for i, status in enumerate(('em_analise', 'em_andamento', 'aguardando_solicitante',
                                    'planejada', 'concluido', 'duplicado', 'em_analise'), 1):
            db.session.add(ChamadoInterno(
                id=i, solicitante_nome='Solicitante', solicitante_tipo='operario', categoria='ajuste',
                titulo=f'Chamado {i}', descricao='Relato original', prioridade='low', status=status,
                responsavel_id=4 if i == 1 else 3, vaga=1 if status in service.STATUS_ATIVOS else None,
            ))
        db.session.flush()
        db.session.add_all([
            TarefaEquipe(chamado_id=7, titulo='Card manual', descricao='Análise interna', status='em_revisao',
                         prioridade='high', responsavel_id=5, entrega='Entrega da equipe'),
            TarefaEquipe(titulo='Tarefa avulsa', descricao='Pedido por telefone', canal_origem='ligacao'),
        ])
        db.session.commit()
        with db.engine.begin() as conn, Operations.context(MigrationContext.configure(conn)):
            migration.module.upgrade()
            migration.module.upgrade()
        assert TarefaEquipe.query.count() == 8
        assert TarefaEquipe.query.filter_by(chamado_id=None).one().titulo == 'Tarefa avulsa'
        cards = TarefaEquipe.query.filter(TarefaEquipe.chamado_id.isnot(None)).order_by(TarefaEquipe.chamado_id).all()
        assert [t.status for t in cards] == [
            'a_fazer', 'em_andamento', 'em_andamento', 'a_fazer', 'concluido', 'concluido', 'em_revisao',
        ]
        assert cards[0].responsavel_id is None  # Dev que não pertence à OA.
        assert all(t.responsavel_id == 3 for t in cards[1:6])
        assert all(t.prioridade == 'low' and t.revisado_em is None for t in cards[:6])
        manual = cards[-1]
        assert (manual.titulo, manual.entrega, manual.responsavel_id) == ('Card manual', 'Entrega da equipe', 5)
        assert not ChamadoInternoEvento.query.count() and not Notificacao.query.count()


def test_dev_priorities_precede_management_and_link_to_scoped_work(app):
    admin, dev = logged_in(app, 2), logged_in(app, 3)
    ticket = open_ticket(admin, 'Erro no formulário').location
    assert triage(app, dev, ticket, status='em_andamento', estimativa_dias=1).status_code == 303
    assert open_ticket(admin, 'Outro chamado').status_code == 303
    with app.app_context():
        failure = AuditoriaUsuario(usuario_nome='Teste', metodo='GET', path='/test', tipo_evento='ACESSO', status_code=500)
        db.session.add(failure)
        db.session.commit()
        error_link = f'/dev?erro={failure.id}'
    page = dev.get('/admin')
    assert page.status_code == 200
    assert page.text.index('Falhas de servidor · 5xx') < page.text.index('Chamados para triagem') < page.text.index('Prioridades da gestão')
    assert error_link in page.text
    assert 'status=em_analise&amp;responsavel_id=sem_responsavel' in page.text
    assert 'status=em_andamento&amp;responsavel_id=3' in page.text
    assert 'Prioridades de desenvolvimento' in dev.get('/dev').text
    assert 'Prioridades de desenvolvimento' not in admin.get('/admin').text
    assert 'azulPriorityQueue' not in logged_in(app, 4).get('/dev').text


def test_azul_analysis_access_and_local_prompt(app):
    app.config["OPENAI_API_KEY"] = ""
    member, dev, outsider = [logged_in(app, i) for i in (1, 3, 4)]
    path = open_ticket(member, "Filtro por equipe", "sugestao").location
    target = path + "/analise-azul"
    assert "Analisar com a Azul" in dev.get(path).text
    assert "Analisar com a Azul" not in member.get(path).text
    for client in (member, outsider):
        assert client.post(target, data={"_csrf_token": TOKEN}).status_code == 403
    assert dev.post(target).status_code == 403
    assert dev.get(target, headers={"Accept": "application/json"}).status_code == 405
    assert message(dev, path, "Confirmar equipes ativas.").status_code == 303
    assert message(dev, path, "Avaliação reservada", "interna").status_code == 303

    response = dev.post(target, data={"_csrf_token": TOKEN}, headers={"Accept": "application/json"})
    assert response.status_code == 200 and "no-store" in response.cache_control
    assert response.json["modo"] == "local"
    assert "Filtro por equipe" in response.json["resumo"]
    assert "Confirmar equipes ativas." in response.json["prompt"]
    assert "critérios de aceitação" in response.json["roteiro"]
    assert "Avaliação reservada" not in response.json["prompt"]
    html = dev.post(target, data={"_csrf_token": TOKEN, "incluir_notas": "1"})
    assert html.status_code == 200 and "Prompt gerado" in html.text and "Avaliação reservada" in html.text
    with app.app_context():
        assert ChamadoInternoEvento.query.count() == 3


def test_azul_sends_only_selected_evidence_and_keeps_triage_unchanged(app, monkeypatch):
    app.config["OPENAI_API_KEY"] = "somente-para-teste"
    member, dev = logged_in(app, 1), logged_in(app, 3)
    path = open_ticket(member, "Relatório sem filtro", descricao="Não lista a equipe. token=valor-reservado",
                       imagens=[image_upload(), image_upload()]).location
    assert message(dev, path, "Nota da investigação", "interna").status_code == 303
    monkeypatch.setattr(azul, "consume_help_quota", lambda user_id: user_id == 3)
    monkeypatch.setattr(azul, "OpenAI", lambda **kwargs: nullcontext(object()))
    calls = []

    def respond(client, **payload):
        calls.append(payload)
        return SimpleNamespace(
            status="completed", output_text=json.dumps({
                "resumo": "O relatório não apresenta a equipe.", "pontos": "Confirmar o filtro aplicado.",
                "roteiro": "Validar o resultado com a equipe do solicitante.",
            }),
        )

    monkeypatch.setattr(azul.metering, "respond", respond)
    target = path + "/analise-azul"
    headers = {"Accept": "application/json"}
    plain = dev.post(target, data={"_csrf_token": TOKEN}, headers=headers)
    assert plain.json["modo"] == "ia" and plain.json["imagens_analisadas"] == 0
    selected = dev.post(target, data={
        "_csrf_token": TOKEN, "incluir_imagens": "1", "incluir_notas": "1",
    }, headers=headers)
    assert selected.json["imagens_analisadas"] == 2
    assert "Nota da investigação" in selected.json["prompt"]
    assert "Validar o resultado" in selected.json["prompt"]
    assert all(not payload["store"] and "tools" not in payload for payload in calls)
    no_images, with_images = [call["input"][0]["content"] for call in calls]
    assert [part["type"] for part in no_images] == ["input_text"]
    assert [part["type"] for part in with_images].count("input_image") == 2
    assert "Nota da investigação" not in no_images[0]["text"]
    assert "valor-reservado" not in with_images[0]["text"]
    assert "Ana Costa" not in with_images[0]["text"]
    with app.app_context():
        assert ChamadoInterno.query.one().status == "em_analise"
        assert ChamadoInternoEvento.query.count() == 2


def test_member_scope_and_evidence(app):
    member, peer, dev, outsider = [logged_in(app, i) for i in (1, 2, 3, 4)]
    assert app.test_client().get(BASE + "/").status_code == 302
    assert outsider.get(BASE + "/").status_code == 403
    assert outsider.get(BASE + "/fila").status_code == 403
    assert member.post(BASE + "/novo", data={"titulo": "Sem token"}).status_code == 403
    assert member.get(BASE + "/fila").status_code == 403
    assert open_ticket(member, "Muitos arquivos", imagens=[image_upload() for _ in range(3)]).status_code == 422
    assert open_ticket(member, "Arquivo inválido", imagens=(BytesIO(b"documento"), "foto.png")).status_code == 422
    created = open_ticket(member, "Exportação interrompida", imagens=[image_upload(), image_upload()])
    assert created.status_code == 303
    path = created.location
    assert peer.get(path).status_code == 404
    assert "Exportação interrompida" not in peer.get(BASE + "/").text
    assert "Exportação interrompida" in dev.get(BASE + "/fila").text
    with app.app_context():
        assert ChamadoInterno.query.count() == 1
        assert ChamadoInternoImagem.query.count() == 2
        image_id = ChamadoInternoImagem.query.first().id
    url = f"{BASE}/anexos/{image_id}"
    for client in (member, dev):
        evidence = client.get(url)
        assert evidence.status_code == 200 and evidence.mimetype == "image/png"
        assert "no-store" in evidence.cache_control
    assert peer.get(url).status_code == 404
    assert outsider.get(url).status_code == 403
    assert message(member, path, "Nota indevida", "interna").status_code == 403
    assert triage(app, member, path, prioridade="high").status_code == 403


@pytest.mark.parametrize(("triage_date", "expected_deadline"), [
    (date(2026, 12, 10), date(2026, 12, 11)),  # quinta conta como primeiro dia útil
    (date(2026, 12, 11), date(2026, 12, 14)),  # sexta conta e o fim de semana é pulado
    (date(2026, 12, 12), date(2026, 12, 15)),  # sábado não conta
])
def test_public_conversation_deadline_history_and_completion(app, monkeypatch, triage_date, expected_deadline):
    monkeypatch.setattr(service, "current_brazil_date", lambda: triage_date)
    member, dev = logged_in(app, 1), logged_in(app, 3)
    path = open_ticket(member, "Relatório mensal interrompido").location
    assert message(dev, path, "Diagnóstico reservado", "interna").status_code == 303
    assert "Diagnóstico reservado" not in member.get(path).text
    assert "Diagnóstico reservado" in dev.get(path).text
    assert triage(app, dev, path, status="aguardando_solicitante", resumo="Qual filtro foi usado?").status_code == 303
    assert "Qual filtro foi usado?" in member.get(path).text
    assert message(member, path, "Filtro do mês atual.").status_code == 303
    with app.app_context():
        assert ChamadoInterno.query.one().status == "em_analise"
    assert triage(app, dev, path, status="em_andamento", estimativa_dias="2", prioridade="high").status_code == 303
    with app.app_context():
        assert ChamadoInterno.query.one().previsao == expected_deadline
    assert triage(app, dev, path, versao=1, prioridade="low").status_code == 409
    assert triage(app, dev, path, estimativa_dias="4").status_code == 422
    assert triage(app, dev, path, estimativa_dias="4", justificativa="Ajuste da exportação.").status_code == 303
    with app.app_context():
        ticket = ChamadoInterno.query.one()
        assert ticket.estimativa_dias == 4 and ticket.prioridade == "high" and ticket.novidade
        due = ticket.previsao.strftime("%d/%m/%Y")
    detail = member.get(path).text
    assert due in detail and "Ajuste da exportação." in detail and "Davi Silva" in detail
    assert triage(app, dev, path, status="concluido").status_code == 422
    assert triage(app, dev, path, status="concluido", resumo="Exportação corrigida e validada.").status_code == 303
    assert "Exportação corrigida e validada." in member.get(path).text
    with app.app_context():
        ticket = ChamadoInterno.query.one()
        assert ticket.concluido_em and ticket.vaga is None and not ticket.novidade


@pytest.mark.parametrize("use_skybox", [False, True])
def test_completion_report_is_private_and_notifies_requester(app, monkeypatch, use_skybox):
    member, peer, dev, outsider = [logged_in(app, i) for i in (1, 2, 3, 4)]
    path = open_ticket(member, "Melhoria no filtro", "sugestao").location
    target = f"{path}/relatorios"
    report_file = BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    writer.write(report_file)
    pdf = report_file.getvalue()

    def publish(client, contents=pdf, token=TOKEN):
        return client.post(target, data={"relatorio": (BytesIO(contents), "melhoria.pdf"), "_csrf_token": token})

    assert publish(dev).status_code == 422
    assert triage(app, dev, path, status="concluido", resumo="Filtro entregue.").status_code == 303
    assert "Publicar PDF" in dev.get(path).text
    assert "Relatórios de conclusão" not in member.get(path).text
    assert publish(member).status_code == 403
    assert publish(dev, token="inválido").status_code == 403
    assert publish(dev, b"arquivo invalido").status_code == 422
    assert publish(dev, b"0" * (service.MAX_REPORT_BYTES + 256 * 1024)).status_code == 413

    monkeypatch.setattr(service, "skybox_enabled", lambda: use_skybox)
    if use_skybox:
        def unavailable(*args, **kwargs):
            raise skybox.SkyboxError("Falha simulada no upload.")

        monkeypatch.setattr(service, "upload_file_to_skybox", unavailable)
        assert publish(dev).status_code == 503
        with app.app_context():
            assert ChamadoInternoRelatorio.query.count() == 0
            assert not ChamadoInterno.query.one().novidade

        def upload(file, remote_path, **kwargs):
            assert file.mimetype == "application/pdf" and file.stream.read() == pdf
            assert remote_path.startswith(f"suporte-interno/chamados/{path.rsplit('/', 1)[1]}/")
            return skybox.build_skybox_marker(remote_path)

        def download(marker, range_header, *, as_attachment):
            assert skybox.is_skybox_path(marker) and as_attachment
            return app.response_class(pdf)

        monkeypatch.setattr(service, "upload_file_to_skybox", upload)
        monkeypatch.setattr(routes, "stream_skybox_file", download)

    published = publish(dev)
    assert published.status_code == 303 and published.location.endswith("#relatorios-conclusao")
    with app.app_context():
        report = ChamadoInternoRelatorio.query.one()
        assert bool(report.arquivo_path) == use_skybox
        assert report.dados == (None if use_skybox else pdf)
        assert ChamadoInterno.query.one().novidade
        download_url = f"{target}/{report.id}"
    detail = member.get(path).text
    assert "Baixar melhoria.pdf" in detail and "Relatório de conclusão publicado" in detail
    assert "Publicar PDF" not in detail
    assert peer.get(download_url).status_code == 404
    assert outsider.get(download_url).status_code == 403
    for client in (member, dev):
        response = client.get(download_url)
        assert response.status_code == 200 and response.data == pdf
        assert response.mimetype == "application/pdf"
        assert response.headers["Content-Disposition"] == "attachment; filename=melhoria.pdf"
        assert "no-store" in response.cache_control


def test_two_slots_queue_order_and_planned_suggestions(app):
    member, dev = logged_in(app, 1), logged_in(app, 3)
    suggestion = open_ticket(member, "Adicionar filtro de equipe", "sugestao").location
    assert '1 de 2 chamados ativos' in member.get(BASE + '/').text
    bug = open_ticket(member, "Erro na tela de filtros").location
    page = member.get(BASE + '/').text
    assert '2 de 2 chamados ativos' in page and 'Limite atingido' in page
    assert 'Quadro da equipe' not in page
    assert open_ticket(member, "Terceiro chamado").status_code == 409
    assert message(member, bug, "Complemento do relato.").status_code == 303
    assert triage(app, dev, suggestion, prioridade="high").status_code == 303
    queue = dev.get(BASE + "/fila").text
    assert queue.index("Erro na tela de filtros") < queue.index("Adicionar filtro de equipe")
    assert triage(app, dev, suggestion, status="planejada").status_code == 303
    assert open_ticket(member, "Outro chamado da equipe", "ajuste").status_code == 303
    queue = dev.get(BASE + "/fila").text
    assert queue.index("Outro chamado da equipe") < queue.index("Adicionar filtro de equipe")
    recovery = dev.get(BASE + "/fila?page=5&status=planejada", follow_redirects=True)
    assert len(recovery.history) == 1
    assert recovery.request.args["status"] == "planejada"
    assert "Adicionar filtro de equipe" in recovery.text and "Outro chamado da equipe" not in recovery.text
    with app.app_context():
        assert ChamadoInterno.query.filter(ChamadoInterno.vaga.is_not(None)).count() == 2
        assert ChamadoInterno.query.count() == TarefaEquipe.query.count() == 3


def test_duplicate_requester_receives_resolution_privately(app):
    first, second, dev = [logged_in(app, i) for i in (1, 2, 3)]
    original = open_ticket(first, "Travamento na exportação").location
    duplicate = open_ticket(second, "Mesmo travamento no relatório").location
    assert message(dev, original, "Observação restrita da investigação", "interna").status_code == 303
    assert triage(app, dev, duplicate, status="duplicado", duplicado_de_id=original.rsplit("/", 1)[1]).status_code == 303
    assert triage(app, dev, original, status="em_andamento", estimativa_dias=1).status_code == 303
    assert triage(app, dev, original, status="concluido", resumo="Correção disponibilizada.",
                  concluir_card="sim", versao_card="1").status_code == 303
    assert second.get(original).status_code == 404
    detail = second.get(duplicate).text
    assert "Observação restrita da investigação" not in detail
    with app.app_context():
        linked = db.session.get(ChamadoInterno, int(duplicate.rsplit("/", 1)[1]))
        assert linked.status == "concluido" and linked.concluido_em
        card = TarefaEquipe.query.filter_by(chamado_id=int(original.rsplit("/", 1)[1])).one()
        assert card.status == 'concluido' and card.revisado_por_id == 3 and card.responsavel_id is None
        assert TarefaEquipe.query.filter_by(chamado_id=linked.id).one().status == 'a_fazer'


def test_concurrent_requests_for_the_last_slot(app):
    start = Barrier(4)
    assert open_ticket(logged_in(app, 1), "Primeira vaga").status_code == 303

    def submit(index):
        with app.app_context():
            member = db.session.get(Usuario, 1)
            start.wait(timeout=10)
            try:
                service.create_ticket(member, titulo=f"Pedido {index}", categoria="ajuste", descricao="Mesmo usuário.")
                return True
            except service.ConflictError:
                return False

    with ThreadPoolExecutor(max_workers=4) as executor:
        assert sum(executor.map(submit, range(4))) == 1
    with app.app_context():
        assert sorted(row.vaga for row in ChamadoInterno.query.all()) == [1, 2]
        assert sorted(t.chamado_id for t in TarefaEquipe.query.all()) == sorted(c.id for c in ChamadoInterno.query.all())


def test_requester_sidebar_counts_each_unread_public_update(app):
    member, peer, dev = [logged_in(app, i) for i in (1, 2, 3)]
    first = open_ticket(member, "Primeiro chamado").location
    second = open_ticket(member, "Segundo chamado").location
    other = open_ticket(peer, "Chamado de outra conta").location
    assert "data-suporte-contador" not in member.get("/treinamentos").text

    assert message(member, first, "Mais detalhes do solicitante.").status_code == 303
    assert message(dev, first, "Conversa interna.", "interna").status_code == 303
    assert "data-suporte-contador" not in member.get("/treinamentos").text

    assert message(dev, first, "Primeiro retorno.").status_code == 303
    assert message(dev, first, "Segundo retorno.").status_code == 303
    assert message(dev, second, "Outra atualização.").status_code == 303
    assert message(dev, other, "Atualização de outro solicitante.").status_code == 303
    assert member.head(first).status_code == 200
    assert "data-suporte-contador>3</span>" in member.get("/treinamentos").text
    assert "data-suporte-contador>1</span>" in peer.get(BASE + "/").text
    assert "2 atualizações não lidas" in member.get(BASE + "/").text

    assert "data-suporte-contador>1</span>" in member.get(first).text
    assert "data-suporte-contador" not in member.get(second).text
    assert message(dev, first, "Retorno após a leitura.").status_code == 303
    assert "data-suporte-contador>1</span>" in member.get(BASE + "/").text


def test_dev_sidebar_counts_tickets_awaiting_triage(app):
    member, peer, dev, outsider, other_dev = [logged_in(app, i) for i in (1, 2, 3, 4, 5)]
    suggestion = open_ticket(member, "Novo filtro", "sugestao").location
    open_ticket(member, "Erro ao exportar")
    open_ticket(peer, "Ajustar relatório", "ajuste")

    assert "data-suporte-contador" not in member.get("/treinamentos").text
    assert "sidebar-suporte" not in outsider.get("/treinamentos").text
    queue = dev.get(BASE + "/fila").text
    assert "data-suporte-contador>3</span>" in queue
    assert queue.count(">Aguardando triagem</span>") == 3
    assert "3 chamados aguardando triagem" in queue
    assert "data-suporte-contador>3</span>" in other_dev.get("/treinamentos").text

    assert "data-suporte-contador>3</span>" in dev.get(suggestion).text
    assert triage(app, dev, suggestion, status="em_andamento").status_code == 422
    assert "data-suporte-contador>3</span>" in dev.get(BASE + "/fila").text

    assert triage(app, dev, suggestion).status_code == 303
    queue = other_dev.get(BASE + "/fila").text
    assert "data-suporte-contador>2</span>" in queue
    assert queue.count(">Aguardando triagem</span>") == 2
    assert "data-suporte-contador>1</span>" in member.get(BASE + "/").text


def test_dev_requester_sees_updates_and_head_keeps_notification(app):
    requester, dev = logged_in(app, 5), logged_in(app, 3)
    path = open_ticket(requester, "Revisar exportação", "ajuste").location
    assert message(dev, path, "O ajuste está em análise.").status_code == 303
    assert requester.head(path).status_code == 200
    queue = requester.get(BASE + "/fila").text
    assert "1 chamado aguardando triagem, 1 atualização não lida" in queue
    assert "data-suporte-contador>2</span>" in queue
    assert "Nova atualização" in requester.get(BASE + "/").text
    assert "O ajuste está em análise." in requester.get(path).text
    assert "Nova atualização" not in requester.get(BASE + "/").text


@pytest.mark.parametrize("vigilancia_enabled", [True, False])
def test_legacy_report_flow_is_retired_and_internal_support_remains_available(app, vigilancia_enabled):
    app.config["VIGILANCIA_UI_ENABLED"] = vigilancia_enabled
    with app.app_context():
        reporter = db.session.get(Usuario, 2)
        reporter.tipo_usuario = "regional"
        reporter.trabalha_oceano_azul = False
        db.session.add(FeedbackTopico(
            id=1, uvis_usuario_id=2, uvis_nome=reporter.nome_uvis, criado_por_id=2,
            criado_por_nome=reporter.nome_uvis, titulo="Relato arquivado", descricao="Histórico antigo",
            categoria="bug", setor_suporte="tecnico",
        ))
        db.session.commit()

    dev, regional = logged_in(app, 3), logged_in(app, 2)
    for client in (dev, regional):
        library = client.get("/treinamentos")
        assert library.status_code == 200
        for label in ("Reportar bug", "Caixa de bugs", "Bugs reportados", "guia-reporte-acompanhamento-bugs"):
            assert label not in library.text
        assert client.get("/treinamentos/arquivos/guia-reporte-acompanhamento-bugs").status_code == 403
        for path in ("/bugs", "/bugs/ajuda", "/bugs/novo", "/bugs/1/acompanhar", "/feedback",
                     "/feedback/1", "/feedback/1/status", "/feedback/anexos/1", "/feedback/notificacoes/status"):
            assert client.get(path).status_code == 404, path
        for path in ("/bugs/novo", "/feedback/novo?tipo=bug", "/feedback/1/comentar", "/feedback/1/corrigir"):
            assert client.post(path, data={"_csrf_token": TOKEN}).status_code == 404, path

    assert dev.get(BASE + "/fila").status_code == 200
    assert regional.get(BASE + "/").status_code == 403
    member = logged_in(app, 1)
    assert "Suporte e melhorias" in member.get(BASE + "/").text
    assert open_ticket(member, "Chamado na central atual").status_code == 303
    assert "Chamado na central atual" in dev.get(BASE + "/fila").text
    with app.app_context():
        assert FeedbackTopico.query.one().titulo == "Relato arquivado"
