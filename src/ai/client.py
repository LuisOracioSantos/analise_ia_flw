import asyncio
import time
from typing import cast

import httpx

from src.core.errors import AppError
from src.repositories.settings import SettingsRepository
from src.schemas.settings import Provider
from src.services.flw_collection import object_value


class AiClient:
    def __init__(self, settings: SettingsRepository) -> None:
        self.settings = settings
        self.transport: httpx.AsyncBaseTransport | None = None
        self.failures: dict[tuple[Provider, int], int] = {}
        self.open_until: dict[tuple[Provider, int], float] = {}

    async def structured_request(
        self,
        provider: Provider,
        model: str,
        timeout: int,
        request_id: str,
        system: str,
        user: str,
        schema: dict[str, object],
        name: str,
        company_id: int,
    ) -> dict[str, object]:
        key = await asyncio.to_thread(self.settings.key, provider, company_id)
        if provider == "openai":
            url = "https://api.openai.com/v1/responses"
            headers = {"Authorization": "Bearer " + key, "X-Client-Request-Id": request_id}
            payload: dict[str, object] = {
                "model": model,
                "store": False,
                "instructions": system,
                "input": user,
                "max_output_tokens": 4096,
                "text": {
                    "format": {
                        "type": "json_schema",
                        "name": name,
                        "strict": True,
                        "schema": schema,
                    }
                },
            }
        else:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
            headers = {"x-goog-api-key": key, "X-Request-ID": request_id}
            payload = {
                "systemInstruction": {"parts": [{"text": system}]},
                "contents": [{"role": "user", "parts": [{"text": user}]}],
                "generationConfig": {
                    "maxOutputTokens": 4096,
                    "responseFormat": {"text": {"mimeType": "APPLICATION_JSON", "schema": schema}},
                },
            }
        return await self.request(provider, timeout, url, headers, payload, company_id)

    async def request(
        self,
        provider: Provider,
        timeout: int,
        url: str,
        headers: dict[str, str],
        payload: dict[str, object],
        company_id: int,
    ) -> dict[str, object]:
        scope = (provider, company_id)
        if self.open_until.get(scope, 0) > time.monotonic():
            raise AppError(
                "O provedor está indisponível. Aguarde um minuto antes de processar novamente.", 503
            )
        async with httpx.AsyncClient(
            timeout=timeout, follow_redirects=False, transport=self.transport
        ) as client:
            for attempt in range(3):
                try:
                    response = await client.post(url, headers=headers, json=payload)
                except httpx.HTTPError:
                    if attempt < 2:
                        await asyncio.sleep(2**attempt)
                        continue
                    break
                if response.status_code == 429 or response.status_code >= 500:
                    wait = response.headers.get("Retry-After", "")
                    delay = float(wait) if wait.isdigit() else 2**attempt
                    if attempt < 2 and delay <= 5:
                        await asyncio.sleep(max(0.1, delay))
                        continue
                    break
                if provider == "gemini" and response.status_code == 404:
                    raise AppError(
                        "O modelo Gemini não está disponível para esta chave. Escolha um modelo acessível em Provedores de IA e teste a conexão.",
                        422,
                    )
                if not response.is_success:
                    raise AppError(
                        "O provedor recusou a análise. Confira a chave, o modelo e o suporte a respostas estruturadas.",
                        422,
                    )
                try:
                    raw: object = response.json()
                    if not isinstance(raw, dict) or len(response.content) > 1_000_000:
                        raise ValueError
                except ValueError:
                    raise AppError(
                        "O provedor retornou uma resposta inválida. Nenhuma classificação foi salva.",
                        502,
                    ) from None
                self.failures[scope] = 0
                self.open_until[scope] = 0
                return cast(dict[str, object], raw)
        self.failures[scope] = self.failures.get(scope, 0) + 1
        if self.failures[scope] >= 3:
            self.open_until[scope] = time.monotonic() + 60
        raise AppError(
            "O provedor está sem cota ou indisponível após três tentativas. Aguarde e processe novamente.",
            503,
        )

    @staticmethod
    def extract(raw: dict[str, object], provider: Provider) -> str:
        if provider == "openai":
            if raw.get("status") != "completed":
                raise ValueError
            output = raw.get("output")
            if not isinstance(output, list):
                raise ValueError
            texts: list[str] = []
            for entry in output:
                item = object_value(entry)
                if item.get("type") != "message":
                    continue
                content = item.get("content")
                if not isinstance(content, list):
                    raise TypeError
                for part in content:
                    segment = object_value(part)
                    if segment.get("type") == "refusal":
                        raise ValueError
                    if segment.get("type") == "output_text" and isinstance(
                        segment.get("text"), str
                    ):
                        texts.append(str(segment["text"]))
            return "".join(texts)
        candidates = raw.get("candidates")
        if not isinstance(candidates, list) or len(candidates) != 1:
            raise ValueError
        candidate = object_value(candidates[0])
        if candidate.get("finishReason") != "STOP":
            raise ValueError
        parts = object_value(candidate.get("content")).get("parts")
        if not isinstance(parts, list):
            raise TypeError
        return "".join(
            str(p["text"])
            for part in parts
            if (p := object_value(part)).get("text") and not p.get("thought")
        )
