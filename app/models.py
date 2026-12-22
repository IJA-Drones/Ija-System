from app import db
from app.shared.finance_values import calcular_baixa, total_retido
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from flask_login import UserMixin
from sqlalchemy.ext.hybrid import hybrid_property


class LoginBloqueio(db.Model):
    __tablename__ = "login_bloqueios"

    chave = db.Column(db.String(64), primary_key=True)
    escopo = db.Column(db.String(10), nullable=False)
    identificacao = db.Column(db.String(128), nullable=False)
    falhas = db.Column(db.Integer, nullable=False, default=0)
    janela_inicio = db.Column(db.DateTime, nullable=False)
    bloqueado_ate = db.Column(db.DateTime, index=True)


class LoginEvento(db.Model):
    __tablename__ = "login_eventos"

    id = db.Column(db.Integer, primary_key=True)
    criado_em = db.Column(db.DateTime, nullable=False, index=True)
    login = db.Column(db.String(50), nullable=False)
    ip = db.Column(db.String(45), nullable=False)
    canal = db.Column(db.String(20), nullable=False)
    resultado = db.Column(db.String(24), nullable=False)
    usuario_id = db.Column(db.Integer, db.ForeignKey("usuarios.id", ondelete="SET NULL"))
    responsavel_id = db.Column(db.Integer, db.ForeignKey("usuarios.id", ondelete="SET NULL"))
    motivo = db.Column(db.String(500))


cioest_prefeituras = db.Table(
    "cioest_prefeituras",
    db.Column("usuario_id", db.Integer, db.ForeignKey("usuarios.id", ondelete="CASCADE"), primary_key=True),
    db.Column("prefeitura_id", db.Integer, db.ForeignKey("prefeituras.id"), primary_key=True, index=True),
)

equipe_cioest_atendimento = db.Table(
    "equipe_cioest_atendimento",
    db.Column("equipe_id", db.Integer, db.ForeignKey("equipes.id", ondelete="CASCADE"), primary_key=True),
    db.Column("cioest_id", db.Integer, db.ForeignKey("usuarios.id", ondelete="CASCADE"), primary_key=True, index=True),
)


class Prefeitura(db.Model):
    __tablename__ = "prefeituras"

    id = db.Column(db.Integer, primary_key=True)
    nome = db.Column(db.String(120), nullable=False, unique=True, index=True)
    slug = db.Column(db.String(120), nullable=False, unique=True, index=True)
    ativa = db.Column(db.Boolean, nullable=False, default=True, index=True)
    criada_em = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)

    usuarios = db.relationship("Usuario", back_populates="prefeitura", lazy="select")
    solicitacoes = db.relationship("Solicitacao", back_populates="prefeitura", lazy="select")
    clientes = db.relationship("Clientes", back_populates="prefeitura", lazy="select")
    clientes_agro = db.relationship("ClienteAgro", back_populates="prefeitura", lazy="select")
    fornecedores_agro = db.relationship("FornecedorAgro", back_populates="prefeitura", lazy="select")
    orcamentos_agro = db.relationship("OrcamentoAgro", back_populates="prefeitura", lazy="select")
    rds_mapeamento_agro = db.relationship("RdMapeamentoAgro", back_populates="prefeitura", lazy="select")
    contratos_agro = db.relationship("ContratoAgro", back_populates="prefeitura", lazy="select")
    ordens_servico_agro = db.relationship("OrdemServicoAgro", back_populates="prefeitura", lazy="select")
    financeiros_agro = db.relationship("FinanceiroAgro", back_populates="prefeitura", lazy="select")
    financeiros_agro_entradas = db.relationship("FinanceiroAgroEntrada", back_populates="prefeitura", lazy="select")
    financeiros_agro_saidas = db.relationship("FinanceiroAgroSaida", back_populates="prefeitura", lazy="select")
    financeiros_agro_categorias = db.relationship("FinanceiroAgroCategoria", back_populates="prefeitura", lazy="select")
    financeiros_agro_caixa_diarios = db.relationship("FinanceiroAgroCaixaDiario", back_populates="prefeitura", lazy="select")
    pilotos = db.relationship("Pilotos", back_populates="prefeitura", lazy="select")
    pilotos_agro = db.relationship("PilotoAgro", back_populates="prefeitura", lazy="select")
    curriculos_agro = db.relationship("CurriculoAgro", back_populates="prefeitura", lazy="select")
    equipes = db.relationship("Equipe", lazy="select")
    equipes_agro = db.relationship("EquipeAgro", back_populates="prefeitura", lazy="select")
    equipamentos = db.relationship("Equipamentos", back_populates="prefeitura", lazy="select")
    equipamentos_agro = db.relationship("EquipamentoAgro", back_populates="prefeitura", lazy="select")
    estoque_pecas = db.relationship("EstoquePeca", back_populates="prefeitura", lazy="select")
    manutencoes_equipamentos = db.relationship("ManutencaoEquipamento", back_populates="prefeitura", lazy="select")
    manutencao_pecas_usadas = db.relationship("ManutencaoPecaUso", back_populates="prefeitura", lazy="select")
    rastreamento_posicoes = db.relationship("RastreamentoPosicao", back_populates="prefeitura", lazy="select")
    rastreamento_historicos = db.relationship("RastreamentoHistorico", back_populates="prefeitura", lazy="select")
    rastreamento_alertas = db.relationship("RastreamentoAlerta", back_populates="prefeitura", lazy="select")
    denuncias = db.relationship("Denuncia", back_populates="prefeitura", lazy="select")


class Ortomosaico(db.Model):
    __tablename__ = 'ortomosaicos'

    id = db.Column(db.Integer, primary_key=True)
    prefeitura_id = db.Column(db.Integer, db.ForeignKey('prefeituras.id'), nullable=False, index=True)
    usuario_id = db.Column(db.Integer, db.ForeignKey('usuarios.id', ondelete='SET NULL'))
    nome = db.Column(db.String(120), nullable=False)
    arquivo_nome = db.Column(db.String(255), nullable=False)
    original_path = db.Column(db.String(512), nullable=False)
    cog_path = db.Column(db.String(512))
    tipo = db.Column(db.String(20), nullable=False, default='rgb', server_default='rgb')
    intervalo_m = db.Column(db.Float)
    resolucao_m = db.Column(db.Float)
    curvas_path = db.Column(db.String(512))
    jpeg_path = db.Column(db.String(512))
    sha256 = db.Column(db.String(64), nullable=False)
    tamanho_bytes = db.Column(db.BigInteger, nullable=False)
    status = db.Column(db.String(20), nullable=False, default='pendente', index=True)
    metadados = db.Column(db.JSON)
    erro = db.Column(db.String(500))
    processamento_token = db.Column(db.String(36))
    processamento_ate = db.Column(db.DateTime)
    criado_em = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    atualizado_em = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    prefeitura = db.relationship('Prefeitura')


class OrtomosaicoEstimativaAgua(db.Model):
    __tablename__ = 'ortomosaico_estimativas_agua'

    id = db.Column(db.Integer, primary_key=True)
    ortomosaico_id = db.Column(db.Integer, db.ForeignKey('ortomosaicos.id'), nullable=False, index=True)
    usuario_id = db.Column(db.Integer, db.ForeignKey('usuarios.id', ondelete='SET NULL'))
    dados = db.Column(db.JSON, nullable=False)
    criado_em = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))


class OrtomosaicoArea(db.Model):
    __tablename__ = 'ortomosaico_areas'

    id = db.Column(db.Integer, primary_key=True)
    ortomosaico_id = db.Column(db.Integer, db.ForeignKey('ortomosaicos.id'), nullable=False, index=True)
    usuario_id = db.Column(db.Integer, db.ForeignKey('usuarios.id', ondelete='SET NULL'))
    dados = db.Column(db.JSON, nullable=False)
    criado_em = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))


class PrefeituraDocumentoConfig(db.Model):
    """Preferências municipais aplicadas às exportações PDF."""
    __tablename__ = "prefeitura_documento_config"

    prefeitura_id = db.Column(db.Integer, db.ForeignKey("prefeituras.id"), primary_key=True)
    ativo = db.Column(db.Boolean, nullable=False, default=False)
    imagem_path = db.Column(db.String(500))
    imagem_nome = db.Column(db.String(180))
    opacidade = db.Column(db.Integer, nullable=False, default=12)
    largura_percentual = db.Column(db.Integer, nullable=False, default=55)
    identificar_usuario = db.Column(db.Boolean, nullable=False, default=False)
    atualizado_em = db.Column(db.DateTime, nullable=False, default=datetime.now, onupdate=datetime.now)
    versao = db.Column(db.Integer, nullable=False, default=1)

    __mapper_args__ = {"version_id_col": versao}
    __table_args__ = (
        db.CheckConstraint("opacidade BETWEEN 5 AND 30", name="ck_doc_config_opacidade"),
        db.CheckConstraint("largura_percentual BETWEEN 25 AND 80", name="ck_doc_config_largura"),
    )


class PrefeituraDocumentoHistorico(db.Model):
    __tablename__ = "prefeitura_documento_historico"

    id = db.Column(db.Integer, primary_key=True)
    prefeitura_id = db.Column(db.Integer, db.ForeignKey("prefeituras.id"), nullable=False, index=True)
    usuario_id = db.Column(db.Integer, db.ForeignKey("usuarios.id", ondelete="SET NULL"), nullable=True)
    usuario_nome = db.Column(db.String(100), nullable=False)
    antes = db.Column(db.JSON, nullable=False)
    depois = db.Column(db.JSON, nullable=False)
    criado_em = db.Column(db.DateTime, nullable=False, default=datetime.now)


# -------------------------------------------------------------
# USUÁRIO (login do sistema)
# - UVIS também é um Usuario (tipo_usuario="uvis")
# - Piloto também é um Usuario (tipo_usuario="piloto") e aponta para Pilotos via piloto_id
# -------------------------------------------------------------
class Usuario(UserMixin, db.Model):
    __tablename__ = "usuarios"

    TIPO_DEV = "dev"
    PERFIL_ESTAGIARIO_DEV = "estagiario_dev"
    ESTAGIARIO_DEV_LABEL = "Estagiário Dev"
    ESTAGIARIO_DEV_DESCRICAO = "Estagiário de Desenvolvimento de Hardware e Software"
    TIPO_ADMIN = "admin"
    TIPO_UVIS = "uvis"
    TIPO_AGENTE_ENDEMIAS = "agente_endemias"
    TIPO_OPERARIO = "operario"
    TIPO_VISUALIZADOR = "visualizador"
    TIPO_REGIONAL = "regional"
    TIPO_PILOTO = "piloto"
    TIPO_EQUIPE_UVIS = "equipe_uvis"
    TIPO_EQUIPE_OCEANO = "equipe_oceano"
    TIPO_ADMIN_SUPERVISOR = "sup_veiculos"

    id = db.Column(db.Integer, primary_key=True)
    prefeitura_id = db.Column(db.Integer, db.ForeignKey("prefeituras.id"), nullable=True, index=True)

    nome_uvis = db.Column(db.String(100), nullable=False, index=True)
    regiao = db.Column(db.String(50), index=True)
    codigo_setor = db.Column(db.String(10))

    login = db.Column(db.String(50), unique=True, nullable=False, index=True)
    senha_hash = db.Column(db.String(200), nullable=False)
    # NULL preserves legacy credentials until their next password change.
    senha_alterada_em = db.Column(db.DateTime(), nullable=True)

    # + incluir "equipe_uvis" e "regional"
    # tipos esperados: "dev", "admin", "uvis", "operario", "visualizador", "regional", "piloto", "equipe_uvis", "equipe_oceano", "supervisor_veiculos"
    tipo_usuario = db.Column(db.String(20), default="uvis", index=True)
    # O estágio usa as permissões de dev. O Quadro da equipe distingue os dois perfis.
    estagiario_dev = db.Column(db.Boolean, nullable=False, server_default=db.false(), default=False)
    trabalha_oceano_azul = db.Column(db.Boolean, nullable=False, default=False, index=True)
    trabalha_agro = db.Column(db.Boolean, nullable=False, default=False, index=True)
    suporte_operacional = db.Column(db.Boolean, nullable=False, default=False, index=True)
    suporte_tecnico = db.Column(db.Boolean, nullable=False, default=False, index=True)

    # ----------------------------
    # Piloto (já existe)
    # ----------------------------
    piloto_id = db.Column(db.Integer, db.ForeignKey("pilotos.id"), nullable=True, index=True)
    telegram_chat_id = db.Column(db.String(32), nullable=True, index=True)
    telegram_codigo = db.Column(db.String(40), nullable=True)
    piloto = db.relationship("Pilotos", lazy="joined")
    piloto_agro_id = db.Column(db.Integer, db.ForeignKey("pilotos_agro.id"), nullable=True, index=True)
    piloto_agro = db.relationship("PilotoAgro", back_populates="usuario", lazy="joined", foreign_keys=[piloto_agro_id])

    # ----------------------------
    # Equipe UVIS
    # Essa "conta" representa uma equipe específica de uma UVIS dona.
    # ----------------------------
    equipe_uvis_uvis_usuario_id = db.Column(
        db.Integer,
        db.ForeignKey("usuarios.id"),
        nullable=True,
        index=True
    )
    equipe_uvis_nome = db.Column(db.String(100), nullable=True, index=True)

    # relação para pegar a UVIS "dona" da equipe
    equipe_uvis_dona = db.relationship(
        "Usuario",
        foreign_keys=[equipe_uvis_uvis_usuario_id],
        lazy="joined"
    )
    prefeitura = db.relationship("Prefeitura", back_populates="usuarios", lazy="joined")
    prefeituras_cioest = db.relationship(
        "Prefeitura", secondary=cioest_prefeituras, order_by="Prefeitura.nome",
        backref=db.backref("usuarios_cioest", passive_deletes="all"),
    )

    __table_args__ = (
        # evita duas contas de login para a mesma equipe da mesma uvis
        db.UniqueConstraint(
            "equipe_uvis_uvis_usuario_id",
            "equipe_uvis_nome",
            name="uq_usuario_conta_equipe_uvis"
        ),
        db.Index("ix_usuario_equipe_uvis", "equipe_uvis_uvis_usuario_id", "equipe_uvis_nome"),
    )

    # Solicitações criadas por este usuário
    solicitacoes = db.relationship("Solicitacao", back_populates="usuario", lazy="select")
    presenca = db.relationship(
        "UsuarioPresenca",
        back_populates="usuario",
        uselist=False,
        cascade="all, delete-orphan",
        lazy="select",
    )

    vinculos_pilotos = db.relationship(
        "PilotoUvis",
        back_populates="uvis_usuario",
        lazy="select",
        cascade="all, delete-orphan"
    )

    equipe_uvis_membros = db.relationship(
        "EquipeUvis",
        back_populates="uvis_usuario",
        lazy="select",
        cascade="all, delete-orphan",
        order_by="EquipeUvis.ordem"
    )

    feedbacks_criados = db.relationship(
        "FeedbackTopico",
        foreign_keys="FeedbackTopico.criado_por_id",
        back_populates="criado_por",
        lazy="select",
    )

    feedbacks_da_uvis = db.relationship(
        "FeedbackTopico",
        foreign_keys="FeedbackTopico.uvis_usuario_id",
        back_populates="uvis_usuario",
        lazy="select",
    )

    @hybrid_property
    def tipo_perfil(self):
        if self.tipo_usuario == self.TIPO_DEV and self.estagiario_dev:
            return self.PERFIL_ESTAGIARIO_DEV
        return self.tipo_usuario

    @tipo_perfil.expression
    def tipo_perfil(cls):
        return db.case(
            (db.and_(cls.tipo_usuario == cls.TIPO_DEV, cls.estagiario_dev.is_(True)), cls.PERFIL_ESTAGIARIO_DEV),
            else_=cls.tipo_usuario,
        )

    @property
    def is_admin(self):
        """Retorna True se for administrador, desenvolvedor ou o novo supervisor de veículos"""
        return self.tipo_usuario in [self.TIPO_ADMIN, self.TIPO_DEV, self.TIPO_ADMIN_SUPERVISOR]

    @property
    def is_piloto(self):
        """Retorna True se for piloto ou o novo supervisor (ganha acesso aos menus do piloto)"""
        return self.tipo_usuario in [self.TIPO_PILOTO, self.TIPO_ADMIN_SUPERVISOR]

    def set_senha(self, senha):
        from app.shared.password_policy import PasswordPolicyError, validate_password

        error = validate_password(senha)
        if error:
            raise PasswordPolicyError(error)
        self.senha_hash = generate_password_hash(senha)
        self.senha_alterada_em = datetime.now(timezone.utc).replace(tzinfo=None)

    def check_senha(self, senha):
        return check_password_hash(self.senha_hash, senha)


class PoliticaSenha(db.Model):
    __tablename__ = "politica_senha"

    id = db.Column(db.Integer(), primary_key=True)
    validade_dias = db.Column(db.Integer(), nullable=False, default=90)
    atualizado_em = db.Column(db.DateTime(), nullable=True)
    atualizado_por_id = db.Column(db.Integer(), db.ForeignKey("usuarios.id", ondelete="SET NULL"), nullable=True)
    __table_args__ = (
        db.CheckConstraint("id = 1", name="ck_politica_senha_singleton"),
        db.CheckConstraint("validade_dias BETWEEN 1 AND 365", name="ck_politica_senha_validade"),
    )

class CentralTiUsuarioConfiguracao(db.Model):
    """An explicit personal selection replaces the profile's capabilities."""

    __tablename__ = "central_ti_usuarios_configuracoes"
    usuario_id = db.Column(db.Integer, db.ForeignKey("usuarios.id", ondelete="CASCADE"), primary_key=True)
    nome_acesso = db.Column(db.String(80), nullable=False, default="", server_default="")
    versao = db.Column(db.Integer, nullable=False, server_default="1")
    atualizado_em = db.Column(db.DateTime, nullable=False, server_default=db.func.now())
    atualizado_por_id = db.Column(db.Integer, db.ForeignKey("usuarios.id", ondelete="SET NULL"), nullable=True)
    __table_args__ = (db.CheckConstraint("versao >= 1", name="ck_central_ti_usuario_versao"),)


class CentralTiUsuarioSelecao(db.Model):
    __tablename__ = "central_ti_usuarios_selecoes"
    usuario_id = db.Column(db.Integer, db.ForeignKey("central_ti_usuarios_configuracoes.usuario_id", ondelete="CASCADE"), primary_key=True)
    codigo = db.Column(db.String(120), primary_key=True)


class CentralTiUsuarioAuditoria(db.Model):
    __tablename__ = "central_ti_usuarios_auditoria"
    id = db.Column(db.Integer, primary_key=True)
    lote = db.Column(db.String(36), nullable=False, index=True)
    usuario_alvo_id = db.Column(db.Integer, db.ForeignKey("usuarios.id", ondelete="SET NULL"), nullable=True, index=True)
    usuario_id = db.Column(db.Integer, db.ForeignKey("usuarios.id", ondelete="SET NULL"), nullable=True)
    usuario_login = db.Column(db.String(50), nullable=False)
    versao_anterior = db.Column(db.Integer, nullable=False)
    versao_nova = db.Column(db.Integer, nullable=False)
    antes = db.Column(db.JSON, nullable=False)
    depois = db.Column(db.JSON, nullable=False)
    criado_em = db.Column(db.DateTime, nullable=False, server_default=db.func.now())
    __table_args__ = (db.CheckConstraint("versao_anterior >= 0 AND versao_nova > versao_anterior", name="ck_central_ti_usuario_auditoria_versao"),)


class CentralTiPerfilConfiguracao(db.Model):
    """Proposed profile configuration; not consumed by access checks yet."""

    __tablename__ = "central_ti_perfis_configuracoes"

    perfil_codigo = db.Column(db.String(20), primary_key=True)
    versao = db.Column(db.Integer, nullable=False, server_default="1")
    atualizado_em = db.Column(db.DateTime, nullable=False, server_default=db.func.now())
    atualizado_por_id = db.Column(db.Integer, db.ForeignKey("usuarios.id", ondelete="SET NULL"), nullable=True)
    __table_args__ = (db.CheckConstraint("versao >= 1", name="ck_central_ti_perfil_versao"),)


class CentralTiSelecao(db.Model):
    __tablename__ = "central_ti_selecoes"

    perfil_codigo = db.Column(
        db.String(20), db.ForeignKey("central_ti_perfis_configuracoes.perfil_codigo", ondelete="CASCADE"),
        primary_key=True,
    )
    codigo = db.Column(db.String(120), primary_key=True)


class CentralTiAuditoria(db.Model):
    __tablename__ = "central_ti_auditoria"

    id = db.Column(db.Integer, primary_key=True)
    lote = db.Column(db.String(36), nullable=False, index=True)
    perfil_codigo = db.Column(db.String(20), nullable=False, index=True)
    usuario_id = db.Column(db.Integer, db.ForeignKey("usuarios.id", ondelete="SET NULL"), nullable=True)
    usuario_login = db.Column(db.String(50), nullable=False)
    versao_anterior = db.Column(db.Integer, nullable=False)
    versao_nova = db.Column(db.Integer, nullable=False)
    antes = db.Column(db.JSON, nullable=False)
    depois = db.Column(db.JSON, nullable=False)
    criado_em = db.Column(db.DateTime, nullable=False, server_default=db.func.now())
    __table_args__ = (
        db.CheckConstraint("versao_anterior >= 0 AND versao_nova > versao_anterior", name="ck_central_ti_auditoria_versao"),
    )


class FeedbackTopico(db.Model):
    __tablename__ = "feedback_topicos"

    id = db.Column(db.Integer, primary_key=True)
    prefeitura_id = db.Column(db.Integer, db.ForeignKey("prefeituras.id"), nullable=True, index=True)
    uvis_usuario_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"), nullable=False, index=True)
    uvis_nome = db.Column(db.String(100), nullable=False, index=True)
    regiao = db.Column(db.String(50), nullable=True, index=True)

    criado_por_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"), nullable=False, index=True)
    criado_por_nome = db.Column(db.String(100), nullable=False)
    criado_por_tipo = db.Column(db.String(20), nullable=True, index=True)

    titulo = db.Column(db.String(180), nullable=False, index=True)
    descricao = db.Column(db.Text, nullable=False)
    categoria = db.Column(db.String(30), nullable=False, default="sugestao", index=True)
    setor_suporte = db.Column(db.String(30), nullable=True, index=True)
    status = db.Column(db.String(30), nullable=False, default="aberto", index=True)
    prioridade = db.Column(db.String(20), nullable=False, default="media", index=True)

    responsavel_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"), nullable=True, index=True)
    resolvido_em = db.Column(db.DateTime, nullable=True, index=True)
    criado_em = db.Column(db.DateTime, nullable=False, default=datetime.now, index=True)
    atualizado_em = db.Column(db.DateTime, nullable=False, default=datetime.now, onupdate=datetime.now, index=True)

    prefeitura = db.relationship("Prefeitura", lazy="joined")
    uvis_usuario = db.relationship("Usuario", foreign_keys=[uvis_usuario_id], back_populates="feedbacks_da_uvis", lazy="joined")
    criado_por = db.relationship("Usuario", foreign_keys=[criado_por_id], back_populates="feedbacks_criados", lazy="joined")
    responsavel = db.relationship("Usuario", foreign_keys=[responsavel_id], lazy="joined")
    comentarios = db.relationship(
        "FeedbackComentario",
        back_populates="topico",
        cascade="all, delete-orphan",
        lazy="select",
        order_by="FeedbackComentario.criado_em.asc()",
    )

    __table_args__ = (
        db.Index("ix_feedback_topicos_scope", "prefeitura_id", "regiao", "uvis_usuario_id"),
        db.Index("ix_feedback_topicos_status_updated", "status", "atualizado_em"),
    )


class FeedbackComentario(db.Model):
    __tablename__ = "feedback_comentarios"

    id = db.Column(db.Integer, primary_key=True)
    topico_id = db.Column(db.Integer, db.ForeignKey("feedback_topicos.id"), nullable=False, index=True)
    usuario_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"), nullable=False, index=True)
    usuario_nome = db.Column(db.String(100), nullable=False)
    usuario_tipo = db.Column(db.String(20), nullable=True, index=True)
    mensagem = db.Column(db.Text, nullable=False)
    interno = db.Column(db.Boolean, nullable=False, default=False, index=True)
    criado_em = db.Column(db.DateTime, nullable=False, default=datetime.now, index=True)

    topico = db.relationship("FeedbackTopico", back_populates="comentarios", lazy="joined")
    usuario = db.relationship("Usuario", lazy="joined")
    anexos = db.relationship(
        "FeedbackComentarioAnexo",
        back_populates="comentario",
        cascade="all, delete-orphan",
        lazy="select",
        order_by="FeedbackComentarioAnexo.id.asc()",
    )


