import asyncio
from typing import Annotated, Literal, cast

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import SecretStr
from sqlalchemy import select

from src.ai.providers import ProviderService
from src.api.routers.auth import require_admin, require_local_admin, require_user
from src.core.config import Settings
from src.core.errors import AppError
from src.models.tables import integrator_companies
from src.repositories.collection import CollectionRepository
from src.repositories.company_deletion import delete_company
from src.repositories.hub_companies import hub_company_snapshot, search_hub_companies
from src.repositories.native import NativeRepository
from src.repositories.settings import SettingsRepository
from src.repositories.source import SourceRepository
from src.schemas.auth import User, UserCreate
from src.schemas.company import CompanyCreate
from src.schemas.integrator_import import ImportSummary
from src.schemas.settings import (
    Page,
    Provider,
    ProviderUpdate,
    ProviderView,
    SourceStatus,
    TestResult,
)
from src.services.auth import AuthService, hash_password
from src.services.hub_registration import register_hub_company
from src.services.integrator_import import IntegratorImport


def company_repository(request: Request, user: User) -> NativeRepository:
    return cast(NativeRepository, request.app.state.native_repository)


def local_company_id(request: Request, user: User) -> int | None:
    if user.origem == "local" or user.empresaId is None:
        return user.empresaId
    service = cast(AuthService, request.app.state.auth_service)
    with service.local.database.connection() as db:
        value = db.execute(
            select(integrator_companies.c.company_id).where(
                integrator_companies.c.source_key == service.scope_for("integrador"),
                integrator_companies.c.external_id == user.empresaId,
            )
        ).scalar_one_or_none()
        return int(value) if value is not None else None


def require_local_company(request: Request, user: User, company_id: int) -> None:
    if user.perfil != "admin" and local_company_id(request, user) != company_id:
        raise AppError("Você não tem acesso a esta empresa.", 403)


router = APIRouter(prefix="/api", dependencies=[Depends(require_user)])


@router.get("/session", response_model=User)
def session(user: Annotated[User, Depends(require_user)]) -> User:
    return user


@router.get(
    "/settings/providers", response_model=list[ProviderView], dependencies=[Depends(require_admin)]
)
def providers(request: Request) -> list[ProviderView]:
    names: tuple[Provider, Provider] = ("openai", "gemini")
    return [cast(SettingsRepository, request.app.state.provider_repository).get(p) for p in names]


@router.put(
    "/settings/providers/{provider}",
    response_model=ProviderView,
    dependencies=[Depends(require_admin)],
)
def save_provider(provider: Provider, value: ProviderUpdate, request: Request) -> ProviderView:
    return cast(SettingsRepository, request.app.state.provider_repository).save(provider, value)


@router.delete(
    "/settings/providers/{provider}", status_code=204, dependencies=[Depends(require_admin)]
)
def delete_provider(provider: Provider, request: Request) -> Response:
    cast(SettingsRepository, request.app.state.provider_repository).delete(provider)
    return Response(status_code=204)


@router.post(
    "/settings/providers/{provider}/test",
    response_model=TestResult,
    dependencies=[Depends(require_admin)],
)
async def test_provider(provider: Provider, request: Request) -> TestResult:
    return await cast(ProviderService, request.app.state.provider_service).test(
        provider, request.state.request_id
    )


@router.get("/source", response_model=SourceStatus, dependencies=[Depends(require_admin)])
def source(request: Request) -> SourceStatus:
    primary = cast(NativeRepository, request.app.state.native_repository).status()
    source = cast(SourceRepository | None, request.app.state.source_repository)
    primary.hub_configured = cast(Settings, request.app.state.settings).hub_database_url is not None
    primary.integrator_configured = source is not None
    if source is not None:
        secondary = source.status()
        primary.integrator_connected = secondary.connected
        primary.integrator_message = secondary.message
    return primary


