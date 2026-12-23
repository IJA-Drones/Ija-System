"""Voice-only controls. Execution and field values stay in the originating page."""
from flask import jsonify

from app.modules.chatbot import navigation_catalog, scope, settings
from app.modules.gestao_ti.permissions import can_access_endpoint

# Each page has a corresponding, reviewed set of controls in azul-actions.js.
EXAMPLES = {
    'estoque_listar': 'Diga “filtre por status reservada” ou “clique em Nova peça”.',
    'estoque_novo': 'Diga “preencha modelo da peça com hélice” ou “coloque três em quantidade”.',
    'kanban': 'Diga “clique em Filtros” e depois “filtre por minhas tarefas”.',
    'nova_tarefa': 'Diga “preencha o título com revisar a tela” ou “preencha a descrição”.',
    'agenda': 'Diga “clique em Filtros” ou “clique em Hoje”.',
    'admin_dashboard': 'Você pode selecionar um status e depois dizer “aplique os filtros”.',
    'listar_clientes': 'Você pode escolher a ordenação e depois dizer “clique em Filtrar”.',
    'dev_dashboard': 'Diga “clique na aba Erros” ou “clique na aba Operação”.',
}
_DRAFT_FORMS = {'estoque_novo': 'main.estoque_novo', 'nova_tarefa': 'suporte_interno.nova_tarefa'}

# These phrases are eligible for narration. Never sign a DOM label, field value
# or user-provided string as feedback for an action.
_FEEDBACK = {
    'filled': 'Preenchi o campo. Confira o valor na tela.',
    'selected': 'Pronto, ajustei a seleção.',
    'clicked': 'Pronto, acionei o botão.',
    'confirm': 'Esse campo já tem conteúdo. Diga “confirmo a substituição” para trocar o valor ou “cancelar”.',
    'cancelled': 'Tudo bem, não fiz a alteração.',
    'expired': 'Essa escolha expirou. Peça novamente o preenchimento.',
    'value': 'Qual valor devo colocar nesse campo? Você também pode dizer “cancelar”.',
    'ambiguous': 'Encontrei mais de uma opção. Repita o pedido com o nome completo que aparece na tela.',
    'invalid': 'Esse valor não é válido para o campo. Confira o formato ou as opções disponíveis.',
    'changed': 'A tela mudou ou o controle está indisponível. Confira a página e peça de novo.',
    'draft': 'Há um rascunho nessa página. Guarde o texto antes de mudar de tela.',
    'manual': 'Consigo preparar os campos. Para salvar, enviar, baixar ou excluir, use o controle da própria tela.',
    'single': 'Posso fazer uma coisa por vez. Diga o nome do campo e o valor, ou o botão que devo acionar.',
}


def page_id(user, path, destinations=None):
    if not path or not scope.can_use_voice(user):
        return None
    if destinations is None:
        destinations = navigation_catalog.screens(user)
    for key, entry in destinations.items():
        if key in EXAMPLES and entry['url'] == path:
            if key in _DRAFT_FORMS and not can_access_endpoint(user, _DRAFT_FORMS[key], 'POST'):
                return None
            return key
    return None


def feedback(user, payload, channel, key):
    """Return a fixed acknowledgement only. This endpoint cannot operate the UI."""
    if (channel != 'sistema' or payload.get('voice') is not True or not payload.get('chat_key')
            or not settings.audio_flags(user)['conversation_enabled']):
        return jsonify(answer='Comandos de voz indisponíveis neste acesso.'), 403
    page = page_id(user, payload.get('page'))
    if not page:
        return jsonify(answer='Comandos indisponíveis nessa tela.'), 403
    code = payload.get('feedback')
    if (not isinstance(code, str) or code not in (*_FEEDBACK, 'help', 'missing')
            or payload.get('history') or 'screen' in payload):
        return jsonify(answer='Comando de voz inválido.'), 400
    if code == 'help':
        answer = EXAMPLES[page]
    elif code == 'missing':
        answer = 'Não encontrei esse controle disponível. ' + EXAMPLES[page]
    else:
        answer = _FEEDBACK[code]
    result = jsonify(answer=answer, mode='action', links=[], chat_key=key)
    result.headers['Cache-Control'] = 'private, no-store'
    return result
