"""Permite cadastrar o mesmo documento de fornecedor em empresas diferentes."""

from alembic import op
import sqlalchemy as sa


revision = "8f50a6d03c71"
down_revision = "851d6edfac4a"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("fornecedores_agro", sa.Column("empresa_slug", sa.String(80), nullable=True))
    op.execute("""
        UPDATE fornecedores_agro AS fornecedor
        SET empresa_slug = COALESCE((
            SELECT perfil.empresa_slug
            FROM financeiro_empresa_perfis AS perfil
            WHERE perfil.prefeitura_id = fornecedor.prefeitura_id
        ), 'ija')
    """)

    # Durante a publicação, a versão anterior ainda pode gravar sem a nova coluna.
    op.execute("""
        CREATE FUNCTION preencher_empresa_fornecedor_agro() RETURNS trigger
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
        CREATE TRIGGER preencher_empresa_fornecedor_agro
        BEFORE INSERT ON fornecedores_agro FOR EACH ROW
        WHEN (NEW.empresa_slug IS NULL)
        EXECUTE FUNCTION preencher_empresa_fornecedor_agro()
    """)
    op.alter_column("fornecedores_agro", "empresa_slug", nullable=False)
    op.create_unique_constraint(
        "uq_fornecedores_agro_empresa_documento", "fornecedores_agro", ["empresa_slug", "documento"],
    )

    inspector = sa.inspect(op.get_bind())
    # A migração original podia criar tanto a restrição quanto o índice global.
    for index in inspector.get_indexes("fornecedores_agro"):
        if index["unique"] and index["column_names"] == ["documento"] and not index.get("duplicates_constraint"):
            op.drop_index(index["name"], table_name="fornecedores_agro")
    for constraint in inspector.get_unique_constraints("fornecedores_agro"):
        if constraint["column_names"] == ["documento"]:
            op.drop_constraint(constraint["name"], "fornecedores_agro", type_="unique")


def downgrade():
    duplicates = op.get_bind().execute(sa.text("""
        SELECT 1 FROM fornecedores_agro WHERE documento IS NOT NULL
        GROUP BY documento HAVING COUNT(*) > 1 LIMIT 1
    """)).first()
    if duplicates:
        raise RuntimeError("Há documentos de fornecedores usados em mais de uma empresa; não é possível restaurar a unicidade global.")

    op.create_index("ix_fornecedores_agro_documento", "fornecedores_agro", ["documento"], unique=True)
    op.drop_constraint("uq_fornecedores_agro_empresa_documento", "fornecedores_agro", type_="unique")
    op.execute("DROP TRIGGER preencher_empresa_fornecedor_agro ON fornecedores_agro")
    op.execute("DROP FUNCTION preencher_empresa_fornecedor_agro()")
    op.drop_column("fornecedores_agro", "empresa_slug")
