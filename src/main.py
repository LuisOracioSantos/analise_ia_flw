import asyncio
import time
from collections import defaultdict, deque
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import cast
from uuid import uuid4

import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select
from starlette.responses import Response

from src.ai.classifier import ConversationClassifier
from src.ai.client import AiClient
from src.ai.providers import ProviderService
from src.api.routers.analyses import router as analyses_router
from src.api.routers.auth import router as auth_router
from src.api.routers.classification import router as classification_router
from src.api.routers.collection import router as collection_router
from src.api.routers.configuration import router
from src.core.config import ROOT, Settings
from src.core.errors import AppError
from src.db.database import Database
from src.repositories.analyses import AnalysisRepository
from src.repositories.auto_schedule import ScheduleRepository
from src.repositories.classification import ClassificationRepository
from src.repositories.collection import CollectionRepository
from src.repositories.native import NativeRepository
from src.repositories.settings import SettingsRepository
from src.repositories.source import SourceRepository
from src.services.auth import AuthService, hash_password
from src.services.auto_schedule import AutoSchedule
from src.services.conversation_summary import ConversationSummary
from src.services.flw_collection import FlwCollection
from src.services.summary_worker import SummaryWorker

structlog.configure(
    processors=[structlog.processors.TimeStamper(fmt="iso"), structlog.processors.JSONRenderer()]
)
logger = structlog.get_logger()