class FeedbackComentarioAnexo(db.Model):
    __tablename__ = "feedback_comentario_anexos"

    id = db.Column(db.Integer, primary_key=True)
    comentario_id = db.Column(db.Integer, db.ForeignKey("feedback_comentarios.id"), nullable=False, index=True)
    arquivo_path = db.Column(db.String(255), nullable=False)
    arquivo_nome = db.Column(db.String(255), nullable=False)
    mime_type = db.Column(db.String(120), nullable=True)
    tamanho_bytes = db.Column(db.Integer, nullable=True)
    criado_em = db.Column(db.DateTime, nullable=False, default=datetime.now, index=True)

    comentario = db.relationship("FeedbackComentario", back_populates="anexos", lazy="joined")

# -------------------------------------------------------------
# EQUIPE UVIS (até 5 pessoas por UVIS)
# - 1 linha por membro
# - limite 5 via ordem 1..5 (CheckConstraint) + UniqueConstraint(uvis_usuario_id, ordem)
# -------------------------------------------------------------
# -------------------------------------------------------------
# AUDITORIA DE USUARIOS
# -------------------------------------------------------------
class AuditoriaUsuario(db.Model):
    __tablename__ = "auditoria_usuarios"

    id = db.Column(db.Integer, primary_key=True)

    usuario_id = db.Column(db.Integer, nullable=True, index=True)
    usuario_nome = db.Column(db.String(100), nullable=False, index=True)
    usuario_login = db.Column(db.String(50), nullable=True, index=True)
    tipo_usuario = db.Column(db.String(20), nullable=True, index=True)

    metodo = db.Column(db.String(10), nullable=False, index=True)
    tipo_evento = db.Column(db.String(20), nullable=False, index=True)
    endpoint = db.Column(db.String(120), nullable=True, index=True)
    path = db.Column(db.String(255), nullable=False, index=True)
    query_string = db.Column(db.Text)

    status_code = db.Column(db.Integer, nullable=False, index=True)
    ip = db.Column(db.String(64), nullable=True, index=True)
    user_agent = db.Column(db.Text)
    referrer = db.Column(db.String(255), nullable=True)

    criado_em = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)

    # Nullable additions preserve historical rows without inventing old details.
    evento_id = db.Column(db.String(36), unique=True, nullable=True)
    requisicao_id = db.Column(db.String(36), index=True, nullable=True)
    prefeitura_id = db.Column(db.Integer, index=True, nullable=True)
    prefeitura_usuario_id = db.Column(db.Integer, nullable=True)
    objeto_tipo = db.Column(db.String(100), index=True, nullable=True)
    objeto_id = db.Column(db.String(100), nullable=True)
    resultado = db.Column(db.String(30), index=True, nullable=True)
    detalhes = db.Column(db.JSON, nullable=True)
    arquivo_id = db.Column(db.String(36), db.ForeignKey('auditoria_arquivos.id'), index=True, nullable=True)
    arquivado_em = db.Column(db.DateTime, nullable=True, index=True)


class AuditoriaSyslogEntrega(db.Model):
    __tablename__ = 'auditoria_syslog_entregas'
    auditoria_id = db.Column(db.Integer, db.ForeignKey('auditoria_usuarios.id', ondelete='CASCADE'), primary_key=True)
    enviado_em = db.Column(db.DateTime, nullable=True)
    tentativas = db.Column(db.Integer, nullable=False, default=0)
    proxima_tentativa = db.Column(db.DateTime, nullable=False)
    lease_token = db.Column(db.String(36), nullable=True)
    lease_ate = db.Column(db.DateTime, nullable=True)
    ultimo_erro = db.Column(db.String(200), nullable=True)


class AuditoriaArquivo(db.Model):
    __tablename__ = 'auditoria_arquivos'
    id = db.Column(db.String(36), primary_key=True)
    caminho = db.Column(db.String(500), nullable=False, unique=True)
    conteudo = db.Column(db.Text, nullable=True)
    sha256 = db.Column(db.String(64), nullable=False)
    quantidade = db.Column(db.Integer, nullable=False)
    prefeitura_id = db.Column(db.Integer, nullable=True)
    criado_em = db.Column(db.DateTime, nullable=False)
    enviado_em = db.Column(db.DateTime, nullable=True)
    tentativas = db.Column(db.Integer, nullable=False, default=0)
    proxima_tentativa = db.Column(db.DateTime, nullable=False, index=True)
    lease_token = db.Column(db.String(36), nullable=True)
    lease_ate = db.Column(db.DateTime, nullable=True)
    ultimo_erro = db.Column(db.String(200), nullable=True)


class AuditoriaInstalacao(db.Model):
    __tablename__ = 'auditoria_instalacao'
    id = db.Column(db.Integer, primary_key=True)
    identificador = db.Column(db.String(36), nullable=False)
    __table_args__ = (db.CheckConstraint('id = 1', name='ck_auditoria_instalacao_singleton'),)


# -------------------------------------------------------------
# EQUIPE UVIS (atÃ© 5 pessoas por UVIS)
# - 1 linha por membro
# - limite 5 via ordem 1..5 (CheckConstraint) + UniqueConstraint(uvis_usuario_id, ordem)
# -------------------------------------------------------------
class WatchdogDeployEvent(db.Model):
    __tablename__ = "watchdog_deploy_events"

    id = db.Column(db.Integer, primary_key=True)
    event_id = db.Column(db.String(64), nullable=False, unique=True, index=True)
    status = db.Column(db.String(30), nullable=False, default="redeploy_triggered", index=True)
    source = db.Column(db.String(60), nullable=True, index=True)
    health_url = db.Column(db.String(255), nullable=True)
    failures = db.Column(db.Integer, nullable=False, default=0)
    attempts = db.Column(db.Integer, nullable=False, default=0)
    started_at = db.Column(db.DateTime, nullable=True, index=True)
    recovered_at = db.Column(db.DateTime, nullable=True, index=True)
    criado_em = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)


class PreferenciasMenu(db.Model):
    """Uma linha por usuário e central, com estatísticas agregadas por atalho."""

    __tablename__ = "usuario_preferencias_menu"

    usuario_id = db.Column(db.Integer, db.ForeignKey("usuarios.id", ondelete="CASCADE"), primary_key=True)
    contexto = db.Column(db.String(16), primary_key=True)
    favoritos = db.Column(db.JSON, nullable=False, default=list)
    acessos = db.Column(db.JSON, nullable=False, default=dict)
    organizacao = db.Column(db.JSON, nullable=True)


class UsuarioPresenca(db.Model):
    __tablename__ = "usuario_presencas"

    id = db.Column(db.Integer, primary_key=True)
    usuario_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"), nullable=False, unique=True, index=True)

    primeiro_acesso_em = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)
    ultimo_acesso_em = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)
    login_em = db.Column(db.DateTime, nullable=True, index=True)
    logout_em = db.Column(db.DateTime, nullable=True, index=True)

    ultimo_metodo = db.Column(db.String(10), nullable=True)
    ultimo_endpoint = db.Column(db.String(120), nullable=True, index=True)
    ultimo_path = db.Column(db.String(255), nullable=False, default="/", index=True)
    ultimo_query_string = db.Column(db.Text, nullable=True)

    ip = db.Column(db.String(64), nullable=True, index=True)
    user_agent = db.Column(db.Text, nullable=True)
    referrer = db.Column(db.String(255), nullable=True)

    usuario = db.relationship("Usuario", back_populates="presenca", lazy="joined")


class EquipeUvis(db.Model):
    __tablename__ = "equipe_uvis"

    id = db.Column(db.Integer, primary_key=True)

    uvis_usuario_id = db.Column(
        db.Integer,
        db.ForeignKey("usuarios.id"),
        nullable=False,
        index=True
    )

    # nome da equipe (agrupa membros)
    nome_equipe = db.Column(db.String(100), nullable=False, index=True)

    # slot fixo pra limitar em 5 DENTRO da equipe
    ordem = db.Column(db.Integer, nullable=False)

    # dados do membro
    nome = db.Column(db.String(100), nullable=False, index=True)
    funcao = db.Column(db.String(80))
    contato = db.Column(db.String(80))

    criado_em = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)

    uvis_usuario = db.relationship("Usuario", back_populates="equipe_uvis_membros")

    __table_args__ = (
        db.UniqueConstraint("uvis_usuario_id", "nome_equipe", "ordem", name="uq_equipe_uvis_equipe_slot"),
        db.CheckConstraint("ordem >= 1 AND ordem <= 5", name="ck_equipe_uvis_ordem_1_5"),
        db.Index("ix_equipe_uvis_uvis", "uvis_usuario_id"),
        db.Index("ix_equipe_uvis_uvis_equipe", "uvis_usuario_id", "nome_equipe"),
        db.Index("ix_equipe_uvis_uvis_equipe_ordem", "uvis_usuario_id", "nome_equipe", "ordem"),
    )


# -------------------------------------------------------------
# PILOTOS (cadastro do piloto)
# -------------------------------------------------------------
class Pilotos(db.Model):
    __tablename__ = "pilotos"

    id = db.Column(db.Integer, primary_key=True, index=True)
    prefeitura_id = db.Column(db.Integer, db.ForeignKey("prefeituras.id"), nullable=True, index=True)

    nome_piloto = db.Column(db.String(100), nullable=False, index=True)
    regiao = db.Column(db.String(20))
    regiao_alternativa = db.Column(db.String(20))
    telefone = db.Column(db.String(20))
    prefeitura = db.relationship("Prefeitura", back_populates="pilotos", lazy="joined")

    # Solicitações atribuídas ao piloto
    solicitacoes = db.relationship(
        "Solicitacao",
        back_populates="piloto",
        lazy="select"
    )

    # UVIS que este piloto atende (vínculo N:N via PilotoUvis)
    vinculos_uvis = db.relationship(
        "PilotoUvis",
        back_populates="piloto",
        lazy="select",
        cascade="all, delete-orphan"
    )


# -------------------------------------------------------------
# VÍNCULO PILOTO ↔ UVIS (N:N)
# -------------------------------------------------------------
class PilotoUvis(db.Model):
    __tablename__ = "piloto_uvis"

    id = db.Column(db.Integer, primary_key=True)

    piloto_id = db.Column(
        db.Integer,
        db.ForeignKey("pilotos.id"),
        nullable=False,
        index=True
    )

    uvis_usuario_id = db.Column(
        db.Integer,
        db.ForeignKey("usuarios.id"),
        nullable=False,
        index=True
    )

    criado_em = db.Column(
        db.DateTime,
        default=datetime.now,
        nullable=False,
        index=True
    )

    piloto = db.relationship("Pilotos", back_populates="vinculos_uvis")
    uvis_usuario = db.relationship("Usuario", back_populates="vinculos_pilotos")

    __table_args__ = (
        db.UniqueConstraint("piloto_id", "uvis_usuario_id", name="uq_piloto_uvis"),
        db.Index("ix_piloto_uvis_piloto", "piloto_id"),
        db.Index("ix_piloto_uvis_uvis", "uvis_usuario_id"),
    )


# -------------------------------------------------------------
# SOLICITAÇÃO / ORDEM DE SERVIÇO
# -------------------------------------------------------------
class Solicitacao(db.Model):
    __tablename__ = "solicitacoes"

    versao_edicao = db.Column(db.Integer, nullable=False, default=1, server_default="1")
    __mapper_args__ = {"version_id_col": versao_edicao}

    id = db.Column(db.Integer, primary_key=True)
    prefeitura_id = db.Column(db.Integer, db.ForeignKey("prefeituras.id"), nullable=True, index=True)

    # Dados Básicos e Data
    data_agendamento = db.Column(db.Date, nullable=False, index=True)
    hora_agendamento = db.Column(db.Time, nullable=False)

    foco = db.Column(db.String(50), nullable=False, index=True)

    # Detalhes Operacionais
    tipo_operacao = db.Column(db.String(50), index=True) #monitoramento ou tratamento
    tipo_visita = db.Column(db.String(50), index=True)
    tipo_imovel = db.Column(db.String(30), index=True)
    altura_voo = db.Column(db.String(20), index=True)
    distrito_administrativo = db.Column(db.String(100))

    criadouro = db.Column(db.Boolean, default=False)
    apoio_cet = db.Column(db.Boolean, default=False)

    observacao = db.Column(db.Text)
    area_restrita = db.Column(db.Boolean, default=False, nullable=False)

    # Endereço
    cep = db.Column(db.String(9), nullable=False)
    logradouro = db.Column(db.String(150), nullable=False)
    bairro = db.Column(db.String(100), nullable=False, index=True)
    cidade = db.Column(db.String(100), nullable=False, index=True)
    uf = db.Column(db.String(2), nullable=False, index=True)

    numero = db.Column(db.String(20))
    complemento = db.Column(db.String(100))

    # Geolocalização
    latitude = db.Column(db.String(50))
    longitude = db.Column(db.String(50))
    place_id = db.Column(db.String(255), index=True)
    perimetro_planejado = db.Column(db.Text)   # JSON com as coordenadas do desenho da UVIS
    perimetro_executado = db.Column(db.Text)   # JSON com o log real do drone (telemetria)

    #Trava de endereços para evitar duplicidade de voos em endereços já atendidos
    endereco_bloqueado = db.Column(db.Boolean, default=False, nullable=False)

    # Anexos
    anexo_path = db.Column(db.String(255))
    anexo_nome = db.Column(db.String(255))

    # Controle Admin
    protocolo = db.Column(db.String(50), index=True)
    justificativa = db.Column(db.Text)
    equipe_uvis_nome = db.Column(db.String(100), index=True)
    quadra_confirmada_admin = db.Column(db.Boolean, default=False, nullable=False, index=True)
    quadra_visualizada_admin = db.Column(db.Boolean, default=False, nullable=False, index=True)
    quadra_visualizada_admin_em = db.Column(db.DateTime, nullable=True, index=True)

    data_criacao = db.Column(db.DateTime, default=datetime.now, index=True)

    status = db.Column(db.String(30), default="EM ANÁLISE", index=True)

    # UVIS (usuário) que criou/abriu a OS
    usuario_id = db.Column(
        db.Integer,
        db.ForeignKey("usuarios.id"),
        nullable=False,
        index=True
    )
    usuario = db.relationship("Usuario", back_populates="solicitacoes")
    prefeitura = db.relationship("Prefeitura", back_populates="solicitacoes", lazy="joined")

    # Piloto responsável
    piloto_id = db.Column(
        db.Integer,
        db.ForeignKey("pilotos.id"),
        nullable=True,
        index=True
    )
    piloto = db.relationship("Pilotos", back_populates="solicitacoes")

    # Equipe responsável
    equipe_id = db.Column(
        db.Integer,
        db.ForeignKey("equipes.id"),
        nullable=True,
        index=True
    )
    equipe = db.relationship("Equipe", lazy="joined")

    origem_retorno_id = db.Column(
        db.Integer,
        db.ForeignKey("solicitacoes.id"),
        nullable=True,
        index=True
    )
    gerada_automaticamente = db.Column(
        db.Boolean,
        default=False,
        nullable=False,
        index=True
    )
    origem_retorno = db.relationship(
        "Solicitacao",
        remote_side=[id],
        backref=db.backref("retornos_automaticos", lazy="select")
    )

    ordem_servico = db.relationship(
        "OrdemServico",
        back_populates="solicitacao",
        uselist=False,
        lazy="select",
        cascade="all, delete-orphan"
    )
    ordem_servico_equipe_uvis = db.relationship(
        "OrdemServicoEquipeUvis",
        back_populates="solicitacao",
        uselist=False,
        lazy="select",
        cascade="all, delete-orphan"
    )

    __table_args__ = (
        db.Index("ix_solicitacao_data_status", "data_criacao", "status"),
        db.Index("ix_solicitacao_usuario_data", "usuario_id", "data_criacao"),
        db.Index("ix_solicitacao_piloto_data", "piloto_id", "data_criacao"),
        db.Index("ix_solicitacao_agenda", "data_agendamento", "hora_agendamento"),
    )


class RelatoSaude(db.Model):
    """A self-reported illness suspicion; never a confirmed case or focus/OS."""
    __tablename__ = 'relatos_saude'
    id = db.Column(db.Integer, primary_key=True)
    prefeitura_id = db.Column(db.Integer, db.ForeignKey('prefeituras.id'), nullable=False, index=True)
    uvis_usuario_id = db.Column(db.Integer, db.ForeignKey('usuarios.id'), index=True)
    protocolo = db.Column(db.String(40), nullable=False, unique=True)
    envio_id = db.Column(db.String(64), nullable=False, unique=True)
    origem_hash = db.Column(db.String(64), nullable=False, index=True)
    status = db.Column(db.String(30), nullable=False, default='RECEBIDO', index=True)
    cidadao_nome = db.Column(db.String(150), nullable=False)
    cidadao_telefone = db.Column(db.String(30), nullable=False)
    logradouro = db.Column(db.String(150), nullable=False)
    numero = db.Column(db.String(20), nullable=False)
    bairro = db.Column(db.String(100), nullable=False)
    descricao = db.Column(db.Text, nullable=False)
    inicio_sintomas = db.Column(db.Date)
    consentimento = db.Column(db.Boolean, nullable=False)
    criado_em = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    atualizado_em = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    concluido_em = db.Column(db.DateTime)
    versao = db.Column(db.Integer, nullable=False, default=1)
    __mapper_args__ = {'version_id_col': versao}
    prefeitura = db.relationship('Prefeitura')
    uvis = db.relationship('Usuario', foreign_keys=[uvis_usuario_id])
    eventos = db.relationship('RelatoSaudeEvento', back_populates='relato', order_by='RelatoSaudeEvento.id')


class RelatoSaudeEvento(db.Model):
    __tablename__ = 'relatos_saude_eventos'
    id = db.Column(db.Integer, primary_key=True)
    relato_id = db.Column(db.Integer, db.ForeignKey('relatos_saude.id'), nullable=False, index=True)
    usuario_id = db.Column(db.Integer, db.ForeignKey('usuarios.id'))
    uvis_usuario_id = db.Column(db.Integer, db.ForeignKey('usuarios.id'))
    responsavel = db.Column(db.String(150), nullable=False)
    acao = db.Column(db.String(30), nullable=False)
    status = db.Column(db.String(30), nullable=False)
    observacao = db.Column(db.Text)
    criado_em = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    relato = db.relationship('RelatoSaude', back_populates='eventos')
    uvis = db.relationship('Usuario', foreign_keys=[uvis_usuario_id])


class Denuncia(db.Model):
    __tablename__ = "denuncias"

    STATUS_RECEBIDA = "RECEBIDA"
    STATUS_EM_TRIAGEM_COVISA = "EM_TRIAGEM_COVISA"
    STATUS_ENCAMINHADA_COORDENADORIA = "ENCAMINHADA_COORDENADORIA"
    STATUS_ENCAMINHADA_UVIS = "ENCAMINHADA_UVIS"
    STATUS_CONVERTIDA_SOLICITACAO = "CONVERTIDA_SOLICITACAO"
    STATUS_ARQUIVADA = "ARQUIVADA"

    versao_edicao = db.Column(db.Integer, nullable=False, default=1, server_default="1")
    __mapper_args__ = {"version_id_col": versao_edicao}

    id = db.Column(db.Integer, primary_key=True)
    protocolo = db.Column(db.String(40), nullable=False, unique=True, index=True)
    status = db.Column(db.String(40), nullable=False, default=STATUS_RECEBIDA, index=True)

    tipo_visita = db.Column(db.String(50), nullable=False, index=True)
    tipo_imovel = db.Column(db.String(30), nullable=True, index=True)
    foco = db.Column(db.String(80), nullable=False, index=True)
    descricao = db.Column(db.Text)

    cep = db.Column(db.String(9), nullable=True, index=True)
    logradouro = db.Column(db.String(150), nullable=False)
    numero = db.Column(db.String(20), nullable=False)
    complemento = db.Column(db.String(100))
    bairro = db.Column(db.String(100), nullable=False, index=True)
    cidade = db.Column(db.String(100), nullable=False, index=True)
    uf = db.Column(db.String(2), nullable=False, index=True)
    latitude = db.Column(db.String(50))
    longitude = db.Column(db.String(50))
    place_id = db.Column(db.String(255), index=True)

    cidadao_nome = db.Column(db.String(150), nullable=False)
    cidadao_cpf = db.Column(db.String(14), nullable=False, index=True)
    cidadao_rg = db.Column(db.String(30), nullable=False, index=True)
    cidadao_telefone = db.Column(db.String(30), nullable=False)

    prefeitura_id = db.Column(db.Integer, db.ForeignKey("prefeituras.id"), nullable=True, index=True)
    coordenadoria = db.Column(db.String(100), nullable=True, index=True)
    uvis_usuario_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"), nullable=True, index=True)
    solicitacao_id = db.Column(db.Integer, db.ForeignKey("solicitacoes.id"), nullable=True, unique=True, index=True)
    triado_por_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"), nullable=True, index=True)
    encaminhado_em = db.Column(db.DateTime, nullable=True, index=True)
    arquivado_em = db.Column(db.DateTime, nullable=True, index=True)
    arquivado_motivo = db.Column(db.Text, nullable=True)

    ip_origem = db.Column(db.String(64), nullable=True)
    user_agent = db.Column(db.Text, nullable=True)
    consentimento = db.Column(db.Boolean, nullable=False, default=False)
    criado_em = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)
    atualizado_em = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now, nullable=False, index=True)

    prefeitura = db.relationship("Prefeitura", back_populates="denuncias", lazy="joined")
    uvis_usuario = db.relationship("Usuario", foreign_keys=[uvis_usuario_id], lazy="joined")
    solicitacao = db.relationship("Solicitacao", foreign_keys=[solicitacao_id], lazy="joined")
    triado_por = db.relationship("Usuario", foreign_keys=[triado_por_id], lazy="joined")
    anexos = db.relationship(
        "DenunciaAnexo",
        back_populates="denuncia",
        cascade="all, delete-orphan",
        lazy="select",
        order_by="DenunciaAnexo.id.asc()",
    )

    __table_args__ = (
        db.Index("ix_denuncias_status_criado", "status", "criado_em"),
        db.Index("ix_denuncias_localizacao", "cidade", "uf", "bairro"),
        db.Index("ix_denuncias_fluxo", "coordenadoria", "uvis_usuario_id", "status"),
    )


class DenunciaAnexo(db.Model):
    __tablename__ = "denuncia_anexos"

    id = db.Column(db.Integer, primary_key=True)
    denuncia_id = db.Column(db.Integer, db.ForeignKey("denuncias.id"), nullable=False, index=True)
    arquivo_path = db.Column(db.String(255), nullable=False)
    arquivo_nome = db.Column(db.String(255), nullable=False)
    mime_type = db.Column(db.String(120), nullable=True)
    tamanho_bytes = db.Column(db.Integer, nullable=True)
    tipo_midia = db.Column(db.String(20), nullable=False, default="arquivo", index=True)
    criado_em = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)

    denuncia = db.relationship("Denuncia", back_populates="anexos", lazy="joined")


