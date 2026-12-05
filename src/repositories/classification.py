from __future__ import annotations

from cryptography.fernet import InvalidToken
from pydantic import ValidationError
from sqlalchemy import Select, func, insert, select, update

from src.core.errors import AppError
from src.models.tables import (
    analyses,
    company_ai_context,
    company_ai_settings,
    company_ai_summary,
    conversas,
)
from src.models.tables import (
    conversation_classifications as labels,
)
from src.models.tables import (
    conversation_decisions as decisions,
)
from src.repositories.collection import CollectionRepository
from src.repositories.summary_queue import SummaryQueue
from src.schemas.analyses import AnalysisResult
from src.schemas.classification import (
    AiContent,
    AiInstructions,
    AiSummarySettings,
    ClassificationInput,
    ClassificationPage,
    ClassificationView,
    Decision,
)
from src.services.auth import LOCAL_SOURCE_ID

CRITERIA_REQUIRED = (
    "Preencha a descrição e os critérios de todas as classificações da empresa "
    "antes de iniciar a tabulação."
)


def missing_criteria_count(company_id: int) -> Select[tuple[int]]:
    description = labels.c.description
    return (
        select(func.count())
        .select_from(labels)
        .where(
            labels.c.company_id == company_id,
            func.trim(
                func.replace(func.replace(func.replace(description, "\t", ""), "\n", ""), "\r", "")
            )
            == "",
        )
    )


