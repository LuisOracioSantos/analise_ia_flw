from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    UniqueConstraint,
    func,
)

metadata = MetaData()
migrations = Table(
    "schema_migrations",
    metadata,
    Column("version", Integer, primary_key=True),
    Column("aplicada_em", DateTime(timezone=True), nullable=False, server_default=func.now()),
)
empresas = Table(
    "empresas",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("nome", Text, nullable=False),
    Column("slug", Text, nullable=False, unique=True),
    Column("ativo", Integer, nullable=False, server_default="1"),
    Column("flw_company_id", Text, unique=True),
    Column("flw_token", Text),
    Column("crm_id", Integer, ForeignKey("crms.id", use_alter=True, name="fk_empresa_crm")),
    Column("flw_auto_conclusao_ativa", Integer, nullable=False, server_default="0"),
    Column("flw_auto_conclusao_minutos", Integer),
    Column("flw_auto_conclusao_categoria", Text, server_default="OTHER"),
    Column("flw_auto_conclusao_descricao", Text),
    Column("flw_auto_conclusao_dias", Text, nullable=False, server_default="[]"),
    Column("flw_auto_conclusao_inicio", Text),
    Column("flw_auto_conclusao_fim", Text),
    CheckConstraint("ativo IN (0,1)", name="ck_empresa_ativo"),
)
usuarios = Table(
    "usuarios",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("nome", Text, nullable=False),
    Column("usuario", Text, nullable=False, unique=True),
    Column("senha_hash", Text, nullable=False),
    Column("perfil", Text, nullable=False),
    Column("empresa_id", Integer, ForeignKey("empresas.id")),
    Column("ativo", Integer, nullable=False, server_default="1"),
    CheckConstraint("perfil IN ('admin','gestor','operador')", name="ck_usuario_perfil"),
    CheckConstraint("ativo IN (0,1)", name="ck_usuario_ativo"),
)
crms = Table(
    "crms",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("empresa_id", Integer, ForeignKey("empresas.id"), nullable=False),
    Column("tipo", Text, nullable=False),
    Column("configuracao_json", Text, nullable=False, server_default="{}"),
    Column("segredos_json", Text, nullable=False, server_default="{}"),
)
tabulacoes = Table(
    "tabulacoes_mapeamento",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("empresa_id", Integer, ForeignKey("empresas.id"), nullable=False),
    Column("tabulacao_flw", Text, nullable=False),
    Column("descricao", Text),
    Column("codigo_ocorrencia_vcom", Text),
    Column("codigo_ocorrencia_cobmais", Text),
    Column("codigos_crm_json", Text, nullable=False, server_default="{}"),
    UniqueConstraint("empresa_id", "tabulacao_flw"),
)
campos = Table(
    "camposintegracao",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("empresa_id", Integer, ForeignKey("empresas.id"), nullable=False),
    Column("campo_destino", Text, nullable=False),
    Column("flw_key", Text, nullable=False),
    Column("flw_nome", Text),
    Column("ativo", Integer, nullable=False, server_default="1"),
    UniqueConstraint("empresa_id", "campo_destino"),
)
providers = Table(
    "ai_providers",
    metadata,
    Column("provider", Text, primary_key=True),
    Column("model", Text, nullable=False),
    Column("encrypted_key", Text),
    Column("enabled", Integer, nullable=False),
    Column("timeout_seconds", Integer, nullable=False),
)
company_providers = Table(
    "company_ai_providers",
    metadata,
    Column("company_id", Integer, ForeignKey("empresas.id", ondelete="CASCADE"), primary_key=True),
    Column("provider", Text, primary_key=True),
    Column("model", Text, nullable=False),
    Column("encrypted_key", Text),
    Column("enabled", Integer, nullable=False),
    Column("timeout_seconds", Integer, nullable=False),
)
sessions = Table(
    "auth_sessions",
    metadata,
    Column("token_hash", Text, primary_key=True),
    Column("user_id", Integer, nullable=False),
    Column("expires_at", Float, nullable=False),
    Column("source_id", Text, nullable=False),
)
analyses = Table(
    "analises_conversas",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("source_id", Text, nullable=False),
    Column("empresa_id", Integer, nullable=False),
    Column("conversa_id", Text, nullable=False),
    Column("dados_criptografados", Text, nullable=False),
    Column("atualizado_em", DateTime(timezone=True), nullable=False, server_default=func.now()),
    UniqueConstraint("source_id", "empresa_id", "conversa_id"),
)
conversas = Table(
    "conversas",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("empresa_id", Integer, ForeignKey("empresas.id"), nullable=False),
    Column("referencia_externa", Text, nullable=False),
    Column("contexto_criptografado", Text),
    Column("status", Text, nullable=False, server_default="pendente"),
    Column("tabulation_error", Integer, nullable=False, server_default="0"),
    Column("criado_em", DateTime(timezone=True), nullable=False, server_default=func.now()),
    UniqueConstraint("empresa_id", "referencia_externa"),
)
mensagens = Table(
    "mensagens",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("conversa_id", Integer, ForeignKey("conversas.id"), nullable=False),
    Column("referencia_externa", Text, nullable=False),
    Column("direcao", Text, nullable=False),
    Column("conteudo_criptografado", Text, nullable=False),
    Column("criado_em", DateTime(timezone=True), nullable=False, server_default=func.now()),
    UniqueConstraint("conversa_id", "referencia_externa"),
)
Index("ix_empresas_nome", empresas.c.nome, empresas.c.id)
Index("ix_usuarios_empresa", usuarios.c.empresa_id)
Index("ix_crms_empresa", crms.c.empresa_id)
Index("ix_campos_empresa", campos.c.empresa_id, campos.c.id)
Index("ix_tabulacoes_empresa", tabulacoes.c.empresa_id, tabulacoes.c.id)
Index("ix_sessoes_validade", sessions.c.expires_at)
Index(
    "ix_analises_origem",
    analyses.c.source_id,
    analyses.c.atualizado_em.desc(),
    analyses.c.id.desc(),
)
Index(
    "ix_analises_empresa",
    analyses.c.source_id,
    analyses.c.empresa_id,
    analyses.c.atualizado_em.desc(),
    analyses.c.id.desc(),
)
Index("ix_conversas_empresa", conversas.c.empresa_id, conversas.c.criado_em)
Index("ix_mensagens_conversa", mensagens.c.conversa_id, mensagens.c.criado_em)

