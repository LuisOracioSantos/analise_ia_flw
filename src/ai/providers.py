import asyncio
import time
from collections.abc import Callable

import httpx

from src.core.errors import AppError
from src.repositories.settings import SettingsRepository
from src.schemas.settings import Provider, TestResult


class ProviderService:
    """Teste sintético: não recebe dados de empresas, conversas ou clientes."""

    def __init__(
        self,
        repository: SettingsRepository,
        client_factory: Callable[..., httpx.AsyncClient] = httpx.AsyncClient,
    ) -> None:
        self.repository = repository
        self.client_factory = client_factory
        self.failures: dict[tuple[Provider, int | None], int] = {}
        self.open_until: dict[tuple[Provider, int | None], float] = {}
        self.locks = {p: asyncio.Lock() for p in ("openai", "gemini")}

    async def test(
        self, provider: Provider, request_id: str, company_id: int | None = None
    ) -> TestResult:
        async with self.locks[provider]:
            return await self._test(provider, request_id, company_id)

    async def _test(
        self, provider: Provider, request_id: str, company_id: int | None = None
    ) -> TestResult:
        scope = (provider, company_id)
        if self.open_until.get(scope, 0) > time.monotonic():
            raise AppError(
                "O provedor está indisponível. Aguarde um minuto e teste novamente.", 503
            )
        config = await asyncio.to_thread(self.repository.get, provider, company_id)
        if not config.model:
            raise AppError("Salve o identificador do modelo antes de testar.", 409)
        key = await asyncio.to_thread(self.repository.key, provider, company_id)
        prompt = "Responda apenas OK. Este é um teste de conexão sem dados pessoais."
        if provider == "openai":
            url = "https://api.openai.com/v1/responses"
            headers = {"Authorization": f"Bearer {key}", "X-Client-Request-Id": request_id}
            payload: dict[str, object] = {
                "model": config.model,
                "input": prompt,
                "max_output_tokens": 64,
                "store": False,
            }
        else:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{config.model}:generateContent"
            headers = {"x-goog-api-key": key, "X-Request-Id": request_id}
            payload = {
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"maxOutputTokens": 64},
            }
        async with self.client_factory(
            timeout=config.timeout_seconds, follow_redirects=False
        ) as client:
            for attempt in range(3):
                try:
                    response = await client.post(url, headers=headers, json=payload)
                except httpx.TransportError:
                    if attempt < 2:
                        await asyncio.sleep(2**attempt)
                        continue
                    return self.unavailable(scope)
                if response.status_code in (429, 500, 502, 503, 504):
                    if attempt < 2:
                        retry_after = response.headers.get("Retry-After", "")
                        wait = float(retry_after) if retry_after.isdigit() else 2**attempt
                        if wait <= 5:
                            await asyncio.sleep(wait)
                            continue
                    return self.unavailable(scope)
                if provider == "gemini" and response.status_code == 404:
                    raise AppError(
                        "O modelo Gemini não está disponível para esta chave. Escolha um modelo acessível e salve a configuração.",
                        422,
                    )
                if response.status_code in (400, 401, 403, 404):
                    raise AppError(
                        "O provedor recusou o teste. Confira a chave, o modelo e as permissões da conta.",
                        422,
                    )
                if not response.is_success:
                    return self.unavailable(scope)
                self.failures[scope] = 0
                self.open_until[scope] = 0
                return TestResult(
                    ok=True, message="Conexão confirmada. O modelo aceitou a solicitação de teste."
                )
        return self.unavailable(scope)

    def unavailable(self, scope: tuple[Provider, int | None]) -> TestResult:
        self.failures[scope] = self.failures.get(scope, 0) + 1
        if self.failures[scope] >= 3:
            self.open_until[scope] = time.monotonic() + 60
        raise AppError(
            "O provedor está temporariamente indisponível ou sem cota. Aguarde e teste novamente.",
            503,
        )
