"""Preserva justificativas extensas e o histórico das correções pela UVIS."""

from alembic import op
import sqlalchemy as sa

revision = "37b26cfa091d"
down_revision = "9b24f7d6a10c"
branch_labels = None
depends_on = None


def upgrade():
    # SQLite already stores unbounded text in VARCHAR columns. Avoid rebuilding
    # a table referenced by orders, attachments and follow-up requests.
    if op.get_bind().dialect.name != "sqlite":
        op.alter_column("solicitacoes", "justificativa", existing_type=sa.String(255),
                        type_=sa.Text(), existing_nullable=True)


def downgrade():
    connection = op.get_bind()
    if connection.dialect.name == "sqlite":
        return
    if connection.scalar(sa.text(
        "SELECT 1 FROM solicitacoes WHERE char_length(justificativa) > 255 LIMIT 1"
    )):
        raise RuntimeError("Há justificativas com mais de 255 caracteres. Reversão interrompida para preservar os textos.")
    op.alter_column("solicitacoes", "justificativa", existing_type=sa.Text(),
                    type_=sa.String(255), existing_nullable=True)