def create_app(settings: Settings | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        config = settings or Settings()
        app.state.settings = config
        database = Database(config.database_url.get_secret_value())
        app.state.database = database
        database.migrate()
        app.state.provider_repository = SettingsRepository(
            database, config.encryption_key.get_secret_value()
        )
        app.state.native_repository = NativeRepository(
            database, app.state.provider_repository.cipher
        )
        if (
            config.initial_admin_password is not None
            and not app.state.native_repository.admin_exists()
        ):
            if not 12 <= len(config.initial_admin_password.get_secret_value()) <= 1024:
                raise AppError(
                    "A senha do primeiro administrador deve ter entre 12 e 1024 caracteres. Corrija INITIAL_ADMIN_PASSWORD.",
                    503,
                )
            app.state.native_repository.create_first_admin(
                config.initial_admin_username,
                hash_password(config.initial_admin_password.get_secret_value()),
            )
        app.state.source_repository = (
            SourceRepository(config.source_db_path) if config.source_db_path is not None else None
        )
        app.state.collection_repository = CollectionRepository(
            database, app.state.provider_repository.cipher
        )
        app.state.collection_service = FlwCollection(
            app.state.collection_repository, app.state.native_repository
        )
        app.state.classification_repository = ClassificationRepository(
            app.state.collection_repository
        )
        app.state.ai_client = AiClient(app.state.provider_repository)
        app.state.conversation_classifier = ConversationClassifier(
            app.state.classification_repository,
            app.state.provider_repository,
            app.state.ai_client,
        )
        app.state.schedule_repository = ScheduleRepository(
            database, app.state.collection_repository
        )
        app.state.auto_schedule = AutoSchedule(
            app.state.schedule_repository,
            app.state.collection_service,
            app.state.conversation_classifier,
        )
        app.state.provider_service = ProviderService(app.state.provider_repository)
        app.state.auth_service = AuthService(
            app.state.source_repository, app.state.provider_repository, config.auth_mode
        )
        app.state.analysis_repository = AnalysisRepository(
            app.state.provider_repository, app.state.auth_service.source_id
        )
        summary = ConversationSummary(
            app.state.classification_repository,
            app.state.provider_repository,
            app.state.collection_service,
            app.state.ai_client,
        )
        app.state.summary_worker = SummaryWorker(app.state.classification_repository, summary)
        tasks = (
            [
                asyncio.create_task(app.state.auto_schedule.serve()),
                asyncio.create_task(app.state.summary_worker.serve()),
            ]
            if config.environment != "test"
            else []
        )
        try:
            yield
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            database.close()

    app = FastAPI(
        title="Análise IA · FLW",
        version="0.1.0",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    windows: dict[str, deque[float]] = defaultdict(deque)

    @app.middleware("http")
    async def safeguards(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request.state.request_id = str(uuid4())
        start = time.monotonic()
        response: Response
        if request.url.path.startswith("/api/"):
            # Duplicated parameters can bypass validation in proxies; reject them consistently.
            keys = [key for key, _ in request.query_params.multi_items()]
            peer = request.client.host if request.client else "local"
            now = time.monotonic()
            for key in list(windows):
                if not windows[key] or windows[key][-1] < now - 60:
                    del windows[key]
            bucket = windows[peer]
            while bucket and bucket[0] < now - 60:
                bucket.popleft()
            if len(bucket) >= 90 or len(windows) > 10000:
                response = JSONResponse(
                    {"message": "Muitas solicitações. Aguarde um minuto e tente novamente."},
                    status_code=429,
                    headers={"Retry-After": "60"},
                )
            elif len(set(keys)) != len(keys):
                response = JSONResponse(
                    {"message": "Remova os parâmetros repetidos da consulta."}, status_code=400
                )
            elif len(await request.body()) > 65536:
                response = JSONResponse(
                    {"message": "A configuração excede o tamanho permitido."}, status_code=413
                )
            else:
                bucket.append(now)
                response = await call_next(request)
        else:
            response = await call_next(request)
        response.headers.update(
            {
                "X-Request-ID": request.state.request_id,
                "X-Content-Type-Options": "nosniff",
                "X-Frame-Options": "DENY",
                "Referrer-Policy": "no-referrer",
                "Cache-Control": "no-store",
                "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self'; font-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
            }
        )
        # Logs de conteúdo, query, caminho com identificadores ou cabeçalhos são proibidos.
        logger.info(
            "http_request",
            request_id=request.state.request_id,
            method=request.method,
            status=response.status_code,
            duration_ms=round((time.monotonic() - start) * 1000),
        )
        return response

    @app.exception_handler(AppError)
    async def app_error(request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            {"message": exc.message, "request_id": request.state.request_id}, status_code=exc.status
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        # Pydantic pode incluir a entrada original nos erros: nunca devolver chaves ou PII.
        detail = "Confira os campos informados, o modelo e os limites de paginação."
        if request.method == "PUT" and request.url.path.endswith(
            ("/collection/schedule", "/collection/automation")
        ):
            detail = "Escolha dias sem repetição e um horário válido para a execução automática."
        if request.method == "PUT" and request.url.path.endswith("/collection/ai-threshold"):
            detail = "Informe o mínimo de mensagens para IA como um número inteiro de 0 a 99."
        if request.method == "PUT" and (
            request.url.path.startswith("/api/settings/providers/")
            or (
                request.url.path.startswith("/api/companies/") and "/providers/" in request.url.path
            )
        ):
            fields = {str(part) for error in exc.errors() for part in error["loc"]}
            if "api_key" in fields:
                detail = "A chave de API não pode conter espaços internos e deve ter entre 10 e 512 caracteres."
            elif "model" in fields:
                detail = "Informe o identificador do modelo, por exemplo gemini-2.5-flash, sem espaços ou barras."
            elif "timeout_seconds" in fields:
                detail = "O tempo limite deve estar entre 5 e 60 segundos."
        return JSONResponse(
            {
                "message": (
                    "Informe usuário e senha válidos."
                    if request.url.path == "/api/auth/login"
                    else detail
                ),
                "request_id": request.state.request_id,
            },
            status_code=422,
        )

    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        logger.error(
            "request_failed", request_id=request.state.request_id, error_type=type(exc).__name__
        )
        return JSONResponse(
            {
                "message": "Não foi possível concluir a solicitação. Tente novamente e informe o código de atendimento se persistir.",
                "request_id": request.state.request_id,
            },
            status_code=500,
        )

    @app.get("/health")
    def health() -> dict[str, str]:
        with cast(Database, app.state.database).connection() as db:
            db.execute(select(1))
        return {"status": "ok"}

    app.include_router(classification_router)
    app.include_router(collection_router)
    app.include_router(analyses_router)
    app.include_router(auth_router)
    app.include_router(router)
    frontend = ROOT / "frontend" / "dist"
    if frontend.is_dir():
        app.mount("/", StaticFiles(directory=frontend, html=True), name="frontend")
    return app


app = create_app()