legacy_imports = Table(
    "legacy_imports",
    metadata,
    Column("fingerprint", Text, primary_key=True),
    Column("importado_em", DateTime(timezone=True), nullable=False, server_default=func.now()),
)

integrator_companies = Table(
    "integrator_companies",
    metadata,
    Column("source_key", Text, primary_key=True),
    Column("external_id", Integer, primary_key=True),
    Column("company_id", Integer, ForeignKey("empresas.id", ondelete="CASCADE"), nullable=False),
    Column("snapshot_encrypted", Text, nullable=False),
    Column("imported_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    UniqueConstraint("source_key", "company_id"),
)
integrator_crms = Table(
    "integrator_crms",
    metadata,
    Column("source_key", Text, primary_key=True),
    Column("external_id", Integer, primary_key=True),
    Column("crm_id", Integer, ForeignKey("crms.id", ondelete="CASCADE"), nullable=False),
)
integrator_imports = Table(
    "integrator_imports",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("source_key", Text, nullable=False),
    Column("actor_id", Integer, nullable=False),
    Column("summary_json", Text, nullable=False),
    Column("completed_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)
Index("ix_integrator_companies_company", integrator_companies.c.company_id)
Index(
    "ix_integrator_imports_source",
    integrator_imports.c.source_key,
    integrator_imports.c.completed_at.desc(),
)

collection_settings = Table(
    "flw_collection_settings",
    metadata,
    Column("company_id", Integer, ForeignKey("empresas.id"), primary_key=True),
    Column("message_limit", Integer, nullable=False, server_default="10"),
    Column("minimum_messages_for_ai", Integer, nullable=False, server_default="0"),
    CheckConstraint("message_limit BETWEEN 1 AND 100", name="ck_collection_limit"),
)

auto_schedules = Table(
    "company_auto_schedules",
    metadata,
    Column("company_id", Integer, ForeignKey("empresas.id", ondelete="CASCADE"), primary_key=True),
    Column("enabled", Integer, nullable=False, server_default="0"),
    Column("days_json", Text, nullable=False, server_default="[]"),
    Column("run_time", Text, nullable=False, server_default="18:00"),
    CheckConstraint("enabled IN (0,1)", name="ck_auto_schedule_enabled"),
)
auto_runs = Table(
    "company_auto_runs",
    metadata,
    Column("company_id", Integer, ForeignKey("empresas.id", ondelete="CASCADE"), primary_key=True),
    Column("run_date", Text, primary_key=True),
    Column("status", Text, nullable=False),
    Column("phase", Text, nullable=False, server_default="collect"),
    Column("collection_page", Integer, nullable=False, server_default="1"),
    Column("last_conversation_id", Integer, nullable=False, server_default="0"),
    Column("collected", Integer, nullable=False, server_default="0"),
    Column("processed", Integer, nullable=False, server_default="0"),
    Column("failed", Integer, nullable=False, server_default="0"),
    Column("attempts", Integer, nullable=False, server_default="0"),
    Column("lease_until", DateTime(timezone=True)),
    Column("next_attempt_at", DateTime(timezone=True)),
    Column("last_error", Text),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)
Index("ix_auto_runs_recent", auto_runs.c.company_id, auto_runs.c.run_date.desc())

company_ai_settings = Table(
    "company_ai_settings",
    metadata,
    Column("company_id", Integer, ForeignKey("empresas.id"), primary_key=True),
    Column("provider", Text, nullable=False),
    Column("instructions_encrypted", Text, nullable=False),
)
conversation_classifications = Table(
    "conversation_classifications",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("company_id", Integer, ForeignKey("empresas.id"), nullable=False),
    Column("name", Text, nullable=False),
    Column("description", Text, nullable=False, server_default=""),
    Column("active", Integer, nullable=False, server_default="1"),
    Column("is_default", Integer, nullable=False, server_default="0"),
    UniqueConstraint("company_id", "name"),
    CheckConstraint("active IN (0,1)", name="ck_classification_active"),
)
conversation_decisions = Table(
    "conversation_decisions",
    metadata,
    Column("conversation_id", Integer, ForeignKey("conversas.id"), primary_key=True),
    Column("classification_id", Integer, ForeignKey("conversation_classifications.id")),
    Column("decision_encrypted", Text, nullable=False),
    Column("tabulation_mode", String(12)),
    Column("has_summary", Integer, nullable=False, server_default="0"),
)
Index(
    "ix_classifications_company",
    conversation_classifications.c.company_id,
    conversation_classifications.c.id,
)

company_ai_context = Table(
    "company_ai_context",
    metadata,
    Column("company_id", Integer, ForeignKey("empresas.id"), primary_key=True),
    Column("content_encrypted", Text, nullable=False),
)


company_ai_summary = Table(
    "company_ai_summary",
    metadata,
    Column("company_id", Integer, ForeignKey("empresas.id"), primary_key=True),
    Column("enabled", Boolean, nullable=False),
    Column("minimum_messages", Integer, nullable=False),
    Column("instructions_encrypted", Text, nullable=False),
)


company_work_leases = Table(
    "company_work_leases",
    metadata,
    Column("company_id", Integer, ForeignKey("empresas.id", ondelete="CASCADE"), primary_key=True),
    Column("owner", String(36), nullable=False),
    Column("expires_at", DateTime(timezone=True), nullable=False),
)

conversation_summary_jobs = Table(
    "conversation_summary_jobs",
    metadata,
    Column(
        "conversation_id", Integer, ForeignKey("conversas.id", ondelete="CASCADE"), primary_key=True
    ),
    Column("company_id", Integer, ForeignKey("empresas.id", ondelete="CASCADE"), nullable=False),
    Column("generation", String(36), nullable=False),
    Column("owner", String(36), nullable=True),
    Column("attempts", Integer, nullable=False),
    Column("state", String(16), nullable=False),
    Column("available_at", DateTime(timezone=True), nullable=False),
)
Index(
    "ix_summary_jobs_available",
    conversation_summary_jobs.c.available_at,
    conversation_summary_jobs.c.conversation_id,
    postgresql_where=conversation_summary_jobs.c.state == "pending",
    sqlite_where=conversation_summary_jobs.c.state == "pending",
)