# -------------------------------------------------------------
# ORDEM DE SERVICO (execucao do voo)
# -------------------------------------------------------------
class OrdemServico(db.Model):
    __tablename__ = "ordens_servico"

    versao_edicao = db.Column(db.Integer, nullable=False, default=1, server_default="1")
    __mapper_args__ = {"version_id_col": versao_edicao}

    id = db.Column(db.Integer, primary_key=True)

    # vínculo 1:1 com a solicitação original
    solicitacao_id = db.Column(
        db.Integer,
        db.ForeignKey("solicitacoes.id"),
        nullable=False,
        unique=True,
        index=True
    )

    # equipe executora
    equipe_id = db.Column(
        db.Integer,
        db.ForeignKey("equipes.id"),
        nullable=False,
        index=True
    )

    # campos do formulario Excel (aba: "formularios")
    identificador_os = db.Column(db.String(100), index=True)
    respondido_por = db.Column(db.String(150), index=True)
    respondido_em = db.Column(db.DateTime, index=True)

    situacao_aplicacao = db.Column(db.String(100), index=True)
    larva_visualizada = db.Column(db.String(20))
    retornar_proxima_semana_monitorar_larvas = db.Column(db.String(20))

    distrito_administrativo = db.Column(db.String(100))
    nome_rf_ace_responsavel_os = db.Column(db.String(200))
    criadouro_os_tipo_volume = db.Column(db.Text)

    data_aplicacao = db.Column(db.Date, index=True)
    hora_inicio_aplicacao = db.Column(db.Time)
    hora_termino_aplicacao = db.Column(db.Time)

    tratamento_adicional_realizado = db.Column(db.String(20))
    quantos_quais = db.Column(db.Text)

    descricao_produto = db.Column(db.String(200))
    formulacao_produto = db.Column(db.String(200))
    dosagem_g_10l = db.Column(db.String(50))
    calculo_dosagem_planejado = db.Column(db.Text)
    calculo_dosagem_planejado_em = db.Column(db.DateTime, index=True)

    tipo_aplicacao = db.Column(db.String(100), index=True)
    quantidade_produto_administrada_ml = db.Column(db.Float)

    pulverizacao_area_l_ha = db.Column(db.Float)

    prefixo_aeronave_pulverizacao = db.Column(db.String(100), index=True)
    prefixo_aeronave_monitoramento = db.Column(db.String(100), index=True)

    quantidade_videos_registradas = db.Column(db.Integer)
    quantidade_imagens_registradas = db.Column(db.Integer)

    imagem_principal = db.Column(db.String(255))
    outras_imagens = db.Column(db.Text)  # JSON array de paths
    video = db.Column(db.String(255))
    uvis_visualizado = db.Column(db.Boolean, default=False, nullable=False, index=True)
    uvis_visualizado_em = db.Column(db.DateTime, nullable=True, index=True)
    uvis_visualizado_por_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"), nullable=True, index=True)
    uvis_visualizado_por = db.relationship("Usuario", foreign_keys=[uvis_visualizado_por_id], lazy="joined")

    ponta_pulverizacao = db.Column(db.String(100))

    temperatura_c = db.Column(db.Float)
    umidade_relativa_pct = db.Column(db.Float)
    velocidade_vento_kmh = db.Column(db.Float)

    motivo_nao_realizacao = db.Column(db.String(255))
    observacoes = db.Column(db.Text)

    piloto = db.Column(db.String(150), index=True)
    assinatura_piloto = db.Column(db.Text)

    auxiliar = db.Column(db.String(150), index=True)

    proprietario_ou_preposto = db.Column(db.String(200))
    assinatura_proprietario_ou_preposto = db.Column(db.Text)

    # ----------------------------
    # Drone usado na OS (FK) + snapshot
    # ----------------------------
    drone_id = db.Column(db.Integer, db.ForeignKey("drones.id"), nullable=True, index=True)
    drone = db.relationship(
        "Drones", 
        foreign_keys=[drone_id], # <--- ISSO RESOLVE O ERRO
        lazy="joined"
    )

    # Relacionamento 2: Drone de Monitoramento
    drone_monitoramento_id = db.Column(db.Integer, db.ForeignKey("drones.id"), nullable=True, index=True)
    drone_monitoramento = db.relationship(
        "Drones", 
        foreign_keys=[drone_monitoramento_id], # <--- ISSO RESOLVE O ERRO
        lazy="joined"
    )

    dji_kml_route_id = db.Column(
        db.Integer,
        db.ForeignKey("dji_flight_kml_routes.id"),
        nullable=True,
        index=True,
    )
    dji_kml_route = db.relationship(
        "DjiFlightKmlRoute",
        foreign_keys=[dji_kml_route_id],
        lazy="joined",
    )

    # Snapshots do primeiro drone
    drone_denominacao = db.Column(db.String(100)) # 'renomacao'
    drone_modelo = db.Column(db.String(100))
    drone_numero_serie = db.Column(db.String(100))
    drone_registro_anatel = db.Column(db.String(50))
    drone_registro_anac = db.Column(db.String(50))


    # Snapshots do drone de monitoramento
    drone_monitoramento_denominacao = db.Column(db.String(100)) #  'renomacao'
    drone_monitoramento_modelo = db.Column(db.String(100))
    drone_monitoramento_numero_serie = db.Column(db.String(100))
    drone_monitoramento_registro_anatel = db.Column(db.String(50))
    drone_monitoramento_registro_anac = db.Column(db.String(50))

    solicitacao = db.relationship("Solicitacao", back_populates="ordem_servico")
    equipe = db.relationship("Equipe", back_populates="ordens_servico")

    __table_args__ = (
        db.Index("ix_os_equipe", "equipe_id"),
        db.Index("ix_os_identificador", "identificador_os"),
        db.Index("ix_os_respondido_em", "respondido_em"),
        db.Index("ix_os_data_aplicacao", "data_aplicacao"),
        db.Index("ix_os_equipe_drone", "equipe_id", "drone_id"),
    )


class OsAnaliseLarvascan(db.Model):
    __tablename__ = "os_analises_larvascan"
    __table_args__ = (
        db.Index("ix_os_analises_larvascan_ordem_data", "ordem_servico_id", "criado_em"),
        db.CheckConstraint("tempo_ms >= 0", name="ck_os_analises_larvascan_tempo"),
    )

    id = db.Column(db.String(36), primary_key=True)
    ordem_servico_id = db.Column(db.Integer, db.ForeignKey("ordens_servico.id", ondelete="CASCADE"), nullable=False)
    usuario_id = db.Column(db.Integer, db.ForeignKey("usuarios.id", ondelete="SET NULL"))
    fonte = db.Column(db.String(24), nullable=False)
    referencia = db.Column(db.String(64))
    tempo_ms = db.Column(db.Integer)
    modelos = db.Column(db.JSON, nullable=False)
    busca_larvas = db.Column(db.Boolean, nullable=False)
    marcacoes = db.Column(db.JSON, nullable=False)
    criado_em = db.Column(db.DateTime(timezone=True), nullable=False, server_default=db.func.now())


class LarvascanExemploTreino(db.Model):
    __tablename__ = "larvascan_exemplos_treino"
    __table_args__ = (
        db.Index("ix_larvascan_exemplos_treino_ordem", "ordem_servico_id"),
        db.CheckConstraint("tempo_ms >= 0", name="ck_larvascan_exemplos_treino_tempo"),
    )

    id = db.Column(db.String(36), primary_key=True)
    ordem_servico_id = db.Column(db.Integer, db.ForeignKey("ordens_servico.id", ondelete="CASCADE"))
    usuario_id = db.Column(db.Integer, db.ForeignKey("usuarios.id", ondelete="SET NULL"))
    fonte = db.Column(db.String(24), nullable=False)
    referencia = db.Column(db.String(64))
    tempo_ms = db.Column(db.Integer)
    grupo = db.Column(db.String(80), nullable=False)
    larvas_avaliaveis = db.Column(db.Boolean, nullable=False)
    largura = db.Column(db.Integer, nullable=False)
    altura = db.Column(db.Integer, nullable=False)
    caixas = db.Column(db.JSON, nullable=False)
    jpeg = db.Column(db.LargeBinary, nullable=False)
    criado_em = db.Column(db.DateTime(timezone=True), nullable=False, server_default=db.func.now())


class OrdemServicoEquipeUvis(db.Model):
    __tablename__ = "ordens_servico_equipe_uvis"

    versao_edicao = db.Column(db.Integer, nullable=False, default=1, server_default="1")
    __mapper_args__ = {"version_id_col": versao_edicao}

    id = db.Column(db.Integer, primary_key=True)

    solicitacao_id = db.Column(
        db.Integer,
        db.ForeignKey("solicitacoes.id"),
        nullable=False,
        unique=True,
        index=True
    )

    equipe_uvis_nome = db.Column(db.String(100), nullable=False, index=True)
    equipe_id = db.Column(db.Integer, db.ForeignKey("equipes.id"), nullable=True, index=True)

    identificador_os = db.Column(db.String(100), index=True)
    respondido_por = db.Column(db.String(150), index=True)
    respondido_em = db.Column(db.DateTime, index=True)
    status = db.Column(db.String(30), nullable=False, default="EM_ANDAMENTO", index=True)

    situacao_aplicacao = db.Column(db.String(100), index=True)
    tratamento_adicional_realizado = db.Column(db.String(20))
    quantos_quais = db.Column(db.Text)
    quantidade_produto_administrada_ml = db.Column(db.Float)
    motivo_nao_realizacao = db.Column(db.String(255))
    larva_visualizada = db.Column(db.String(20))
    retornar_proxima_semana_monitorar_larvas = db.Column(db.String(20))
    retorno_monitoramento_em = db.Column(db.DateTime, index=True)
    observacoes = db.Column(db.Text)

    criado_em = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)
    atualizado_em = db.Column(
        db.DateTime,
        default=datetime.now,
        onupdate=datetime.now,
        nullable=False,
        index=True
    )

    solicitacao = db.relationship("Solicitacao", back_populates="ordem_servico_equipe_uvis")
    equipe = db.relationship("Equipe", lazy="joined")


# -------------------------------------------------------------
# NOTIFICACOES
# -------------------------------------------------------------
class Notificacao(db.Model):
    __tablename__ = "notificacoes"

    TITULO_URGENCIA_CHECKLIST = "URGÊNCIA no checklist"
    EVENTOS_RESPONSAVEL_QUADRO = ("atribuicao", "devolucao", "aprovacao")

    id = db.Column(db.Integer, primary_key=True)

    usuario_id = db.Column(
        db.Integer,
        db.ForeignKey("usuarios.id"),
        nullable=False,
        index=True
    )

    titulo = db.Column(db.String(140), nullable=False)
    mensagem = db.Column(db.Text)
    link = db.Column(db.String(255))
    preventiva_plano_id = db.Column(db.Integer, db.ForeignKey("preventiva_planos.id", ondelete="CASCADE"), index=True)
    chave_preventiva = db.Column(db.String(100), unique=True, index=True)
    checklist_veiculo_id = db.Column(db.Integer, db.ForeignKey("checklists_semanais_veiculo.id", ondelete="CASCADE"), index=True)
    semana_lembrete_checklist = db.Column(db.Date)
    tarefa_equipe_id = db.Column(db.Integer, db.ForeignKey("tarefas_equipe.id", ondelete="CASCADE"), index=True)
    evento_quadro = db.Column(db.String(12))

    criada_em = db.Column(
        db.DateTime,
        default=datetime.now,
        nullable=False,
        index=True
    )

    lida_em = db.Column(db.DateTime, index=True)
    apagada_em = db.Column(db.DateTime, index=True)

    __table_args__ = (
        db.UniqueConstraint("usuario_id", "checklist_veiculo_id", name="uq_notificacao_usuario_checklist_veiculo"),
        db.Index("uq_notificacao_lembrete_checklist_semanal", "usuario_id", "semana_lembrete_checklist", unique=True),
        db.CheckConstraint(
            "(tarefa_equipe_id IS NULL AND evento_quadro IS NULL) OR "
            "(tarefa_equipe_id IS NOT NULL AND evento_quadro IS NOT NULL "
            "AND evento_quadro IN ('atribuicao', 'revisao', 'devolucao', 'aprovacao'))",
            name="ck_notificacoes_evento_quadro",
        ),
    )

    @hybrid_property
    def urgencia_checklist(self):
        return self.checklist_veiculo_id is not None and self.titulo.startswith(self.TITULO_URGENCIA_CHECKLIST)

    @urgencia_checklist.expression
    def urgencia_checklist(cls):
        return cls.checklist_veiculo_id.isnot(None) & cls.titulo.startswith(cls.TITULO_URGENCIA_CHECKLIST)


# -------------------------------------------------------------
# CLIENTES
# -------------------------------------------------------------
class Clientes(db.Model):
    __tablename__ = "clientes"

    id = db.Column(db.Integer, primary_key=True, index=True)
    prefeitura_id = db.Column(db.Integer, db.ForeignKey("prefeituras.id"), nullable=True, index=True)

    nome_cliente = db.Column(db.String(100), nullable=False, index=True)

    documento = db.Column(db.String(50), unique=True, nullable=False, index=True)

    contato = db.Column(db.String(100))
    telefone = db.Column(db.String(20))
    email = db.Column(db.String(100), index=True)
    endereco = db.Column(db.String(255))
    prefeitura = db.relationship("Prefeitura", back_populates="clientes", lazy="joined")


# -------------------------------------------------------------
# CLIENTES AGRO
# -------------------------------------------------------------
class ParceiroAgro(db.Model):
    __tablename__ = "parceiros_agro"
    id = db.Column(db.Integer, primary_key=True)
    prefeitura_id = db.Column(db.Integer, db.ForeignKey("prefeituras.id"), index=True)
    chave_unica = db.Column(db.String(64), nullable=False, unique=True)
    nome = db.Column(db.String(180), nullable=False)
    cidade = db.Column(db.String(180), nullable=False)
    telefone = db.Column(db.String(100), nullable=False, default="")
    whatsapp = db.Column(db.String(100), nullable=False, default="")
    oportunidade = db.Column(db.Text, nullable=False, default="")
    culturas = db.Column(db.Text, nullable=False, default="")
    abordagem = db.Column(db.Text, nullable=False, default="")
    fontes = db.Column(db.JSON, nullable=False, default=list)
    status = db.Column(db.String(30), nullable=False, default="A_ABORDAR", index=True)
    responsavel = db.Column(db.String(180), nullable=False, default="")
    proximo_contato = db.Column(db.Date, index=True)
    ultimo_contato = db.Column(db.DateTime)
    versao = db.Column(db.Integer, nullable=False, default=1)
    criado_em = db.Column(db.DateTime, nullable=False, default=datetime.now)
    atualizado_em = db.Column(db.DateTime, nullable=False, default=datetime.now)
    historico = db.relationship("ParceiroAgroHistorico", back_populates="parceiro", lazy="select",
                                order_by="ParceiroAgroHistorico.id.desc()")


class ParceiroAgroHistorico(db.Model):
    __tablename__ = "parceiros_agro_historico"
    id = db.Column(db.Integer, primary_key=True)
    parceiro_id = db.Column(db.Integer, db.ForeignKey("parceiros_agro.id"), nullable=False, index=True)
    usuario_id = db.Column(db.Integer, db.ForeignKey("usuarios.id", ondelete="SET NULL"))
    autor = db.Column(db.String(180), nullable=False)
    acao = db.Column(db.String(40), nullable=False)
    status_anterior = db.Column(db.String(30))
    status_novo = db.Column(db.String(30), nullable=False)
    observacao = db.Column(db.Text, nullable=False, default="")
    criado_em = db.Column(db.DateTime, nullable=False, default=datetime.now)
    parceiro = db.relationship("ParceiroAgro", back_populates="historico")


class ClienteAgro(db.Model):
    __tablename__ = "clientes_agro"
    __table_args__ = (db.UniqueConstraint("empresa_slug", "documento", name="uq_clientes_agro_empresa_documento"),)

    id = db.Column(db.Integer, primary_key=True, index=True)
    prefeitura_id = db.Column(db.Integer, db.ForeignKey("prefeituras.id"), nullable=True, index=True)
    empresa_slug = db.Column(db.String(80), nullable=False, default="ija")

    documento = db.Column(db.String(50), nullable=True, index=True)
    nome = db.Column(db.String(150), nullable=False, index=True)

    cep = db.Column(db.String(9), nullable=True)
    logradouro = db.Column(db.String(150), nullable=True)
    numero = db.Column(db.String(20), nullable=True)
    complemento = db.Column(db.String(100))
    bairro = db.Column(db.String(100), nullable=True, index=True)
    cidade = db.Column(db.String(100), nullable=True, index=True)
    uf = db.Column(db.String(2), nullable=True, index=True)

    criado_em = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)

    prefeitura = db.relationship("Prefeitura", back_populates="clientes_agro", lazy="joined")
    orcamentos = db.relationship(
        "OrcamentoAgro",
        back_populates="cliente",
        lazy="select",
        cascade="all, delete-orphan",
    )
    financeiros = db.relationship("FinanceiroAgro", back_populates="cliente", lazy="select")
    financeiros_entradas = db.relationship("FinanceiroAgroEntrada", back_populates="cliente", lazy="select")
    financeiros_saidas = db.relationship("FinanceiroAgroSaida", back_populates="cliente", lazy="select")


# -------------------------------------------------------------
# FORNECEDORES AGRO
# -------------------------------------------------------------
class FornecedorAgro(db.Model):
    __tablename__ = "fornecedores_agro"
    __table_args__ = (db.UniqueConstraint("empresa_slug", "documento", name="uq_fornecedores_agro_empresa_documento"),)

    id = db.Column(db.Integer, primary_key=True, index=True)
    prefeitura_id = db.Column(db.Integer, db.ForeignKey("prefeituras.id"), nullable=True, index=True)
    empresa_slug = db.Column(db.String(80), nullable=False, default="ija")

    documento = db.Column(db.String(50), nullable=True)
    nome = db.Column(db.String(150), nullable=False, index=True)

    cep = db.Column(db.String(9), nullable=True)
    logradouro = db.Column(db.String(150), nullable=True)
    numero = db.Column(db.String(20), nullable=True)
    complemento = db.Column(db.String(100))
    bairro = db.Column(db.String(100), nullable=True, index=True)
    cidade = db.Column(db.String(100), nullable=True, index=True)
    uf = db.Column(db.String(2), nullable=True, index=True)

    criado_em = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)

    prefeitura = db.relationship("Prefeitura", back_populates="fornecedores_agro", lazy="joined")
    financeiros_saidas = db.relationship("FinanceiroAgroSaida", back_populates="fornecedor", lazy="select")


# -------------------------------------------------------------
# ORCAMENTOS AGRO
# -------------------------------------------------------------
class OrcamentoAgro(db.Model):
    __tablename__ = "orcamentos_agro"

    SERVICO_MAPEAMENTO = "Mapeamento"
    SERVICO_MAPEAMENTO_PULVERIZACAO = "Mapeamento e pulverização"
    SERVICO_PULVERIZACAO = "Pulverização"

    id = db.Column(db.Integer, primary_key=True, index=True)
    prefeitura_id = db.Column(db.Integer, db.ForeignKey("prefeituras.id"), nullable=True, index=True)
    cliente_agro_id = db.Column(db.Integer, db.ForeignKey("clientes_agro.id"), nullable=True, index=True)

    cliente_nome = db.Column(db.String(150), nullable=False, index=True)
    cliente_documento = db.Column(db.String(50), nullable=True, index=True)
    nome_fazenda = db.Column(db.String(150), nullable=False, index=True)
    mapeamento = db.Column(db.Boolean, default=False, nullable=False, index=True)
    risco_operacional = db.Column(db.Text)
    cultura = db.Column(db.String(100), index=True)
    cultura_alternativa = db.Column(db.String(100), index=True)
    servico = db.Column(db.String(50), nullable=False, default=SERVICO_MAPEAMENTO, index=True)
    area_ha = db.Column(db.Numeric(12, 2), nullable=True, default=0)
    elaborado_por_nome = db.Column(db.String(150), index=True)
    preco_base = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    preco_mapeamento = db.Column("preco_monitoramento", db.Numeric(12, 2), nullable=False, default=0)
    preco_pulverizacao = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    preco_pulverizacao_adicional = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    deslocamento_habilitado = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    deslocamento_valor_km = db.Column(db.Numeric(12, 2), nullable=False, default=0, server_default="0")
    deslocamento_km = db.Column(db.Numeric(12, 2), nullable=False, default=0, server_default="0")
    drone_agro_id = db.Column(db.Integer, db.ForeignKey("equipamentos_agro.id"), nullable=True, index=True)
    drone_mapeamento_agro_id = db.Column(db.Integer, db.ForeignKey("equipamentos_agro.id"), nullable=True, index=True)
    drone_tipo = db.Column(db.String(50))
    drone_identificacao = db.Column(db.String(100))
    drone_modelo = db.Column(db.String(100))
    drone_funcao_operacional = db.Column(db.String(30))
    drone_registro_anatel = db.Column(db.String(50))
    drone_registro_anac = db.Column(db.String(50))
    drone_capacidade_tanque_l = db.Column(db.Numeric(10, 2))
    drone_mapeamento_identificacao = db.Column(db.String(100))
    drone_mapeamento_modelo = db.Column(db.String(100))
    drone_mapeamento_funcao_operacional = db.Column(db.String(30))
    drone_mapeamento_registro_anatel = db.Column(db.String(50))
    drone_mapeamento_registro_anac = db.Column(db.String(50))
    possui_produto_aplicado = db.Column(db.Boolean, default=False, nullable=False, index=True)
    produto_aplicado_receituario = db.Column(db.Text)
    inicio_aplicacao_prevista = db.Column(db.Date, index=True)
    fim_aplicacao_prevista = db.Column(db.Date, index=True)

    cep = db.Column(db.String(9), nullable=False)
    logradouro = db.Column(db.String(150), nullable=False)
    numero = db.Column(db.String(20), nullable=False)
    complemento = db.Column(db.String(100))
    bairro = db.Column(db.String(100), nullable=False, index=True)
    cidade = db.Column(db.String(100), nullable=False, index=True)
    uf = db.Column(db.String(2), nullable=False, index=True)

    anexo_path = db.Column(db.String(255))
    anexo_nome = db.Column(db.String(255))
    protocolo = db.Column(db.String(80), index=True)

    data_criacao = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)

    prefeitura = db.relationship("Prefeitura", back_populates="orcamentos_agro", lazy="joined")
    cliente = db.relationship("ClienteAgro", back_populates="orcamentos", lazy="joined")
    drone_agro = db.relationship("EquipamentoAgro", foreign_keys=[drone_agro_id], lazy="joined")
    drone_mapeamento_agro = db.relationship("EquipamentoAgro", foreign_keys=[drone_mapeamento_agro_id], lazy="joined")
    contrato = db.relationship(
        "ContratoAgro",
        back_populates="orcamento",
        uselist=False,
        lazy="select",
        cascade="all, delete-orphan",
    )
    rd_mapeamento = db.relationship(
        "RdMapeamentoAgro",
        back_populates="orcamento",
        uselist=False,
        lazy="select",
        cascade="all, delete-orphan",
    )
    ordens_servico = db.relationship("OrdemServicoAgro", back_populates="orcamento", lazy="select")
    financeiros = db.relationship("FinanceiroAgro", back_populates="orcamento", lazy="select")

    __table_args__ = (
        db.Index("ix_orcamentos_agro_cliente_data", "cliente_agro_id", "data_criacao"),
        db.Index("ix_orcamentos_agro_protocolo_data", "protocolo", "data_criacao"),
    )

    @staticmethod
    def _decimal_or_zero(value):
        if value in (None, ""):
            return Decimal("0")
        if isinstance(value, Decimal):
            return value
        try:
            return Decimal(str(value))
        except (InvalidOperation, ValueError, TypeError):
            return Decimal("0")

    @staticmethod
    def _format_decimal_br(value):
        amount = OrcamentoAgro._decimal_or_zero(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        return f"{amount:.2f}".replace(".", ",")

    @classmethod
    def calcular_valor_item(cls, area_ha, valor_por_ha):
        area = cls._decimal_or_zero(area_ha)
        valor = cls._decimal_or_zero(valor_por_ha)
        return (area * valor).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    @classmethod
    def calcular_valor_total(
        cls,
        area_ha,
        preco_pulverizacao,
        preco_mapeamento=0,
        *,
        mapeamento_ativo=False,
        preco_pulverizacao_adicional=0,
        pulverizacao_adicional_ativa=False,
        deslocamento_total=0,
    ):
        total = cls.calcular_valor_item(area_ha, preco_pulverizacao) + deslocamento_total
        if mapeamento_ativo:
            total += cls.calcular_valor_item(area_ha, preco_mapeamento)
        if pulverizacao_adicional_ativa:
            total += cls.calcular_valor_item(area_ha, preco_pulverizacao_adicional)
        return total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    @property
    def culturas_formatadas(self):
        culturas = []
        for cultura in (self.cultura, self.cultura_alternativa):
            valor = (cultura or "").strip()
            if valor and valor not in culturas:
                culturas.append(valor)
        return " / ".join(culturas)

    @property
    def inclui_mapeamento(self):
        return bool(
            self.mapeamento
            or self._decimal_or_zero(self.preco_mapeamento) > 0
            or self.servico in (self.SERVICO_MAPEAMENTO, self.SERVICO_MAPEAMENTO_PULVERIZACAO)
        )

    @property
    def inclui_pulverizacao(self):
        return self._decimal_or_zero(self.preco_pulverizacao) > 0 or self.servico in (
            self.SERVICO_MAPEAMENTO_PULVERIZACAO,
            self.SERVICO_PULVERIZACAO,
        )

    @property
    def inclui_pulverizacao_adicional(self):
        return (
            self._decimal_or_zero(self.preco_pulverizacao_adicional) > 0
            or bool((self.cultura_alternativa or "").strip())
        )

    @property
    def area_ha_formatada(self):
        if self.area_ha in (None, ""):
            return ""
        return self._format_decimal_br(self.area_ha)

    @property
    def estimativa_aplicacao_dias(self):
        if not self.inicio_aplicacao_prevista or not self.fim_aplicacao_prevista:
            return None
        if self.fim_aplicacao_prevista < self.inicio_aplicacao_prevista:
            return None
        return (self.fim_aplicacao_prevista - self.inicio_aplicacao_prevista).days + 1

    @property
    def valor_mapeamento_total(self):
        if not self.inclui_mapeamento:
            return Decimal("0.00")
        return self.calcular_valor_item(self.area_ha, self.preco_mapeamento)

    @property
    def valor_pulverizacao_total(self):
        if not self.inclui_pulverizacao:
            return Decimal("0.00")
        return self.calcular_valor_item(self.area_ha, self.preco_pulverizacao)

    @property
    def valor_pulverizacao_adicional_total(self):
        if not self.inclui_pulverizacao_adicional:
            return Decimal("0.00")
        return self.calcular_valor_item(self.area_ha, self.preco_pulverizacao_adicional)

    @property
    def deslocamento_total(self):
        if not self.deslocamento_habilitado:
            return Decimal("0.00")
        return self.calcular_valor_item(self.deslocamento_km, self.deslocamento_valor_km)

    @property
    def valor_total_calculado(self):
        return self.calcular_valor_total(
            self.area_ha,
            self.preco_pulverizacao,
            self.preco_mapeamento if self.inclui_mapeamento else 0,
            mapeamento_ativo=self.inclui_mapeamento,
            preco_pulverizacao_adicional=(
                self.preco_pulverizacao_adicional if self.inclui_pulverizacao_adicional else 0
            ),
            pulverizacao_adicional_ativa=self.inclui_pulverizacao_adicional,
            deslocamento_total=self.deslocamento_total,
        )


# -------------------------------------------------------------
# CONTRATOS AGRO
# -------------------------------------------------------------
class ContratoAgro(db.Model):
    __tablename__ = "contratos_agro"

    STATUS_EM_ELABORACAO = "EM ELABORACAO"
    STATUS_APROVADO = "APROVADO"
    STATUS_OPTIONS = (
        STATUS_EM_ELABORACAO,
        STATUS_APROVADO,
    )

    id = db.Column(db.Integer, primary_key=True, index=True)
    prefeitura_id = db.Column(db.Integer, db.ForeignKey("prefeituras.id"), nullable=True, index=True)
    orcamento_agro_id = db.Column(db.Integer, db.ForeignKey("orcamentos_agro.id"), nullable=False, unique=True, index=True)
    equipe_agro_id = db.Column(db.Integer, db.ForeignKey("equipes_agro.id"), nullable=True, index=True)

    status = db.Column(db.String(30), nullable=False, default=STATUS_EM_ELABORACAO, index=True)

    contratante_nome = db.Column(db.String(150), nullable=False, index=True)
    contratante_documento = db.Column(db.String(50), nullable=False, index=True)
    contratante_rg = db.Column(db.String(40), index=True)

    contratante_cep = db.Column(db.String(9), nullable=False)
    contratante_logradouro = db.Column(db.String(150), nullable=False)
    contratante_numero = db.Column(db.String(20), nullable=False)
    contratante_complemento = db.Column(db.String(100))
    contratante_bairro = db.Column(db.String(100), nullable=False, index=True)
    contratante_cidade = db.Column(db.String(100), nullable=False, index=True)
    contratante_uf = db.Column(db.String(2), nullable=False, index=True)

    propriedade_nome = db.Column(db.String(150), nullable=False, index=True)
    propriedade_cep = db.Column(db.String(9), nullable=False)
    propriedade_logradouro = db.Column(db.String(150), nullable=False)
    propriedade_numero = db.Column(db.String(20), nullable=False)
    propriedade_complemento = db.Column(db.String(100))
    propriedade_bairro = db.Column(db.String(100), nullable=False, index=True)
    propriedade_cidade = db.Column(db.String(100), nullable=False, index=True)
    propriedade_uf = db.Column(db.String(2), nullable=False, index=True)

    descricao_servico = db.Column(db.Text, nullable=False)
    cultura = db.Column(db.String(100), index=True)
    cultura_alternativa = db.Column(db.String(100), index=True)
    area_contratada = db.Column(db.String(50))

    valor_total = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    valor_mapeamento_ha = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    valor_pulverizacao_ha = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    valor_pulverizacao_adicional_ha = db.Column(db.Numeric(12, 2), nullable=False, default=0)

    prazo_inicio_dias = db.Column(db.Integer, nullable=False, default=10)
    prazo_pagamento_dias = db.Column(db.Integer, nullable=False, default=10)
    cidade_assinatura = db.Column(db.String(100), nullable=False, default="São Paulo")
    foro_cidade = db.Column(db.String(100), nullable=False, default="São Paulo")
    data_assinatura = db.Column(db.Date)
    observacoes_adicionais = db.Column(db.Text)
    comprovante_pagamento_path = db.Column(db.String(255))
    comprovante_pagamento_nome = db.Column(db.String(255))
    comprovante_pagamento_enviado_em = db.Column(db.DateTime, index=True)

    criado_em = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)
    atualizado_em = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True, onupdate=datetime.now)

    prefeitura = db.relationship("Prefeitura", back_populates="contratos_agro", lazy="joined")
    orcamento = db.relationship("OrcamentoAgro", back_populates="contrato", lazy="joined")
    equipe = db.relationship("EquipeAgro", back_populates="contratos", lazy="joined")
    ordens_servico = db.relationship("OrdemServicoAgro", back_populates="contrato", lazy="select")
    financeiros = db.relationship("FinanceiroAgro", back_populates="contrato", lazy="select")

    @property
    def culturas_formatadas(self):
        culturas = []
        for cultura in (self.cultura, self.cultura_alternativa):
            valor = (cultura or "").strip()
            if valor and valor not in culturas:
                culturas.append(valor)
        return " / ".join(culturas)

    __table_args__ = (
        db.Index("ix_contratos_agro_orcamento_data", "orcamento_agro_id", "atualizado_em"),
        db.Index("ix_contratos_agro_status_equipe", "status", "equipe_agro_id"),
    )


