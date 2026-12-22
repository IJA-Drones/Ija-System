"""O layout não depende da disponibilidade das contagens da barra de navegação."""
from unittest.mock import patch

import pytest
from flask import abort, template_rendered
from sqlalchemy import text

from app.extensions import db
from tests.test_municipal_isolation import municipal


@pytest.fixture
def admin_contexts(municipal):
    contexts = []

    def capture(sender, template, context, **kwargs):
        if template.name == "admin.html":
            contexts.append(context)

    with template_rendered.connected_to(capture, municipal.app):
        yield contexts


def test_normal_navigation_count_keeps_user_scope(municipal, admin_contexts):
    municipal.login("covisa", 1)
    assert municipal.client.get("/admin").status_code == 200
    context, = admin_contexts
    # A base tem uma notificação para cada um dos dois usuários de municípios distintos.
    assert context["notif_count"] == 1


def test_admin_keeps_edit_controls_when_navigation_query_fails(municipal, admin_contexts):
    m = municipal
    m.login("dev")

    def fail_query(_user):
        # Provoca um erro SQL na mesma sessão que atende o GET, já após carregar os pedidos.
        return db.session.execute(text("SELECT COUNT(*) FROM contador_inexistente")).scalar()

    with patch("app.core.templating.count_denuncias_alerta", side_effect=fail_query) as counter, \
         patch.object(db.session, "rollback", wraps=db.session.rollback) as rollback:
        response = m.client.get("/admin")
        counter.assert_called_once()
        rollback.assert_called()

    assert response.status_code == 200
    assert 'data-edit-inline-save="true"' in response.text
    context, = admin_contexts
    assert context["pedidos"] and context["is_editable"]
    assert callable(context["is_admin_solicitacao_quadra"])
    assert callable(context["is_solicitacao_quadra"])
    for key in ("notif_count", "limpeza_alertas_operacionais_count", "limpeza_alertas_admin_count", "denuncias_nav_count"):
        assert context[key] == 0
    assert db.session.execute(text("SELECT 1")).scalar() == 1


@pytest.mark.parametrize("role", ["dev", "uvis"])
def test_error_layout_keeps_original_status_without_dashboard_queries(municipal, role):
    m = municipal
    m.app.add_url_rule("/erro-isolado", "erro_isolado", lambda: abort(403))
    m.login(role)
    with patch.dict(m.app.view_functions, {"auth.login": lambda: abort(403)}), \
         patch("app.core.templating.missing_unread_count_expression") as counter:
        for path, expected in ("/erro-isolado", 403), ("/login", 403), ("/rota-inexistente", 404):
            response = m.client.get(path)
            assert response.status_code == expected
            assert "error-page-bg" in response.text
        counter.assert_not_called()
