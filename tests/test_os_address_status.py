"""Address reopening permissions and transactional audit evidence."""
import re
from unittest.mock import patch

import pytest

from app.extensions import db
from app.models import AuditoriaUsuario, OrdemServico, Solicitacao, Usuario
from app.modules.auditoria.recorder import register_audit
from app.modules.piloto_os import service
from test_sprint1_workflows import app, client


@pytest.mark.parametrize('role,allowed', [
    ('dev', True), ('diretor', True), ('admin', False), ('operario', False),
])
def test_admin_address_status_is_saved_only_for_authorized_roles_and_audited(app, role, allowed):
    with app.app_context():
        db.session.get(Usuario, 1).tipo_usuario = role
        solicitacao = db.session.get(Solicitacao, 1)
        solicitacao.status = 'CONCLUIDO'
        solicitacao.endereco_bloqueado = True
        db.session.add(OrdemServico(solicitacao_id=1, equipe_id=1,
                                    situacao_aplicacao='APENAS MONITORADO'))
        db.session.commit()
    register_audit(app)
    c = client(app, 1)
    response = c.get('/admin/os/1/formulario')
    assert response.status_code == 200
    checkbox = re.search(r'<input[^>]*id="endereco_concluido"[^>]*>', response.text).group()
    assert ('disabled' not in checkbox) == allowed

    # Keep this test focused on the existing admin save path and real DB/audit hooks.
    with patch.object(service, '_aplicar_campos_formulario'):
        assert c.post('/admin/os/1/formulario', data={}).status_code == 302
    with app.app_context():
        assert db.session.get(Solicitacao, 1).endereco_bloqueado == (not allowed)
        events = AuditoriaUsuario.query.filter_by(objeto_tipo='solicitacoes', objeto_id='1',
                                                  tipo_evento='EDICAO').all()
        changes = [event for event in events if 'endereco_bloqueado' in event.detalhes['campos']]
        assert len(changes) == int(allowed)
        if allowed:
            event = changes[0]
            assert event.usuario_id == 1
            assert event.tipo_usuario == role
            assert event.criado_em is not None
            assert event.detalhes['campos']['endereco_bloqueado'] == {'antes': True, 'depois': False}
            # Reloaded form reflects the persisted state.
    if allowed:
        checkbox = re.search(r'<input[^>]*id="endereco_concluido"[^>]*>',
                             c.get('/admin/os/1/formulario').text).group()
        assert 'checked' not in checkbox