# -------------------------------------------------------------
# RD DE MAPEAMENTO AGRO
# -------------------------------------------------------------
class RdMapeamentoAgro(db.Model):
    __tablename__ = "rds_mapeamento_agro"

    STATUS_AGUARDANDO_PREENCHIMENTO = "AGUARDANDO PREENCHIMENTO"
    STATUS_PREENCHIDO = "PREENCHIDO"
    STATUS_OPTIONS = (
        STATUS_AGUARDANDO_PREENCHIMENTO,
        STATUS_PREENCHIDO,
    )
    RESPOSTA_SIM = "SIM"
    RESPOSTA_NAO = "NAO"
    RESPOSTA_OPTIONS = (
        RESPOSTA_SIM,
        RESPOSTA_NAO,
    )

    id = db.Column(db.Integer, primary_key=True, index=True)
    prefeitura_id = db.Column(db.Integer, db.ForeignKey("prefeituras.id"), nullable=True, index=True)
    orcamento_agro_id = db.Column(db.Integer, db.ForeignKey("orcamentos_agro.id"), nullable=False, unique=True, index=True)
    equipe_agro_id = db.Column(db.Integer, db.ForeignKey("equipes_agro.id"), nullable=True, index=True)
    piloto_agro_id = db.Column(db.Integer, db.ForeignKey("pilotos_agro.id"), nullable=True, index=True)

    status = db.Column(db.String(40), nullable=False, default=STATUS_AGUARDANDO_PREENCHIMENTO, index=True)

    cliente_nome = db.Column(db.String(150), nullable=False, index=True)
    numero_os = db.Column(db.String(80), index=True)
    propriedade_nome = db.Column(db.String(150), nullable=False, index=True)
    municipio = db.Column(db.String(100), nullable=False, index=True)
    uf = db.Column(db.String(2), index=True)
    proprietario_ou_preposto = db.Column(db.String(150))

    tipo_servico = db.Column(db.String(120))
    cultura = db.Column(db.String(150))
    equipamento = db.Column(db.String(150))
    altura_voo_m = db.Column(db.Numeric(10, 2))
    area_ha = db.Column(db.Numeric(12, 2))
    sobreposicao_frontal_pct = db.Column(db.Numeric(10, 2))
    sobreposicao_lateral_pct = db.Column(db.Numeric(10, 2))
    gsd = db.Column(db.String(50))
    outros = db.Column(db.Text)
    data_relatorio = db.Column(db.Date, index=True)

    rede_energia_baixa = db.Column(db.String(3))
    rede_energia_alta_media = db.Column(db.String(3))
    poste = db.Column(db.String(3))
    poste_com_tirante = db.Column(db.String(3))
    acesso_area = db.Column(db.String(3))
    arvores_secas = db.Column(db.String(3))
    outros_area = db.Column(db.Text)

    observacoes = db.Column(db.Text)
    responsavel_nome = db.Column(db.String(150))

    enviado_em = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)
    preenchido_em = db.Column(db.DateTime, index=True)
    criado_em = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)
    atualizado_em = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True, onupdate=datetime.now)

    prefeitura = db.relationship("Prefeitura", back_populates="rds_mapeamento_agro", lazy="joined")
    orcamento = db.relationship("OrcamentoAgro", back_populates="rd_mapeamento", lazy="joined")
    equipe = db.relationship("EquipeAgro", back_populates="rds_mapeamento", lazy="joined")
    piloto = db.relationship("PilotoAgro", back_populates="rds_mapeamento_preenchidos", lazy="joined")

    __table_args__ = (
        db.Index("ix_rd_mapeamento_status_equipe", "status", "equipe_agro_id"),
        db.Index("ix_rd_mapeamento_orcamento_status", "orcamento_agro_id", "status"),
    )


# -------------------------------------------------------------
# ORDENS DE SERVICO AGRO
# -------------------------------------------------------------
class OrdemServicoAgro(db.Model):
    __tablename__ = "ordens_servico_agro"

    STATUS_PLANEJADA = "PLANEJADA"
    STATUS_EM_EXECUCAO = "EM EXECUCAO"
    STATUS_CONCLUIDA = "CONCLUIDA"
    STATUS_CANCELADA = "CANCELADA"
    STATUS_OPTIONS = (
        STATUS_PLANEJADA,
        STATUS_EM_EXECUCAO,
        STATUS_CONCLUIDA,
        STATUS_CANCELADA,
    )

    id = db.Column(db.Integer, primary_key=True, index=True)
    prefeitura_id = db.Column(db.Integer, db.ForeignKey("prefeituras.id"), nullable=True, index=True)
    contrato_agro_id = db.Column(db.Integer, db.ForeignKey("contratos_agro.id"), nullable=False, index=True)
    orcamento_agro_id = db.Column(db.Integer, db.ForeignKey("orcamentos_agro.id"), nullable=False, index=True)
    equipe_agro_id = db.Column(db.Integer, db.ForeignKey("equipes_agro.id"), nullable=False, index=True)
    piloto_agro_id = db.Column(db.Integer, db.ForeignKey("pilotos_agro.id"), nullable=True, index=True)

    drone_pulverizacao_id = db.Column(db.Integer, db.ForeignKey("equipamentos_agro.id"), nullable=True, index=True)
    drone_mapeamento_id = db.Column(db.Integer, db.ForeignKey("equipamentos_agro.id"), nullable=True, index=True)

    identificador_os = db.Column(db.String(50), nullable=False, unique=True, index=True)
    status = db.Column(db.String(30), nullable=False, default=STATUS_PLANEJADA, index=True)
    data_aplicacao = db.Column(db.Date, index=True)
    periodo_aplicacao = db.Column(db.String(120))

    cliente_nome = db.Column(db.String(150), nullable=False, index=True)
    propriedade_nome = db.Column(db.String(150), nullable=False, index=True)
    cultura = db.Column(db.String(100), index=True)
    servico = db.Column(db.String(50), index=True)
    protocolo = db.Column(db.String(80), index=True)
    cidade_operacao = db.Column(db.String(100), index=True)
    uf_operacao = db.Column(db.String(2), index=True)

    drone_pulverizacao_identificacao = db.Column(db.String(100))
    drone_pulverizacao_modelo = db.Column(db.String(100))
    drone_pulverizacao_tipo = db.Column(db.String(50))
    drone_pulverizacao_registro_anatel = db.Column(db.String(50))
    drone_pulverizacao_registro_anac = db.Column(db.String(50))

    drone_mapeamento_identificacao = db.Column(db.String(100))
    drone_mapeamento_modelo = db.Column(db.String(100))
    drone_mapeamento_tipo = db.Column(db.String(50))
    drone_mapeamento_registro_anatel = db.Column(db.String(50))
    drone_mapeamento_registro_anac = db.Column(db.String(50))

    altura_voo_m = db.Column(db.Numeric(10, 2))
    largura_faixa_m = db.Column(db.Numeric(10, 2))
    ponta_pulverizacao = db.Column(db.String(100))
    mapeamento_descricao = db.Column(db.String(120))

    temperatura_min_c = db.Column(db.Numeric(10, 2))
    temperatura_max_c = db.Column(db.Numeric(10, 2))
    umidade_min_pct = db.Column(db.Numeric(10, 2))
    umidade_max_pct = db.Column(db.Numeric(10, 2))
    vento_min_kmh = db.Column(db.Numeric(10, 2))
    vento_max_kmh = db.Column(db.Numeric(10, 2))

    area_total_ha = db.Column(db.Numeric(12, 2))
    total_calda_l = db.Column(db.Numeric(12, 2))
    media_aplicada_l_ha = db.Column(db.Numeric(12, 2))
    taxa_aplicacao_l_ha = db.Column(db.Numeric(12, 2))
    tipo_aplicacao = db.Column(db.String(100))

    produto_aplicado = db.Column(db.String(200))
    formulacao_produto = db.Column(db.String(200))
    dosagem = db.Column(db.String(100))
    classe_toxica = db.Column(db.String(100))

    relatorio_pdf_path = db.Column(db.String(255))
    relatorio_pdf_nome = db.Column(db.String(255))
    mapa_aplicacao_path = db.Column(db.String(255))
    mapa_aplicacao_nome = db.Column(db.String(255))
    agro_kml_route_id = db.Column(
        db.Integer,
        db.ForeignKey("agro_flight_kml_routes.id"),
        nullable=True,
        index=True,
    )
    observacoes = db.Column(db.Text)

    criado_em = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)
    atualizado_em = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True, onupdate=datetime.now)
    finalizado_em = db.Column(db.DateTime, index=True)

    prefeitura = db.relationship("Prefeitura", back_populates="ordens_servico_agro", lazy="joined")
    contrato = db.relationship("ContratoAgro", back_populates="ordens_servico", lazy="joined")
    orcamento = db.relationship("OrcamentoAgro", back_populates="ordens_servico", lazy="joined")
    equipe = db.relationship("EquipeAgro", back_populates="ordens_servico", lazy="joined")
    piloto = db.relationship("PilotoAgro", back_populates="ordens_servico", lazy="joined")
    drone_pulverizacao = db.relationship("EquipamentoAgro", foreign_keys=[drone_pulverizacao_id], back_populates="ordens_servico_pulverizacao", lazy="joined")
    drone_mapeamento = db.relationship("EquipamentoAgro", foreign_keys=[drone_mapeamento_id], back_populates="ordens_servico_mapeamento", lazy="joined")
    agro_kml_route = db.relationship("AgroFlightKmlRoute", foreign_keys=[agro_kml_route_id], lazy="joined")
    financeiros = db.relationship("FinanceiroAgro", back_populates="ordem_servico", lazy="select")

    __table_args__ = (
        db.Index("ix_os_agro_status_equipe", "status", "equipe_agro_id"),
        db.Index("ix_os_agro_contrato_data", "contrato_agro_id", "data_aplicacao"),
        db.Index("ix_os_agro_piloto_status", "piloto_agro_id", "status"),
    )


# -------------------------------------------------------------
# FINANCEIRO AGRO
# -------------------------------------------------------------
class ValoresContaFinanceira:
    impostos = db.Column(db.JSON, nullable=False, default=dict, server_default="{}")
    desconto = db.Column(db.Numeric(12, 2), nullable=False, default=0, server_default="0")
    juros = db.Column(db.Numeric(12, 2), nullable=False, default=0, server_default="0")
    multa = db.Column(db.Numeric(12, 2), nullable=False, default=0, server_default="0")

    @property
    def valor_retido(self):
        return total_retido(self.impostos)

    @property
    def valor_liquido(self):
        return self.valor_decimal - self.valor_retido

    @property
    def valor_baixa(self):
        return calcular_baixa(self.valor_liquido, self.desconto, self.juros, self.multa)


class FinanceiroAgro(ValoresContaFinanceira, db.Model):
    __tablename__ = "financeiro_agro"

    STATUS_PENDENTE = "PENDENTE"
    STATUS_PARCIAL = "PARCIAL"
    STATUS_RECEBIDO = "RECEBIDO"
    STATUS_VENCIDO = "VENCIDO"
    STATUS_CANCELADO = "CANCELADO"
    STATUS_OPTIONS = (
        STATUS_PENDENTE,
        STATUS_PARCIAL,
        STATUS_RECEBIDO,
        STATUS_VENCIDO,
        STATUS_CANCELADO,
    )

    id = db.Column(db.Integer, primary_key=True, index=True)
    prefeitura_id = db.Column(db.Integer, db.ForeignKey("prefeituras.id"), nullable=True, index=True)
    cliente_agro_id = db.Column(db.Integer, db.ForeignKey("clientes_agro.id"), nullable=True, index=True)
    orcamento_agro_id = db.Column(db.Integer, db.ForeignKey("orcamentos_agro.id"), nullable=True, index=True)
    contrato_agro_id = db.Column(db.Integer, db.ForeignKey("contratos_agro.id"), nullable=False, index=True)
    ordem_servico_agro_id = db.Column(db.Integer, db.ForeignKey("ordens_servico_agro.id"), nullable=True, index=True)
    banco_agro_id = db.Column(db.Integer, db.ForeignKey("banco_agro.id"), nullable=True, index=True)

    cliente_nome = db.Column(db.String(150), nullable=False, index=True)
    cultura = db.Column(db.String(100), index=True)
    forma_recebimento = db.Column(db.String(50))
    status = db.Column(db.String(30), nullable=False, default=STATUS_PENDENTE, index=True)
    observacoes = db.Column(db.Text)

    competencia_mes = db.Column(db.Integer, index=True)
    competencia_ano = db.Column(db.Integer, index=True)

    data_elaboracao_contrato = db.Column(db.Date, index=True)
    data_servico_executado = db.Column(db.Date, index=True)
    data_vencimento = db.Column(db.Date, nullable=False, index=True)
    data_recebimento = db.Column(db.Date, index=True)

    area_mapeamento_ha = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    valor_mapeamento_ha = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    total_mapeamento = db.Column(db.Numeric(12, 2), nullable=False, default=0)

    area_pulverizacao_ha = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    area_pulverizada_real_ha = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    valor_pulverizacao_ha = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    total_pulverizacao = db.Column(db.Numeric(12, 2), nullable=False, default=0)

    valor_total_contrato = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    valor_recebido = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    recebimentos_anteriores = db.Column(db.JSON, nullable=False, default=dict, server_default="{}")

    comissao_por_ha = db.Column(db.Numeric(12, 2), nullable=False, default=8)
    valor_comissao = db.Column(db.Numeric(12, 2), nullable=False, default=0)

    comissao_cooperativa_por_ha = db.Column(db.Numeric(12, 2), nullable=False, default=10)
    valor_comissao_cooperativa = db.Column(db.Numeric(12, 2), nullable=False, default=0)

    criado_em = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)
    atualizado_em = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True, onupdate=datetime.now)

    prefeitura = db.relationship("Prefeitura", back_populates="financeiros_agro", lazy="joined")
    cliente = db.relationship("ClienteAgro", back_populates="financeiros", lazy="joined")
    orcamento = db.relationship("OrcamentoAgro", back_populates="financeiros", lazy="joined")
    contrato = db.relationship("ContratoAgro", back_populates="financeiros", lazy="joined")
    ordem_servico = db.relationship("OrdemServicoAgro", back_populates="financeiros", lazy="select")
    banco_agro = db.relationship("BancoAgro", back_populates="financeiros_agro", lazy="joined")

    __table_args__ = (
        db.Index("ix_financeiro_agro_status_vencimento", "status", "data_vencimento"),
        db.Index("ix_financeiro_agro_competencia", "competencia_ano", "competencia_mes"),
        db.Index("ix_financeiro_agro_contrato_vencimento", "contrato_agro_id", "data_vencimento"),
    )

    @staticmethod
    def _decimal_or_zero(value):
        if value in (None, ""):
            return Decimal("0")
        if isinstance(value, Decimal):
            return value
        try:
            return Decimal(str(value))
        except (InvalidOperation, ValueError, TypeError):
            return Decimal("0")

    @classmethod
    def calcular_total_item(cls, area_ha, valor_por_ha):
        area = cls._decimal_or_zero(area_ha)
        valor = cls._decimal_or_zero(valor_por_ha)
        return (area * valor).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    @classmethod
    def calcular_total_comissao(cls, area_ha, valor_por_ha):
        return cls.calcular_total_item(area_ha, valor_por_ha)

    @property
    def valor_decimal(self):
        return self._decimal_or_zero(self.valor_total_contrato)

    @property
    def total_comissoes(self):
        return (
            self._decimal_or_zero(self.valor_comissao)
            + self._decimal_or_zero(self.valor_comissao_cooperativa)
        ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    @property
    def valor_liquido_previsto(self):
        return (
            self.valor_liquido - self.total_comissoes
        ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    @property
    def valor_recebido_decimal(self):
        return self._decimal_or_zero(self.valor_recebido).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    @property
    def recebimentos_por_data(self):
        anteriores = {
            date.fromisoformat(dia): Decimal(valor)
            for dia, valor in (self.recebimentos_anteriores or {}).items()
        }
        if self.data_recebimento:
            anteriores[self.data_recebimento] = self.valor_recebido_decimal - sum(anteriores.values())
        return anteriores

    def registrar_total_recebido(self, total, dia, *, quitacao=False):
        # The form specifies the cumulative amount. Preserve previous cash dates when
        # another receipt is added, including a final settlement with a full discount.
        anteriores = dict(self.recebimentos_anteriores or {})
        if self.data_recebimento and dia != self.data_recebimento and (quitacao or total > self.valor_recebido_decimal):
            anteriores = {d.isoformat(): str(v) for d, v in self.recebimentos_por_data.items() if v}
        remanescente = total
        historico = {}
        for data_iso, valor in sorted(anteriores.items()):
            if dia is None or data_iso >= dia.isoformat():
                break
            valor = min(Decimal(valor), remanescente)
            if valor > 0:
                historico[data_iso] = str(valor)
                remanescente -= valor
        self.recebimentos_anteriores = historico
        self.data_recebimento = dia
        self.valor_recebido = total

    @property
    def saldo_receber(self):
        saldo = self.valor_baixa - self.valor_recebido_decimal
        if saldo < Decimal("0"):
            saldo = Decimal("0")
        return saldo.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


class BancoAgro(db.Model):
    __tablename__ = "banco_agro"

    TIPO_CORRENTE = "CORRENTE"
    TIPO_POUPANCA = "POUPANCA"
    TIPO_CAIXA = "CAIXA"
    TIPO_OPTIONS = (
        TIPO_CORRENTE,
        TIPO_POUPANCA,
        TIPO_CAIXA,
    )

    id = db.Column(db.Integer, primary_key=True, index=True)
    prefeitura_id = db.Column(db.Integer, db.ForeignKey("prefeituras.id"), nullable=True, index=True)

    nome = db.Column(db.String(120), nullable=False, index=True)
    banco_nome = db.Column(db.String(120), nullable=False, index=True)
    agencia = db.Column(db.String(20))
    conta = db.Column(db.String(40))
    tipo_conta = db.Column(db.String(20), nullable=False, default=TIPO_CORRENTE, index=True)
    saldo_inicial = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    saldo_previsto = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    saldo_atual = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    ativo = db.Column(db.Boolean, nullable=False, default=True, index=True)
    observacoes = db.Column(db.Text)

    criado_em = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)
    atualizado_em = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True, onupdate=datetime.now)

    prefeitura = db.relationship("Prefeitura", lazy="joined")
    financeiros_agro = db.relationship("FinanceiroAgro", back_populates="banco_agro", lazy="select")
    financeiros_agro_entradas = db.relationship("FinanceiroAgroEntrada", back_populates="banco_agro", lazy="select")
    financeiros_agro_saidas = db.relationship("FinanceiroAgroSaida", back_populates="banco_agro", lazy="select")

    __table_args__ = (
        db.Index("ix_banco_agro_nome_ativo", "nome", "ativo"),
    )

    @property
    def saldo_inicial_decimal(self):
        return FinanceiroAgro._decimal_or_zero(self.saldo_inicial)

    @property
    def saldo_previsto_decimal(self):
        return FinanceiroAgro._decimal_or_zero(self.saldo_previsto)

    @property
    def saldo_atual_decimal(self):
        return FinanceiroAgro._decimal_or_zero(self.saldo_atual)


