"""Preserve existing reasons and reject a lossy downgrade on PostgreSQL."""
import os
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory

from app.models import Solicitacao


@pytest.mark.parametrize('backend', ['sqlite', 'postgresql'])
def test_explanations_over_255_chars_round_trip_without_data_loss(backend):
    target = 'sqlite://'
    if backend == 'postgresql':
        target = os.environ.get('IJA_SOLICITACAO_TEST_POSTGRES_URL')
        if not target:
            pytest.skip('Defina IJA_SOLICITACAO_TEST_POSTGRES_URL para usar PostgreSQL temporário.')
        url = sa.engine.make_url(target)
        assert url.get_backend_name() == backend and url.database.startswith('ija_solicitacao_test')
    graph = ScriptDirectory(str(Path(__file__).resolve().parents[1] / 'migrations'))
    migration = graph.get_revision('37b26cfa091d').module
    assert isinstance(Solicitacao.justificativa.type, sa.Text)
    engine = sa.create_engine(target)
    try:
        with engine.begin() as connection, Operations.context(MigrationContext.configure(connection)):
            # Use only a session-local table. Never alter existing application tables.
            connection.exec_driver_sql('CREATE TEMP TABLE solicitacoes (id INTEGER PRIMARY KEY, justificativa VARCHAR(255))')
            connection.exec_driver_sql("INSERT INTO solicitacoes VALUES (1, 'Anterior'), (2, NULL)")
            update = sa.text('UPDATE solicitacoes SET justificativa=:value WHERE id=2')
            reason = 'Recomendação de voo.\n' * 30
            if backend == 'postgresql':
                with pytest.raises(sa.exc.DataError), connection.begin_nested():
                    connection.execute(update, dict(value=reason))
            migration.upgrade()
            assert connection.scalar(sa.text('SELECT justificativa FROM solicitacoes WHERE id=2')) is None
            connection.execute(update, dict(value=reason))
            if backend == 'postgresql':
                with pytest.raises(RuntimeError, match='preservar'):
                    migration.downgrade()
            assert connection.scalar(sa.text('SELECT justificativa FROM solicitacoes WHERE id=2')) == reason
            connection.execute(update, dict(value='â' * 255))
            migration.downgrade()
            assert connection.exec_driver_sql('SELECT justificativa FROM solicitacoes ORDER BY id').scalars().all() == ['Anterior', 'â' * 255]
    finally:
        engine.dispose()
