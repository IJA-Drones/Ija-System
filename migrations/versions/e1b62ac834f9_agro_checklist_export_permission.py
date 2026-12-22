"""Habilita exportação PDF para diretores e devs que já consultam checklists Agro."""

from uuid import uuid4

from alembic import op
import sqlalchemy as sa


revision = "e1b62ac834f9"
down_revision = "db617f3c850e"
branch_labels = None
depends_on = None

ROLES = ("diretor", "dev")
REQUIRED = {"area:agro", "agro.checklists.consultar"}
GRANT = "agro.checklists.exportar"
ACTOR = f"alembic_{revision}"


def _snapshot(codes, row):
    # Match the Central TI audit format, including the legacy vehicle bundle.
    visible = codes - {"schema:vehicles-v1"}
    if "prefeitura.veiculos.consultar" in codes and "schema:vehicles-v1" not in codes:
        visible.update({"prefeitura.rastreamento_veiculos.consultar", "prefeitura.limpezas_veiculos.consultar",
                        "prefeitura.alertas_limpeza_veiculos.consultar"})
    result = {
        "areas": sorted(code[5:] for code in visible if code.startswith("area:")),
        "permissions": sorted(code for code in visible if not code.startswith("area:")),
    }
    if "nome_acesso" in row:
        result["nome_acesso"] = row["nome_acesso"]
    return result


def _migrate(*, undo):
    conn = op.get_bind()
    batch = str(uuid4())
    metadata = sa.MetaData()
    users = sa.table("usuarios", sa.column("id"), sa.column("tipo_usuario"))
    for personal in (False, True):
        prefix = "central_ti_usuarios_" if personal else "central_ti_"
        key = "usuario_id" if personal else "perfil_codigo"
        target = "usuario_alvo_id" if personal else key
        config, selection, audit = (
            sa.Table(prefix + name, metadata, autoload_with=conn, resolve_fks=False)
            for name in ("configuracoes" if personal else "perfis_configuracoes", "selecoes", "auditoria")
        )
        query = sa.select(config)
        if personal:
            query = query.join(users, users.c.id == config.c.usuario_id).where(
                sa.func.lower(sa.func.trim(users.c.tipo_usuario)).in_(ROLES)
            )
        else:
            query = query.where(config.c.perfil_codigo.in_(ROLES))
        for row in conn.execute(query.order_by(config.c[key]).with_for_update()).mappings().all():
            owner, version = row[key], row["versao"]
            scope = selection.c[key] == owner
            codes = set(conn.scalars(sa.select(selection.c.codigo).where(scope)))
            if not REQUIRED <= codes or (GRANT in codes) != undo:
                continue
            before = _snapshot(codes, row)
            if undo:
                # Only reverse our own grant if no subsequent edit superseded it.
                last = conn.execute(sa.select(audit).where(audit.c[target] == owner)
                                    .order_by(audit.c.id.desc()).limit(1)).mappings().first()
                if not last or last["usuario_login"] != ACTOR or last["usuario_id"] is not None \
                        or last["versao_nova"] != version or last["depois"] != before:
                    continue
                conn.execute(selection.delete().where(scope, selection.c.codigo == GRANT))
                codes.remove(GRANT)
            else:
                conn.execute(selection.insert().values({key: owner, "codigo": GRANT}))
                codes.add(GRANT)

            conn.execute(config.update().where(config.c[key] == owner).values(versao=version + 1))
            conn.execute(audit.insert().values({
                target: owner, "lote": batch, "usuario_login": ACTOR + ("_downgrade" if undo else ""),
                "versao_anterior": version, "versao_nova": version + 1,
                "antes": before, "depois": _snapshot(codes, row),
            }))


def upgrade():
    _migrate(undo=False)


def downgrade():
    _migrate(undo=True)