class FinanceiroAgroCategoria(db.Model):
    __tablename__ = "financeiro_agro_categorias"

    TIPO_ENTRADA = "ENTRADA"
    TIPO_SAIDA = "SAIDA"
    TIPO_OPTIONS = (
        TIPO_ENTRADA,
        TIPO_SAIDA,
    )

    id = db.Column(db.Integer, primary_key=True, index=True)
    prefeitura_id = db.Column(db.Integer, db.ForeignKey("prefeituras.id"), nullable=True, index=True)
    tipo_movimento = db.Column(db.String(20), nullable=False, index=True)
    nome = db.Column(db.String(120), nullable=False, index=True)
    ativo = db.Column(db.Boolean, nullable=False, default=True, index=True)
    criado_em = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)
    atualizado_em = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True, onupdate=datetime.now)

    prefeitura = db.relationship("Prefeitura", back_populates="financeiros_agro_categorias", lazy="joined")
    subcategorias = db.relationship(
        "FinanceiroAgroSubcategoria",
        back_populates="categoria",
        lazy="select",
        cascade="all, delete-orphan",
        order_by="FinanceiroAgroSubcategoria.nome",
    )

    __table_args__ = (
        db.UniqueConstraint("prefeitura_id", "tipo_movimento", "nome", name="uq_financeiro_agro_categoria_pref_tipo_nome"),
        db.Index("ix_financeiro_agro_categoria_pref_tipo_ativo", "prefeitura_id", "tipo_movimento", "ativo"),
    )


class FinanceiroAgroSubcategoria(db.Model):
    __tablename__ = "financeiro_agro_subcategorias"

    id = db.Column(db.Integer, primary_key=True, index=True)
    categoria_id = db.Column(db.Integer, db.ForeignKey("financeiro_agro_categorias.id"), nullable=False, index=True)
    nome = db.Column(db.String(120), nullable=False, index=True)
    ativo = db.Column(db.Boolean, nullable=False, default=True, index=True)
    criado_em = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)
    atualizado_em = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True, onupdate=datetime.now)

    categoria = db.relationship("FinanceiroAgroCategoria", back_populates="subcategorias", lazy="joined")

    __table_args__ = (
        db.UniqueConstraint("categoria_id", "nome", name="uq_financeiro_agro_subcategoria_categoria_nome"),
        db.Index("ix_financeiro_agro_subcategoria_categoria_ativo", "categoria_id", "ativo"),
    )


class FinanceiroAgroSaida(ValoresContaFinanceira, db.Model):
    __tablename__ = "financeiro_agro_saidas"

    TIPO_DESPESA = "DESPESA"
    TIPO_IMPOSTO = "IMPOSTO"
    TIPO_RETENCAO = "RETENCAO"
    TIPO_OUTRA_SAIDA = "OUTRA_SAIDA"
    TIPO_OPTIONS = (
        TIPO_DESPESA,
        TIPO_IMPOSTO,
        TIPO_RETENCAO,
        TIPO_OUTRA_SAIDA,
    )

    STATUS_PENDENTE = "PENDENTE"
    STATUS_PAGO = "PAGO"
    STATUS_VENCIDO = "VENCIDO"
    STATUS_CANCELADO = "CANCELADO"
    STATUS_OPTIONS = (
        STATUS_PENDENTE,
        STATUS_PAGO,
        STATUS_VENCIDO,
        STATUS_CANCELADO,
    )

    id = db.Column(db.Integer, primary_key=True, index=True)
    prefeitura_id = db.Column(db.Integer, db.ForeignKey("prefeituras.id"), nullable=True, index=True)
    cliente_agro_id = db.Column(db.Integer, db.ForeignKey("clientes_agro.id"), nullable=True, index=True)
    fornecedor_agro_id = db.Column(db.Integer, db.ForeignKey("fornecedores_agro.id"), nullable=True, index=True)
    banco_agro_id = db.Column(db.Integer, db.ForeignKey("banco_agro.id"), nullable=True, index=True)
    motivo_caixinha = db.Column(db.String(1000))

    tipo_saida = db.Column(db.String(30), nullable=False, default=TIPO_DESPESA, index=True)
    categoria = db.Column(db.String(120), nullable=False, index=True)
    subcategoria = db.Column(db.String(120), index=True)
    descricao = db.Column(db.String(180), nullable=False)
    documento_referencia = db.Column(db.String(80), index=True)
    detalhamento_imposto = db.Column(db.String(180))
    favorecido = db.Column(db.String(150), index=True)
    cep = db.Column(db.String(9), nullable=True)
    logradouro = db.Column(db.String(150), nullable=True)
    numero = db.Column(db.String(20), nullable=True)
    complemento = db.Column(db.String(100))
    bairro = db.Column(db.String(100), nullable=True, index=True)
    cidade = db.Column(db.String(100), nullable=True, index=True)
    uf = db.Column(db.String(2), nullable=True, index=True)
    forma_pagamento = db.Column(db.String(50))
    status = db.Column(db.String(30), nullable=False, default=STATUS_PENDENTE, index=True)
    observacoes = db.Column(db.Text)

    competencia_mes = db.Column(db.Integer, index=True)
    competencia_ano = db.Column(db.Integer, index=True)

    data_lancamento = db.Column(db.Date, index=True)
    data_emissao = db.Column(db.Date, index=True)
    data_vencimento = db.Column(db.Date, nullable=False, index=True)
    data_pagamento = db.Column(db.Date, index=True)
    grupo_lancamento = db.Column(db.String(36), index=True)
    parcela_numero = db.Column(db.Integer, nullable=False, default=1)
    parcela_total = db.Column(db.Integer, nullable=False, default=1)

    valor = db.Column(db.Numeric(12, 2), nullable=False, default=0)

    criado_em = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)
    atualizado_em = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True, onupdate=datetime.now)

    prefeitura = db.relationship("Prefeitura", back_populates="financeiros_agro_saidas", lazy="joined")
    cliente = db.relationship("ClienteAgro", back_populates="financeiros_saidas", lazy="joined")
    fornecedor = db.relationship("FornecedorAgro", back_populates="financeiros_saidas", lazy="joined")
    banco_agro = db.relationship("BancoAgro", back_populates="financeiros_agro_saidas", lazy="joined")

    __table_args__ = (
        db.CheckConstraint(
            "motivo_caixinha IS NULL OR (banco_agro_id IS NULL AND length(trim(motivo_caixinha)) BETWEEN 1 AND 1000)",
            name="ck_financeiro_agro_saidas_caixinha",
        ),
        db.Index("ix_financeiro_agro_saidas_competencia", "competencia_ano", "competencia_mes"),
        db.Index("ix_financeiro_agro_saidas_status_vencimento", "status", "data_vencimento"),
        db.Index("ix_financeiro_agro_saidas_tipo_status", "tipo_saida", "status"),
    )

    @property
    def valor_decimal(self):
        return FinanceiroAgro._decimal_or_zero(self.valor)


class FinanceiroAgroEntrada(ValoresContaFinanceira, db.Model):
    __tablename__ = "financeiro_agro_entradas"

    CATEGORIA_CONTRATO_SOFTWARE = "Contrato de software"
    CATEGORIA_OUTRA_ENTRADA = "Outra entrada"
    CATEGORIA_OPTIONS = (
        CATEGORIA_CONTRATO_SOFTWARE,
        CATEGORIA_OUTRA_ENTRADA,
    )

    STATUS_PENDENTE = "PENDENTE"
    STATUS_RECEBIDO = "RECEBIDO"
    STATUS_VENCIDO = "VENCIDO"
    STATUS_CANCELADO = "CANCELADO"
    STATUS_OPTIONS = (
        STATUS_PENDENTE,
        STATUS_RECEBIDO,
        STATUS_VENCIDO,
        STATUS_CANCELADO,
    )

    id = db.Column(db.Integer, primary_key=True, index=True)
    prefeitura_id = db.Column(db.Integer, db.ForeignKey("prefeituras.id"), nullable=True, index=True)
    cliente_agro_id = db.Column(db.Integer, db.ForeignKey("clientes_agro.id"), nullable=True, index=True)
    banco_agro_id = db.Column(db.Integer, db.ForeignKey("banco_agro.id"), nullable=True, index=True)
    motivo_caixinha = db.Column(db.String(1000))

    categoria = db.Column(db.String(120), nullable=False, index=True)
    subcategoria = db.Column(db.String(120), index=True)
    descricao = db.Column(db.String(180), nullable=False)
    documento_referencia = db.Column(db.String(80), index=True)
    cliente_nome = db.Column(db.String(150), nullable=False, index=True)
    cep = db.Column(db.String(9), nullable=True)
    logradouro = db.Column(db.String(150), nullable=True)
    numero = db.Column(db.String(20), nullable=True)
    complemento = db.Column(db.String(100))
    bairro = db.Column(db.String(100), nullable=True, index=True)
    cidade = db.Column(db.String(100), nullable=True, index=True)
    uf = db.Column(db.String(2), nullable=True, index=True)
    forma_recebimento = db.Column(db.String(50))
    status = db.Column(db.String(30), nullable=False, default=STATUS_PENDENTE, index=True)
    observacoes = db.Column(db.Text)

    competencia_mes = db.Column(db.Integer, index=True)
    competencia_ano = db.Column(db.Integer, index=True)

    data_lancamento = db.Column(db.Date, index=True)
    data_emissao = db.Column(db.Date, index=True)
    data_vencimento = db.Column(db.Date, nullable=False, index=True)
    data_recebimento = db.Column(db.Date, index=True)
    grupo_lancamento = db.Column(db.String(36), index=True)
    parcela_numero = db.Column(db.Integer, nullable=False, default=1)
    parcela_total = db.Column(db.Integer, nullable=False, default=1)

    valor = db.Column(db.Numeric(12, 2), nullable=False, default=0)

    criado_em = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)
    atualizado_em = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True, onupdate=datetime.now)

    prefeitura = db.relationship("Prefeitura", back_populates="financeiros_agro_entradas", lazy="joined")
    cliente = db.relationship("ClienteAgro", back_populates="financeiros_entradas", lazy="joined")
    banco_agro = db.relationship("BancoAgro", back_populates="financeiros_agro_entradas", lazy="joined")

    __table_args__ = (
        db.CheckConstraint(
            "motivo_caixinha IS NULL OR (banco_agro_id IS NULL AND length(trim(motivo_caixinha)) BETWEEN 1 AND 1000)",
            name="ck_financeiro_agro_entradas_caixinha",
        ),
        db.Index("ix_financeiro_agro_entradas_competencia", "competencia_ano", "competencia_mes"),
        db.Index("ix_financeiro_agro_entradas_status_vencimento", "status", "data_vencimento"),
        db.Index("ix_financeiro_agro_entradas_categoria_status", "categoria", "status"),
    )

    @property
    def valor_decimal(self):
        return FinanceiroAgro._decimal_or_zero(self.valor)


class FinanceiroAgroCaixaDiario(db.Model):
    __tablename__ = "financeiro_agro_caixa_diario"

    STATUS_ABERTO = "ABERTO"
    STATUS_FECHADO = "FECHADO"
    STATUS_OPTIONS = (
        STATUS_ABERTO,
        STATUS_FECHADO,
    )

    id = db.Column(db.Integer, primary_key=True, index=True)
    prefeitura_id = db.Column(db.Integer, db.ForeignKey("prefeituras.id"), nullable=True, index=True)

    data_caixa = db.Column(db.Date, nullable=False, index=True)
    status = db.Column(db.String(20), nullable=False, default=STATUS_ABERTO, index=True)

    saldo_anterior = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    saldo_abertura = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    total_entradas = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    total_saidas = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    saldo_fechamento = db.Column(db.Numeric(12, 2), nullable=False, default=0)

    aberto_por_nome = db.Column(db.String(120))
    fechado_por_nome = db.Column(db.String(120))
    observacoes_abertura = db.Column(db.Text)
    observacoes_fechamento = db.Column(db.Text)

    aberto_em = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)
    fechado_em = db.Column(db.DateTime, index=True)
    criado_em = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)
    atualizado_em = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True, onupdate=datetime.now)

    prefeitura = db.relationship("Prefeitura", back_populates="financeiros_agro_caixa_diarios", lazy="joined")

    __table_args__ = (
        db.UniqueConstraint("prefeitura_id", "data_caixa", name="uq_financeiro_agro_caixa_diario_prefeitura_data"),
        db.Index("ix_financeiro_agro_caixa_diario_status_data", "status", "data_caixa"),
    )

    @property
    def saldo_anterior_decimal(self):
        return FinanceiroAgro._decimal_or_zero(self.saldo_anterior)

    @property
    def saldo_abertura_decimal(self):
        return FinanceiroAgro._decimal_or_zero(self.saldo_abertura)

    @property
    def total_entradas_decimal(self):
        return FinanceiroAgro._decimal_or_zero(self.total_entradas)

    @property
    def total_saidas_decimal(self):
        return FinanceiroAgro._decimal_or_zero(self.total_saidas)

    @property
    def saldo_fechamento_decimal(self):
        return FinanceiroAgro._decimal_or_zero(self.saldo_fechamento)


class FinanceiroAgroCaixaAjuste(db.Model):
    """Histórico permanente de correções do saldo inicial, sem edição pela interface."""
    __tablename__ = "financeiro_agro_caixa_ajustes"

    id = db.Column(db.Integer, primary_key=True)
    caixa_id = db.Column(db.Integer, db.ForeignKey("financeiro_agro_caixa_diario.id"), nullable=False, index=True)
    saldo_anterior = db.Column(db.Numeric(12, 2), nullable=False)
    saldo_novo = db.Column(db.Numeric(12, 2), nullable=False)
    motivo = db.Column(db.String(1000), nullable=False)
    usuario_id = db.Column(db.Integer, nullable=False)
    usuario_nome = db.Column(db.String(120), nullable=False)
    criado_em = db.Column(db.DateTime, default=datetime.now, nullable=False)


class FinanceiroAgroCompetenciaControle(db.Model):
    __tablename__ = "financeiro_agro_competencia_controle"

    id = db.Column(db.Integer, primary_key=True, index=True)
    prefeitura_id = db.Column(db.Integer, db.ForeignKey("prefeituras.id"), nullable=True, index=True)
    competencia_ano = db.Column(db.Integer, nullable=False, index=True)
    competencia_mes = db.Column(db.Integer, nullable=False, index=True)
    liberado = db.Column(db.Boolean, nullable=False, default=False, index=True)
    atualizado_por_nome = db.Column(db.String(120))
    criado_em = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)
    atualizado_em = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True, onupdate=datetime.now)

    __table_args__ = (
        db.UniqueConstraint("prefeitura_id", "competencia_ano", "competencia_mes", name="uq_financeiro_agro_competencia_controle"),
        db.Index("ix_financeiro_agro_competencia_controle_ano_mes", "competencia_ano", "competencia_mes"),
    )


# -------------------------------------------------------------
# EQUIPES AGRO
# -------------------------------------------------------------
class EquipeAgro(db.Model):
    __tablename__ = "equipes_agro"

    id = db.Column(db.Integer, primary_key=True, index=True)
    prefeitura_id = db.Column(db.Integer, db.ForeignKey("prefeituras.id"), nullable=True, index=True)

    nome = db.Column(db.String(120), nullable=False, index=True)
    descricao = db.Column(db.Text)
    ativa = db.Column(db.Boolean, default=True, nullable=False, index=True)
    criado_em = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)

    prefeitura = db.relationship("Prefeitura", back_populates="equipes_agro", lazy="joined")
    contratos = db.relationship("ContratoAgro", back_populates="equipe", lazy="select")
    rds_mapeamento = db.relationship("RdMapeamentoAgro", back_populates="equipe", lazy="select")
    ordens_servico = db.relationship("OrdemServicoAgro", back_populates="equipe", lazy="select")
    pilotos = db.relationship("PilotoAgro", back_populates="equipe", lazy="select")
    equipamentos = db.relationship("EquipamentoAgro", back_populates="equipe", lazy="select")


# -------------------------------------------------------------
# PILOTOS AGRO
# -------------------------------------------------------------
class PilotoAgro(db.Model):
    __tablename__ = "pilotos_agro"

    id = db.Column(db.Integer, primary_key=True, index=True)
    prefeitura_id = db.Column(db.Integer, db.ForeignKey("prefeituras.id"), nullable=True, index=True)
    equipe_agro_id = db.Column(db.Integer, db.ForeignKey("equipes_agro.id"), nullable=True, index=True)

    nome = db.Column(db.String(120), nullable=False, index=True)
    telefone = db.Column(db.String(20))
    ativo = db.Column(db.Boolean, default=True, nullable=False, index=True)
    criado_em = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)

    prefeitura = db.relationship("Prefeitura", back_populates="pilotos_agro", lazy="joined")
    equipe = db.relationship("EquipeAgro", back_populates="pilotos", lazy="joined")
    rds_mapeamento_preenchidos = db.relationship("RdMapeamentoAgro", back_populates="piloto", lazy="select")
    ordens_servico = db.relationship("OrdemServicoAgro", back_populates="piloto", lazy="select")
    usuario = db.relationship("Usuario", back_populates="piloto_agro", uselist=False, foreign_keys="Usuario.piloto_agro_id")


# -------------------------------------------------------------
# BANCO DE TALENTOS AGRO
# -------------------------------------------------------------
class CurriculoAgro(db.Model):
    __tablename__ = "curriculos_agro"

    STATUS_NOVO = "NOVO"
    STATUS_EM_ANALISE = "EM_ANALISE"
    STATUS_ENTREVISTA = "ENTREVISTA"
    STATUS_APROVADO = "APROVADO"
    STATUS_ARQUIVADO = "ARQUIVADO"
    STATUS_OPTIONS = (
        STATUS_NOVO,
        STATUS_EM_ANALISE,
        STATUS_ENTREVISTA,
        STATUS_APROVADO,
        STATUS_ARQUIVADO,
    )

    ANALISE_PROCESSANDO = "PROCESSANDO"
    ANALISE_CONCLUIDA = "CONCLUIDA"
    ANALISE_ERRO = "ERRO"

    id = db.Column(db.Integer, primary_key=True, index=True)
    prefeitura_id = db.Column(db.Integer, db.ForeignKey("prefeituras.id"), nullable=True, index=True)
    criado_por_usuario_id = db.Column(
        db.Integer,
        db.ForeignKey("usuarios.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    nome = db.Column(db.String(180), nullable=False, index=True)
    email = db.Column(db.String(180), index=True)
    telefone = db.Column(db.String(40), index=True)
    cidade = db.Column(db.String(120), index=True)
    uf = db.Column(db.String(2), index=True)
    linkedin = db.Column(db.String(255))

    titulo_profissional = db.Column(db.String(180), index=True)
    area_principal = db.Column(db.String(180), index=True)
    resumo_perfil = db.Column(db.Text)
    objetivo_profissional = db.Column(db.Text)
    habilidades_tecnicas = db.Column(db.JSON, nullable=False, default=list)
    habilidades_comportamentais = db.Column(db.JSON, nullable=False, default=list)
    areas_atuacao = db.Column(db.JSON, nullable=False, default=list)
    areas_desenvolvimento = db.Column(db.JSON, nullable=False, default=list)
    experiencias = db.Column(db.JSON, nullable=False, default=list)
    formacoes = db.Column(db.JSON, nullable=False, default=list)
    certificacoes = db.Column(db.JSON, nullable=False, default=list)
    idiomas = db.Column(db.JSON, nullable=False, default=list)

    status = db.Column(db.String(30), nullable=False, default=STATUS_NOVO, index=True)
    observacoes = db.Column(db.Text)
    analise_status = db.Column(db.String(30), nullable=False, default=ANALISE_PROCESSANDO, index=True)
    analise_erro = db.Column(db.Text)
    gemini_modelo = db.Column(db.String(100))
    analisado_em = db.Column(db.DateTime, index=True)

    arquivo_nome_original = db.Column(db.String(255), nullable=False)
    arquivo_mime_type = db.Column(db.String(100), nullable=False, default="application/pdf")
    arquivo_tamanho = db.Column(db.Integer, nullable=False)
    arquivo_sha256 = db.Column(db.String(64), nullable=False, index=True)
    dropbox_path = db.Column(db.String(500), nullable=False, unique=True)
    dropbox_rev = db.Column(db.String(100))

    criado_em = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)
    atualizado_em = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True, onupdate=datetime.now)

    prefeitura = db.relationship("Prefeitura", back_populates="curriculos_agro", lazy="joined")
    criado_por = db.relationship("Usuario", foreign_keys=[criado_por_usuario_id], lazy="joined")

    __table_args__ = (
        db.UniqueConstraint(
            "prefeitura_id",
            "arquivo_sha256",
            name="uq_curriculos_agro_prefeitura_arquivo_sha256",
        ),
        db.Index("ix_curriculos_agro_status_analise", "status", "analise_status"),
        db.Index("ix_curriculos_agro_area_criado_em", "area_principal", "criado_em"),
    )


# -------------------------------------------------------------
# EQUIPAMENTOS AGRO
# -------------------------------------------------------------
class EquipamentoAgro(db.Model):
    __tablename__ = "equipamentos_agro"

    id = db.Column(db.Integer, primary_key=True, index=True)
    prefeitura_id = db.Column(db.Integer, db.ForeignKey("prefeituras.id"), nullable=True, index=True)
    equipe_agro_id = db.Column(db.Integer, db.ForeignKey("equipes_agro.id"), nullable=True, index=True)

    tipo = db.Column(db.String(50), nullable=False, index=True)
    modelo = db.Column(db.String(100), nullable=False, index=True)
    identificacao = db.Column(db.String(100), nullable=False, index=True)
    numero_serie = db.Column(db.String(100), unique=True, index=True)
    status = db.Column(db.String(30), default="Ativo", nullable=False, index=True)
    funcao_operacional = db.Column(db.String(30), index=True)
    registro_anatel = db.Column(db.String(50), index=True)
    registro_anac = db.Column(db.String(50), index=True)
    capacidade_tanque_l = db.Column(db.Numeric(10, 2))
    largura_faixa_m = db.Column(db.Numeric(10, 2))
    altura_voo_padrao_m = db.Column(db.Numeric(10, 2))
    ponta_pulverizacao = db.Column(db.String(100))
    criado_em = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)

    prefeitura = db.relationship("Prefeitura", back_populates="equipamentos_agro", lazy="joined")
    equipe = db.relationship("EquipeAgro", back_populates="equipamentos", lazy="joined")
    ordens_servico_pulverizacao = db.relationship("OrdemServicoAgro", foreign_keys="[OrdemServicoAgro.drone_pulverizacao_id]", back_populates="drone_pulverizacao", lazy="select")
    ordens_servico_mapeamento = db.relationship("OrdemServicoAgro", foreign_keys="[OrdemServicoAgro.drone_mapeamento_id]", back_populates="drone_mapeamento", lazy="select")