class ClassificationRepository:
    def __init__(self, collection: CollectionRepository) -> None:
        self.collection = collection
        self.summary_queue = SummaryQueue(collection.database)
        self.database = collection.database
        self.cipher = collection.cipher

    def instructions(self, company_id: int) -> AiInstructions:
        with self.database.connection() as db:
            row = (
                db.execute(
                    select(company_ai_settings, company_ai_context.c.content_encrypted)
                    .outerjoin(
                        company_ai_context,
                        company_ai_context.c.company_id == company_ai_settings.c.company_id,
                    )
                    .where(company_ai_settings.c.company_id == company_id)
                )
                .mappings()
                .first()
            )
        if row is None:
            return AiInstructions()
        try:
            return AiInstructions(
                provider=row["provider"],
                instructions=self.cipher.decrypt(row["instructions_encrypted"].encode()).decode(),
                content=self.cipher.decrypt(row["content_encrypted"].encode()).decode()
                if row["content_encrypted"]
                else "",
            )
        except (InvalidToken, ValidationError):
            raise AppError(
                "Não foi possível ler as instruções. Verifique ENCRYPTION_KEY.", 409
            ) from None

    def configure(self, company_id: int, value: AiInstructions) -> AiInstructions:
        with self.collection.collecting(company_id), self.database.connection() as db:
            exists = db.execute(
                select(company_ai_settings.c.company_id).where(
                    company_ai_settings.c.company_id == company_id
                )
            ).first()
            data = {
                "provider": value.provider,
                "instructions_encrypted": self.cipher.encrypt(value.instructions.encode()).decode(),
            }
            if exists:
                db.execute(
                    update(company_ai_settings)
                    .where(company_ai_settings.c.company_id == company_id)
                    .values(**data)
                )
            else:
                db.execute(insert(company_ai_settings).values(company_id=company_id, **data))
            if "content" in value.model_fields_set:
                context = self.cipher.encrypt(value.content.encode()).decode()
                existing_context = db.execute(
                    select(company_ai_context.c.company_id).where(
                        company_ai_context.c.company_id == company_id
                    )
                ).first()
                if existing_context:
                    db.execute(
                        update(company_ai_context)
                        .where(company_ai_context.c.company_id == company_id)
                        .values(content_encrypted=context)
                    )
                else:
                    db.execute(
                        insert(company_ai_context).values(
                            company_id=company_id, content_encrypted=context
                        )
                    )
        return self.instructions(company_id)

    def summary_settings(self, company_id: int) -> AiSummarySettings:
        with self.database.connection() as db:
            row = (
                db.execute(
                    select(company_ai_summary).where(company_ai_summary.c.company_id == company_id)
                )
                .mappings()
                .first()
            )
        if row is None:
            return AiSummarySettings()
        try:
            return AiSummarySettings(
                enabled=row["enabled"],
                minimum_messages=row["minimum_messages"],
                instructions=self.cipher.decrypt(row["instructions_encrypted"].encode()).decode(),
            )
        except (InvalidToken, ValidationError):
            raise AppError(
                "Não foi possível ler as instruções do resumo. Verifique ENCRYPTION_KEY.", 409
            ) from None

    def configure_summary(self, company_id: int, value: AiSummarySettings) -> AiSummarySettings:
        with self.collection.collecting(company_id), self.database.connection() as db:
            condition = company_ai_summary.c.company_id == company_id
            data = {
                "enabled": value.enabled,
                "minimum_messages": value.minimum_messages,
                "instructions_encrypted": self.cipher.encrypt(value.instructions.encode()).decode(),
            }
            existing = db.execute(select(company_ai_summary.c.company_id).where(condition)).first()
            if existing:
                db.execute(update(company_ai_summary).where(condition).values(**data))
            else:
                db.execute(insert(company_ai_summary).values(company_id=company_id, **data))
        return value

    def content(self, company_id: int) -> AiContent:
        return AiContent(content=self.instructions(company_id).content)

    def configure_content(self, company_id: int, value: AiContent) -> AiContent:
        with self.collection.collecting(company_id), self.database.connection() as db:
            settings_exist = db.execute(
                select(company_ai_settings.c.company_id).where(
                    company_ai_settings.c.company_id == company_id
                )
            ).first()
            if not settings_exist:
                db.execute(
                    insert(company_ai_settings).values(
                        company_id=company_id,
                        provider="openai",
                        instructions_encrypted=self.cipher.encrypt(b"").decode(),
                    )
                )
            context = self.cipher.encrypt(value.content.encode()).decode()
            context_exists = db.execute(
                select(company_ai_context.c.company_id).where(
                    company_ai_context.c.company_id == company_id
                )
            ).first()
            if context_exists:
                db.execute(
                    update(company_ai_context)
                    .where(company_ai_context.c.company_id == company_id)
                    .values(content_encrypted=context)
                )
            else:
                db.execute(
                    insert(company_ai_context).values(
                        company_id=company_id, content_encrypted=context
                    )
                )
        return self.content(company_id)

    def list_labels(
        self, company_id: int, page: int, size: int, active_only: bool = False
    ) -> ClassificationPage:
        with self.database.connection() as db:
            condition = labels.c.company_id == company_id
            if active_only:
                condition = condition & (labels.c.active == 1)
            total = int(
                db.execute(select(func.count()).select_from(labels).where(condition)).scalar_one()
            )
            rows = (
                db.execute(
                    select(labels)
                    .where(condition)
                    .order_by(labels.c.id)
                    .offset((page - 1) * size)
                    .limit(size)
                )
                .mappings()
                .all()
            )
        return ClassificationPage(
            items=[
                ClassificationView(
                    id=row["id"],
                    name=row["name"],
                    description=row["description"],
                    active=bool(row["active"]),
                    is_default=bool(row["is_default"]),
                )
                for row in rows
            ],
            total=total,
            page=page,
            size=size,
            has_next=page * size < total,
        )

    def require_criteria(self, company_id: int) -> None:
        with self.database.connection() as db:
            if db.execute(missing_criteria_count(company_id)).scalar_one():
                raise AppError(CRITERIA_REQUIRED, 409)

    def active(self, company_id: int) -> list[ClassificationView]:
        with self.database.connection() as db:
            rows = (
                db.execute(
                    select(labels)
                    .where(labels.c.company_id == company_id, labels.c.active == 1)
                    .order_by(labels.c.id)
                    .limit(101)
                )
                .mappings()
                .all()
            )
        if len(rows) > 100:
            raise AppError(
                "Mantenha até 100 classificações ativas por empresa para processar.", 409
            )
        return [
            ClassificationView(
                id=row["id"],
                name=row["name"],
                description=row["description"],
                active=True,
                is_default=bool(row["is_default"]),
            )
            for row in rows
        ]

    def save(
        self, company_id: int, value: ClassificationInput, label_id: int | None = None
    ) -> ClassificationView:
        if value.is_default and not value.active:
            raise AppError("Ative a classificação para defini-la como padrão.", 422)
        with self.collection.collecting(company_id), self.database.connection() as db:
            if (
                label_id is not None
                and db.execute(
                    select(labels.c.id).where(
                        labels.c.id == label_id, labels.c.company_id == company_id
                    )
                ).first()
                is None
            ):
                raise AppError("Classificação não encontrada nesta empresa.", 404)
            collision = db.execute(
                select(labels.c.id).where(
                    labels.c.company_id == company_id,
                    func.lower(labels.c.name) == value.name.lower(),
                    labels.c.id != (label_id or 0),
                )
            ).first()
            if collision:
                raise AppError("Esta empresa já tem uma classificação com esse nome.", 409)
            data = {
                "name": value.name,
                "description": value.description,
                "active": int(value.active),
                "is_default": int(value.is_default),
            }
            if value.is_default:
                db.execute(
                    update(labels)
                    .where(labels.c.company_id == company_id, labels.c.is_default == 1)
                    .values(is_default=0)
                )
            if label_id is None:
                label_id = int(
                    db.execute(
                        insert(labels).values(company_id=company_id, **data).returning(labels.c.id)
                    ).scalar_one()
                )
            else:
                db.execute(
                    update(labels)
                    .where(labels.c.id == label_id, labels.c.company_id == company_id)
                    .values(**data)
                )
        return ClassificationView(id=label_id, **value.model_dump())

    def decision(self, company_id: int, conversation_id: int) -> Decision | None:
        with self.database.connection() as db:
            raw = db.execute(
                select(decisions.c.decision_encrypted)
                .join(conversas, conversas.c.id == decisions.c.conversation_id)
                .where(conversas.c.empresa_id == company_id, conversas.c.id == conversation_id)
            ).scalar_one_or_none()
        if raw is None:
            return None
        try:
            return Decision.model_validate_json(self.cipher.decrypt(raw.encode()))
        except (InvalidToken, ValidationError):
            raise AppError(
                "Não foi possível ler a decisão de IA. Verifique ENCRYPTION_KEY.", 409
            ) from None

    def mark_tabulation_error(self, company_id: int, conversation_id: int, failed: bool) -> None:
        with self.database.connection() as db:
            db.execute(
                update(conversas)
                .where(
                    conversas.c.empresa_id == company_id,
                    conversas.c.id == conversation_id,
                    conversas.c.tabulation_error != int(failed),
                )
                .values(tabulation_error=int(failed))
            )

    def finish(
        self,
        company_id: int,
        conversation_id: int,
        sample: str,
        decision: Decision,
        result: AnalysisResult,
    ) -> None:
        with self.database.connection() as db:
            raw = db.execute(
                select(conversas.c.contexto_criptografado)
                .where(conversas.c.id == conversation_id, conversas.c.empresa_id == company_id)
                .with_for_update()
            ).scalar_one_or_none()
            if raw is None or self.collection.context(raw).get("amostra_hash", "") != sample:
                raise AppError(
                    "As mensagens mudaram durante o processamento. Execute novamente.", 409
                )
            data = {
                "classification_id": decision.classification_id,
                "tabulation_mode": decision.effective_tabulation_mode(),
                "has_summary": int(bool(decision.summary)),
                "decision_encrypted": self.cipher.encrypt(
                    decision.model_dump_json().encode()
                ).decode(),
            }
            exists = db.execute(
                select(decisions.c.conversation_id).where(
                    decisions.c.conversation_id == conversation_id
                )
            ).first()
            if exists:
                db.execute(
                    update(decisions)
                    .where(decisions.c.conversation_id == conversation_id)
                    .values(**data)
                )
            else:
                db.execute(insert(decisions).values(conversation_id=conversation_id, **data))
            db.execute(
                update(conversas)
                .where(conversas.c.id == conversation_id)
                .values(
                    status="classificada" if decision.classification_id else "revisar",
                    tabulation_error=0,
                )
            )
            from sqlalchemy.dialects.postgresql import insert as pg_insert
            from sqlalchemy.dialects.sqlite import insert as sqlite_insert

            statement = (
                pg_insert(analyses) if self.database.is_postgres else sqlite_insert(analyses)
            ).values(
                source_id=LOCAL_SOURCE_ID,
                empresa_id=company_id,
                conversa_id=result.conversa_id,
                dados_criptografados=self.cipher.encrypt(
                    result.model_dump_json().encode()
                ).decode(),
            )
            db.execute(
                statement.on_conflict_do_update(
                    index_elements=["source_id", "empresa_id", "conversa_id"],
                    set_={
                        "dados_criptografados": statement.excluded.dados_criptografados,
                        "atualizado_em": func.now(),
                    },
                )
            )
            enabled = decision.classification_id is not None and bool(
                db.execute(
                    select(company_ai_summary.c.enabled).where(
                        company_ai_summary.c.company_id == company_id
                    )
                ).scalar_one_or_none()
            )
            self.summary_queue.enqueue(db, company_id, conversation_id, enabled)
