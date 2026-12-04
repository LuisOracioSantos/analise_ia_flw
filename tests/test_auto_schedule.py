from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select, update

from src.core.errors import AppError
from src.models.tables import auto_runs
from src.schemas.collection import CollectionResult
from src.services.flw_collection import BRASILIA


def test_schedule_is_per_company_and_admin_only(client, headers):
    path = "/api/companies/1/collection/schedule"
    assert client.get(path).status_code == 401
    initial = client.get(path, headers=headers).json()
    assert initial["enabled"] is False
    assert initial["days"] == []
    value = {"enabled": True, "days": [0, 2, 4], "time": "18:30"}
    response = client.put(path, headers=headers, json=value)
    assert response.status_code == 200
    assert response.json()["days"] == [0, 2, 4]
    assert client.get(path, headers=headers).json()["time"] == "18:30"
    for bad in (
        {"enabled": True, "days": [], "time": "18:30"},
        {"enabled": True, "days": [7], "time": "18:30"},
        {"enabled": True, "days": [0, 0], "time": "18:30"},
        {"enabled": True, "days": [0], "time": "25:00"},
    ):
        assert client.put(path, headers=headers, json=bad).status_code == 422
    assert (
        client.get("/api/companies/2/collection/schedule", headers=headers).json()["enabled"]
        is False
    )


def test_automation_saves_threshold_and_schedule_together(client, headers):
    path = "/api/companies/1/collection/automation"
    assert client.get(path).status_code == 401
    value = {
        "minimum_messages_for_ai": 10,
        "enabled": True,
        "days": [0, 2],
        "time": "18:30",
    }
    saved = client.put(path, headers=headers, json=value)
    assert saved.status_code == 200
    assert {key: saved.json()[key] for key in value} == value
    assert saved.json()["message_limit"] == 10
    assert client.put(path, headers=headers, json={**value, "message_limit": 15}).status_code == 200
    assert client.get("/api/companies/1/collection/settings", headers=headers).json() == {
        "message_limit": 15
    }
    assert client.put(path, headers=headers, json=value).json()["message_limit"] == 15
    assert client.get(path, headers=headers).json()["minimum_messages_for_ai"] == 10
    assert client.get("/api/companies/1/collection/ai-threshold", headers=headers).json() == {
        "minimum_messages_for_ai": 10
    }
    assert client.get("/api/companies/1/collection/schedule", headers=headers).json()["days"] == [
        0,
        2,
    ]
    invalid = {**value, "minimum_messages_for_ai": 11, "days": [7]}
    assert client.put(path, headers=headers, json=invalid).status_code == 422
    assert client.get(path, headers=headers).json()["minimum_messages_for_ai"] == 10


@pytest.mark.asyncio
async def test_due_run_collects_once_and_records_result(client, headers, monkeypatch):
    from src.services.auto_schedule import AutoSchedule

    now = datetime(2026, 11, 2, 18, 31, tzinfo=BRASILIA)
    schedule = client.app.state.auto_schedule
    repo = client.app.state.schedule_repository
    repo.configure(1, {"enabled": True, "days": [0], "time": "18:30"})
    calls: list[int] = []

    async def collect(company_id, page, day, request_id):
        calls.append(page)
        return CollectionResult(
            day=now.date(),
            page=page,
            has_next=False,
            examined=0,
            collected=0,
            skipped=0,
            failed=0,
            messages=0,
            message_limit=10,
        )

    monkeypatch.setattr(schedule.collection, "collect", collect)
    assert isinstance(schedule, AutoSchedule)
    await schedule.tick(now)
    await schedule.tick(now)
    assert calls == [1]
    assert repo.due(now) == []
    status = client.get("/api/companies/1/collection/schedule", headers=headers).json()
    assert status["last_status"] == "completed"
    assert status["last_run_date"] == "2026-11-02"


