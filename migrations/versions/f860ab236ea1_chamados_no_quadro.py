"""Inclui os chamados existentes no quadro interno, preservando os cards manuais."""

from alembic import op


revision = "f860ab236ea1"
down_revision = "75efe308c96d"
branch_labels = None
depends_on = None


# Copie a situação do atendimento só na entrada. Uma nova execução nunca deve
# sobrescrever atribuições, entregas ou decisões de revisão da equipe.
INSERIR_AUSENTES = """
    INSERT INTO tarefas_equipe (
        chamado_id, titulo, descricao, prioridade, responsavel_id, status,
        criterios, entrega, link_pr, versao, criado_em, atualizado_em
    )
    SELECT c.id, c.titulo, c.descricao, c.prioridade, u.id,
           CASE WHEN c.status IN ('concluido', 'duplicado') THEN 'concluido'
                WHEN c.status IN ('em_andamento', 'aguardando_solicitante') THEN 'em_andamento'
                ELSE 'a_fazer' END,
           '', '', '', 1, c.criado_em, c.atualizado_em
      FROM chamados_internos c
      LEFT JOIN usuarios u ON u.id = c.responsavel_id
                         AND u.trabalha_oceano_azul AND lower(trim(u.tipo_usuario)) = 'dev'
     WHERE NOT EXISTS (SELECT 1 FROM tarefas_equipe t WHERE t.chamado_id = c.id)
     ORDER BY c.id
    ON CONFLICT (chamado_id) DO NOTHING
"""


def upgrade():
    op.execute(INSERIR_AUSENTES)


def downgrade():
    # A versão anterior também usa esses cartões. Removê-los apagaria trabalho interno.
    pass