class ChecklistSemanalAgro(db.Model):
    __tablename__ = "checklists_semanais_agro"

    id = db.Column(db.Integer, primary_key=True)
    prefeitura_id = db.Column(db.Integer, db.ForeignKey("prefeituras.id", ondelete="SET NULL"))
    equipe_agro_id = db.Column(db.Integer, db.ForeignKey("equipes_agro.id", ondelete="SET NULL"))
    piloto_agro_id = db.Column(db.Integer, db.ForeignKey("pilotos_agro.id", ondelete="SET NULL"))
    equipamento_agro_id = db.Column(db.Integer, db.ForeignKey("equipamentos_agro.id", ondelete="SET NULL"))
    semana_inicio = db.Column(db.Date, nullable=False)
    data_registro = db.Column(db.DateTime, nullable=False)
    tipo = db.Column(db.String(10), nullable=False)
    equipamento_identificacao = db.Column(db.String(100), nullable=False)
    equipamento_modelo = db.Column(db.String(100), nullable=False)
    nome_responsavel = db.Column(db.String(150), nullable=False)
    assinatura_piloto = db.Column(db.Text, nullable=False)
    respostas = db.Column(db.JSON, nullable=False)
    imagens = db.relationship(
        "ChecklistSemanalAgroImagem", order_by="ChecklistSemanalAgroImagem.id",
        cascade="all, delete-orphan", passive_deletes=True,
    )

    __table_args__ = (
        db.UniqueConstraint("piloto_agro_id", "equipe_agro_id", "semana_inicio", "equipamento_agro_id",
                            name="uq_checklists_semanais_agro_registro"),
    )


class ChecklistSemanalAgroImagem(db.Model):
    __tablename__ = "checklists_semanais_agro_imagens"

    id = db.Column(db.Integer, primary_key=True)
    checklist_id = db.Column(db.Integer, db.ForeignKey("checklists_semanais_agro.id", ondelete="CASCADE"),
                             nullable=False, index=True)
    arquivo_path = db.Column(db.String(255), nullable=False, unique=True)


# -------------------------------------------------------------
# EQUIPES
# -------------------------------------------------------------
class Equipe(db.Model):
    __tablename__ = "equipes"

    id = db.Column(db.Integer, primary_key=True, index=True)
    prefeitura_id = db.Column(db.Integer, db.ForeignKey("prefeituras.id"), nullable=True, index=True)

    nome_equipe = db.Column(db.String(100), nullable=False, index=True)
    descricao = db.Column(db.Text)

    regiao = db.Column(db.String(20), index=True)
    ativa = db.Column(db.Boolean, default=True, nullable=False, index=True)
    trabalha_oceano_azul = db.Column(db.Boolean, default=True, nullable=False, index=True)

    criada_em = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)

    membros = db.relationship(
        "EquipePiloto",
        back_populates="equipe",
        lazy="select",
        cascade="all, delete-orphan"
    )

    # relacionamento com os equipamentos (Drones/Baterias/Veículos da equipe)
    equipamentos = db.relationship(
        "Equipamentos",
        back_populates="equipe",
        lazy="select"
    )

    ordens_servico = db.relationship(
        "OrdemServico",
        back_populates="equipe",
        lazy="select"
    )

    logs_veiculo = db.relationship(
        "LogVeiculo",
        back_populates="equipe",
        lazy="select"
    )

    checklists_veiculo = db.relationship(
        "ChecklistSemanalVeiculo",
        back_populates="equipe",
        lazy="select"
    )

    checklists_drone = db.relationship(
        "ChecklistSemanalDrone",
        back_populates="equipe",
        lazy="select"
    )

    @property
    def piloto_titular(self):
        return next((m.piloto for m in self.membros if m.papel == "piloto"), None)

    @property
    def piloto_auxiliar(self):
        return next((m.piloto for m in self.membros if m.papel == "auxiliar"), None)


# -------------------------------------------------------------
# VÍNCULO EQUIPE <-> PILOTOS (com papel)
# -------------------------------------------------------------
class EquipePiloto(db.Model):
    __tablename__ = "equipe_pilotos"

    id = db.Column(db.Integer, primary_key=True)

    equipe_id = db.Column(
        db.Integer,
        db.ForeignKey("equipes.id"),
        nullable=False,
        index=True
    )

    piloto_id = db.Column(
        db.Integer,
        db.ForeignKey("pilotos.id"),
        nullable=False,
        index=True
    )

    # papel na equipe: "piloto" (titular) ou "auxiliar"
    papel = db.Column(db.String(20), nullable=False)

    criado_em = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)

    equipe = db.relationship("Equipe", back_populates="membros")
    piloto = db.relationship("Pilotos", lazy="joined")

    __table_args__ = (
        db.UniqueConstraint("equipe_id", "piloto_id", name="uq_equipe_piloto_unico"),
        db.UniqueConstraint("equipe_id", "papel", name="uq_equipe_papel_unico"),
        db.Index("ix_equipe_pilotos_equipe", "equipe_id"),
        db.Index("ix_equipe_pilotos_piloto", "piloto_id"),
        db.Index("ix_equipe_pilotos_papel", "papel"),
    )


# -------------------------------------------------------------
# EQUIPAMENTOS (base) + subclasses (Drones, Baterias, Veículos)
# -------------------------------------------------------------
class Equipamentos(db.Model):
    __tablename__ = "equipamentos"

    id = db.Column(db.Integer, primary_key=True, index=True)

    tipo_equipamento = db.Column(db.String(50), nullable=False, index=True)

    # Status geral (ex: Ativo, Inativo, Em Manutenção)
    status = db.Column(db.String(20), default="Ativo", index=True)

    modelo = db.Column(db.String(100), nullable=False, index=True)

    # RENOMAÇÃO (ex: PLOA 19, ANDRE 020)
    renomacao = db.Column(db.String(100), nullable=False, index=True)

    categoria = db.Column(db.String(100))

    ano_fabricacao = db.Column(db.Integer)
    numero_serie = db.Column(db.String(100), unique=True, index=True)

    # Manutenção
    ultima_manutencao = db.Column(db.Date)

    criado_em = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)

    # vínculo com a equipe
    equipe_id = db.Column(db.Integer, db.ForeignKey("equipes.id"), nullable=True, index=True)
    equipe = db.relationship("Equipe", back_populates="equipamentos")
    prefeitura_id = db.Column(db.Integer, db.ForeignKey("prefeituras.id"), nullable=True, index=True)
    prefeitura = db.relationship("Prefeitura", back_populates="equipamentos", lazy="joined")

    __mapper_args__ = {
        "polymorphic_identity": "equipamentos",
        "polymorphic_on": tipo_equipamento
    }


class EquipamentoMovimentacao(db.Model):
    """Registro de custódia com origem e destino preservados no momento da movimentação."""
    __tablename__ = "equipamento_movimentacoes"

    id = db.Column(db.Integer, primary_key=True)
    equipamento_id = db.Column(db.Integer, db.ForeignKey("equipamentos.id", ondelete="RESTRICT"), nullable=False)
    prefeitura_id = db.Column(db.Integer, db.ForeignKey("prefeituras.id"), nullable=False)
    tipo = db.Column(db.String(20), nullable=False)
    origem = db.Column(db.JSON(none_as_null=True), nullable=False)
    destino = db.Column(db.JSON(none_as_null=True), nullable=False)
    # Horários operacionais de Brasília, sem conversão para UTC.
    ocorrido_em = db.Column(db.DateTime, nullable=False)
    previsto_em = db.Column(db.DateTime)
    motivo = db.Column(db.String(120), nullable=False)
    observacoes = db.Column(db.Text)
    usuario_id = db.Column(db.Integer, db.ForeignKey("usuarios.id", ondelete="SET NULL"))
    usuario_nome = db.Column(db.String(200), nullable=False)
    criado_em = db.Column(db.DateTime, nullable=False)
    saida_id = db.Column(db.Integer, db.ForeignKey("equipamento_movimentacoes.id", ondelete="RESTRICT"))
    movimento_drone_id = db.Column(db.Integer, db.ForeignKey("equipamento_movimentacoes.id", ondelete="RESTRICT"))

    __table_args__ = (
        db.CheckConstraint(
            "tipo IN ('inicial', 'temporaria', 'definitiva', 'devolucao')",
            name="ck_equipamento_movimentacoes_tipo",
        ),
        db.CheckConstraint(
            "(tipo = 'temporaria' AND previsto_em IS NOT NULL AND previsto_em > ocorrido_em) OR "
            "(tipo <> 'temporaria' AND previsto_em IS NULL)",
            name="ck_equipamento_movimentacoes_previsao",
        ),
        db.CheckConstraint(
            "(tipo = 'devolucao' AND saida_id IS NOT NULL) OR (tipo <> 'devolucao' AND saida_id IS NULL)",
            name="ck_equipamento_movimentacoes_devolucao",
        ),
        db.UniqueConstraint("saida_id", name="uq_equipamento_movimentacoes_saida"),
        db.Index("ix_equipamento_movimentacoes_equipamento_id_id", "equipamento_id", "id"),
        db.Index("ix_equipamento_movimentacoes_prefeitura_id_id", "prefeitura_id", "id"),
        db.Index("ix_equipamento_movimentacoes_movimento_drone_id", "movimento_drone_id"),
    )


class Drones(Equipamentos):
    __tablename__ = "drones"

    id = db.Column(db.Integer, db.ForeignKey("equipamentos.id"), primary_key=True)

    registro_anatel = db.Column(db.String(50), nullable=False, index=True)
    registro_anac = db.Column(db.String(50), nullable=False, unique=True, index=True)

    # pmd (peso máximo de decolagem)
    pmd_kg = db.Column(db.Float, nullable=False)

    baterias = db.relationship(
        "Baterias",
        back_populates="drone_vinculado",
        lazy="select",
        foreign_keys="[Baterias.drone_id]"
    )
    controles_remotos = db.relationship(
        "ControlesRemotos", back_populates="drone_vinculado",
        foreign_keys="[ControlesRemotos.drone_id]", passive_deletes="all",
    )
    pecas_estoque = db.relationship(
        "EstoquePeca",
        back_populates="drone",
        lazy="select",
        foreign_keys="[EstoquePeca.drone_id]",
    )
    manutencoes_pecas_usadas = db.relationship(
        "ManutencaoPecaUso",
        back_populates="drone",
        lazy="select",
        foreign_keys="[ManutencaoPecaUso.drone_id]",
    )
    manutencoes = db.relationship(
        "ManutencaoEquipamento",
        back_populates="drone",
        lazy="select",
        foreign_keys="[ManutencaoEquipamento.drone_id]",
    )

    __mapper_args__ = {"polymorphic_identity": "drones"}


estoque_peca_equipamentos = db.Table(
    "estoque_peca_equipamentos",
    db.Column("peca_id", db.Integer, db.ForeignKey("estoque_pecas.id", ondelete="CASCADE"), primary_key=True),
    db.Column("equipamento_id", db.Integer, db.ForeignKey("equipamentos.id", ondelete="CASCADE"), primary_key=True),
    db.Index("ix_estoque_peca_equipamentos_equipamento", "equipamento_id"),
)


class EstoquePeca(db.Model):
    __tablename__ = "estoque_pecas"

    id = db.Column(db.Integer, primary_key=True)
    prefeitura_id = db.Column(db.Integer, db.ForeignKey("prefeituras.id"), nullable=True, index=True)
    equipamento_id = db.Column(db.Integer, db.ForeignKey("equipamentos.id"), nullable=True, index=True)
    # Mantido para compatibilidade com integrações e registros antigos.
    drone_id = db.Column(db.Integer, db.ForeignKey("drones.id"), nullable=True, index=True)

    numero_serie = db.Column(db.String(100), nullable=True)
    codigo_dji = db.Column(db.String(120), nullable=True)
    modelo_peca = db.Column(db.String(120), nullable=False, index=True)
    prateleira_local = db.Column(db.String(120), nullable=True, index=True)
    modelos_compativeis = db.Column(db.Text, nullable=True)
    quantidade = db.Column(db.Integer, nullable=False, default=1)
    status = db.Column(db.String(30), nullable=False, default="disponivel_manutencao", index=True)
    observacoes = db.Column(db.Text, nullable=True)

    criado_em = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)
    atualizado_em = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now, nullable=False, index=True)
    arquivada_em = db.Column(db.DateTime, nullable=True, index=True)

    prefeitura = db.relationship("Prefeitura", back_populates="estoque_pecas", lazy="joined")
    equipamento = db.relationship("Equipamentos", lazy="joined", foreign_keys=[equipamento_id])
    drone = db.relationship("Drones", back_populates="pecas_estoque", lazy="joined", foreign_keys=[drone_id])
    usos_manutencao = db.relationship("ManutencaoPecaUso", back_populates="peca", lazy="select")
    equipamentos_compativeis = db.relationship("Equipamentos", secondary=estoque_peca_equipamentos, lazy="selectin")

    @property
    def equipamentos_compativeis_exibicao(self):
        equipamentos = {e.id: e for e in self.equipamentos_compativeis}
        for equipamento in (self.equipamento, self.drone):
            if equipamento is not None:
                equipamentos.setdefault(equipamento.id, equipamento)
        return sorted(equipamentos.values(), key=lambda e: ((e.renomacao or "").casefold(), e.id))

    __table_args__ = (
        db.CheckConstraint("quantidade >= 0", name="ck_estoque_pecas_quantidade_nao_negativa"),
        db.Index("ix_estoque_pecas_drone_status", "drone_id", "status"),
        db.Index("uq_estoque_pecas_serie_ativa", "numero_serie", unique=True,
                 postgresql_where=db.text("arquivada_em IS NULL"), sqlite_where=db.text("arquivada_em IS NULL")),
    )


class EstoqueImportacao(db.Model):
    __tablename__ = "estoque_importacoes"
    id = db.Column(db.String(36), primary_key=True)
    prefeitura_id = db.Column(db.Integer, db.ForeignKey("prefeituras.id"), nullable=False, index=True)
    usuario_id = db.Column(db.Integer, db.ForeignKey("usuarios.id", ondelete="SET NULL"), nullable=True, index=True)
    arquivo_nome = db.Column(db.String(255), nullable=False)
    digest = db.Column(db.String(64), nullable=False)
    linhas = db.Column(db.JSON, nullable=False)
    criado_em = db.Column(db.DateTime, nullable=False, default=datetime.now)
    expira_em = db.Column(db.DateTime, nullable=False)
    concluida_em = db.Column(db.DateTime, nullable=True)
    __table_args__ = (
        db.Index("uq_estoque_importacao_concluida", "prefeitura_id", "digest", unique=True,
                 postgresql_where=db.text("concluida_em IS NOT NULL"), sqlite_where=db.text("concluida_em IS NOT NULL")),
    )


STATUS_INICIAL_MANUTENCAO = "aguardando_avaliacao"
STATUS_FINAL_MANUTENCAO = "concluida"
STATUS_EQUIPAMENTO = {
    STATUS_INICIAL_MANUTENCAO: "Aguardando avaliação",
    "aguardando_orcamento": "Aguardando orçamento",
    "em_manutencao": "Em manutenção",
    STATUS_FINAL_MANUTENCAO: "Manutenção concluída",
}


class ManutencaoPecaUso(db.Model):
    __tablename__ = "manutencao_pecas_usadas"

    @property
    def nome_peca_historico(self):
        return self.nome_peca_snapshot if self.nome_peca_snapshot is not None else self.peca.modelo_peca

    @property
    def codigo_dji_historico(self):
        return self.codigo_dji_snapshot if self.codigo_dji_snapshot is not None else self.peca.codigo_dji

    @property
    def numero_serie_historico(self):
        return self.numero_serie_snapshot if self.numero_serie_snapshot is not None else self.peca.numero_serie

    @property
    def equipamento(self):
        return self.controle or self.veiculo or self.drone

    id = db.Column(db.Integer, primary_key=True)
    prefeitura_id = db.Column(db.Integer, db.ForeignKey("prefeituras.id"), nullable=True, index=True)
    manutencao_id = db.Column(db.Integer, db.ForeignKey("manutencoes_equipamentos.id"), nullable=True, index=True)
    drone_id = db.Column(db.Integer, db.ForeignKey("drones.id"), nullable=True, index=True)
    veiculo_id = db.Column(db.Integer, db.ForeignKey("veiculos.id"), nullable=True, index=True)
    controle_id = db.Column(db.Integer, db.ForeignKey("controles_remotos.id"), nullable=True, index=True)
    peca_id = db.Column(db.Integer, db.ForeignKey("estoque_pecas.id"), nullable=False, index=True)
    usuario_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"), nullable=True, index=True)

    quantidade_usada = db.Column(db.Integer, nullable=False, default=1)
    nome_peca_snapshot = db.Column(db.String(120), nullable=True)
    codigo_dji_snapshot = db.Column(db.String(120), nullable=True)
    numero_serie_snapshot = db.Column(db.String(100), nullable=True)
    observacoes = db.Column(db.Text, nullable=True)
    criado_em = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)

    prefeitura = db.relationship("Prefeitura", back_populates="manutencao_pecas_usadas", lazy="joined")
    manutencao = db.relationship("ManutencaoEquipamento", back_populates="pecas_usadas", lazy="joined")
    drone = db.relationship("Drones", back_populates="manutencoes_pecas_usadas", lazy="joined", foreign_keys=[drone_id])
    veiculo = db.relationship("Veiculos", lazy="joined", foreign_keys=[veiculo_id])
    controle = db.relationship("ControlesRemotos", lazy="joined", foreign_keys=[controle_id])
    peca = db.relationship("EstoquePeca", back_populates="usos_manutencao", lazy="joined")
    usuario = db.relationship("Usuario", lazy="joined")

    __table_args__ = (
        db.CheckConstraint(
            "(CASE WHEN drone_id IS NULL THEN 0 ELSE 1 END + "
            "CASE WHEN veiculo_id IS NULL THEN 0 ELSE 1 END + "
            "CASE WHEN controle_id IS NULL THEN 0 ELSE 1 END) = 1",
            name="ck_manutencao_peca_equipamento",
        ),
        db.CheckConstraint("quantidade_usada > 0", name="ck_manutencao_pecas_usadas_quantidade_positiva"),
        db.Index("ix_manutencao_pecas_usadas_drone_criado", "drone_id", "criado_em"),
    )


class ManutencaoEquipamento(db.Model):
    __tablename__ = "manutencoes_equipamentos"

    @property
    def numero_os(self):
        return f"OSM-{self.id:06d}" if self.id is not None else "OS de manutenção"

    @property
    def equipamento(self):
        return self.controle or self.veiculo or self.drone

    id = db.Column(db.Integer, primary_key=True)
    prefeitura_id = db.Column(db.Integer, db.ForeignKey("prefeituras.id"), nullable=True, index=True)
    drone_id = db.Column(db.Integer, db.ForeignKey("drones.id"), nullable=True, index=True)
    veiculo_id = db.Column(db.Integer, db.ForeignKey("veiculos.id"), nullable=True, index=True)
    controle_id = db.Column(db.Integer, db.ForeignKey("controles_remotos.id"), nullable=True, index=True)
    checklist_veiculo_id = db.Column(db.Integer, db.ForeignKey("checklists_semanais_veiculo.id", ondelete="SET NULL"))
    km_recebimento = db.Column(db.Float, nullable=True)
    aberta_por_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"), nullable=True, index=True)
    encerrada_por_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"), nullable=True, index=True)

    status = db.Column(db.String(30), nullable=False, default="aberta", index=True)
    status_equipamento = db.Column(db.String(32), index=True)
    status_equipamento_em = db.Column(db.DateTime)
    aberta_em = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)
    encerrada_em = db.Column(db.DateTime, nullable=True, index=True)
    observacoes = db.Column(db.Text, nullable=True)
    responsavel_avaria = db.Column(db.String(120), nullable=True)
    responsavel_manutencao = db.Column(db.String(120), nullable=True)
    piloto_responsavel_avaria = db.Column(db.String(120), nullable=True)
    imagens_ocorrido = db.Column(db.Text, nullable=True)
    avarias_identificadas = db.Column(db.Text, nullable=True)
    drone_testado = db.Column(db.Boolean, nullable=False, default=False)
    observacoes_teste = db.Column(db.Text, nullable=True)
    assinatura_responsavel_tecnico = db.Column(db.Text, nullable=True)
    assinatura_responsavel_avaria = db.Column(db.Text, nullable=True)
    recebido_em = db.Column(db.DateTime, nullable=True)
    condicao_chegada = db.Column(db.String(40), nullable=True)
    diagnostico_tecnico = db.Column(db.Text, nullable=True)
    tipo_manutencao = db.Column(db.String(20), nullable=True)
    servicos_realizados = db.Column(db.Text, nullable=True)
    condicao_final = db.Column(db.String(40), nullable=True)
    # Damaged components describe the diagnosis; repair items are an unspent draft.
    pecas_avariadas = db.Column(db.JSON, nullable=True)
    pecas_reparo = db.Column(db.JSON, nullable=True)
    versao = db.Column(db.Integer, nullable=False, default=0, server_default="0")
    atualizada_em = db.Column(db.DateTime, nullable=True)

    prefeitura = db.relationship("Prefeitura", back_populates="manutencoes_equipamentos", lazy="joined")
    drone = db.relationship("Drones", back_populates="manutencoes", lazy="joined", foreign_keys=[drone_id])
    veiculo = db.relationship("Veiculos", lazy="joined", foreign_keys=[veiculo_id])
    controle = db.relationship("ControlesRemotos", lazy="joined", foreign_keys=[controle_id])
    checklist_veiculo = db.relationship("ChecklistSemanalVeiculo", foreign_keys=[checklist_veiculo_id])
    aberta_por = db.relationship("Usuario", foreign_keys=[aberta_por_id], lazy="joined")
    encerrada_por = db.relationship("Usuario", foreign_keys=[encerrada_por_id], lazy="joined")
    historico_status = db.relationship(
        "ManutencaoStatusHistorico", back_populates="manutencao",
        order_by="(ManutencaoStatusHistorico.alterado_em, ManutencaoStatusHistorico.id)",
        cascade="all, delete-orphan", passive_deletes=True,
    )
    pecas_usadas = db.relationship(
        "ManutencaoPecaUso",
        back_populates="manutencao",
        lazy="select",
        order_by="ManutencaoPecaUso.criado_em.desc()",
    )

    __table_args__ = (
        db.UniqueConstraint("checklist_veiculo_id", name="uq_manutencao_checklist_veiculo"),
        db.CheckConstraint(
            "(CASE WHEN drone_id IS NULL THEN 0 ELSE 1 END + "
            "CASE WHEN veiculo_id IS NULL THEN 0 ELSE 1 END + "
            "CASE WHEN controle_id IS NULL THEN 0 ELSE 1 END) = 1",
            name="ck_manutencao_equipamento",
        ),
        db.CheckConstraint(status_equipamento.in_(tuple(STATUS_EQUIPAMENTO)), name="ck_manutencao_status_equipamento"),
        db.CheckConstraint("checklist_veiculo_id IS NULL OR veiculo_id IS NOT NULL", name="ck_manutencao_checklist_veiculo"),
        db.Index("ix_manutencoes_equipamentos_drone_status", "drone_id", "status"),
        db.Index("ix_manutencoes_equipamentos_periodo", "aberta_em", "encerrada_em"),
    )


class ManutencaoStatusHistorico(db.Model):
    __tablename__ = "manutencao_status_historico"

    id = db.Column(db.Integer, primary_key=True)
    manutencao_id = db.Column(db.Integer, db.ForeignKey("manutencoes_equipamentos.id", ondelete="CASCADE"), nullable=False)
    status_equipamento = db.Column(db.String(32), nullable=False)
    alterado_em = db.Column(db.DateTime, nullable=False)
    usuario_id = db.Column(db.Integer, db.ForeignKey("usuarios.id", ondelete="SET NULL"))
    usuario_nome = db.Column(db.String(200))
    manutencao = db.relationship("ManutencaoEquipamento", back_populates="historico_status")

    __table_args__ = (
        db.CheckConstraint(status_equipamento.in_(tuple(STATUS_EQUIPAMENTO)), name="ck_manutencao_historico_status"),
        db.Index("ix_manutencao_status_cronologia", "manutencao_id", "alterado_em", "id"),
    )


class Baterias(Equipamentos):
    __tablename__ = "baterias"

    id = db.Column(db.Integer, db.ForeignKey("equipamentos.id"), primary_key=True)

    ciclo = db.Column(db.Integer, nullable=True)
    atualizado_em = db.Column(db.DateTime, nullable=True, index=True)
    atualizado_por_id = db.Column(db.Integer, db.ForeignKey("usuarios.id", ondelete="SET NULL"), nullable=True)
    atualizado_por = db.relationship("Usuario", foreign_keys=[atualizado_por_id], lazy="joined")
    ciclos_atualizados_em = db.Column(db.DateTime, nullable=True)
    atualizacoes = db.relationship("BateriaAtualizacao", back_populates="bateria", foreign_keys="[BateriaAtualizacao.bateria_id]", passive_deletes="all")

    # a qual Drone essa bateria pertence
    drone_id = db.Column(db.Integer, db.ForeignKey("drones.id"), nullable=True, index=True)
    drone_vinculado = db.relationship(
        "Drones",
        back_populates="baterias",
        foreign_keys=[drone_id]
    )

    __mapper_args__ = {"polymorphic_identity": "baterias"}


