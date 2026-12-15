"""Etapas da manutenção, histórico e OS de controles remotos."""
from contextlib import contextmanager

from alembic import op
import sqlalchemy as sa


revision = "ab73e9c2105f"
down_revision = "e27d35e89c04"
branch_labels = None
depends_on = None

ORDENS = "manutencoes_equipamentos"
PECAS = "manutencao_pecas_usadas"
HISTORICO = "manutencao_status_historico"
ETAPAS = "status_equipamento IN ('aguardando_avaliacao', 'aguardando_orcamento', 'em_manutencao', 'concluida')"
EQUIPAMENTO = (
    "(CASE WHEN drone_id IS NULL THEN 0 ELSE 1 END + "
    "CASE WHEN veiculo_id IS NULL THEN 0 ELSE 1 END + "
    "CASE WHEN controle_id IS NULL THEN 0 ELSE 1 END) = 1"
)
TABELAS = ((ORDENS, "ck_manutencao_equipamento"), (PECAS, "ck_manutencao_peca_equipamento"))


@contextmanager
def alterar_tabelas_com_vinculos():
    bind = op.get_bind()
    if bind.dialect.name != "sqlite" or not bind.exec_driver_sql("PRAGMA foreign_keys").scalar():
        yield
        return
    # SQLite rebuilds the parent table. Keep its parts and preventive records linked
    # while Alembic copies the rows to a temporary table and restores the original name.
    if not bind.connection.driver_connection.in_transaction:
        bind.exec_driver_sql("BEGIN")
    bind.exec_driver_sql("PRAGMA defer_foreign_keys=ON")
    yield
    if bind.exec_driver_sql("PRAGMA foreign_key_check").first():
        raise RuntimeError("Foram encontrados vínculos inválidos ao migrar as manutenções.")
    # SQLite retains a deferred DROP TABLE violation even after the parent is restored.
    bind.exec_driver_sql("PRAGMA defer_foreign_keys=OFF")


@alterar_tabelas_com_vinculos()
def upgrade():
    for tabela, constraint in TABELAS:
        with op.batch_alter_table(tabela) as batch:
            batch.drop_constraint(constraint, type_="check")
            batch.add_column(sa.Column("controle_id", sa.Integer()))
            batch.create_foreign_key(f"fk_{tabela}_controle", "controles_remotos", ["controle_id"], ["id"])
            batch.create_index(f"ix_{tabela}_controle_id", ["controle_id"])
            batch.create_check_constraint(constraint, EQUIPAMENTO)
            if tabela == ORDENS:
                batch.add_column(sa.Column("status_equipamento", sa.String(32)))
                batch.add_column(sa.Column("status_equipamento_em", sa.DateTime()))
                batch.create_check_constraint("ck_manutencao_status_equipamento", ETAPAS)
                batch.create_index(f"ix_{ORDENS}_status_equipamento", ["status_equipamento"])

    op.create_table(
        HISTORICO,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("manutencao_id", sa.Integer(), sa.ForeignKey(f"{ORDENS}.id", ondelete="CASCADE"), nullable=False),
        sa.Column("status_equipamento", sa.String(32), nullable=False),
        sa.Column("alterado_em", sa.DateTime(), nullable=False),
        sa.Column("usuario_id", sa.Integer(), sa.ForeignKey("usuarios.id", ondelete="SET NULL")),
        sa.Column("usuario_nome", sa.String(200)),
        sa.CheckConstraint(ETAPAS, name="ck_manutencao_historico_status"),
    )
    op.create_index("ix_manutencao_status_cronologia", HISTORICO, ["manutencao_id", "alterado_em", "id"])
    # Only closure is evidenced in older orders. An open order's stage is unknown.
    op.execute("""
        UPDATE manutencoes_equipamentos
        SET status_equipamento = 'concluida', status_equipamento_em = encerrada_em
        WHERE status = 'encerrada'
    """)
    op.execute("""
        INSERT INTO manutencao_status_historico (manutencao_id, status_equipamento, alterado_em, usuario_id, usuario_nome)
        SELECT m.id, m.status_equipamento, m.encerrada_em, u.id, COALESCE(NULLIF(u.nome_uvis, ''), u.login)
        FROM manutencoes_equipamentos m LEFT JOIN usuarios u ON u.id = m.encerrada_por_id
        WHERE m.status = 'encerrada' AND m.encerrada_em IS NOT NULL
    """)


@alterar_tabelas_com_vinculos()
def downgrade():
    for tabela, _ in TABELAS:
        if op.get_bind().execute(sa.text(f"SELECT id FROM {tabela} WHERE controle_id IS NOT NULL LIMIT 1")).first():
            raise RuntimeError("A versão anterior não comporta manutenções de controles remotos já registradas.")
    op.drop_table(HISTORICO)
    for tabela, constraint in reversed(TABELAS):
        with op.batch_alter_table(tabela) as batch:
            if tabela == ORDENS:
                batch.drop_index(f"ix_{ORDENS}_status_equipamento")
                batch.drop_constraint("ck_manutencao_status_equipamento", type_="check")
                batch.drop_column("status_equipamento_em")
                batch.drop_column("status_equipamento")
            batch.drop_constraint(constraint, type_="check")
            batch.drop_index(f"ix_{tabela}_controle_id")
            batch.drop_constraint(f"fk_{tabela}_controle", type_="foreignkey")
            batch.drop_column("controle_id")
            batch.create_check_constraint(constraint, "(drone_id IS NOT NULL) <> (veiculo_id IS NOT NULL)")
