from typing import Annotated, cast

from fastapi import APIRouter, Depends, Query, Request

from src.api.routers.auth import require_user
from src.api.routers.configuration import local_company_id
from src.repositories.analyses import AnalysisRepository
from src.schemas.analyses import AnalysisPage
from src.schemas.auth import User
from src.services.auth import LOCAL_SOURCE_ID, AuthService

router = APIRouter(prefix="/api/analyses")


@router.get("", response_model=AnalysisPage, response_model_exclude_none=True)
def analyses(
    request: Request,
    user: Annotated[User, Depends(require_user)],
    page: Annotated[int, Query(ge=1, le=100000)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> AnalysisPage:
    if user.perfil != "admin" and user.empresaId is None:
        return AnalysisPage(items=[], total=0, page=page, size=size, has_next=False)
    auth = cast(AuthService, request.app.state.auth_service)
    scopes = [(auth.scope_for(user.origem), user.empresaId if user.perfil != "admin" else None)]
    if user.origem != "local":
        mapped = local_company_id(request, user)
        if user.perfil == "admin" or mapped is not None:
            scopes.append((LOCAL_SOURCE_ID, mapped if user.perfil != "admin" else None))
    return cast(AnalysisRepository, request.app.state.analysis_repository).list_results(
        page,
        size,
        scopes=scopes,
    )
