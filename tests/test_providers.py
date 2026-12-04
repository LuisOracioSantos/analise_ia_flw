from unittest.mock import AsyncMock

import httpx
import pytest

from src.ai.providers import ProviderService
from src.core.errors import AppError
from src.repositories.settings import SettingsRepository
from src.schemas.settings import ProviderUpdate


@pytest.mark.parametrize("provider", ["openai", "gemini"])
async def test_provider_contracts_and_synthetic_prompt(settings, provider):
    repository = SettingsRepository(
        settings.app_db_path, settings.encryption_key.get_secret_value()
    )
    repository.save(provider, ProviderUpdate(model="test-model", api_key="synthetic-api-key"))
    captured = []

    def handler(request):
        captured.append(request)
        return httpx.Response(200, json={"id": "synthetic-response"})

    service = ProviderService(
        repository,
        lambda **kwargs: httpx.AsyncClient(transport=httpx.MockTransport(handler), **kwargs),
    )
    result = await service.test(provider, "request-123")
    assert result.ok
    assert len(captured) == 1
    request = captured[0]
    assert "Empresa" not in request.content.decode()
    assert "synthetic-api-key" not in str(request.url)
    assert not request.url.params
    if provider == "openai":
        assert request.url.path == "/v1/responses"
        assert request.headers["Authorization"] == "Bearer synthetic-api-key"
        assert b'"store":false' in request.content
    else:
        assert request.url.path.endswith("/test-model:generateContent")
        assert request.headers["x-goog-api-key"] == "synthetic-api-key"


async def test_retries_circuit_breaker_and_no_upstream_secret_leak(settings, monkeypatch):
    repository = SettingsRepository(
        settings.app_db_path, settings.encryption_key.get_secret_value()
    )
    repository.save("openai", ProviderUpdate(model="test-model", api_key="synthetic-api-key"))
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(503, text="UPSTREAM_SECRET", headers={"Retry-After": "0"})

    monkeypatch.setattr("src.ai.providers.asyncio.sleep", AsyncMock())
    service = ProviderService(
        repository,
        lambda **kwargs: httpx.AsyncClient(transport=httpx.MockTransport(handler), **kwargs),
    )
    for _ in range(3):
        with pytest.raises(AppError) as error:
            await service.test("openai", "request-id")
        assert "UPSTREAM_SECRET" not in str(error.value)
    assert len(requests) == 9
    with pytest.raises(AppError):
        await service.test("openai", "request-id")
    assert len(requests) == 9


async def test_gemini_connection_reports_unavailable_model(settings):
    repository = SettingsRepository(
        settings.app_db_path, settings.encryption_key.get_secret_value()
    )
    repository.save("gemini", ProviderUpdate(model="test-model", api_key="synthetic-api-key"))
    service = ProviderService(
        repository,
        lambda **kwargs: httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda request: httpx.Response(404, text="PRIVATE_UPSTREAM_DATA")
            ),
            **kwargs,
        ),
    )
    with pytest.raises(AppError) as error:
        await service.test("gemini", "request-id")
    assert error.value.message == (
        "O modelo Gemini não está disponível para esta chave. Escolha um modelo acessível e salve a configuração."
    )
    assert "PRIVATE_UPSTREAM_DATA" not in str(error.value)
