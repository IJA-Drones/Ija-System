from types import SimpleNamespace
from unittest.mock import patch

import pytest
from flask import Flask
from flask_login import AnonymousUserMixin

from app.extensions import db
from app.models import CentralTiUsuarioConfiguracao, CentralTiUsuarioSelecao
from app.modules.chatbot import practical
from app.modules.chatbot.navigation_catalog import screens
from app.modules.suporte_interno.routes import bp as support
from tests.test_screen_guide import guide_app


@pytest.mark.parametrize('intern', [False, True])
def test_dev_screens_are_real_internal_get_pages_with_or_without_prebuilt_groups(guide_app, intern):
    app = guide_app.app
    app.register_blueprint(support)
    user = guide_app.users['dev']
    user.estagiario_dev = intern
    user.trabalha_oceano_azul = user.trabalha_agro = True
    with app.test_request_context('/api/azul/ajuda', method='POST'):
        destinations = screens(user)
        groups = practical.catalog(user)
        with patch.object(practical, 'catalog') as rebuild:
            assert screens(user, groups) == destinations
            rebuild.assert_not_called()
        assert {'dev_dashboard', 'admin_dashboard', 'inicio', 'treinamentos', 'azul_chat',
                'azul_settings', 'kanban', 'financeiro_central', 'admin_agro'} <= destinations.keys()
        assert destinations['agro_contas_pagar_listar']['area'] == 'financeiro'
        adapter = app.url_map.bind('localhost')
        for key, item in destinations.items():
            assert item['id'] == key and item['title']
            assert item['module'].split('.')[0] == item['area']
            assert item['area'] in {'sistema', 'prefeitura', 'financeiro', 'agro'}
            assert item['url'].startswith('/') and not item['url'].startswith(('/api/', '//'))
            assert '?' not in item['url'] and '#' not in item['url']
            endpoint, _ = adapter.match(item['url'], method='GET')
            support_endpoints = {'kanban':'suporte_interno.quadro', 'nova_tarefa':'suporte_interno.nova_tarefa'}
            assert endpoint == support_endpoints.get(key, 'main.' + key)


def test_no_catalog_for_other_roles_or_revoked_chat_access(guide_app):
    with guide_app.app.test_request_context():
        user = guide_app.users['dev']
        groups = practical.catalog(user)
        for other in (guide_app.users['admin'], guide_app.users['gestor_ti'], guide_app.users['operario']):
            other.estagiario_dev = True
            assert screens(other, groups) == {}
        assert screens(AnonymousUserMixin(), groups) == {}
        with patch('app.modules.chatbot.scope.can_access_endpoint', return_value=False):
            assert screens(user, groups) == {}


def test_visibility_and_membership_checks_apply_to_existing_groups(guide_app):
    app = guide_app.app
    app.register_blueprint(support)
    user = guide_app.users['dev']
    user.trabalha_oceano_azul = user.trabalha_agro = True
    with app.test_request_context():
        groups = practical.catalog(user)
        assert {'kanban', 'vigilancia', 'admin_agro'} <= screens(user, groups).keys()
        user.trabalha_oceano_azul = user.trabalha_agro = False
        app.config['VIGILANCIA_UI_ENABLED'] = False
        destinations = screens(user, groups)
        assert 'kanban' not in destinations
        assert 'vigilancia' not in destinations
        assert not any(item['area'] == 'agro' for item in destinations.values())


def test_personal_permissions_limit_both_the_destinations_and_area_dashboards(guide_app):
    app = guide_app.app
    app.config['CENTRAL_TI_USER_PERMISSIONS_ENABLED'] = True
    user = guide_app.users['dev']
    db.session.add(CentralTiUsuarioConfiguracao(usuario_id=user.id, versao=1))
    for code in ('area:sistema', 'sistema.estoque.consultar', 'area:agro', 'agro.clientes.consultar'):
        db.session.add(CentralTiUsuarioSelecao(usuario_id=user.id, codigo=code))
    db.session.commit()
    with app.test_request_context():
        destinations = screens(user)
        assert {'estoque_listar', 'agro_clientes_listar'} <= destinations.keys()
        assert not {'estoque_novo', 'dev_dashboard', 'admin_agro', 'financeiro_central'} & destinations.keys()


def test_only_reviewed_destinations_with_canonical_paths_are_accepted(guide_app):
    groups = [dict(id='sistema.estoque', functions=[
        dict(id='estoque_listar', url='/estoque?export=1'),
        dict(id='estoque_novo', url='//example.org/estoque/novo'),
        dict(id='estoque_importar', url='/api/azul/ajuda'),
        dict(id='estoque_importar_modelo', url='/estoque/importar/modelo'),
    ])]
    with guide_app.app.test_request_context():
        destinations = screens(guide_app.users['dev'], groups)
        assert not any(item['module'] == 'sistema.estoque' for item in destinations.values())


def test_unavailable_pages_post_only_and_api_routes_do_not_become_destinations():
    app = Flask(__name__)
    app.add_url_rule('/inicio', 'main.inicio', lambda: '', methods=['POST'])
    app.add_url_rule('/api/treinamentos', 'main.treinamentos', lambda: '')
    user = SimpleNamespace(is_authenticated=True, tipo_usuario='dev')
    with app.test_request_context():
        assert screens(user, []) == {}
