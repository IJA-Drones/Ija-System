"""Chamados exclusivos dos colaboradores da Oceano Azul."""

from datetime import timedelta

from sqlalchemy import and_, case
from sqlalchemy.ext.hybrid import hybrid_property

from app.extensions import db
from app.shared.timezone import now_brazil_naive


class SprintEquipe(db.Model):
    __tablename__ = 'sprints_equipe'
    DURACAO = timedelta(days=7)

    id = db.Column(db.Integer, primary_key=True)
    nome = db.Column(db.String(100), nullable=False)
    objetivo = db.Column(db.String(280), nullable=False, default='')
    inicio = db.Column(db.Date, nullable=False)
    fim = db.Column(db.Date, nullable=False)
    encerrada_em = db.Column(db.DateTime)
    versao = db.Column(db.Integer, nullable=False, default=1, server_default='1')

    __mapper_args__ = {'version_id_col': versao}
    __table_args__ = (
        db.UniqueConstraint('inicio', name='uq_sprints_equipe_inicio'),
        db.CheckConstraint('fim >= inicio', name='ck_sprints_equipe_periodo'),
    )


class TarefaEquipe(db.Model):
    __tablename__ = 'tarefas_equipe'

    id = db.Column(db.Integer, primary_key=True)
    chamado_id = db.Column(db.Integer, db.ForeignKey('chamados_internos.id', ondelete='SET NULL'))
    sprint_id = db.Column(db.Integer, db.ForeignKey('sprints_equipe.id', name='fk_tarefas_equipe_sprint_id', ondelete='SET NULL'))
    criado_por_id = db.Column(db.Integer, db.ForeignKey('usuarios.id', ondelete='SET NULL'))
    responsavel_id = db.Column(db.Integer, db.ForeignKey('usuarios.id', ondelete='SET NULL'))
    revisado_por_id = db.Column(db.Integer, db.ForeignKey('usuarios.id', ondelete='SET NULL'))
    titulo = db.Column(db.String(160), nullable=False)
    descricao = db.Column(db.Text, nullable=False)
    canal_origem = db.Column(db.String(12))
    criterios = db.Column(db.Text, nullable=False, default='')
    entrega = db.Column(db.Text, nullable=False, default='')
    motivo_devolucao = db.Column(db.Text)
    link_pr = db.Column(db.String(2048), nullable=False, default='')
    status = db.Column(db.String(16), nullable=False, default='a_fazer')
    prioridade = db.Column(db.String(8), nullable=False, default='medium')
    versao = db.Column(db.Integer, nullable=False, default=1)
    criado_em = db.Column(db.DateTime, nullable=False, default=now_brazil_naive)
    atualizado_em = db.Column(db.DateTime, nullable=False, default=now_brazil_naive, onupdate=now_brazil_naive)
    revisado_em = db.Column(db.DateTime)

    criador = db.relationship('Usuario', foreign_keys=[criado_por_id])
    responsavel = db.relationship('Usuario', foreign_keys=[responsavel_id])
    revisor = db.relationship('Usuario', foreign_keys=[revisado_por_id])
    sprint = db.relationship(SprintEquipe)

    __mapper_args__ = {'version_id_col': versao}
    __table_args__ = (
        db.UniqueConstraint('chamado_id', name='uq_tarefas_equipe_chamado'),
        db.CheckConstraint("status IN ('a_fazer','em_andamento','em_revisao','concluido')", name='ck_tarefas_equipe_status'),
        db.CheckConstraint("prioridade IN ('high','medium','low')", name='ck_tarefas_equipe_prioridade'),
        db.CheckConstraint(
            "canal_origem IS NULL OR (chamado_id IS NULL AND canal_origem IN ('whatsapp','email','ligacao','outro'))",
            name='ck_tarefas_equipe_canal_origem',
        ),
        db.Index('ix_tarefas_equipe_responsavel', 'responsavel_id'),
        db.Index('ix_tarefas_equipe_sprint_id', 'sprint_id'),
    )


