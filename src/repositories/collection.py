import asyncio
import hashlib
import json
import unicodedata
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from datetime import UTC, date, datetime, timedelta
from threading import Lock
from typing import cast
from uuid import uuid4
from zoneinfo import ZoneInfo

from cryptography.fernet import Fernet, InvalidToken
from pydantic import ValidationError
from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import Connection

from src.core.errors import AppError
from src.db.database import Database
from src.models.tables import (
    analyses,
    collection_settings,
    company_work_leases,
    conversas,
    conversation_summary_jobs,
    mensagens,
)
from src.models.tables import (
    conversation_decisions as decisions,
)
from src.schemas.classification import Decision
from src.schemas.collection import (
    AiThreshold,
    CollectedPage,
    CollectedRow,
    CollectionSettings,
    ConversationDetail,
    MessagePage,
    MessageView,
)

BRASILIA = ZoneInfo("America/Sao_Paulo")


def search_name(value: object) -> str:
    text = unicodedata.normalize("NFD", str(value or "").casefold())
    return " ".join("".join(char for char in text if not unicodedata.combining(char)).split())


def search_phone(value: object) -> str:
    return "".join(char for char in str(value or "") if char.isascii() and char.isdigit())


def conversation_date(context: dict[str, object], collected_at: datetime) -> date:
    ended = context.get("encerrada_em")
    value = collected_at
    if isinstance(ended, str):
        try:
            value = datetime.fromisoformat(ended)
        except ValueError:
            value = collected_at
    return (value if value.tzinfo else value.replace(tzinfo=UTC)).astimezone(BRASILIA).date()