class BateriaAtualizacao(db.Model):
    __tablename__ = "bateria_atualizacoes"

    id = db.Column(db.Integer, primary_key=True)
    bateria_id = db.Column(db.Integer, db.ForeignKey("baterias.id", ondelete="RESTRICT"), nullable=False, index=True)
    prefeitura_id = db.Column(db.Integer, db.ForeignKey("prefeituras.id"), nullable=True, index=True)
    usuario_id = db.Column(db.Integer, db.ForeignKey("usuarios.id", ondelete="SET NULL"), nullable=True)
    usuario_nome = db.Column(db.String(200), nullable=False)
    criado_em = db.Column(db.DateTime, nullable=False, index=True)
    tipo = db.Column(db.String(30), nullable=False)
    alteracoes = db.Column(db.JSON, nullable=False)
    bateria = db.relationship("Baterias", back_populates="atualizacoes", foreign_keys=[bateria_id])


class ControlesRemotos(Equipamentos):
    __tablename__ = "controles_remotos"

    id = db.Column(db.Integer, db.ForeignKey("equipamentos.id"), primary_key=True)
    drone_id = db.Column(db.Integer, db.ForeignKey("drones.id", ondelete="RESTRICT"), nullable=False, index=True)
    localizacao = db.Column(db.String(150), nullable=True)
    observacoes = db.Column(db.Text, nullable=True)
    drone_vinculado = db.relationship(
        "Drones", back_populates="controles_remotos", foreign_keys=[drone_id],
    )

    __mapper_args__ = {"polymorphic_identity": "controles_remotos"}


class ControleRemotoAtualizacao(db.Model):
    __tablename__ = "controle_remoto_atualizacoes"

    id = db.Column(db.Integer, primary_key=True)
    controle_id = db.Column(db.Integer, db.ForeignKey("controles_remotos.id", ondelete="CASCADE"), nullable=False, index=True)
    prefeitura_id = db.Column(db.Integer, db.ForeignKey("prefeituras.id"), nullable=False)
    usuario_id = db.Column(db.Integer, db.ForeignKey("usuarios.id", ondelete="SET NULL"))
    usuario_nome = db.Column(db.String(200), nullable=False)
    criado_em = db.Column(db.DateTime, nullable=False)
    tipo = db.Column(db.String(20), nullable=False)
    alteracoes = db.Column(db.JSON, nullable=False)
    controle = db.relationship("ControlesRemotos", foreign_keys=[controle_id])


class Veiculos(Equipamentos):
    __tablename__ = "veiculos"

    id = db.Column(db.Integer, db.ForeignKey("equipamentos.id"), primary_key=True)

    # FROTA: PROPRIA | ALUGADA
    frota = db.Column(db.String(20), nullable=False, index=True)

    # OPERAÇÃO: PMSP | AGRO (ou outras no futuro)
    operacao = db.Column(db.String(30), nullable=False, index=True)

    placa = db.Column(db.String(10), nullable=False, unique=True, index=True)

    responsavel = db.Column(db.String(120), index=True)

    @property
    def supervisor_usuario_id(self):
        marker = (self.responsavel or "").strip()
        if not marker.startswith("sup_veiculos:"):
            return None
        try:
            return int(marker.split(":", 1)[1])
        except ValueError:
            return None

    @property
    def responsavel_exibicao(self):
        supervisor_id = self.supervisor_usuario_id
        if supervisor_id is None:
            return self.responsavel
        supervisor = db.session.get(Usuario, supervisor_id)
        return (supervisor.nome_uvis or supervisor.login) if supervisor else f"Supervisor #{supervisor_id}"

    km_atual = db.Column(db.Float, default=0, nullable=False)
    km_prox_revisao = db.Column(db.Float, nullable=True)

    revisao_marcada_em = db.Column(db.DateTime, nullable=True, index=True)
    revisao_obs = db.Column(db.String(255))

    rastreamento_posicoes = db.relationship(
        "RastreamentoPosicao",
        back_populates="veiculo",
        lazy="select",
        cascade="all, delete-orphan",
    )
    rastreamento_historicos = db.relationship(
        "RastreamentoHistorico",
        back_populates="veiculo",
        lazy="select",
        cascade="all, delete-orphan",
    )
    rastreamento_alertas = db.relationship(
        "RastreamentoAlerta",
        back_populates="veiculo",
        lazy="select",
        cascade="all, delete-orphan",
    )

    __mapper_args__ = {"polymorphic_identity": "veiculos"}

    @property
    def km_restante_revisao(self):
        if self.km_prox_revisao is None:
            return None
        try:
            return float(self.km_prox_revisao) - float(self.km_atual or 0)
        except Exception:
            return None


# -------------------------------------------------------------
# RASTREAMENTO (posição atual, histórico e alertas)
# -------------------------------------------------------------
class RastreamentoSincronizacao(db.Model):
    __tablename__ = "rastreamento_sincronizacao"

    id = db.Column(db.Integer, primary_key=True)
    tentado_em = db.Column(db.DateTime)
    sincronizado_em = db.Column(db.DateTime)
    erro = db.Column(db.String(80))


class RastreamentoPosicao(db.Model):
    __tablename__ = "rastreamento_posicoes"

    id = db.Column(db.Integer, primary_key=True)
    veiculo_id = db.Column(db.Integer, db.ForeignKey("veiculos.id", ondelete="CASCADE"), nullable=False, index=True)
    prefeitura_id = db.Column(db.Integer, db.ForeignKey("prefeituras.id"), nullable=True, index=True)

    latitude = db.Column(db.Float, nullable=False)
    longitude = db.Column(db.Float, nullable=False)
    velocidade_kmh = db.Column(db.Float, nullable=True)
    ignicao = db.Column(db.Boolean, nullable=True)
    hodometro_km = db.Column(db.Float, nullable=True)
    endereco = db.Column(db.String(255), nullable=True)
    telemetria = db.Column(db.JSON, nullable=True)
    reportado_em = db.Column(db.DateTime, nullable=False, index=True)
    provedor = db.Column(db.String(40), nullable=False, default="RedGPS", index=True)
    is_demo = db.Column(db.Boolean, nullable=False, default=False, index=True)
    chave_fixture = db.Column(db.String(160), nullable=True, unique=True, index=True)

    veiculo = db.relationship("Veiculos", back_populates="rastreamento_posicoes")
    prefeitura = db.relationship("Prefeitura", back_populates="rastreamento_posicoes", lazy="joined")

    __table_args__ = (
        db.Index("ix_rastreamento_posicoes_veiculo_reportado", "veiculo_id", "reportado_em"),
    )


class RastreamentoHistorico(db.Model):
    __tablename__ = "rastreamento_historicos"

    id = db.Column(db.Integer, primary_key=True)
    veiculo_id = db.Column(db.Integer, db.ForeignKey("veiculos.id", ondelete="CASCADE"), nullable=False, index=True)
    prefeitura_id = db.Column(db.Integer, db.ForeignKey("prefeituras.id"), nullable=True, index=True)

    latitude = db.Column(db.Float, nullable=False)
    longitude = db.Column(db.Float, nullable=False)
    velocidade_kmh = db.Column(db.Float, nullable=True)
    ignicao = db.Column(db.Boolean, nullable=True)
    hodometro_km = db.Column(db.Float, nullable=True)
    reportado_em = db.Column(db.DateTime, nullable=False, index=True)
    provedor = db.Column(db.String(40), nullable=False, default="RedGPS", index=True)
    is_demo = db.Column(db.Boolean, nullable=False, default=False, index=True)
    chave_fixture = db.Column(db.String(160), nullable=True, unique=True, index=True)

    veiculo = db.relationship("Veiculos", back_populates="rastreamento_historicos")
    prefeitura = db.relationship("Prefeitura", back_populates="rastreamento_historicos", lazy="joined")

    __table_args__ = (
        db.Index("ix_rastreamento_historicos_veiculo_reportado", "veiculo_id", "reportado_em"),
    )


class RastreamentoAlerta(db.Model):
    __tablename__ = "rastreamento_alertas"

    id = db.Column(db.Integer, primary_key=True)
    veiculo_id = db.Column(db.Integer, db.ForeignKey("veiculos.id", ondelete="CASCADE"), nullable=False, index=True)
    prefeitura_id = db.Column(db.Integer, db.ForeignKey("prefeituras.id"), nullable=True, index=True)

    tipo = db.Column(db.String(80), nullable=False, index=True)
    severidade = db.Column(db.String(20), nullable=False, default="media", index=True)
    mensagem = db.Column(db.String(255), nullable=False)
    reportado_em = db.Column(db.DateTime, nullable=False, index=True)
    resolvido = db.Column(db.Boolean, nullable=False, default=False, index=True)
    provedor = db.Column(db.String(40), nullable=False, default="RedGPS", index=True)
    is_demo = db.Column(db.Boolean, nullable=False, default=False, index=True)
    chave_fixture = db.Column(db.String(160), nullable=True, unique=True, index=True)

    veiculo = db.relationship("Veiculos", back_populates="rastreamento_alertas")
    prefeitura = db.relationship("Prefeitura", back_populates="rastreamento_alertas", lazy="joined")

    __table_args__ = (
        db.Index("ix_rastreamento_alertas_veiculo_reportado", "veiculo_id", "reportado_em"),
    )
# -------------------------------------------------------------
# LOGS DE VEÍCULO (UNIFICADO: ABS + CCD)
# -------------------------------------------------------------
class LogVeiculo(db.Model):
    __tablename__ = "logs_veiculo"

    id = db.Column(db.Integer, primary_key=True)

    # Identificação e Relacionamentos
    veiculo_id = db.Column(db.Integer, db.ForeignKey("veiculos.id"), nullable=False, index=True)
    piloto_id = db.Column(db.Integer, db.ForeignKey("pilotos.id"), nullable=True, index=True)
    equipe_id = db.Column(db.Integer, db.ForeignKey("equipes.id"), nullable=True, index=True)
    data_registro = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)
    # Vehicle shifts use naive Brasília timestamps, as does data_registro.
    encerrado_em = db.Column(db.DateTime, nullable=True)
    condutor_nome = db.Column(db.String(120), nullable=True)
    drones_transportados = db.Column(db.JSON(none_as_null=True), nullable=True)

    # Quilometragem (Essencial para ambos os formulários)
    km_inicial = db.Column(db.Float, nullable=False)
    km_final = db.Column(db.Float, nullable=True)

    # Seção de Checklist Diário (CCD)
    check_diario = db.Column(db.Boolean, default=False) # Define se este registro é o checklist do dia 
    qtd_fazendas_enderecos = db.Column(db.Integer) #Quantos endereços fez no dia (final)
    foto_painel_path = db.Column(db.String(255), nullable=True) # Foto comprovando Nível de Combustível/KM [cite: 62]
    foto_painel_final_path = db.Column(db.String(255), nullable=True)
    
    # Validação e Assinatura
    assinatura_piloto = db.Column(db.Text) # Armazena o Base64 do seu Canvas 
    observacao = db.Column(db.Text)

    # Relacionamento com os diversos abastecimentos que podem ocorrer
    abastecimentos_detalhados = db.relationship(
        "Abastecimento", 
        back_populates="log_pai", 
        cascade="all, delete-orphan"
    )
    limpezas_detalhadas = db.relationship(
        "LimpezaVeiculo",
        back_populates="log_pai",
        cascade="all, delete-orphan",
    )
    
    # Relacionamentos
    veiculo = db.relationship(
        "Veiculos",
        backref=db.backref("logs", lazy="select", cascade="all, delete-orphan")
    )
    piloto = db.relationship("Pilotos", backref=db.backref("logs_veiculo", lazy="select"))
    equipe = db.relationship("Equipe", back_populates="logs_veiculo", lazy="joined")

    @property
    def abastecimentos_ordenados(self):
        return sorted(
            self.abastecimentos_detalhados or [],
            key=lambda item: item.data_hora or self.data_registro or datetime.min
        )

    @property
    def teve_abastecimento(self):
        return bool(self.abastecimentos_detalhados)

    @property
    def qtd_abastecimentos(self):
        return len(self.abastecimentos_detalhados or [])

    @property
    def tipos_abastecimento(self):
        tipos = []
        for item in self.abastecimentos_ordenados:
            tipo = (item.tipo_abastecimento or "").strip()
            if tipo and tipo not in tipos:
                tipos.append(tipo)
        return tipos

    @property
    def tipos_abastecimento_resumo(self):
        return ", ".join(self.tipos_abastecimento)

    @property
    def total_litros_abastecidos(self):
        return sum((item.litros or 0) for item in (self.abastecimentos_detalhados or []))

    @property
    def total_valor_abastecido(self):
        return sum((item.valor_total or 0) for item in (self.abastecimentos_detalhados or []))

    @property
    def limpezas_ordenadas(self):
        return sorted(
            self.limpezas_detalhadas or [],
            key=lambda item: item.data_hora or self.data_registro or datetime.min
        )

    @property
    def teve_limpeza(self):
        return bool(self.limpezas_detalhadas)

    @property
    def qtd_limpezas(self):
        return len(self.limpezas_detalhadas or [])

    @property
    def total_valor_limpeza(self):
        return sum((float(item.valor_total or 0)) for item in (self.limpezas_detalhadas or []))

    @property
    def ultima_movimentacao_em(self):
        datas = [self.data_registro] if self.data_registro else []
        if self.encerrado_em:
            datas.append(self.encerrado_em)
        datas.extend(
            item.data_hora
            for item in (self.abastecimentos_detalhados or [])
            if item.data_hora is not None
        )
        datas.extend(
            item.data_hora
            for item in (self.limpezas_detalhadas or [])
            if item.data_hora is not None
        )
        return max(datas) if datas else None

    @property
    def ultimo_km_registrado(self):
        kms = [self.km_inicial or 0]
        kms.extend(
            item.km_registro
            for item in (self.abastecimentos_detalhados or [])
            if item.km_registro is not None
        )
        if self.km_final is not None:
            kms.append(self.km_final)
        return max(kms) if kms else 0

# -------------------------------------------------------------
# ABASTECIMENTOS (Pode haver vários em um turno)
# -------------------------------------------------------------
class Abastecimento(db.Model):
    __tablename__ = "abastecimentos"

    id = db.Column(db.Integer, primary_key=True)
    
    # Vincula ao log do veículo (que é o turno atual do piloto)
    log_veiculo_id = db.Column(db.Integer, db.ForeignKey("logs_veiculo.id"), nullable=False, index=True)
    
    data_hora = db.Column(db.DateTime, default=datetime.now, nullable=False)
    
    km_registro = db.Column(db.Float, nullable=False)
    tipo_abastecimento = db.Column(db.String(100), nullable=False) # Tipo registrado na nota fiscal
    litros = db.Column(db.Float, nullable=False)
    valor_total = db.Column(db.Float, nullable=True)
    
    # Caminho da foto da NF capturada NA HORA (capture="environment")
    foto_nf_path = db.Column(db.String(255), nullable=False)
    foto_painel_path = db.Column(db.String(255), nullable=True)
    
    # Relacionamento
    log_pai = db.relationship("LogVeiculo", back_populates="abastecimentos_detalhados")


# -------------------------------------------------------------
# LIMPEZAS DE VEICULO (registradas dentro do turno)
# -------------------------------------------------------------
class LimpezaVeiculo(db.Model):
    __tablename__ = "limpezas_veiculo"

    id = db.Column(db.Integer, primary_key=True)

    log_veiculo_id = db.Column(db.Integer, db.ForeignKey("logs_veiculo.id"), nullable=False, index=True)
    veiculo_id = db.Column(db.Integer, db.ForeignKey("veiculos.id"), nullable=False, index=True)
    piloto_id = db.Column(db.Integer, db.ForeignKey("pilotos.id"), nullable=True, index=True)
    equipe_id = db.Column(db.Integer, db.ForeignKey("equipes.id"), nullable=True, index=True)

    data_registro = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)
    data_hora = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)
    limpeza_realizada = db.Column(db.Boolean, default=True, nullable=False)
    tipo_limpeza = db.Column(db.String(30), nullable=False)
    valor_total = db.Column(db.Numeric(10, 2), nullable=True)
    observacao = db.Column(db.Text)

    log_pai = db.relationship("LogVeiculo", back_populates="limpezas_detalhadas")
    veiculo = db.relationship("Veiculos", backref=db.backref("limpezas", lazy="select"))
    piloto = db.relationship("Pilotos", backref=db.backref("limpezas_veiculo", lazy="select"))
    equipe = db.relationship("Equipe", backref=db.backref("limpezas_veiculo", lazy="select"))
# -------------------------------------------------------------
# CHECKLIST SEMANAL DE VEÍCULO
# -------------------------------------------------------------
class LimpezaVeiculoAlertaCiencia(db.Model):
    __tablename__ = "limpezas_veiculo_alertas_ciencia"

    id = db.Column(db.Integer, primary_key=True)
    veiculo_id = db.Column(db.Integer, db.ForeignKey("veiculos.id"), nullable=False, index=True)
    usuario_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"), nullable=False, index=True)
    piloto_id = db.Column(db.Integer, db.ForeignKey("pilotos.id"), nullable=True, index=True)
    equipe_id = db.Column(db.Integer, db.ForeignKey("equipes.id"), nullable=True, index=True)
    referencia_limpeza_em = db.Column(db.DateTime, nullable=False, index=True)
    prazo_dias = db.Column(db.Integer, nullable=False, default=14, index=True)
    reconhecido_em = db.Column(db.DateTime, nullable=True, index=True)
    criado_em = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)
    atualizado_em = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now, nullable=False)

    veiculo = db.relationship("Veiculos", backref=db.backref("limpezas_alertas_ciencia", lazy="select"))
    usuario = db.relationship("Usuario", backref=db.backref("limpezas_alertas_ciencia", lazy="select"))
    piloto = db.relationship("Pilotos", backref=db.backref("limpezas_alertas_ciencia", lazy="select"))
    equipe = db.relationship("Equipe", backref=db.backref("limpezas_alertas_ciencia", lazy="select"))

    __table_args__ = (
        db.UniqueConstraint(
            "veiculo_id",
            "usuario_id",
            "referencia_limpeza_em",
            "prazo_dias",
            name="uq_limpeza_alerta_ciencia_ref_usuario",
        ),
        db.Index("ix_limpeza_alerta_ciencia_veic_ref", "veiculo_id", "referencia_limpeza_em"),
    )


class ChecklistSemanalVeiculo(db.Model):
    __tablename__ = "checklists_semanais_veiculo"
    __table_args__ = (db.Index("ix_checklist_veiculo_ultimo_registro", "veiculo_id", "data_registro", "id"),)

    id = db.Column(db.Integer, primary_key=True)
    
    # Identificação
    veiculo_id = db.Column(db.Integer, db.ForeignKey("veiculos.id"), nullable=False, index=True)
    piloto_id = db.Column(db.Integer, db.ForeignKey("pilotos.id"), nullable=True, index=True)
    equipe_id = db.Column(db.Integer, db.ForeignKey("equipes.id"), nullable=True, index=True)
    data_registro = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)
    km_leitura = db.Column(db.Float, nullable=False)

    # Luzes direção / iluminação
    farois_funcionando = db.Column(db.Boolean, default=True)
    setas_funcionando = db.Column(db.Boolean, default=True)
    lanternas_funcionando = db.Column(db.Boolean, default=True)
    piscaalerta_funcionando = db.Column(db.Boolean, default=True)
    condicao_luzes_direcao = db.Column(db.Text) 

    # Luzes painel
    luz_painel = db.Column(db.Boolean, default=True)
    condicao_luz_painel = db.Column(db.Text) 

    # Itens de Manutenção Preventiva
    limpador_parabrisa = db.Column(db.Boolean, default=True)
    agua_radiador = db.Column(db.Boolean, default=True)
    fluido_freio = db.Column(db.Boolean, default=True)
    oleo_motor = db.Column(db.Boolean, default=True)
    condicao_itens_manutencao = db.Column(db.Text)  

    # Embreagem e freios
    embreagem = db.Column(db.Boolean, default=True)
    freio_mao = db.Column(db.Boolean, default=True)
    freio_pe = db.Column(db.Boolean, default=True)
    condicao_embreagem_freios = db.Column(db.Text)

    # Itens de Segurança motorista
    vidros = db.Column(db.Boolean, default=True)
    retrovisores = db.Column(db.Boolean, default=True)
    condicao_vidros_retrovisores = db.Column(db.Text)

    pneus = db.Column(db.Boolean, default=True)
    estepe = db.Column(db.Boolean, default=True)
    macaco = db.Column(db.Boolean, default=True)
    triangulo = db.Column(db.Boolean, default=True)
    chave_roda = db.Column(db.Boolean, default=True)
    condicao_pneus_estepe = db.Column(db.Text)

    extintor = db.Column(db.Boolean, default=True)
    cinto_seguranca = db.Column(db.Boolean, default=True)
    condicao_itens_seguranca = db.Column(db.Text) 

    # Itens carro interno
    alarme = db.Column(db.Boolean, default=True)
    ar_condicionado = db.Column(db.Boolean, default=True)
    radio = db.Column(db.Boolean, default=True)
    condicao_itens_carro_interno = db.Column(db.Text)

    giroflex = db.Column(db.Boolean, default=True)
    isqueiro = db.Column(db.Boolean, default=True)
    carregador = db.Column(db.Boolean, default=True)
    condicao_giroflex_isqueiro_carregador = db.Column(db.Text)

    # Itens carro externo (Lataria)
    lataria_frontal = db.Column(db.Boolean, default=True) 
    lataria_lateral = db.Column(db.Boolean, default=True) 
    lataria_traseira = db.Column(db.Boolean, default=True) 
    condicao_lataria = db.Column(db.Text)
    lataria_porta_frontal = db.Column(db.Boolean, default=True) 
    lataria_porta_traseira = db.Column(db.Boolean, default=True) 
    lataria_porta_lateral = db.Column(db.Boolean, default=True) 
    condicao_lataria_portas = db.Column(db.Text)

    parachoque_frontal = db.Column(db.Boolean, default=True)
    parachoque_traseiro = db.Column(db.Boolean, default=True)
    condicao_itens_carro_externo = db.Column(db.Text)

    assinatura_piloto = db.Column(db.Text) # Base64
    
    # Relacionamentos
    veiculo = db.relationship("Veiculos", backref=db.backref("checklists_semanais", lazy="select"))
    piloto = db.relationship("Pilotos", backref=db.backref("checklists_veiculo", lazy="select"))
    equipe = db.relationship("Equipe", back_populates="checklists_veiculo", lazy="joined")


# -------------------------------------------------------------
# CHECKLIST SEMANAL DE EQUIPAMENTO (DRONE)
# -------------------------------------------------------------
class ChecklistSemanalDrone(db.Model):
    __tablename__ = "checklists_semanais_drone"

    id = db.Column(db.Integer, primary_key=True)
    
    # Identificação
    drone_id = db.Column(db.Integer, db.ForeignKey("drones.id"), nullable=False, index=True)
    piloto_id = db.Column(db.Integer, db.ForeignKey("pilotos.id"), nullable=True, index=True)
    equipe_id = db.Column(db.Integer, db.ForeignKey("equipes.id"), nullable=True, index=True)
    data_registro = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)

    # Itens do Drone
    helices_status = db.Column(db.Boolean, default=True) # CW e CCW funcional/defeituoso
    condicao_helices = db.Column(db.Text) # Observações sobre as hélices (ex: "Hélice 1 com rachadura leve")

    tanque = db.Column(db.Boolean, default=True) # Tanque/Trem de Pouso/Câmeras
    trem_pouso = db.Column(db.Boolean, default=True)
    cameras = db.Column(db.Boolean, default=True)
    condicao_estrutura = db.Column(db.Text)

    carregador_controle = db.Column(db.Boolean, default=True) # Carregador Controle/WB/Baterias
    baterias = db.Column(db.Boolean, default=True) # WB/Baterias
    condicao_carregador_bateria = db.Column(db.Text)

    cabos_carregador = db.Column(db.Boolean, default=True) # Cabo do carregador / Correia
    correia_pescoco = db.Column(db.Boolean, default=True)
    condicao_cabos_correia = db.Column(db.Text)

    # Quantidades
    num_baterias = db.Column(db.Integer, default=0)
    num_baterias_wb = db.Column(db.Integer, default=0)
    
    observacoes_equipamento = db.Column(db.Text)
    assinatura_piloto = db.Column(db.Text) # Base64
    nome_responsavel = db.Column(db.String(150), index=True) # Nome do piloto que fez o checklist (para facilitar consulta)
    assinatura_piloto_responsavel = db.Column(db.Text) # Base64 da assinatura do piloto (para facilitar consulta)

    # Relacionamentos
    drone = db.relationship("Drones", backref=db.backref("checklists_semanais", lazy="select"))
    piloto = db.relationship("Pilotos", backref=db.backref("checklists_drone", lazy="select"))
    equipe = db.relationship("Equipe", back_populates="checklists_drone", lazy="joined")


