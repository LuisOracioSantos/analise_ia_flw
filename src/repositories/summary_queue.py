from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.engine import Connection

from src.db.database import Database
from src.models.tables import conversas, conversation_decisions
from src.models.tables import conversation_summary_jobs as jobs

MAX_ATTEMPTS = 3


@dataclass(frozen=True)
class SummaryJob:
    company_id: int
    conversation_id: int
    generation: str
    owner: str
    attempts: int


class SummaryQueue:
    def __init__(self, database: Database) -> None:
        self.database = database

    def enqueue(self, db: Connection, company_id: int, conversation_id: int, enabled: bool) -> None:
        if not enabled:
            db.execute(
                update(jobs)
                .where(jobs.c.conversation_id == conversation_id)
                .values(state="cancelled", owner=None, generation=str(uuid4()))
            )
            return
        values = {
            "company_id": company_id,
            "generation": str(uuid4()),
            "owner": None,
            "attempts": 0,
            "state": "pending",
            "available_at": datetime.now(UTC),
        }
        insert = pg_insert if self.database.is_postgres else sqlite_insert
        db.execute(
            insert(jobs)
            .values(conversation_id=conversation_id, **values)
            .on_conflict_do_update(index_elements=[jobs.c.conversation_id], set_=values)
        )

    def claim(self) -> SummaryJob | None:
        now = datetime.now(UTC)
        due = (jobs.c.state == "pending") & (jobs.c.available_at <= now)
        with self.database.connection() as db:
            db.execute(
                update(jobs)
                .where(due, jobs.c.attempts >= MAX_ATTEMPTS)
                .values(state="failed", owner=None)
            )
            candidate = (
                select(jobs.c.conversation_id)
                .where(due)
                .order_by(jobs.c.available_at, jobs.c.conversation_id)
                .limit(1)
            )
            if self.database.is_postgres:
                candidate = candidate.with_for_update(skip_locked=True)
            owner = str(uuid4())
            row = (
                db.execute(
                    update(jobs)
                    .where(jobs.c.conversation_id == candidate.scalar_subquery())
                    .values(
                        owner=owner,
                        attempts=jobs.c.attempts + 1,
                        available_at=now + timedelta(seconds=90),
                    )
                    .returning(*jobs.c)
                )
                .mappings()
                .first()
            )
            if row is None:
                return None
            return SummaryJob(
                row["company_id"], row["conversation_id"], row["generation"], owner, row["attempts"]
            )

    def finish(
        self,
        job: SummaryJob,
        encrypted_decision: str | None = None,
        *,
        has_summary: bool = False,
        retry: bool = False,
        failed: bool = False,
    ) -> None:
        with self.database.connection() as db:
            if encrypted_decision is not None:
                # Match the lock order of classification and collection before touching the job.
                db.execute(
                    select(conversas.c.id)
                    .where(
                        conversas.c.id == job.conversation_id,
                        conversas.c.empresa_id == job.company_id,
                    )
                    .with_for_update()
                ).first()
            state = (
                "pending"
                if retry and job.attempts < MAX_ATTEMPTS
                else "failed"
                if failed or retry
                else "done"
            )
            matched = db.execute(
                update(jobs)
                .where(
                    jobs.c.conversation_id == job.conversation_id,
                    jobs.c.generation == job.generation,
                    jobs.c.owner == job.owner,
                )
                .values(
                    state=state,
                    owner=None,
                    available_at=datetime.now(UTC)
                    + timedelta(seconds=15 * 2 ** (job.attempts - 1)),
                )
                .returning(jobs.c.conversation_id)
            ).scalar_one_or_none()
            if matched is not None and encrypted_decision is not None:
                db.execute(
                    update(conversation_decisions)
                    .where(conversation_decisions.c.conversation_id == job.conversation_id)
                    .values(decision_encrypted=encrypted_decision, has_summary=int(has_summary))
                )