@pytest.mark.asyncio
async def test_scheduled_run_processes_newly_collected_conversation(client, monkeypatch):
    now = datetime.now(BRASILIA)
    schedule = client.app.state.auto_schedule
    collection_repo = client.app.state.collection_repository
    processed: list[int] = []

    async def collect(company_id, page, day, request_id):
        collection_repo.save(company_id, str(uuid4()), {}, [])
        return CollectionResult(
            day=day,
            page=page,
            has_next=False,
            examined=1,
            collected=1,
            skipped=0,
            failed=0,
            messages=0,
            message_limit=10,
        )

    async def classify(company_id, conversation_id, reprocess, request_id):
        processed.append(conversation_id)

    monkeypatch.setattr(schedule.collection, "collect", collect)
    monkeypatch.setattr(schedule.classifier, "process", classify)
    await schedule.run(1, now)
    assert len(processed) == 1
    result = schedule.repository.get(1)
    assert result.last_status == "completed"
    assert result.last_collected == 1
    assert result.last_processed == 1


@pytest.mark.asyncio
async def test_scheduled_run_resumes_failed_collection_page(client, monkeypatch):
    now = datetime.now(BRASILIA)
    schedule = client.app.state.auto_schedule
    pages: list[int] = []

    async def collect(company_id, page, day, request_id):
        pages.append(page)
        if page == 2 and pages.count(2) == 1:
            raise AppError("A FLW está temporariamente indisponível.", 503)
        return CollectionResult(
            day=day,
            page=page,
            has_next=page == 1,
            examined=0,
            collected=0,
            skipped=0,
            failed=0,
            messages=0,
            message_limit=10,
        )

    monkeypatch.setattr(schedule.collection, "collect", collect)
    await schedule.run(1, now)
    assert schedule.repository.get(1).last_status == "failed"
    with schedule.repository.database.connection() as db:
        db.execute(
            update(auto_runs).values(next_attempt_at=datetime.now(UTC) - timedelta(minutes=1))
        )
    await schedule.run(1, now)
    assert pages == [1, 2, 2]
    assert schedule.repository.get(1).last_status == "completed"


@pytest.mark.asyncio
async def test_scheduler_yields_batches_to_other_companies(client, monkeypatch):
    from collections import Counter

    now = datetime(2026, 11, 2, 18, 31, tzinfo=BRASILIA)
    schedule = client.app.state.auto_schedule
    repo = schedule.repository
    companies = [1]
    for suffix in ("b", "c"):
        company = client.app.state.native_repository.create_company(
            "Empresa " + suffix, "lotes-" + suffix
        )
        companies.append(company["id"])
    for company_id in companies:
        repo.configure(company_id, {"enabled": True, "days": [0], "time": "18:30"})
    order = []
    dispatched = []
    run_batch = schedule.run_batch

    async def observe_batch(company_id, current):
        dispatched.append(company_id)
        return await run_batch(company_id, current)

    monkeypatch.setattr(schedule, "run_batch", observe_batch)

    async def collect(company_id, page, day, request_id):
        order.append(("collect", company_id))
        return CollectionResult(
            day=day,
            page=page,
            has_next=page < 4,
            examined=0,
            collected=0,
            skipped=0,
            failed=0,
            messages=0,
            message_limit=10,
        )

    def pending(_company_id, _day, after_id, limit):
        return list(range(after_id + 1, min(after_id + limit + 1, 19)))

    async def classify(company_id, _conversation_id, _reprocess, _request_id):
        order.append(("process", company_id))

    monkeypatch.setattr(schedule.collection, "collect", collect)
    monkeypatch.setattr(repo, "pending_ids", pending)
    monkeypatch.setattr(schedule.classifier, "process", classify)
    await schedule.tick(now)
    collection_order = [company_id for stage, company_id in order if stage == "collect"]
    assert set(dispatched[:3]) == set(companies)
    assert Counter(dispatched) == dict.fromkeys(companies, 8)
    assert Counter(collection_order) == dict.fromkeys(companies, 4)
    processing_order = [company_id for stage, company_id in order if stage == "process"]
    assert Counter(processing_order) == dict.fromkeys(companies, 18)
    for company_id in companies:
        assert repo.get(company_id).last_status == "completed"
    with repo.database.connection() as db:
        attempts = db.execute(select(auto_runs.c.attempts)).scalars().all()
        assert attempts == [1, 1, 1]