# -------------------------------------------------------------
# IMPORTACAO DE LOGS DJI (IMPORTAR EXCEL)
# -------------------------------------------------------------
class DjiFlightLogImport(db.Model):
    __tablename__ = "dji_flight_log_imports"

    id = db.Column(db.Integer, primary_key=True)

    uploaded_by_id = db.Column(
        db.Integer,
        db.ForeignKey("usuarios.id"),
        nullable=True,
        index=True,
    )

    original_filename = db.Column(db.String(255), nullable=False)
    stored_filename = db.Column(db.String(255), nullable=False)
    stored_path = db.Column(db.String(255), nullable=False)
    file_sha256 = db.Column(db.String(64), nullable=False, index=True)

    total_rows = db.Column(db.Integer, nullable=False, default=0)
    imported_rows = db.Column(db.Integer, nullable=False, default=0)
    skipped_rows = db.Column(db.Integer, nullable=False, default=0)

    period_start = db.Column(db.DateTime, index=True)
    period_end = db.Column(db.DateTime, index=True)
    uploaded_at = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)

    uploaded_by = db.relationship("Usuario", lazy="joined")
    records = db.relationship(
        "DjiFlightRecord",
        back_populates="import_batch",
        lazy="select",
        cascade="all, delete-orphan",
    )

    @property
    def period_display(self):
        if self.period_start and self.period_end:
            return f"{self.period_start.strftime('%d/%m/%Y %H:%M')} ate {self.period_end.strftime('%d/%m/%Y %H:%M')}"
        return "Periodo nao identificado"


class DjiFlightRecord(db.Model):
    __tablename__ = "dji_flight_records"

    id = db.Column(db.Integer, primary_key=True)

    import_id = db.Column(
        db.Integer,
        db.ForeignKey("dji_flight_log_imports.id"),
        nullable=False,
        index=True,
    )

    source_row_number = db.Column(db.Integer, nullable=False)
    fingerprint = db.Column(db.String(64), nullable=False, unique=True, index=True)

    flight_window = db.Column(db.String(80), nullable=False)
    flight_start = db.Column(db.DateTime, nullable=False, index=True)
    flight_end = db.Column(db.DateTime, nullable=False, index=True)

    location = db.Column(db.Text)
    place_id = db.Column(db.String(255), index=True)
    aircraft_name = db.Column(db.String(120), index=True)
    task_type = db.Column(db.String(80), index=True)
    sprayed_area_ha = db.Column(db.Float, default=0)
    total_amount_l_kg = db.Column(db.Float, default=0)
    flight_duration_seconds = db.Column(db.Integer, default=0)
    flight_duration_label = db.Column(db.String(20))

    crop = db.Column(db.String(80), index=True)
    pilot_name = db.Column(db.String(120), index=True)
    team_name = db.Column(db.String(120), index=True)
    field_name = db.Column(db.String(150), index=True)
    serial_number = db.Column(db.String(120), index=True)

    starting_battery_level = db.Column(db.Integer)
    ending_battery_level = db.Column(db.Integer)
    battery_consumed_level = db.Column(db.Integer)
    battery_sn = db.Column(db.String(120), index=True)

    raw_payload = db.Column(db.Text)
    imported_at = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)

    import_batch = db.relationship("DjiFlightLogImport", back_populates="records")
    route_kml = db.relationship(
        "DjiFlightKmlRoute",
        back_populates="flight_record",
        uselist=False,
        lazy="select",
    )

    __table_args__ = (
        db.Index("ix_dji_flight_record_aircraft_start", "aircraft_name", "flight_start"),
        db.Index("ix_dji_flight_record_pilot_start", "pilot_name", "flight_start"),
        db.Index("ix_dji_flight_record_team_start", "team_name", "flight_start"),
        db.Index("ix_dji_flight_record_serial_start", "serial_number", "flight_start"),
    )

    @property
    def duration_display(self):
        total_seconds = int(self.flight_duration_seconds or 0)
        hours, remainder = divmod(total_seconds, 3600)
        minutes, seconds = divmod(remainder, 60)
        if hours:
            return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
        return f"{minutes:02d}:{seconds:02d}"

    @property
    def location_short(self):
        value = (self.location or "").strip()
        if not value:
            return "Nao informado"
        return value.split(",")[0].strip() or "Nao informado"

    @property
    def battery_consumption_pct(self):
        if self.battery_consumed_level is not None:
            return self.battery_consumed_level
        if self.starting_battery_level is None or self.ending_battery_level is None:
            return None
        return self.starting_battery_level - self.ending_battery_level


class DjiFlightKmlRoute(db.Model):
    __tablename__ = "dji_flight_kml_routes"

    id = db.Column(db.Integer, primary_key=True)

    flight_record_id = db.Column(
        db.Integer,
        db.ForeignKey("dji_flight_records.id"),
        nullable=True,
        unique=True,
        index=True,
    )

    uploaded_by_id = db.Column(
        db.Integer,
        db.ForeignKey("usuarios.id"),
        nullable=True,
        index=True,
    )

    route_code = db.Column(db.String(120), nullable=False, unique=True, index=True)
    original_filename = db.Column(db.String(255), nullable=False)
    stored_filename = db.Column(db.String(255), nullable=False)
    stored_path = db.Column(db.String(255), nullable=False)
    file_sha256 = db.Column(db.String(64), nullable=False, unique=True, index=True)

    aircraft_name = db.Column(db.String(120), index=True)
    pilot_name = db.Column(db.String(120), index=True)
    flight_controller_id = db.Column(db.String(120), index=True)
    route_timestamp = db.Column(db.DateTime, index=True)
    place_id = db.Column(db.String(255), index=True)
    mode_selection = db.Column(db.String(40))
    flight_time_raw = db.Column(db.String(40))
    task_area = db.Column(db.Float)
    spray_amount = db.Column(db.Float)

    route_color = db.Column(db.String(20))
    route_width = db.Column(db.Float)
    point_count = db.Column(db.Integer, nullable=False, default=0)
    points_json = db.Column(db.Text, nullable=False)

    imported_at = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)

    flight_record = db.relationship("DjiFlightRecord", back_populates="route_kml")
    uploaded_by = db.relationship("Usuario", lazy="joined")

    @property
    def has_points(self):
        return bool(self.point_count)


class AgroControleIA(db.Model):
    __tablename__ = "agro_controles_ia"

    id = db.Column(db.String(36), primary_key=True)
    usuario_id = db.Column(db.Integer, db.ForeignKey("usuarios.id", ondelete="CASCADE"), nullable=False, index=True)
    nome = db.Column(db.String(50), nullable=False)
    codigo_hash = db.Column(db.String(64), unique=True)
    codigo_expira_em = db.Column(db.DateTime)
    token_hash = db.Column(db.String(64), unique=True)
    vinculado_em = db.Column(db.DateTime)
    revogado_em = db.Column(db.DateTime)


class AgroRelatoIA(db.Model):
    __tablename__ = "agro_relatos_ia"
    __table_args__ = (
        db.Index("ix_agro_relatos_ia_controle_data", "controle_id", "capturado_em"),
    )

    id = db.Column(db.String(36), primary_key=True)
    controle_id = db.Column(db.String(36), db.ForeignKey("agro_controles_ia.id", ondelete="CASCADE"), nullable=False)
    tipo = db.Column(db.String(8), nullable=False)
    origem = db.Column(db.String(8), nullable=False)
    capturado_em = db.Column(db.DateTime, nullable=False, index=True)
    recebido_em = db.Column(db.DateTime, nullable=False)
    revisado_em = db.Column(db.DateTime)
    apagado_em = db.Column(db.DateTime)
    placa = db.Column(db.String(7))
    imagem = db.deferred(db.Column(db.LargeBinary))
    conteudo_hash = db.Column(db.String(64), nullable=False)


# -------------------------------------------------------------
# IMPORTACAO DE LOGS DE VOO AGRO (SEPARADO DA PREFEITURA)
# -------------------------------------------------------------
class AgroFlightLogImport(db.Model):
    __tablename__ = "agro_flight_log_imports"

    id = db.Column(db.Integer, primary_key=True)
    uploaded_by_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"), nullable=True, index=True)
    original_filename = db.Column(db.String(255), nullable=False)
    stored_filename = db.Column(db.String(255), nullable=False)
    stored_path = db.Column(db.String(255), nullable=False)
    file_sha256 = db.Column(db.String(64), nullable=False, unique=True, index=True)
    total_rows = db.Column(db.Integer, nullable=False, default=0)
    imported_rows = db.Column(db.Integer, nullable=False, default=0)
    skipped_rows = db.Column(db.Integer, nullable=False, default=0)
    period_start = db.Column(db.DateTime, index=True)
    period_end = db.Column(db.DateTime, index=True)
    uploaded_at = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)

    uploaded_by = db.relationship("Usuario", lazy="joined")
    records = db.relationship(
        "AgroFlightRecord",
        back_populates="import_batch",
        lazy="select",
        cascade="all, delete-orphan",
    )

    @property
    def period_display(self):
        if self.period_start and self.period_end:
            return f"{self.period_start.strftime('%d/%m/%Y %H:%M')} ate {self.period_end.strftime('%d/%m/%Y %H:%M')}"
        return "Periodo nao identificado"


class AgroFlightRecord(db.Model):
    __tablename__ = "agro_flight_records"

    id = db.Column(db.Integer, primary_key=True)
    import_id = db.Column(db.Integer, db.ForeignKey("agro_flight_log_imports.id"), nullable=False, index=True)
    source_row_number = db.Column(db.Integer, nullable=False)
    fingerprint = db.Column(db.String(64), nullable=False, unique=True, index=True)
    flight_window = db.Column(db.String(80), nullable=False)
    flight_start = db.Column(db.DateTime, nullable=False, index=True)
    flight_end = db.Column(db.DateTime, nullable=False, index=True)
    location = db.Column(db.Text)
    aircraft_name = db.Column(db.String(120), index=True)
    task_type = db.Column(db.String(80), index=True)
    sprayed_area_ha = db.Column(db.Float, default=0)
    total_amount_l_kg = db.Column(db.Float, default=0)
    flight_duration_seconds = db.Column(db.Integer, default=0)
    flight_duration_label = db.Column(db.String(20))
    crop = db.Column(db.String(80), index=True)
    pilot_name = db.Column(db.String(120), index=True)
    team_name = db.Column(db.String(120), index=True)
    field_name = db.Column(db.String(150), index=True)
    serial_number = db.Column(db.String(120), index=True)
    starting_battery_level = db.Column(db.Integer)
    ending_battery_level = db.Column(db.Integer)
    battery_consumed_level = db.Column(db.Integer)
    battery_sn = db.Column(db.String(120), index=True)
    raw_payload = db.Column(db.Text)
    imported_at = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)

    import_batch = db.relationship("AgroFlightLogImport", back_populates="records")
    route_kml = db.relationship(
        "AgroFlightKmlRoute",
        back_populates="flight_record",
        uselist=False,
        lazy="select",
    )

    __table_args__ = (
        db.Index("ix_agro_flight_record_aircraft_start", "aircraft_name", "flight_start"),
        db.Index("ix_agro_flight_record_pilot_start", "pilot_name", "flight_start"),
        db.Index("ix_agro_flight_record_team_start", "team_name", "flight_start"),
        db.Index("ix_agro_flight_record_serial_start", "serial_number", "flight_start"),
    )

    @property
    def duration_display(self):
        total_seconds = int(self.flight_duration_seconds or 0)
        hours, remainder = divmod(total_seconds, 3600)
        minutes, seconds = divmod(remainder, 60)
        if hours:
            return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
        return f"{minutes:02d}:{seconds:02d}"

    @property
    def location_short(self):
        value = (self.location or "").strip()
        if not value:
            return "Nao informado"
        return value.split(",")[0].strip() or "Nao informado"

    @property
    def battery_consumption_pct(self):
        if self.battery_consumed_level is not None:
            return self.battery_consumed_level
        if self.starting_battery_level is None or self.ending_battery_level is None:
            return None
        return self.starting_battery_level - self.ending_battery_level


class AgroFlightKmlRoute(db.Model):
    __tablename__ = "agro_flight_kml_routes"

    id = db.Column(db.Integer, primary_key=True)
    flight_record_id = db.Column(
        db.Integer,
        db.ForeignKey("agro_flight_records.id"),
        nullable=True,
        unique=True,
        index=True,
    )
    uploaded_by_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"), nullable=True, index=True)
    route_code = db.Column(db.String(120), nullable=False, unique=True, index=True)
    original_filename = db.Column(db.String(255), nullable=False)
    stored_filename = db.Column(db.String(255), nullable=False)
    stored_path = db.Column(db.String(255), nullable=False)
    file_sha256 = db.Column(db.String(64), nullable=False, unique=True, index=True)
    aircraft_name = db.Column(db.String(120), index=True)
    pilot_name = db.Column(db.String(120), index=True)
    flight_controller_id = db.Column(db.String(120), index=True)
    route_timestamp = db.Column(db.DateTime, index=True)
    mode_selection = db.Column(db.String(40))
    flight_time_raw = db.Column(db.String(40))
    task_area = db.Column(db.Float)
    spray_amount = db.Column(db.Float)
    route_color = db.Column(db.String(20))
    route_width = db.Column(db.Float)
    point_count = db.Column(db.Integer, nullable=False, default=0)
    points_json = db.Column(db.Text, nullable=False)
    imported_at = db.Column(db.DateTime, default=datetime.now, nullable=False, index=True)

    flight_record = db.relationship("AgroFlightRecord", back_populates="route_kml")
    uploaded_by = db.relationship("Usuario", lazy="joined")

    @property
    def has_points(self):
        return bool(self.point_count)


class FinanceiroEmpresaPerfil(db.Model):
    
    __tablename__ = "financeiro_empresa_perfis"

    empresa_slug = db.Column(db.String(80), primary_key=True)
    prefeitura_id = db.Column(db.Integer, db.ForeignKey("prefeituras.id"), nullable=True, unique=True, index=True)
    cadastrada = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    nome = db.Column(db.String(120), nullable=True)
    razao_social = db.Column(db.String(180), nullable=True)
    cnpj = db.Column(db.String(14), nullable=True, unique=True)
    logo_path = db.Column(db.String(500), nullable=True)
    tem_logo = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())
    inscricao_municipal = db.Column(db.String(30), nullable=True)
    inscricao_estadual = db.Column(db.String(30), nullable=True)
    regime_tributario = db.Column(db.String(1), nullable=True)
    cnae_principal = db.Column(db.String(7), nullable=True)
    email_fiscal = db.Column(db.String(254), nullable=True)
    telefone_fiscal = db.Column(db.String(11), nullable=True)
    cep = db.Column(db.String(8), nullable=True)
    logradouro = db.Column(db.String(180), nullable=True)
    numero = db.Column(db.String(20), nullable=True)
    complemento = db.Column(db.String(120), nullable=True)
    bairro = db.Column(db.String(100), nullable=True)
    municipio = db.Column(db.String(100), nullable=True)
    uf = db.Column(db.String(2), nullable=True)
    codigo_municipio_ibge = db.Column(db.String(7), nullable=True)

    prefeitura = db.relationship("Prefeitura", lazy="joined")


class EdicaoReserva(db.Model):
    
    __tablename__ = "edicao_reservas"
    tipo = db.Column(db.String(20), primary_key=True)
    objeto_id = db.Column(db.Integer, primary_key=True)
    usuario_id = db.Column(db.Integer, db.ForeignKey("usuarios.id", ondelete="SET NULL"))
    usuario_nome = db.Column(db.String(100))
    token_hash = db.Column(db.String(64))
    expira_em = db.Column(db.DateTime, index=True)
    iniciado_em = db.Column(db.DateTime)
    geracao = db.Column(db.Integer, nullable=False, default=0, server_default="0")


class ArquivoOperacao(db.Model):
    """Durable compensation journal; never stores credentials or file bytes."""
    __tablename__ = 'arquivo_operacoes'
    id = db.Column(db.String(36), primary_key=True)
    backend = db.Column(db.String(12), nullable=False)
    destino = db.Column(db.Text, nullable=False)
    identidade = db.Column(db.String(255), nullable=False)
    lock_key = db.Column(db.BigInteger, nullable=False)
    aliases = db.Column(db.JSON, nullable=False)
    acao = db.Column(db.String(10), nullable=False)
    estado = db.Column(db.String(16), nullable=False)
    criado_em = db.Column(db.DateTime, nullable=False)
    proxima_tentativa = db.Column(db.DateTime, nullable=False)
    tentativas = db.Column(db.Integer, nullable=False)
    ultimo_erro = db.Column(db.String(100))
    concluido_em = db.Column(db.DateTime)
    __table_args__ = (db.Index('ix_arquivo_operacoes_pendentes', 'estado', 'proxima_tentativa'),)


class ConsultaSalva(db.Model):
    __tablename__ = 'consultas_salvas'
    id = db.Column(db.Integer, primary_key=True)
    usuario_id = db.Column(db.Integer, db.ForeignKey('usuarios.id', ondelete='CASCADE'), nullable=False, index=True)
    prefeitura_id = db.Column(db.Integer, db.ForeignKey('prefeituras.id'), index=True)
    nome = db.Column(db.String(100), nullable=False)
    definicao = db.Column(db.JSON, nullable=False)
    versao = db.Column(db.Integer, nullable=False, default=1)
    atualizado_em = db.Column(db.DateTime, nullable=False, default=datetime.now, onupdate=datetime.now)
    __mapper_args__ = {'version_id_col': versao}


class PrefeituraContatoPublico(db.Model):
    __tablename__ = 'prefeitura_contatos_publicos'
    prefeitura_id = db.Column(db.Integer, db.ForeignKey('prefeituras.id'), primary_key=True)
    publicado = db.Column(db.Boolean, nullable=False, default=False)
    telefone = db.Column(db.String(20), nullable=False, default='')
    whatsapp = db.Column(db.String(20), nullable=False, default='')
    instagram = db.Column(db.String(30), nullable=False, default='')
    email = db.Column(db.String(254), nullable=False, default='')
    horario = db.Column(db.String(300), nullable=False, default='')
    servicos = db.Column(db.Text, nullable=False, default='')
    versao = db.Column(db.Integer, nullable=False, default=1)
    atualizado_por_id = db.Column(db.Integer, db.ForeignKey('usuarios.id'), nullable=False)
    atualizado_em = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None), onupdate=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    __mapper_args__ = {'version_id_col': versao}


class PrefeituraContatoHistorico(db.Model):
    __tablename__ = 'prefeitura_contatos_historico'
    id = db.Column(db.Integer, primary_key=True)
    prefeitura_id = db.Column(db.Integer, db.ForeignKey('prefeituras.id'), nullable=False, index=True)
    usuario_id = db.Column(db.Integer, db.ForeignKey('usuarios.id'), nullable=False)
    antes = db.Column(db.JSON, nullable=False)
    depois = db.Column(db.JSON, nullable=False)
    criado_em = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))


class PrefeituraEmailConfig(db.Model):
    __tablename__ = 'prefeitura_email_config'
    prefeitura_id = db.Column(db.Integer, db.ForeignKey('prefeituras.id'), primary_key=True)
    destinatario = db.Column(db.String(254), nullable=False)
    versao = db.Column(db.Integer, nullable=False, default=1)
    atualizado_por_id = db.Column(db.Integer, db.ForeignKey('usuarios.id'), nullable=False)
    atualizado_em = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None), onupdate=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    __mapper_args__ = {'version_id_col': versao}


class ConsultaEmailEnvio(db.Model):
    __tablename__ = 'consulta_email_envios'
    id = db.Column(db.String(36), primary_key=True)
    prefeitura_id = db.Column(db.Integer, db.ForeignKey('prefeituras.id'), nullable=False, index=True)
    usuario_id = db.Column(db.Integer, db.ForeignKey('usuarios.id'), nullable=False)
    destinatario = db.Column(db.String(254), nullable=False)
    estado = db.Column(db.String(20), nullable=False)
    criado_em = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    atualizado_em = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None), onupdate=lambda: datetime.now(timezone.utc).replace(tzinfo=None))



from app.modules.vigilancia.field_models import (  
    CampoLote, CampoImovel, CampoLevantamento, CampoInspecao, CampoLoteInspecao, CampoOsReferencia,
)
from app.modules.vigilancia.sinan_models import SinanJob, SinanCase  
from app.modules.vigilancia.planning_models import (  
    CampoQuarteirao, CampoPlano, CampoPlanoEstrato, CampoPlanoQuarteirao, CampoPlanoVisita,
)

from app.modules.vigilancia.risk_models import RiscoAnalise  
from app.modules.vigilancia.migracao_models import Migracao  
from app.modules.acoes_publicas.models import AcaoPublica, AcaoPublicaMidia, AcaoPublicaEvento  


class ConfiguracaoSmtp(db.Model):
    """Servidor de envio configurado pelo sistema (linha única). Senha cifrada com a SECRET_KEY."""
    __tablename__ = "configuracao_smtp"
    id = db.Column(db.Integer, primary_key=True, default=1)
    host = db.Column(db.String(200), nullable=False)
    porta = db.Column(db.Integer, nullable=False, default=587)
    seguranca = db.Column(db.String(10), nullable=False, default="starttls")  # starttls | ssl
    remetente = db.Column(db.String(254), nullable=False)
    usuario = db.Column(db.String(254))
    senha_cifrada = db.Column(db.Text)
    ativo = db.Column(db.Boolean, nullable=False, default=True)
    atualizado_por_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"))
    atualizado_em = db.Column(db.DateTime, nullable=False, default=datetime.now, onupdate=datetime.now)


class PreventivaPlano(db.Model):
    __tablename__ = "preventiva_planos"
    id = db.Column(db.Integer, primary_key=True)
    equipamento_id = db.Column(db.Integer, db.ForeignKey("equipamentos.id", ondelete="RESTRICT"), nullable=False, unique=True)
    prefeitura_id = db.Column(db.Integer, db.ForeignKey("prefeituras.id"), nullable=False)
    intervalo_dias = db.Column(db.Integer, nullable=False)
    ultima_realizada_em = db.Column(db.Date)
    versao = db.Column(db.Integer, nullable=False, default=1)
    atualizado_em = db.Column(db.DateTime, nullable=False)
    equipamento = db.relationship("Equipamentos", foreign_keys=[equipamento_id])
    __table_args__ = (db.CheckConstraint("intervalo_dias IN (60, 90)", name="ck_preventiva_intervalo"),)


class PreventivaRegistro(db.Model):
    __tablename__ = "preventiva_registros"
    id = db.Column(db.Integer, primary_key=True)
    plano_id = db.Column(db.Integer, db.ForeignKey("preventiva_planos.id", ondelete="RESTRICT"), nullable=False, index=True)
    usuario_id = db.Column(db.Integer, db.ForeignKey("usuarios.id", ondelete="SET NULL"))
    usuario_nome = db.Column(db.String(200), nullable=False)
    criado_em = db.Column(db.DateTime, nullable=False)
    tipo = db.Column(db.String(20), nullable=False)
    realizada_em = db.Column(db.Date)
    descricao = db.Column(db.Text, nullable=False)
    dados = db.Column(db.JSON, nullable=False)
    manutencao_id = db.Column(db.Integer, db.ForeignKey("manutencoes_equipamentos.id", ondelete="RESTRICT"))


# Registra as tabelas da central no metadata compartilhado com o Alembic.
from app.modules.suporte_interno.models import (
    ChamadoInterno as ChamadoInterno,
    ChamadoInternoEvento as ChamadoInternoEvento,
    ChamadoInternoImagem as ChamadoInternoImagem,
    TarefaEquipe as TarefaEquipe,
)
