import asyncio
from datetime import UTC, datetime
from typing import cast
from uuid import uuid4

import structlog

from src.ai.classifier import ConversationClassifier
from src.core.errors import AppError
from src.repositories.auto_schedule import ScheduleRepository
from src.services.flw_collection import BRASILIA, FlwCollection

logger = structlog.get_logger()


class AutoSchedule:
    def __init__(
        self,
        repository: ScheduleRepository,
        collection: FlwCollection,
        classifier: ConversationClassifier,
    ) -> None:
        self.repository = repository
        self.collection = collection
        self.classifier = classifier

    async def tick(self, now: datetime | None = None) -> None:
        local_now = (now or datetime.now(BRASILIA)).astimezone(BRASILIA)
        companies = await asyncio.to_thread(self.repository.due, local_now)
        ready: asyncio.Queue[int] = asyncio.Queue()
        for company_id in companies:
            ready.put_nowait(company_id)

        async def drain() -> None:
            while not ready.empty():
                company_id = ready.get_nowait()
                if await self.run_batch(company_id, local_now):
                    ready.put_nowait(company_id)

        await asyncio.gather(*(drain() for _ in range(min(2, len(companies)))))

    async def run(self, company_id: int, local_now: datetime) -> None:
        while await self.run_batch(company_id, local_now):
            pass

    async def run_batch(self, company_id: int, local_now: datetime) -> bool:
        day = local_now.date()
        claimed = await asyncio.to_thread(self.repository.claim, company_id, day, datetime.now(UTC))
        if claimed is None:
            return False
        phase = str(claimed["phase"])
        page = cast(int, claimed["collection_page"])
        last_id = cast(int, claimed["last_conversation_id"])
        collected = cast(int, claimed["collected"])
        processed = cast(int, claimed["processed"])
        failed = cast(int, claimed["failed"])
        request_id = str(uuid4())
        try:
            if phase == "collect":
                result = await self.collection.collect(company_id, page, day, request_id)
                collected += result.collected
                failed += result.failed
                page += 1
                if result.has_next and page > 10000:
                    raise AppError("A coleta excedeu o limite de páginas do dia.", 409)
                await asyncio.to_thread(
                    self.repository.checkpoint,
                    company_id,
                    day,
                    datetime.now(UTC),
                    phase="collect" if result.has_next else "process",
                    collection_page=page,
                    collected=collected,
                    failed=failed,
                    status="pending",
                    lease_until=None,
                )
                return True
            batch_size = 5
            pending = await asyncio.to_thread(
                self.repository.pending_ids, company_id, day, last_id, batch_size + 1
            )
            deadline = asyncio.get_running_loop().time() + 30
            for index, conversation_id in enumerate(pending[:batch_size]):
                if index and asyncio.get_running_loop().time() >= deadline:
                    break
                try:
                    await self.classifier.process(company_id, conversation_id, False, request_id)
                    processed += 1
                except AppError as exc:
                    logger.warning(
                        "auto_classification_failed",
                        company_id=company_id,
                        conversation_id=conversation_id,
                        status=exc.status,
                        request_id=request_id,
                    )
                    if exc.status not in (404, 422):
                        raise
                    failed += 1
                last_id = conversation_id
            more = bool(pending and last_id != pending[-1])
            if more:
                await asyncio.to_thread(
                    self.repository.checkpoint,
                    company_id,
                    day,
                    datetime.now(UTC),
                    last_conversation_id=last_id,
                    processed=processed,
                    failed=failed,
                    status="pending",
                    lease_until=None,
                )
                return True
            await asyncio.to_thread(
                self.repository.finish,
                company_id,
                day,
                datetime.now(UTC),
                failed,
                last_conversation_id=last_id,
                processed=processed,
            )
            logger.info(
                "auto_classification_finished",
                company_id=company_id,
                collected=collected,
                processed=processed,
                failed=failed,
                request_id=request_id,
            )
        except Exception as exc:  # noqa: BLE001 - worker boundary must persist unexpected failures
            error = (
                exc.message
                if isinstance(exc, AppError)
                else "A execução automática foi interrompida. Confira a integração e tente novamente."
            )
            await asyncio.to_thread(
                self.repository.fail,
                company_id,
                day,
                datetime.now(UTC),
                error,
                last_conversation_id=last_id,
                processed=processed,
                failed=failed,
            )
            logger.error(
                "auto_classification_interrupted",
                company_id=company_id,
                error_type=type(exc).__name__,
                request_id=request_id,
            )

        return False

    async def serve(self) -> None:
        while True:
            try:
                await self.tick()
            except Exception as exc:  # noqa: BLE001 - keep scheduling other companies
                logger.error("auto_schedule_tick_failed", error_type=type(exc).__name__)
            await asyncio.sleep(30)
