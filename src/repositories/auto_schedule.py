import json
from datetime import UTC, date, datetime, timedelta
from typing import cast

from sqlalchemy import and_, case, insert, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.sql import ColumnElement

from src.db.database import Database
from src.models.tables import auto_runs, auto_schedules, collection_settings, conversas, empresas
from src.repositories.collection import CollectionRepository
from src.schemas.auto_schedule import AutomationInput, AutomationView, ScheduleInput, ScheduleView


class ScheduleRepository:
    def __init__(self, database: Database, collection: CollectionRepository) -> None:
        self.database = database
        self.collection = collection

    def get_automation(self, company_id: int) -> AutomationView:
        schedule = self.get(company_id)
        with self.database.connection() as db:
            row = db.execute(
                select(
                    collection_settings.c.minimum_messages_for_ai,
                    collection_settings.c.message_limit,
                ).where(collection_settings.c.company_id == company_id)
            ).first()
        return AutomationView(
            **schedule.model_dump(),
            minimum_messages_for_ai=int(row.minimum_messages_for_ai) if row else 0,
            message_limit=int(row.message_limit) if row else 10,
        )

    def configure_automation(self, company_id: int, value: AutomationInput) -> AutomationView:
        with self.collection.collecting(company_id), self.database.connection() as db:
            schedule_exists = db.execute(
                select(auto_schedules.c.company_id).where(auto_schedules.c.company_id == company_id)
            ).first()
            schedule_values = {
                "enabled": int(value.enabled),
                "days_json": json.dumps(value.days),
                "run_time": value.time,
            }
            if schedule_exists:
                db.execute(
                    update(auto_schedules)
                    .where(auto_schedules.c.company_id == company_id)
                    .values(**schedule_values)
                )
            else:
                db.execute(insert(auto_schedules).values(company_id=company_id, **schedule_values))
            threshold_exists = db.execute(
                select(collection_settings.c.company_id).where(
                    collection_settings.c.company_id == company_id
                )
            ).first()
            limits = {"minimum_messages_for_ai": value.minimum_messages_for_ai}
            if value.message_limit is not None:
                limits["message_limit"] = value.message_limit
            if threshold_exists:
                db.execute(
                    update(collection_settings)
                    .where(collection_settings.c.company_id == company_id)
                    .values(**limits)
                )
            else:
                db.execute(insert(collection_settings).values(company_id=company_id, **limits))
        return self.get_automation(company_id)

    def get(self, company_id: int) -> ScheduleView:
        with self.database.connection() as db:
            schedule = (
                db.execute(select(auto_schedules).where(auto_schedules.c.company_id == company_id))
                .mappings()
                .first()
            )
            run = (
                db.execute(
                    select(auto_runs)
                    .where(auto_runs.c.company_id == company_id)
                    .order_by(auto_runs.c.run_date.desc())
                    .limit(1)
                )
                .mappings()
                .first()
            )
        return ScheduleView(
            enabled=bool(schedule["enabled"]) if schedule else False,
            days=json.loads(schedule["days_json"]) if schedule else [],
            time=schedule["run_time"] if schedule else "18:00",
            last_run_date=date.fromisoformat(run["run_date"]) if run else None,
            last_status=run["status"] if run else None,
            last_collected=int(run["collected"]) if run else 0,
            last_processed=int(run["processed"]) if run else 0,
            last_failed=int(run["failed"]) if run else 0,
            last_error=run["last_error"] if run else None,
        )

    def configure(self, company_id: int, value: ScheduleInput | dict[str, object]) -> ScheduleView:
        schedule = ScheduleInput.model_validate(value)
        with self.database.connection() as db:
            row = db.execute(
                select(auto_schedules.c.company_id).where(auto_schedules.c.company_id == company_id)
            ).first()
            values = {
                "enabled": int(schedule.enabled),
                "days_json": json.dumps(schedule.days),
                "run_time": schedule.time,
            }
            if row:
                db.execute(
                    update(auto_schedules)
                    .where(auto_schedules.c.company_id == company_id)
                    .values(**values)
                )
            else:
                db.execute(insert(auto_schedules).values(company_id=company_id, **values))
        return self.get(company_id)

    def due(self, now: datetime) -> list[int]:
        current = now.astimezone(UTC)
        with self.database.connection() as db:
            rows = (
                db.execute(
                    select(
                        auto_schedules.c.company_id,
                        auto_schedules.c.days_json,
                        auto_schedules.c.run_time,
                    )
                    .join(empresas, empresas.c.id == auto_schedules.c.company_id)
                    .outerjoin(
                        auto_runs,
                        and_(
                            auto_runs.c.company_id == auto_schedules.c.company_id,
                            auto_runs.c.run_date == now.date().isoformat(),
                        ),
                    )
                    .where(
                        auto_schedules.c.enabled == 1,
                        empresas.c.ativo == 1,
                        or_(
                            auto_runs.c.company_id.is_(None),
                            self.claimable(current),
                        ),
                    )
                )
                .mappings()
                .all()
            )
        clock = now.strftime("%H:%M")
        return [
            int(row["company_id"])
            for row in rows
            if now.weekday() in json.loads(row["days_json"]) and clock >= row["run_time"]
        ]

    @staticmethod
    def claimable(now: datetime) -> ColumnElement[bool]:
        return or_(
            auto_runs.c.status == "pending",
            and_(
                auto_runs.c.attempts < 3,
                or_(
                    and_(auto_runs.c.status == "failed", auto_runs.c.next_attempt_at <= now),
                    and_(auto_runs.c.status == "running", auto_runs.c.lease_until <= now),
                ),
            ),
        )

    def claim(self, company_id: int, run_date: date, now: datetime) -> dict[str, object] | None:
        dialect_insert = pg_insert if self.database.is_postgres else sqlite_insert
        day = run_date.isoformat()
        with self.database.connection() as db:
            db.execute(
                dialect_insert(auto_runs)
                .values(company_id=company_id, run_date=day, status="pending")
                .on_conflict_do_nothing(index_elements=["company_id", "run_date"])
            )
            row = (
                db.execute(
                    update(auto_runs)
                    .where(
                        auto_runs.c.company_id == company_id,
                        auto_runs.c.run_date == day,
                        self.claimable(now),
                    )
                    .values(
                        status="running",
                        attempts=case(
                            (
                                and_(auto_runs.c.status == "pending", auto_runs.c.attempts > 0),
                                auto_runs.c.attempts,
                            ),
                            else_=auto_runs.c.attempts + 1,
                        ),
                        lease_until=now + timedelta(minutes=5),
                        last_error=None,
                        updated_at=now,
                    )
                    .returning(auto_runs)
                )
                .mappings()
                .first()
            )
        return cast(dict[str, object], dict(row)) if row else None

    def checkpoint(self, company_id: int, run_date: date, now: datetime, **values: object) -> None:
        data = {"lease_until": now + timedelta(minutes=5), "updated_at": now, **values}
        with self.database.connection() as db:
            db.execute(
                update(auto_runs)
                .where(
                    auto_runs.c.company_id == company_id,
                    auto_runs.c.run_date == run_date.isoformat(),
                    auto_runs.c.status == "running",
                )
                .values(**data)
            )

    def finish(
        self, company_id: int, run_date: date, now: datetime, failed: int, **progress: object
    ) -> None:
        self.checkpoint(
            company_id,
            run_date,
            now,
            status="completed_with_errors" if failed else "completed",
            lease_until=None,
            failed=failed,
            **progress,
        )

    def fail(
        self, company_id: int, run_date: date, now: datetime, error: str, **progress: object
    ) -> None:
        self.checkpoint(
            company_id,
            run_date,
            now,
            status="failed",
            lease_until=None,
            next_attempt_at=now + timedelta(minutes=5),
            last_error=error[:300],
            **progress,
        )

    def pending_ids(self, company_id: int, day: date, after_id: int, limit: int) -> list[int]:
        from src.services.flw_collection import BRASILIA

        start = datetime.combine(day, datetime.min.time(), BRASILIA).astimezone(UTC)
        end = datetime.combine(day + timedelta(days=1), datetime.min.time(), BRASILIA).astimezone(
            UTC
        )
        with self.database.connection() as db:
            rows = (
                db.execute(
                    select(conversas.c.id)
                    .where(
                        conversas.c.empresa_id == company_id,
                        conversas.c.id > after_id,
                        conversas.c.criado_em >= start,
                        conversas.c.criado_em < end,
                        conversas.c.status.in_(["aguardando_ia", "sem_mensagens"]),
                    )
                    .order_by(conversas.c.id)
                    .limit(limit)
                )
                .scalars()
                .all()
            )
        return [int(row) for row in rows]
