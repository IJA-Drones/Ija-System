"""Menu renderizado pelos templates reais em SQLite em memória."""
from html.parser import HTMLParser

import pytest

from app.core.sidebar import CHAVE
from app.modules.chatbot import settings
from app.routes import suporte_interno_bp
from tests import test_central_ti_permissions as ti


@pytest.fixture
def portal():
    case = ti.CentralTiPermissionsTests()
    case.setUp()
    try:
        case.app.register_blueprint(suporte_interno_bp)
        settings.policy()
        case.users['diretor'].trabalha_oceano_azul = True
        yield case
    finally:
        case.tearDown()


class Menu(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.groups = []
        self.links = {}
        self.blocked = set()
        self.guide = None
        self.feed(html)
        assert self.guide == self.links['treinamentos'] == 'ajuda'

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'li':
            group = attrs.get('data-menu-group')
            if self.groups:
                assert group is None
            else:
                assert group in {'inicio', 'operacao', 'territorio', 'equipes', 'frota', 'administracao',
                                 'tecnologia', 'materiais', 'manutencao', 'usuarios',
                                 'ajuda', 'campo', 'vigilancia', 'financeiro', 'original'}
            self.groups.append(group)
        elif tag == 'a':
            key = attrs['data-menu-key']
            assert CHAVE.fullmatch(key) and key not in self.links
            self.links[key] = self.groups[0]
            if attrs.get('data-ti-allowed') == 'false':
                self.blocked.add(key)
        elif 'data-screen-guide-open' in attrs:
            self.guide = self.groups[0]

    def handle_endtag(self, tag):
        if tag == 'li':
            self.groups.pop()


@pytest.mark.parametrize('role, path, context, expected', [
    ('dev', '/treinamentos', 'prefeitura', {
        'dev_dashboard': 'tecnologia', 'admin_logs_usuarios': 'tecnologia', 'backups_list_page': 'tecnologia',
        'dev_video_uploads': 'tecnologia', 'central_ti': 'tecnologia', 'admin_usuarios_listar': 'usuarios',
        'listar_equipamentos': 'materiais', 'estoque_listar': 'materiais', 'veiculos_menu': 'frota',
        'configuracoes': 'administracao', 'equipamentos_manutencao': 'manutencao'}),
    ('diretor', '/treinamentos', 'prefeitura', {
        'mapa_relatorio': 'territorio', 'suporte_interno': 'ajuda', 'azul_chat': 'ajuda',
        'configuracoes': 'administracao', 'listar_pilotos': 'equipes',
        'equipamentos_manutencao': 'manutencao', 'admin_historico_os': 'operacao'}),
    ('piloto', '/treinamentos', 'prefeitura', {
        'piloto_veiculos': 'frota', 'piloto_veiculos_abrir_turno': 'campo'}),
    ('uvis', '/treinamentos', 'prefeitura', {'uvis_acesso_operacional': 'equipes'}),
    ('admin', '/agro/treinamentos', 'agro', {
        'agro_os_listar': 'original', 'agro_orcamentos_listar': 'original', 'agro_clientes_listar': 'original'}),
    ('financeiro_admin', '/financeiro/empresas/ija', 'financeiro', {
        'financeiro_empresa_comercial_orcamentos': 'original', 'financeiro_empresa_comercial_contratos': 'original',
        'agro_contas_receber_listar': 'financeiro', 'agro_contas_receber_listar_recebivel': 'financeiro'}),
])
def test_links_keep_their_group_and_distinct_keys(portal, role, path, context, expected):
    portal.login(role)
    html = portal.sidebar(portal.client.get(path))
    assert f'data-sidebar-context="{context}"' in html
    menu = Menu(html)
    assert menu.links['dashboard'] == 'inicio'
    assert ('mapa_relatorio' in menu.links) == (context == 'prefeitura')
    assert ('agro_os_listar' in menu.links) == (context == 'agro')
    assert ('financeiro_empresa' in menu.links) == (context == 'financeiro')
    assert expected.items() <= menu.links.items()
    assert not menu.blocked.intersection(expected)


def test_revoked_link_remains_blocked_with_the_same_key(portal):
    portal.login('piloto')
    portal.configure('piloto', ['prefeitura.relatorios.consultar'])
    allowed = Menu(portal.sidebar(portal.client.get('/treinamentos')))
    assert allowed.links['relatorios'] == 'operacao'
    assert 'relatorios' not in allowed.blocked
    portal.configure('piloto')
    revoked = Menu(portal.sidebar(portal.client.get('/treinamentos')))
    assert 'relatorios' in revoked.blocked
    assert portal.client.get('/relatorios').status_code == 403