class CollectionRepository:
    def __init__(self, database: Database, cipher: Fernet) -> None:
        self.database = database
        self.cipher = cipher
        self._locks: dict[int, Lock] = {}
        self._locks_guard = Lock()

    @contextmanager
    def collecting(self, company_id: int) -> Iterator[None]:
        with self._locks_guard:
            lock = self._locks.setdefault(company_id, Lock())
        if not lock.acquire(blocking=False):
            raise AppError("Há uma coleta ou análise em andamento. Aguarde e tente novamente.", 409)
        owner = str(uuid4())
        acquired = False
        try:
            if self.database.is_postgres:
                with self.database.connection() as db:
                    now = db.execute(select(func.now())).scalar_one()
                    lease = pg_insert(company_work_leases).values(
                        company_id=company_id, owner=owner, expires_at=now + timedelta(minutes=5)
                    )
                    acquired = (
                        db.execute(
                            lease.on_conflict_do_update(
                                index_elements=[company_work_leases.c.company_id],
                                set_={"owner": owner, "expires_at": lease.excluded.expires_at},
                                where=company_work_leases.c.expires_at <= now,
                            ).returning(company_work_leases.c.company_id)
                        ).scalar_one_or_none()
                        is not None
                    )
                if not acquired:
                    raise AppError("Esta empresa já tem uma coleta ou análise em andamento.", 409)
            yield
        finally:
            try:
                if acquired:
                    with self.database.connection() as db:
                        db.execute(
                            delete(company_work_leases).where(
                                company_work_leases.c.company_id == company_id,
                                company_work_leases.c.owner == owner,
                            )
                        )
            finally:
                lock.release()

    @asynccontextmanager
    async def collecting_async(self, company_id: int) -> AsyncIterator[None]:
        lease = self.collecting(company_id)
        acquire = asyncio.create_task(asyncio.to_thread(lease.__enter__))
        try:
            await asyncio.shield(acquire)
        except asyncio.CancelledError:
            try:
                await acquire
            except AppError:
                raise asyncio.CancelledError from None
            else:
                await asyncio.to_thread(lease.__exit__, None, None, None)
            raise
        try:
            yield
        finally:
            await asyncio.to_thread(lease.__exit__, None, None, None)

    def context(self, raw: str | None) -> dict[str, object]:
        if raw is None:
            return {}
        try:
            value: object = json.loads(self.cipher.decrypt(raw.encode()))
            if not isinstance(value, dict):
                raise TypeError
            return cast(dict[str, object], value)
        except (InvalidToken, ValueError, TypeError):
            raise AppError(
                "Não foi possível ler a conversa. Verifique ENCRYPTION_KEY.", 409
            ) from None

    def settings(self, company_id: int) -> CollectionSettings:
        with self.database.connection() as db:
            limit = db.execute(
                select(collection_settings.c.message_limit).where(
                    collection_settings.c.company_id == company_id
                )
            ).scalar_one_or_none()
        return CollectionSettings(message_limit=int(limit) if limit is not None else 10)

    def configure(self, company_id: int, value: CollectionSettings) -> CollectionSettings:
        with self.collecting(company_id), self.database.connection() as db:
            exists = db.execute(
                select(collection_settings.c.company_id).where(
                    collection_settings.c.company_id == company_id
                )
            ).first()
            if exists:
                db.execute(
                    update(collection_settings)
                    .where(collection_settings.c.company_id == company_id)
                    .values(message_limit=value.message_limit)
                )
            else:
                db.execute(
                    insert(collection_settings).values(
                        company_id=company_id, message_limit=value.message_limit
                    )
                )
        return value

    def ai_threshold(self, company_id: int) -> AiThreshold:
        with self.database.connection() as db:
            minimum = db.execute(
                select(collection_settings.c.minimum_messages_for_ai).where(
                    collection_settings.c.company_id == company_id
                )
            ).scalar_one_or_none()
        return AiThreshold(minimum_messages_for_ai=int(minimum) if minimum is not None else 0)

    def configure_ai_threshold(self, company_id: int, value: AiThreshold) -> AiThreshold:
        with self.collecting(company_id), self.database.connection() as db:
            exists = db.execute(
                select(collection_settings.c.company_id).where(
                    collection_settings.c.company_id == company_id
                )
            ).first()
            if exists:
                db.execute(
                    update(collection_settings)
                    .where(collection_settings.c.company_id == company_id)
                    .values(minimum_messages_for_ai=value.minimum_messages_for_ai)
                )
            else:
                db.execute(
                    insert(collection_settings).values(
                        company_id=company_id,
                        minimum_messages_for_ai=value.minimum_messages_for_ai,
                    )
                )
        return value

    def save(
        self,
        company_id: int,
        reference: str,
        context: dict[str, object],
        items: list[tuple[str, str, str, datetime]],
    ) -> None:
        from src.services.auth import LOCAL_SOURCE_ID

        items = [
            (
                ref,
                direction,
                content,
                created.replace(tzinfo=UTC) if created.tzinfo is None else created.astimezone(UTC),
            )
            for ref, direction, content, created in items
        ]
        context = dict(context)
        history_complete = context.pop("history_complete", False) is True
        digest = hashlib.sha256(
            json.dumps(
                {
                    "context": context,
                    "messages": [
                        (ref, direction, content, created.isoformat())
                        for ref, direction, content, created in items
                    ],
                },
                sort_keys=True,
                ensure_ascii=False,
            ).encode()
        ).hexdigest()
        context["amostra_hash"] = digest
        context["history_complete"] = history_complete
        with self.database.connection() as db:
            previous = (
                db.execute(
                    select(conversas)
                    .where(
                        conversas.c.empresa_id == company_id,
                        conversas.c.referencia_externa == reference,
                    )
                    .with_for_update()
                )
                .mappings()
                .first()
            )
            previous_context = self.context(previous["contexto_criptografado"]) if previous else {}
            changed = previous_context.get("amostra_hash") != digest
            values: dict[str, object] = {
                "criado_em": datetime.now(UTC),
            }
            if changed or previous_context.get("history_complete") is not history_complete:
                values["contexto_criptografado"] = self.cipher.encrypt(
                    json.dumps(context, ensure_ascii=False).encode()
                ).decode()
            if changed:
                values["status"] = "aguardando_ia" if items else "sem_mensagens"
                values["tabulation_error"] = 0
            if previous is None:
                conversation_id = int(
                    db.execute(
                        insert(conversas)
                        .values(empresa_id=company_id, referencia_externa=reference, **values)
                        .returning(conversas.c.id)
                    ).scalar_one()
                )
            else:
                conversation_id = int(previous["id"])
                db.execute(
                    update(conversas).where(conversas.c.id == conversation_id).values(**values)
                )
            if not changed:
                return
            if previous is not None:
                db.execute(delete(decisions).where(decisions.c.conversation_id == conversation_id))
                db.execute(
                    update(conversation_summary_jobs)
                    .where(conversation_summary_jobs.c.conversation_id == conversation_id)
                    .values(state="cancelled", owner=None)
                )
                db.execute(
                    delete(analyses).where(
                        analyses.c.source_id == LOCAL_SOURCE_ID,
                        analyses.c.empresa_id == company_id,
                        analyses.c.conversa_id == reference,
                    )
                )
            db.execute(delete(mensagens).where(mensagens.c.conversa_id == conversation_id))
            if items:
                db.execute(
                    insert(mensagens),
                    [
                        {
                            "conversa_id": conversation_id,
                            "referencia_externa": ref,
                            "direcao": direction,
                            "conteudo_criptografado": self.cipher.encrypt(
                                content.encode()
                            ).decode(),
                            "criado_em": created,
                        }
                        for ref, direction, content, created in items
                    ],
                )

    def detail(self, company_id: int, conversation_id: int) -> ConversationDetail:
        with self.database.connection() as db:
            row = (
                db.execute(
                    select(conversas).where(
                        conversas.c.id == conversation_id, conversas.c.empresa_id == company_id
                    )
                )
                .mappings()
                .first()
            )
        if row is None:
            raise AppError("Conversa não encontrada nesta empresa.", 404)
        context = self.context(row["contexto_criptografado"])
        return ConversationDetail(
            id=row["id"],
            reference=row["referencia_externa"],
            status=row["status"],
            nome=self.optional_text(context.get("nome")),
            telefone=self.optional_text(context.get("telefone")),
            operador=self.optional_text(context.get("operador")),
            sample=str(context.get("amostra_hash", "")),
            history_complete=context.get("history_complete") is True,
        )

    @staticmethod
    def optional_text(value: object) -> str | None:
        return value if isinstance(value, str) and value else None

    def messages(self, company_id: int, conversation_id: int, page: int, size: int) -> MessagePage:
        self.detail(company_id, conversation_id)
        with self.database.connection() as db:
            condition = mensagens.c.conversa_id == conversation_id
            total = int(
                db.execute(
                    select(func.count()).select_from(mensagens).where(condition)
                ).scalar_one()
            )
            rows = (
                db.execute(
                    select(mensagens)
                    .where(condition)
                    .order_by(mensagens.c.criado_em, mensagens.c.id)
                    .offset((page - 1) * size)
                    .limit(size)
                )
                .mappings()
                .all()
            )
        try:
            items = [
                MessageView(
                    id=row["id"],
                    direction=row["direcao"],
                    text=self.cipher.decrypt(row["conteudo_criptografado"].encode()).decode(),
                    created_at=row["criado_em"],
                )
                for row in rows
            ]
        except InvalidToken:
            raise AppError(
                "Não foi possível ler as mensagens. Verifique ENCRYPTION_KEY.", 409
            ) from None
        return MessagePage(
            items=items, total=total, page=page, size=size, has_next=page * size < total
        )

    def filtered_page(
        self,
        db: Connection,
        company_id: int,
        offset: int,
        size: int,
        name: str,
        phone: str,
        start: date | None,
        end: date | None,
    ) -> tuple[list[int], int]:
        order = (conversas.c.criado_em.desc(), conversas.c.id.desc())
        query = (
            select(conversas.c.id, conversas.c.criado_em, conversas.c.contexto_criptografado)
            .where(conversas.c.empresa_id == company_id)
            .order_by(*order)
        )
        ids: list[int] = []
        total = 0
        with db.execute(query.execution_options(yield_per=250)) as result:
            for row in result:
                context = self.context(row.contexto_criptografado)
                if name and name not in search_name(context.get("nome")):
                    continue
                if phone and phone not in search_phone(context.get("telefone")):
                    continue
                if start is not None or end is not None:
                    day = conversation_date(context, row.criado_em)
                    if (start is not None and day < start) or (end is not None and day > end):
                        continue
                if total >= offset and len(ids) < size:
                    ids.append(row.id)
                total += 1
        return ids, total

    def list(
        self,
        company_id: int,
        page: int,
        size: int,
        *,
        name: str = "",
        phone: str = "",
        start: date | None = None,
        end: date | None = None,
    ) -> CollectedPage:
        name, phone = search_name(name), search_phone(phone)
        offset = (page - 1) * size
        with self.database.connection() as db:
            condition = conversas.c.empresa_id == company_id
            order = (conversas.c.criado_em.desc(), conversas.c.id.desc())
            if name or phone or start is not None or end is not None:
                ids, total = self.filtered_page(
                    db, company_id, offset, size, name, phone, start, end
                )
                condition = condition & conversas.c.id.in_(ids)
                offset = 0
            else:
                total = int(
                    db.execute(
                        select(func.count()).select_from(conversas).where(condition)
                    ).scalar_one()
                )
            count = (
                select(func.count())
                .select_from(mensagens)
                .where(mensagens.c.conversa_id == conversas.c.id)
                .correlate(conversas)
                .scalar_subquery()
                .label("messages")
            )
            rows = (
                db.execute(
                    select(conversas, count, decisions.c.decision_encrypted)
                    .outerjoin(decisions, decisions.c.conversation_id == conversas.c.id)
                    .where(condition)
                    .order_by(*order)
                    .offset(offset)
                    .limit(size)
                )
                .mappings()
                .all()
            )
        items: list[CollectedRow] = []
        for row in rows:
            context = self.context(row["contexto_criptografado"])
            classification = None
            if row["decision_encrypted"]:
                try:
                    classification = Decision.model_validate_json(
                        self.cipher.decrypt(row["decision_encrypted"].encode())
                    ).classification
                except (InvalidToken, ValidationError):
                    raise AppError(
                        "Não foi possível ler a classificação. Verifique ENCRYPTION_KEY.", 409
                    ) from None
            items.append(
                CollectedRow(
                    id=row["id"],
                    status=row["status"],
                    messages=row["messages"] or 0,
                    collected_at=row["criado_em"],
                    nome=self.optional_text(context.get("nome")),
                    telefone=self.optional_text(context.get("telefone")),
                    operador=self.optional_text(context.get("operador")),
                    classification=classification,
                )
            )
        return CollectedPage(
            items=items, total=total, page=page, size=size, has_next=page * size < total
        )
