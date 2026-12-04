from typing import Annotated, cast

from fastapi import APIRouter, Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from src.core.errors import AppError
from src.schemas.auth import LoginInput, LoginResult, User
from src.services.auth import AuthService

bearer = HTTPBearer(auto_error=False)


def require_user(
    request: Request, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]
) -> User:
    if credentials is None:
        raise AppError("Sessão inválida ou expirada. Faça login novamente.", 401)
    return cast(AuthService, request.app.state.auth_service).authenticate(credentials.credentials)


def require_admin(user: Annotated[User, Depends(require_user)]) -> User:
    if user.perfil != "admin":
        raise AppError("Acesso permitido apenas a administradores.", 403)
    return user


def require_company(user: User, company_id: int) -> None:
    if user.perfil != "admin" and user.empresaId != company_id:
        raise AppError("Você não tem acesso a esta empresa.", 403)


router = APIRouter(prefix="/api/auth")


@router.post("/login", response_model=LoginResult)
def login(value: LoginInput, request: Request) -> LoginResult:
    return cast(AuthService, request.app.state.auth_service).login(
        value, request.client.host if request.client else "local"
    )


@router.get("/me", response_model=User)
def me(user: Annotated[User, Depends(require_user)]) -> User:
    return user


@router.post("/logout")
def logout(
    request: Request, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]
) -> dict[str, bool]:
    if credentials:
        cast(AuthService, request.app.state.auth_service).logout(credentials.credentials)
    return {"sucesso": True}


@router.get("/context")
def context(request: Request) -> dict[str, object]:
    service = cast(AuthService, request.app.state.auth_service)
    return {
        "mode": "external" if service.default_origin == "integrador" else "standalone",
        "setup_required": not service.users.admin_exists(),
        "integrator_configured": service.source is not None,
        "default_origin": service.default_origin,
    }


def require_local_admin(user: Annotated[User, Depends(require_admin)]) -> User:
    if user.origem != "local":
        raise AppError(
            "Entre com um administrador local para importar configurações para o PostgreSQL.", 403
        )
    return user
