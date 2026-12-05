from datetime import date
from typing import Annotated, cast

from fastapi import APIRouter, Depends, Path, Query, Request

from src.api.routers.auth import require_admin, require_user
from src.api.routers.configuration import require_local_company
from src.core.errors import AppError
from src.repositories.auto_schedule import ScheduleRepository
from src.repositories.collection import CollectionRepository
from src.repositories.collection_metrics import collection_metrics
from src.repositories.native import NativeRepository
from src.schemas.auth import User
from src.schemas.auto_schedule import AutomationInput, AutomationView, ScheduleInput, ScheduleView
from src.schemas.collection import (
    AiThreshold,
    CollectedPage,
    CollectionInput,
    CollectionMetrics,
    CollectionResult,
    CollectionSettings,
)
from src.services.flw_collection import FlwCollection

router = APIRouter(prefix="/api/companies/{company_id}/collection")
CompanyId = Annotated[int, Path(ge=1, le=2147483647)]
Admin = Annotated[User, Depends(require_admin)]
Reader = Annotated[User, Depends(require_user)]


def repository(request: Request, company_id: int) -> CollectionRepository:
    cast(NativeRepository, request.app.state.native_repository).company(company_id)
    return cast(CollectionRepository, request.app.state.collection_repository)


@router.get("/automation", response_model=AutomationView)
def automation(request: Request, company_id: CompanyId, user: Admin) -> AutomationView:
    repository(request, company_id)
    return cast(ScheduleRepository, request.app.state.schedule_repository).get_automation(
        company_id
    )


@router.put("/automation", response_model=AutomationView)
def configure_automation(
    request: Request, company_id: CompanyId, user: Admin, value: AutomationInput
) -> AutomationView:
    repository(request, company_id)
    return cast(ScheduleRepository, request.app.state.schedule_repository).configure_automation(
        company_id, value
    )


@router.get("/schedule", response_model=ScheduleView)
def schedule(request: Request, company_id: CompanyId, user: Admin) -> ScheduleView:
    repository(request, company_id)
    return cast(ScheduleRepository, request.app.state.schedule_repository).get(company_id)


@router.put("/schedule", response_model=ScheduleView)
def configure_schedule(
    request: Request, company_id: CompanyId, user: Admin, value: ScheduleInput
) -> ScheduleView:
    repository(request, company_id)
    return cast(ScheduleRepository, request.app.state.schedule_repository).configure(
        company_id, value
    )


@router.get("/settings", response_model=CollectionSettings)
def settings(request: Request, company_id: CompanyId, user: Admin) -> CollectionSettings:
    return repository(request, company_id).settings(company_id)


@router.put("/settings", response_model=CollectionSettings)
def configure(
    request: Request, company_id: CompanyId, user: Admin, value: CollectionSettings
) -> CollectionSettings:
    return repository(request, company_id).configure(company_id, value)


@router.get("/ai-threshold", response_model=AiThreshold)
def ai_threshold(request: Request, company_id: CompanyId, user: Admin) -> AiThreshold:
    return repository(request, company_id).ai_threshold(company_id)


@router.put("/ai-threshold", response_model=AiThreshold)
def configure_ai_threshold(
    request: Request, company_id: CompanyId, user: Admin, value: AiThreshold
) -> AiThreshold:
    return repository(request, company_id).configure_ai_threshold(company_id, value)


@router.post("/today", response_model=CollectionResult)
async def collect(
    request: Request, company_id: CompanyId, user: Admin, value: CollectionInput
) -> CollectionResult:
    return await cast(FlwCollection, request.app.state.collection_service).collect(
        company_id, value.page, value.day, request.state.request_id, manual=True
    )


@router.get("/conversations", response_model=CollectedPage)
def conversations(
    request: Request,
    company_id: CompanyId,
    user: Reader,
    page: Annotated[int, Query(ge=1, le=10000)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 20,
    name: Annotated[str, Query(max_length=120)] = "",
    phone: Annotated[str, Query(max_length=30, pattern=r"^[0-9+() .|-]*$")] = "",
    start: Annotated[date | None, Query()] = None,
    end: Annotated[date | None, Query()] = None,
) -> CollectedPage:
    require_local_company(request, user, company_id)
    if start is not None and end is not None and start > end:
        raise AppError("A data inicial deve ser anterior ou igual à data final.", 422)
    return repository(request, company_id).list(
        company_id, page, size, name=name, phone=phone, start=start, end=end
    )


@router.get("/metrics", response_model=CollectionMetrics)
def metrics(request: Request, company_id: CompanyId, user: Reader) -> CollectionMetrics:
    require_local_company(request, user, company_id)
    return collection_metrics(repository(request, company_id), company_id)