@router.get("/companies", response_model=Page)
def companies(
    request: Request,
    user: Annotated[User, Depends(require_user)],
    page: Annotated[int, Query(ge=1, le=100000)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 20,
    search: Annotated[str, Query(max_length=100)] = "",
) -> Page:
    selected = local_company_id(request, user)
    if user.perfil != "admin" and selected is None:
        return Page(items=[], total=0, page=page, size=size, has_next=False)
    return company_repository(request, user).companies(
        page, size, search, selected if user.perfil != "admin" else None
    )


@router.get("/companies/{company_id}")
def company(
    company_id: int, request: Request, user: Annotated[User, Depends(require_user)]
) -> dict[str, object]:
    require_local_company(request, user, company_id)
    return company_repository(request, user).company(company_id)


def provider_settings(request: Request, company_id: int) -> SettingsRepository:
    cast(NativeRepository, request.app.state.native_repository).company(company_id)
    return cast(SettingsRepository, request.app.state.provider_repository)


@router.get(
    "/companies/{company_id}/providers",
    response_model=list[ProviderView],
    dependencies=[Depends(require_admin)],
)
def company_providers(company_id: int, request: Request) -> list[ProviderView]:
    settings = provider_settings(request, company_id)
    return [settings.get("openai", company_id), settings.get("gemini", company_id)]


@router.put(
    "/companies/{company_id}/providers/{provider}",
    response_model=ProviderView,
    dependencies=[Depends(require_admin)],
)
def save_company_provider(
    company_id: int, provider: Provider, value: ProviderUpdate, request: Request
) -> ProviderView:
    return provider_settings(request, company_id).save(provider, value, company_id)


@router.delete(
    "/companies/{company_id}/providers/{provider}",
    status_code=204,
    dependencies=[Depends(require_admin)],
)
def delete_company_provider(company_id: int, provider: Provider, request: Request) -> Response:
    provider_settings(request, company_id).delete(provider, company_id)
    return Response(status_code=204)


@router.post(
    "/companies/{company_id}/providers/{provider}/test",
    response_model=TestResult,
    dependencies=[Depends(require_admin)],
)
async def test_company_provider(
    company_id: int, provider: Provider, request: Request
) -> TestResult:
    await asyncio.to_thread(provider_settings, request, company_id)
    return await cast(ProviderService, request.app.state.provider_service).test(
        provider, request.state.request_id, company_id
    )


@router.get("/companies/{company_id}/{kind}", response_model=Page)
def mapping(
    company_id: int,
    kind: Literal["tabulacoes", "campos"],
    request: Request,
    user: Annotated[User, Depends(require_user)],
    page: Annotated[int, Query(ge=1, le=100000)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> Page:
    require_local_company(request, user, company_id)
    return company_repository(request, user).mapping(company_id, kind, page, size)


@router.post("/companies", status_code=201)
def create_company(
    value: CompanyCreate, request: Request, user: Annotated[User, Depends(require_admin)]
) -> dict[str, object]:
    if user.origem != "local":
        raise AppError(
            "Entre com um administrador local para cadastrar empresas no PostgreSQL.", 403
        )
    return cast(NativeRepository, request.app.state.native_repository).create_company(
        value.nome, value.slug, value.flw_company_id, value.flw_token
    )


@router.delete(
    "/companies/{company_id}", status_code=204, dependencies=[Depends(require_local_admin)]
)
def remove_company(company_id: int, request: Request) -> Response:
    repository = cast(CollectionRepository, request.app.state.collection_repository)
    delete_company(repository, company_id)
    return Response(status_code=204)


@router.post("/users", status_code=201)
def create_user(
    value: UserCreate, request: Request, user: Annotated[User, Depends(require_admin)]
) -> dict[str, int]:
    if user.origem != "local":
        raise AppError(
            "Entre com um administrador local para cadastrar usuários no PostgreSQL.", 403
        )
    identifier = cast(NativeRepository, request.app.state.native_repository).create_user(
        value.nome,
        value.usuario,
        hash_password(value.senha.get_secret_value()),
        value.perfil,
        value.empresa_id,
    )
    return {"id": identifier}


def integrator(request: Request) -> SourceRepository:
    source = cast(SourceRepository | None, request.app.state.source_repository)
    if source is None:
        raise AppError("A conexão ao SQLite do integrador não está configurada.", 409)
    return source


@router.get("/hub/companies", response_model=Page, dependencies=[Depends(require_admin)])
def list_hub_companies(
    request: Request,
    page: Annotated[int, Query(ge=1, le=100000)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 20,
    search: Annotated[str, Query(max_length=100)] = "",
) -> Page:
    return search_hub_companies(hub_url(request), page, size, search)


def hub_url(request: Request) -> SecretStr:
    url = cast(Settings, request.app.state.settings).hub_database_url
    if url is None:
        raise AppError(
            "Configure HUB_DATABASE_URL para consultar as empresas do Hub Integrador.", 409
        )
    return url


@router.get("/hub/companies/{company_id}/tabulacoes", dependencies=[Depends(require_admin)])
def hub_tabulations(company_id: int, request: Request) -> dict[str, object]:
    _, rows = hub_company_snapshot(hub_url(request), company_id)
    return {"items": rows}


@router.post("/hub/companies/{company_id}/register", dependencies=[Depends(require_local_admin)])
def register_company_from_hub(company_id: int, request: Request) -> dict[str, int]:
    repository = cast(SettingsRepository, request.app.state.provider_repository)
    return register_hub_company(hub_url(request), repository, company_id)


@router.get("/integrator/companies", response_model=Page, dependencies=[Depends(require_admin)])
def list_integrator_companies(
    request: Request,
    page: Annotated[int, Query(ge=1, le=100000)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 20,
    search: Annotated[str, Query(max_length=100)] = "",
) -> Page:
    return integrator(request).companies(page, size, search)


@router.get("/integrator/companies/{company_id}", dependencies=[Depends(require_admin)])
def integrator_company(company_id: int, request: Request) -> dict[str, object]:
    return integrator(request).company(company_id)


@router.get(
    "/integrator/companies/{company_id}/{kind}",
    response_model=Page,
    dependencies=[Depends(require_admin)],
)
def integrator_mapping(
    company_id: int,
    kind: Literal["campos", "tabulacoes"],
    request: Request,
    page: Annotated[int, Query(ge=1, le=100000)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> Page:
    return integrator(request).mapping(company_id, kind, page, size)


@router.post("/integrator/import", response_model=ImportSummary)
def import_integrator(
    request: Request, user: Annotated[User, Depends(require_local_admin)]
) -> ImportSummary:
    return IntegratorImport(
        integrator(request), cast(SettingsRepository, request.app.state.provider_repository)
    ).run(user.id)
