"""Controles vinculados e recortes temporários da IA do Agro."""

from alembic import op
import sqlalchemy as sa

revision = "9b24f7d6a10c"
down_revision = "f7a8b9c0d1e2"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "agro_controles_ia",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("usuario_id", sa.Integer(), sa.ForeignKey("usuarios.id", ondelete="CASCADE"), nullable=False),
        sa.Column("nome", sa.String(50), nullable=False),
        sa.Column("codigo_hash", sa.String(64), unique=True),
        sa.Column("codigo_expira_em", sa.DateTime()),
        sa.Column("token_hash", sa.String(64), unique=True),
        sa.Column("vinculado_em", sa.DateTime()),
        sa.Column("revogado_em", sa.DateTime()),
    )
    op.create_index("ix_agro_controles_ia_usuario_id", "agro_controles_ia", ["usuario_id"])
    op.create_table(
        "agro_relatos_ia",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("controle_id", sa.String(36), sa.ForeignKey("agro_controles_ia.id", ondelete="CASCADE"), nullable=False),
        sa.Column("tipo", sa.String(8), nullable=False),
        sa.Column("origem", sa.String(8), nullable=False),
        sa.Column("capturado_em", sa.DateTime(), nullable=False),
        sa.Column("recebido_em", sa.DateTime(), nullable=False),
        sa.Column("revisado_em", sa.DateTime()),
        sa.Column("apagado_em", sa.DateTime()),
        sa.Column("placa", sa.String(7)),
        sa.Column("imagem", sa.LargeBinary()),
        sa.Column("conteudo_hash", sa.String(64), nullable=False),
    )
    op.create_index("ix_agro_relatos_ia_controle_data", "agro_relatos_ia", ["controle_id", "capturado_em"])
    op.create_index("ix_agro_relatos_ia_capturado_em", "agro_relatos_ia", ["capturado_em"])


def downgrade():
    op.drop_table("agro_relatos_ia")
    op.drop_table("agro_controles_ia")