class ChamadoInterno(db.Model):
    __tablename__ = 'chamados_internos'

    id = db.Column(db.Integer, primary_key=True)
    solicitante_id = db.Column(db.Integer, db.ForeignKey('usuarios.id', ondelete='SET NULL'))
    solicitante_nome = db.Column(db.String(100), nullable=False)
    solicitante_tipo = db.Column(db.String(20), nullable=False)
    titulo = db.Column(db.String(160), nullable=False)
    descricao = db.Column(db.Text, nullable=False)
    categoria = db.Column(db.String(12), nullable=False)
    tela = db.Column(db.String(160), nullable=False, default='')
    impacto = db.Column(db.String(16), nullable=False, default='')
    status = db.Column(db.String(24), nullable=False, default='em_analise')
    prioridade = db.Column(db.String(8), nullable=False, default='medium')
    responsavel_id = db.Column(db.Integer, db.ForeignKey('usuarios.id', ondelete='SET NULL'))
    estimativa_dias = db.Column(db.Integer)
    previsao = db.Column(db.Date)
    duplicado_de_id = db.Column(db.Integer, db.ForeignKey('chamados_internos.id'))
    vaga = db.Column(db.SmallInteger)
    novidade = db.Column(db.Boolean, nullable=False, default=False)
    atualizacoes_nao_lidas = db.Column(db.Integer, nullable=False, server_default='0')
    versao = db.Column(db.Integer, nullable=False, default=1)
    criado_em = db.Column(db.DateTime, nullable=False, default=now_brazil_naive)
    atualizado_em = db.Column(db.DateTime, nullable=False, default=now_brazil_naive)
    concluido_em = db.Column(db.DateTime)

    solicitante = db.relationship('Usuario', foreign_keys=[solicitante_id], backref='chamados_abertos_internos')
    responsavel = db.relationship('Usuario', foreign_keys=[responsavel_id], backref='chamados_atendidos_internos')
    imagens = db.relationship('ChamadoInternoImagem', order_by='ChamadoInternoImagem.posicao', cascade='all, delete-orphan')

    __mapper_args__ = {'version_id_col': versao}
    __table_args__ = (
        db.UniqueConstraint('solicitante_id', 'vaga', name='uq_chamado_interno_vaga'),
        db.CheckConstraint("(status IN ('em_analise','em_andamento','aguardando_solicitante') AND vaga IS NOT NULL AND vaga IN (1,2)) OR (status IN ('planejada','concluido','duplicado') AND vaga IS NULL)", name='ck_chamado_interno_vaga_status'),
        db.CheckConstraint("categoria IN ('erro','ajuste','sugestao')", name='ck_chamado_interno_categoria'),
        db.CheckConstraint("prioridade IN ('high','medium','low')", name='ck_chamado_interno_prioridade'),
        db.Index('ix_chamados_internos_fila', 'status', 'categoria', 'prioridade', 'criado_em'),
        db.Index('ix_chamados_internos_duplicado', 'duplicado_de_id'),
    )

    @hybrid_property
    def nao_lidas(self):
        return (self.atualizacoes_nao_lidas or 1) if self.novidade else 0

    @nao_lidas.expression
    def nao_lidas(cls):
        return case(
            (cls.novidade.is_(False), 0),
            (cls.atualizacoes_nao_lidas == 0, 1),
            else_=cls.atualizacoes_nao_lidas,
        )

    @hybrid_property
    def aguarda_triagem(self):
        return self.status == 'em_analise' and self.responsavel_id is None

    @aguarda_triagem.expression
    def aguarda_triagem(cls):
        return and_(cls.status == 'em_analise', cls.responsavel_id.is_(None))


class ChamadoInternoEvento(db.Model):
    __tablename__ = 'chamados_internos_eventos'

    id = db.Column(db.Integer, primary_key=True)
    chamado_id = db.Column(db.Integer, db.ForeignKey('chamados_internos.id', ondelete='CASCADE'), nullable=False)
    autor_id = db.Column(db.Integer, db.ForeignKey('usuarios.id', ondelete='SET NULL'))
    autor_nome = db.Column(db.String(100), nullable=False)
    autor_tipo = db.Column(db.String(20), nullable=False)
    tipo = db.Column(db.String(12), nullable=False)
    texto = db.Column(db.Text, nullable=False)
    interno = db.Column(db.Boolean, nullable=False)
    criado_em = db.Column(db.DateTime, nullable=False, default=now_brazil_naive)

    __table_args__ = (db.Index('ix_chamados_internos_eventos_historico', 'chamado_id', 'id'),)


class ChamadoInternoImagem(db.Model):
    __tablename__ = 'chamados_internos_imagens'

    id = db.Column(db.Integer, primary_key=True)
    chamado_id = db.Column(db.Integer, db.ForeignKey('chamados_internos.id', ondelete='CASCADE'), nullable=False)
    posicao = db.Column(db.SmallInteger, nullable=False)
    nome = db.Column(db.String(180), nullable=False)
    mimetype = db.Column(db.String(40), nullable=False)
    dados = db.deferred(db.Column(db.LargeBinary, nullable=False))

    __table_args__ = (
        db.UniqueConstraint('chamado_id', 'posicao', name='uq_chamado_interno_imagem_posicao'),
        db.CheckConstraint('posicao IN (1,2)', name='ck_chamado_interno_imagem_posicao'),
    )


class ChamadoInternoRelatorio(db.Model):
    __tablename__ = 'chamados_internos_relatorios'

    id = db.Column(db.Integer, primary_key=True)
    chamado_id = db.Column(db.Integer, db.ForeignKey('chamados_internos.id', ondelete='CASCADE'), nullable=False)
    nome = db.Column(db.String(180), nullable=False)
    arquivo_path = db.Column(db.String(300))
    dados = db.deferred(db.Column(db.LargeBinary))

    __table_args__ = (
        db.Index('ix_chamados_internos_relatorios_chamado', 'chamado_id', 'id'),
        db.CheckConstraint('(arquivo_path IS NULL) <> (dados IS NULL)', name='ck_chamado_relatorio_armazenamento'),
    )
