import asyncio
from uuid import uuid4

import structlog

from src.core.errors import AppError
from src.repositories.classification import ClassificationRepository
from src.services.conversation_summary import ConversationSummary

logger = structlog.get_logger()


class SummaryWorker:
    def __init__(self, repository: ClassificationRepository, summary: ConversationSummary) -> None:
        self.summary = summary
        self.repository = repository
        self.queue = self.repository.summary_queue

    async def run_once(self) -> bool:
        job = await asyncio.to_thread(self.queue.claim)
        if job is None:
            return False
        request_id = str(uuid4())
        try:
            async with asyncio.timeout(60):
                decision = await asyncio.to_thread(
                    self.repository.decision, job.company_id, job.conversation_id
                )
                encrypted = None
                has_summary = False
                if decision is not None:
                    summarized = await self.summary.summarize(
                        job.company_id,
                        job.conversation_id,
                        decision,
                        request_id,
                    )
                    if summarized != decision:
                        has_summary = bool(summarized.summary)
                        encrypted = self.repository.cipher.encrypt(
                            summarized.model_dump_json().encode()
                        ).decode()
                await asyncio.to_thread(self.queue.finish, job, encrypted, has_summary=has_summary)
        except Exception as exc:  # noqa: BLE001 - worker records and retries job failures
            status = exc.status if isinstance(exc, AppError) else None
            logger.warning(
                "conversation_summary_failed",
                company_id=job.company_id,
                conversation_id=job.conversation_id,
                request_id=request_id,
                attempt=job.attempts,
                status=status,
                error_type=type(exc).__name__,
            )
            await asyncio.to_thread(
                self.queue.finish,
                job,
                retry=status not in (404, 409, 422),
                failed=True,
            )
        return True

    async def serve(self) -> None:
        while True:
            try:
                if not await self.run_once():
                    await asyncio.sleep(5)
            except Exception as exc:  # noqa: BLE001 - keep polling after database failures
                logger.warning("conversation_summary_worker_error", error_type=type(exc).__name__)
                await asyncio.sleep(5)
