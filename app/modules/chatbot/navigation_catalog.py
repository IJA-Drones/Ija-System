"""Internal HTML destinations available to the current DEV account."""
import re

from flask import current_app, url_for
from werkzeug.routing import BuildError

from app.modules.agro.service import can_access_agro_panel
from app.modules.chatbot import practical, scope
from app.modules.gestao_ti.navigation import SCREENS
from app.modules.gestao_ti.permissions import active_configuration, can_access_endpoint, has_permission
from app.modules.suporte_interno import quadro_azul
from app.shared.access import can_access_financeiro_panel
from app.shared.interface_visibility import interface_endpoint_visible, interface_module_visible


def screens(user, groups=None):
    """Reuse practical.catalog groups generated on the server for this request."""
    if not scope.can_use_voice(user):
        return {}

    result = {}

    def add(key, title, module, *, endpoint=None, expected_url=None):
        endpoint = endpoint or 'main.' + key
        if endpoint not in current_app.view_functions or not interface_endpoint_visible(endpoint):
            return
        params = {'empresa_slug': 'ija'} if key.startswith('financeiro_empresa_') else {}
        if not can_access_endpoint(user, endpoint, 'GET', args=params):
            return
        try:
            path = url_for(endpoint, _method='GET', **params)
        except BuildError:
            return
        # Never forward a supplied URL or carry over query parameters (e.g. export).
        if expected_url is not None and path != expected_url:
            return
        if not re.fullmatch(r'/[A-Za-z0-9_/-]+', path) or '//' in path or path.startswith('/api/'):
            return
        result[key] = dict(id=key, title=title, url=path, module=module, area=module.split('.')[0])

    agro = can_access_agro_panel(user)
    finance = can_access_financeiro_panel(user)
    if groups is None:
        groups = practical.catalog(user)
    for group in groups:
        module = group['id']
        if not interface_module_visible(module):
            continue
        if (module.startswith('agro.') and not agro) or (module.startswith('financeiro.') and not finance):
            continue
        # SCREENS is the reviewed set of HTML pages, excluding APIs and files.
        functions = {item['id']: item['url'] for item in group['functions']}
        for key, title in SCREENS.get(module, ()):
            if key in functions:
                add(key, title, module, expected_url=functions[key])

    add('inicio', 'Página inicial', 'sistema.inicio')
    add('azul_settings', 'Configurações da Azul', 'sistema.azul')
    add('azul_chat', 'Conversa com a Azul', 'sistema.azul')
    add('treinamentos', 'Treinamentos', 'sistema.treinamentos')
    if quadro_azul.permitido(user):
        add('kanban', 'Kanban da equipe', 'sistema.kanban', endpoint=quadro_azul.QUADRO)
        add('nova_tarefa', 'Nova tarefa', 'sistema.kanban', endpoint='suporte_interno.nova_tarefa')
    if finance:
        add('financeiro_central', 'Central financeira', 'financeiro.central')
    # main.admin_agro redirects partial profiles to a different screen.
    if agro and (active_configuration(user) is None or all(
        has_permission(user, f'agro.{module}.consultar')
        for module in ('clientes', 'comercial', 'contratos', 'talentos', 'equipes', 'equipamentos', 'os')
    )):
        add('admin_agro', 'Painel Agro', 'agro.painel')
    return result
