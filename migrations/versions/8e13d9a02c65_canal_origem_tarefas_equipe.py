"""Identifica o canal de origem das tarefas internas."""

from alembic import op
import sqlalchemy as sa


revision = '8e13d9a02c65'
down_revision = '3b6c90a41f7d'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('tarefas_equipe') as batch:
        batch.add_column(sa.Column('canal_origem', sa.String(12), nullable=True))
        batch.create_check_constraint(
            'ck_tarefas_equipe_canal_origem',
            "canal_origem IS NULL OR (chamado_id IS NULL AND canal_origem IN ('whatsapp','email','ligacao','outro'))",
        )


def downgrade():
    with op.batch_alter_table('tarefas_equipe') as batch:
        batch.drop_constraint('ck_tarefas_equipe_canal_origem', type_='check')
        batch.drop_column('canal_origem')
