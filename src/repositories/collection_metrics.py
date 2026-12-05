from cryptography.fernet import InvalidToken
from pydantic import ValidationError
from sqlalchemy import func, select, update

from src.core.errors import AppError
from src.models.tables import conversas, mensagens
from src.models.tables import conversation_decisions as decisions
from src.models.tables import conversation_summary_jobs as jobs
from src.repositories.classification import missing_criteria_count
from src.repositories.collection import CollectionRepository
from src.schemas.classification import Decision
from src.schemas.collection import CollectionMetrics


def backfill_decisions(repository: CollectionRepository, company_id: int) -> None:
    """Index decisions encrypted before the metrics columns were deployed."""
    last_id = 0
    while True:
        with repository.database.connection() as db:
            rows = db.execute(
                select(decisions.c.conversation_id, decisions.c.decision_encrypted)
                .join(conversas, conversas.c.id == decisions.c.conversation_id)
                .where(
                    conversas.c.empresa_id == company_id,
                    decisions.c.tabulation_mode.is_(None),
                    decisions.c.conversation_id > last_id,
                )
                .order_by(decisions.c.conversation_id)
                .limit(250)
            ).all()
            for row in rows:
                try:
                    decision = Decision.model_validate_json(
                        repository.cipher.decrypt(row.decision_encrypted.encode())
                    )
                except (InvalidToken, ValidationError):
                    raise AppError(
                        "Não foi possível ler os resultados antigos. Confira ENCRYPTION_KEY.", 409
                    ) from None
                db.execute(
                    update(decisions)
                    .where(
                        decisions.c.conversation_id == row.conversation_id,
                        decisions.c.tabulation_mode.is_(None),
                        decisions.c.decision_encrypted == row.decision_encrypted,
                    )
                    .values(
                        tabulation_mode=decision.effective_tabulation_mode(),
                        has_summary=int(bool(decision.summary)),
                    )
                )
        if len(rows) < 250:
            return
        last_id = int(rows[-1].conversation_id)


def collection_metrics(repository: CollectionRepository, company_id: int) -> CollectionMetrics:
    backfill_decisions(repository, company_id)
    company = conversas.c.empresa_id == company_id
    decision_counts = (
        select(
            func.count().filter(decisions.c.tabulation_mode == "ai").label("ai_tabulations"),
            func.count()
            .filter(decisions.c.tabulation_mode == "default")
            .label("default_tabulations"),
            func.count().filter(decisions.c.has_summary == 1).label("summaries"),
        )
        .select_from(conversas.join(decisions, decisions.c.conversation_id == conversas.c.id))
        .where(company)
        .subquery()
    )
    query = select(
        *decision_counts.c,
        missing_criteria_count(company_id)
        .scalar_subquery()
        .label("missing_classification_criteria"),
        select(func.count())
        .select_from(conversas.join(mensagens, mensagens.c.conversa_id == conversas.c.id))
        .where(company)
        .scalar_subquery()
        .label("messages"),
        select(func.count())
        .select_from(conversas)
        .where(company, conversas.c.tabulation_error == 1)
        .scalar_subquery()
        .label("tabulation_errors"),
        select(func.count())
        .select_from(jobs)
        .where(jobs.c.company_id == company_id, jobs.c.state == "failed")
        .scalar_subquery()
        .label("summary_errors"),
    )
    with repository.database.connection() as db:
        return CollectionMetrics.model_validate(dict(db.execute(query).mappings().one()))
