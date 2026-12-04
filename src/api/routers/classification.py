import asyncio
from typing import Annotated, cast

from fastapi import APIRouter, Depends, Path, Query, Request

from src.ai.classifier import ConversationClassifier
from src.api.routers.auth import require_admin, require_user
from src.api.routers.configuration import require_local_company
from src.core.errors import AppError
from src.repositories.classification import ClassificationRepository
from src.repositories.collection import CollectionRepository
from src.repositories.native import NativeRepository
from src.schemas.auth import User
from src.schemas.classification import (
    AiContent,
    AiInstructions,
    AiSummarySettings,
    ClassificationInput,
    ClassificationPage,
    ClassificationView,
    Decision,
    ProcessInput,
    ProcessResult,
)
from src.schemas.collection import ConversationDetail, MessagePage

router = APIRouter(prefix="/api/companies/{company_id}")
CompanyId = Annotated[int, Path(ge=1, le=2147483647)]
RecordId = Annotated[int, Path(ge=1, le=2147483647)]
Admin = Annotated[User, Depends(require_admin)]
Reader = Annotated[User, Depends(require_user)]


def repository(request: Request, company_id: int) -> ClassificationRepository:
    cast(NativeRepository, request.app.state.native_repository).company(company_id)
    return cast(ClassificationRepository, request.app.state.classification_repository)


@router.get("/classifications", response_model=ClassificationPage)
def labels(
    request: Request,
    company_id: CompanyId,
    user: Reader,
    page: Annotated[int, Query(ge=1, le=10000)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 20,
    active_only: bool = False,
) -> ClassificationPage:
    require_local_company(request, user, company_id)
    return repository(request, company_id).list_labels(company_id, page, size, active_only)


@router.post("/classifications", response_model=ClassificationView, status_code=201)
def create(
    request: Request, company_id: CompanyId, user: Admin, value: ClassificationInput
) -> ClassificationView:
    return repository(request, company_id).save(company_id, value)


@router.put("/classifications/{label_id}", response_model=ClassificationView)
def edit(
    request: Request,
    company_id: CompanyId,
    label_id: RecordId,
    user: Admin,
    value: ClassificationInput,
) -> ClassificationView:
    return repository(request, company_id).save(company_id, value, label_id)


@router.get("/ai-instructions", response_model=AiInstructions)
def instructions(request: Request, company_id: CompanyId, user: Admin) -> AiInstructions:
    return repository(request, company_id).instructions(company_id)


@router.put("/ai-instructions", response_model=AiInstructions)
def configure(
    request: Request, company_id: CompanyId, user: Admin, value: AiInstructions
) -> AiInstructions:
    return repository(request, company_id).configure(company_id, value)


@router.get("/ai-summary", response_model=AiSummarySettings)
def summary_settings(request: Request, company_id: CompanyId, user: Admin) -> AiSummarySettings:
    return repository(request, company_id).summary_settings(company_id)


@router.put("/ai-summary", response_model=AiSummarySettings)
def configure_summary(
    request: Request, company_id: CompanyId, user: Admin, value: AiSummarySettings
) -> AiSummarySettings:
    return repository(request, company_id).configure_summary(company_id, value)


@router.get("/ai-content", response_model=AiContent)
def content(request: Request, company_id: CompanyId, user: Admin) -> AiContent:
    return repository(request, company_id).content(company_id)


@router.put("/ai-content", response_model=AiContent)
def configure_content(
    request: Request, company_id: CompanyId, user: Admin, value: AiContent
) -> AiContent:
    return repository(request, company_id).configure_content(company_id, value)


@router.get("/collection/conversations/{conversation_id}", response_model=ConversationDetail)
def detail(
    request: Request, company_id: CompanyId, conversation_id: RecordId, user: Reader
) -> ConversationDetail:
    require_local_company(request, user, company_id)
    return cast(CollectionRepository, request.app.state.collection_repository).detail(
        company_id, conversation_id
    )


@router.get("/collection/conversations/{conversation_id}/messages", response_model=MessagePage)
def messages(
    request: Request,
    company_id: CompanyId,
    conversation_id: RecordId,
    user: Reader,
    page: Annotated[int, Query(ge=1, le=10000)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> MessagePage:
    require_local_company(request, user, company_id)
    return cast(CollectionRepository, request.app.state.collection_repository).messages(
        company_id, conversation_id, page, size
    )


@router.get("/collection/conversations/{conversation_id}/decision", response_model=Decision | None)
def decision(
    request: Request, company_id: CompanyId, conversation_id: RecordId, user: Reader
) -> Decision | None:
    require_local_company(request, user, company_id)
    repo = repository(request, company_id)
    repo.collection.detail(company_id, conversation_id)
    return repo.decision(company_id, conversation_id)


@router.post("/collection/conversations/{conversation_id}/process", response_model=ProcessResult)
async def process(
    request: Request,
    company_id: CompanyId,
    conversation_id: RecordId,
    user: Admin,
    value: ProcessInput,
) -> ProcessResult:
    native = cast(NativeRepository, request.app.state.native_repository)
    company = await asyncio.to_thread(native.company, company_id)
    collection = cast(CollectionRepository, request.app.state.collection_repository)
    await asyncio.to_thread(collection.detail, company_id, conversation_id)
    if not company["ativo"]:
        raise AppError("Ative a empresa antes de processar as conversas.", 409)
    return await cast(ConversationClassifier, request.app.state.conversation_classifier).process(
        company_id, conversation_id, value.reprocess, request.state.request_id
    )
