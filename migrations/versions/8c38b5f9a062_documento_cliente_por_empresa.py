"""Permite cadastrar o mesmo documento de cliente em empresas diferentes."""

from alembic import op
import sqlalchemy as sa


revision = "8c38b5f9a062"
down_revision = "8f50a6d03c71"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("clientes_agro", sa.Column("empresa_slug", sa.String(80), nullable=True))
    op.execute("""
        UPDATE clientes_agro AS cliente
        SET empresa_slug = COALESCE((
            SELECT perfil.empresa_slug
            FROM financeiro_empresa_perfis AS perfil
            WHERE perfil.prefeitura_id = cliente.prefeitura_id
        ), 'ija')
    """)

    # Durante a publicação, a versão anterior ainda pode gravar sem a nova coluna.
    op.execute("""
        CREATE FUNCTION preencher_empresa_cliente_agro() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            NEW.empresa_slug := COALESCE((
                SELECT empresa_slug FROM financeiro_empresa_perfis
                WHERE prefeitura_id = NEW.prefeitura_id
            ), 'ija');
            RETURN NEW;
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER preencher_empresa_cliente_agro
        BEFORE INSERT ON clientes_agro FOR EACH ROW
        WHEN (NEW.empresa_slug IS NULL)
        EXECUTE FUNCTION preencher_empresa_cliente_agro()
    """)
    op.alter_column("clientes_agro", "empresa_slug", nullable=False)
    op.create_unique_constraint("uq_clientes_agro_empresa_documento", "clientes_agro", ["empresa_slug", "documento"])

    inspector = sa.inspect(op.get_bind())
    for index in inspector.get_indexes("clientes_agro"):
        if index["unique"] and index["column_names"] == ["documento"] and not index.get("duplicates_constraint"):
            op.drop_index(index["name"], table_name="clientes_agro")
    for constraint in inspector.get_unique_constraints("clientes_agro"):
        if constraint["column_names"] == ["documento"]:
            op.drop_constraint(constraint["name"], "clientes_agro", type_="unique")
    if not sa.inspect(op.get_bind()).has_index("clientes_agro", "ix_clientes_agro_documento"):
        op.create_index("ix_clientes_agro_documento", "clientes_agro", ["documento"])


def downgrade():
    duplicates = op.get_bind().execute(sa.text("""
        SELECT 1 FROM clientes_agro WHERE documento IS NOT NULL
        GROUP BY documento HAVING COUNT(*) > 1 LIMIT 1
    """)).first()
    if duplicates:
        raise RuntimeError("Há documentos de clientes usados em mais de uma empresa; não é possível restaurar a unicidade global.")

    op.create_unique_constraint("clientes_agro_documento_key", "clientes_agro", ["documento"])
    op.drop_constraint("uq_clientes_agro_empresa_documento", "clientes_agro", type_="unique")
    op.execute("DROP TRIGGER preencher_empresa_cliente_agro ON clientes_agro")
    op.execute("DROP FUNCTION preencher_empresa_cliente_agro()")
    op.drop_column("clientes_agro", "empresa_slug")
