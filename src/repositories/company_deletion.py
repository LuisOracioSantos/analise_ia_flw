from sqlalchemy import delete, or_, select, text, tuple_, update

from src.core.errors import AppError
from src.models import tables
from src.repositories.collection import CollectionRepository
from src.services.auth import LOCAL_SOURCE_ID


def delete_company(repository: CollectionRepository, company_id: int) -> None:
    with repository.collecting(company_id), repository.database.connection() as db:
        if repository.database.is_postgres:
            # Serializa com os cadastros pela integração.
            db.execute(text("SELECT pg_advisory_xact_lock(724935620)"))
        companies = tables.empresas
        if (
            db.execute(
                select(companies.c.id).where(companies.c.id == company_id).with_for_update()
            ).scalar_one_or_none()
            is None
        ):
            raise AppError("Empresa não encontrada.", 404)

        users = select(tables.usuarios.c.id).where(tables.usuarios.c.empresa_id == company_id)
        conversations = select(tables.conversas.c.id).where(
            tables.conversas.c.empresa_id == company_id
        )
        crms = select(tables.crms.c.id).where(tables.crms.c.empresa_id == company_id)
        links = tables.integrator_companies
        analyses = tables.analyses
        external_accounts = select(links.c.source_key, links.c.external_id).where(
            links.c.company_id == company_id
        )
        db.execute(
            delete(tables.sessions).where(
                tables.sessions.c.source_id == LOCAL_SOURCE_ID, tables.sessions.c.user_id.in_(users)
            )
        )
        db.execute(
            delete(analyses).where(
                or_(
                    (analyses.c.source_id == LOCAL_SOURCE_ID)
                    & (analyses.c.empresa_id == company_id),
                    tuple_(analyses.c.source_id, analyses.c.empresa_id).in_(external_accounts),
                )
            )
        )
        db.execute(
            delete(tables.conversation_summary_jobs).where(
                tables.conversation_summary_jobs.c.company_id == company_id
            )
        )
        db.execute(
            delete(tables.conversation_decisions).where(
                tables.conversation_decisions.c.conversation_id.in_(conversations)
            )
        )
        db.execute(
            delete(tables.mensagens).where(tables.mensagens.c.conversa_id.in_(conversations))
        )
        db.execute(delete(tables.integrator_crms).where(tables.integrator_crms.c.crm_id.in_(crms)))
        db.execute(update(companies).where(companies.c.id == company_id).values(crm_id=None))
        for table in (
            tables.conversas,
            tables.usuarios,
            tables.crms,
            tables.tabulacoes,
            tables.campos,
        ):
            db.execute(delete(table).where(table.c.empresa_id == company_id))
        for table in (
            tables.collection_settings,
            tables.auto_schedules,
            tables.auto_runs,
            tables.company_ai_settings,
            tables.company_ai_context,
            tables.company_ai_summary,
            tables.company_providers,
            tables.conversation_classifications,
            links,
        ):
            db.execute(delete(table).where(table.c.company_id == company_id))
        db.execute(delete(companies).where(companies.c.id == company_id))
