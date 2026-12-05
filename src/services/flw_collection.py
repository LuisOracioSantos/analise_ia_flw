import asyncio
import re
import time
from datetime import UTC, date, datetime, timedelta
from datetime import time as day_time
from typing import cast
from uuid import UUID
from zoneinfo import ZoneInfo

import httpx

from src.core.errors import AppError
from src.repositories.collection import CollectionRepository
from src.repositories.native import NativeRepository
from src.schemas.collection import CollectionResult

BRASILIA = ZoneInfo("America/Sao_Paulo")
PAGE_SIZE = 10


def timestamp(value: object) -> datetime:
    if not isinstance(value, str):
        raise AppError(
            "A FLW retornou uma data inválida. Repita a coleta após conferir a integração.", 502
        )
    try:
        result = datetime.fromisoformat(value)
        if result.tzinfo is None:
            raise ValueError
        return result.astimezone(UTC)
    except ValueError:
        raise AppError("A FLW retornou uma data sem fuso ou inválida.", 502) from None


def identifier(value: object) -> str:
    try:
        return str(UUID(str(value)))
    except ValueError:
        raise AppError("A FLW retornou um identificador inválido.", 502) from None


def object_value(value: object) -> dict[str, object]:
    return cast(dict[str, object], value) if isinstance(value, dict) else {}


def redact(value: str, names: list[str]) -> str:
    for name in names:
        if len(name.strip()) >= 3:
            value = re.sub(
                r"(?<!\w)" + re.escape(name.strip()) + r"(?!\w)",
                "[nome]",
                value,
                flags=re.IGNORECASE,
            )
    value = re.sub(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", "[email]", value)
    # Phones, CPF/CNPJ, account numbers and other long numeric identifiers.
    return re.sub(r"(?<!\w)\+?\d[\d\s()./\-]{5,}\d(?!\w)", "[dado pessoal]", value)


class FlwCollection:
    def __init__(
        self,
        repository: CollectionRepository,
        native: NativeRepository,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.repository = repository
        self.native = native
        self.transport = transport
        self.failures: dict[int, tuple[int, float]] = {}

    async def get(
        self,
        client: httpx.AsyncClient,
        path: str,
        params: dict[str, str | int | list[str]],
        company_id: int,
    ) -> dict[str, object]:
        failures, until = self.failures.get(company_id, (0, 0))
        if until > time.monotonic():
            raise AppError(
                "A FLW está temporariamente indisponível. Aguarde um minuto para repetir a coleta.",
                503,
            )
        for attempt in range(3):
            try:
                response = await client.get(path, params=params)
                if response.status_code in (401, 403):
                    raise AppError(
                        "A FLW recusou as credenciais. Confira o token da empresa no PostgreSQL.",
                        502,
                    )
                if response.status_code == 429 or response.status_code >= 500:
                    if attempt < 2:
                        retry = response.headers.get("Retry-After", "")
                        delay = min(float(retry), 5) if retry.isdigit() else 2**attempt
                        await asyncio.sleep(max(delay, 0.1))
                        continue
                    break
                if not response.is_success:
                    raise AppError(
                        "A FLW recusou a consulta. Confira as permissões do token e tente novamente.",
                        502,
                    )
                if len(response.content) > 4_000_000:
                    raise AppError(
                        "A resposta da FLW excedeu o limite seguro para esta coleta.", 502
                    )
                try:
                    payload: object = response.json()
                except ValueError:
                    raise AppError(
                        "A FLW retornou conteúdo inválido. Tente novamente mais tarde.", 502
                    ) from None
                if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
                    raise AppError(
                        "A FLW retornou uma paginação inválida. Confira a integração.", 502
                    )
                self.failures.pop(company_id, None)
                return cast(dict[str, object], payload)
            except httpx.HTTPError:
                if attempt < 2:
                    await asyncio.sleep(2**attempt)
                    continue
                break
        failures += 1
        self.failures[company_id] = (failures, time.monotonic() + 60 if failures >= 3 else 0)
        raise AppError(
            "Não foi possível consultar a FLW após três tentativas. Aguarde e repita a coleta.", 503
        )

    @staticmethod
    def items(payload: dict[str, object]) -> list[dict[str, object]]:
        values = payload.get("items")
        if not isinstance(values, list) or any(not isinstance(item, dict) for item in values):
            raise AppError("A FLW retornou itens inválidos. Repita a coleta mais tarde.", 502)
        return [cast(dict[str, object], item) for item in values]

    async def summary_messages(
        self, company_id: int, reference: str, names: list[str], request_id: str
    ) -> list[dict[str, str]]:
        connection = await asyncio.to_thread(self.native.runtime_connection, company_id)
        if connection.flw_token is None:
            raise AppError("Configure o token FLW antes de gerar resumos.", 409)
        messages: list[dict[str, str]] = []
        seen: set[str] = set()
        async with httpx.AsyncClient(
            base_url="https://api.wts.chat",
            timeout=httpx.Timeout(10),
            transport=self.transport,
            headers={
                "Authorization": "Bearer " + connection.flw_token.get_secret_value(),
                "X-Request-ID": request_id,
                "Accept": "application/json",
            },
        ) as client:
            for page in range(1, 11):
                payload = await self.get(
                    client,
                    f"/chat/v1/session/{identifier(reference)}/message",
                    {
                        "PageSize": 100,
                        "PageNumber": page,
                        "OrderBy": "CreatedAt",
                        "OrderDirection": "ASCENDING",
                    },
                    company_id,
                )
                items = self.items(payload)
                for item in items:
                    message_id = identifier(item.get("id"))
                    if message_id in seen:
                        raise AppError("A FLW repetiu mensagens durante a coleta do resumo.", 502)
                    seen.add(message_id)
                    content = item.get("text") or object_value(
                        object_value(item.get("details")).get("transcription")
                    ).get("text")
                    direction = item.get("direction")
                    messages.append(
                        {
                            "author": "operador"
                            if direction == "TO_HUB"
                            else "cliente"
                            if direction == "FROM_HUB"
                            else "não identificado",
                            "text": redact(str(content), names)
                            if content
                            else "[mensagem sem texto]",
                        }
                    )
                more = payload.get("hasMorePages")
                if more is False or (more is None and len(items) < 100):
                    return messages
                if not items:
                    break
        raise AppError("A conversa excedeu o limite de coleta integral do resumo.", 422)

    async def collect(
        self, company_id: int, page: int, day: date | None, request_id: str, *, manual: bool = False
    ) -> CollectionResult:
        try:
            async with asyncio.timeout(50):
                return await self._collect(company_id, page, day, request_id, manual=manual)
        except TimeoutError:
            raise AppError(
                "A página excedeu o tempo de coleta. Repita para recuperar as conversas restantes; as já salvas serão preservadas.",
                503,
            ) from None

    async def _collect(
        self, company_id: int, page: int, day: date | None, request_id: str, *, manual: bool = False
    ) -> CollectionResult:
        today = datetime.now(BRASILIA).date()
        selected = day or today
        # day pins pagination across midnight; this routine is intentionally restricted to today.
        if selected != today:
            raise AppError("A coleta é do dia atual. Inicie novamente para atualizar a data.", 422)
        start = datetime.combine(selected, day_time.min, BRASILIA).astimezone(UTC)
        end = datetime.combine(selected + timedelta(days=1), day_time.min, BRASILIA).astimezone(UTC)
        async with self.repository.collecting_async(company_id):
            company = await asyncio.to_thread(self.native.company, company_id)
            if not manual and not company["ativo"]:
                raise AppError("Ative a empresa antes de recuperar as conversas.", 409)
            connection = await asyncio.to_thread(self.native.runtime_connection, company_id)
            if connection.flw_token is None:
                raise AppError("Configure ou importe o token FLW da empresa antes da coleta.", 409)
            limit = (await asyncio.to_thread(self.repository.settings, company_id)).message_limit
            result = CollectionResult(
                day=selected,
                page=page,
                has_next=False,
                examined=0,
                collected=0,
                skipped=0,
                failed=0,
                messages=0,
                message_limit=limit,
            )
            async with httpx.AsyncClient(
                base_url="https://api.wts.chat",
                timeout=httpx.Timeout(10),
                follow_redirects=False,
                transport=self.transport,
                headers={
                    "Authorization": "Bearer " + connection.flw_token.get_secret_value(),
                    "X-Request-ID": request_id,
                    "Accept": "application/json",
                },
            ) as client:
                payload = await self.get(
                    client,
                    "/chat/v2/session",
                    {
                        "Status": "COMPLETED",
                        "EndAt.After": start.isoformat(),
                        "EndAt.Before": end.isoformat(),
                        "OrderBy": "EndAt",
                        "OrderDirection": "ASCENDING",
                        "PageNumber": page,
                        "PageSize": PAGE_SIZE,
                        "IncludeDetails": [
                            "ContactDetails",
                            "AgentDetails",
                            "ClassificationDetails",
                        ],
                    },
                    company_id,
                )
                sessions = self.items(payload)
                if len(sessions) > PAGE_SIZE:
                    raise AppError("A FLW não respeitou o tamanho da página solicitado.", 502)
                more = payload.get("hasMorePages")
                if not isinstance(more, bool) or (more and not sessions):
                    raise AppError("A FLW retornou paginação inconsistente. Repita a coleta.", 502)
                result.has_next = more
                for session in sessions:
                    result.examined += 1
                    if (
                        "classification" not in session
                        or session["classification"] is not None
                        or not (
                            session.get("status") == "COMPLETED"
                            or session.get("statusDescription") == "Concluído"
                        )
                    ):
                        result.skipped += 1
                        continue
                    if (
                        session.get("companyId") is not None
                        and session["companyId"] != connection.flw_company_id
                    ):
                        result.skipped += 1
                        continue
                    try:
                        ended = timestamp(session.get("endAt"))
                        if not start <= ended < end:
                            result.skipped += 1
                            continue
                        ref = identifier(session.get("id"))
                        message_page = await self.get(
                            client,
                            f"/chat/v1/session/{ref}/message",
                            {
                                "PageSize": limit,
                                "PageNumber": 1,
                                "OrderBy": "CreatedAt",
                                "OrderDirection": "DESCENDING",
                            },
                            company_id,
                        )
                        messages = self.items(message_page)
                        if len(messages) > limit:
                            raise AppError("A FLW não respeitou o limite de mensagens.", 502)
                        contact = object_value(session.get("contactDetails"))
                        agent = object_value(session.get("agentDetails"))
                        names = [str(v) for v in (contact.get("name"), agent.get("name")) if v]
                        items: list[tuple[str, str, str, datetime]] = []
                        for message in messages:
                            content = message.get("text") or object_value(
                                object_value(message.get("details")).get("transcription")
                            ).get("text")
                            direction = str(message.get("direction", "UNKNOWN"))
                            items.append(
                                (
                                    identifier(message.get("id")),
                                    direction if direction in ("TO_HUB", "FROM_HUB") else "UNKNOWN",
                                    redact(str(content), names)
                                    if content
                                    else "[mensagem sem texto]",
                                    timestamp(message.get("createdAt")),
                                )
                            )
                        items.sort(key=lambda item: (item[3], item[0]))
                        if len({item[0] for item in items}) != len(items):
                            raise AppError("A FLW retornou mensagens repetidas.", 502)
                        await asyncio.to_thread(
                            self.repository.save,
                            company_id,
                            ref,
                            {
                                "nome": str(contact.get("name") or "")[:200] or None,
                                "telefone": str(
                                    contact.get("phonenumber") or contact.get("phoneNumber") or ""
                                )[:40]
                                or None,
                                "operador": str(agent.get("name") or "")[:200] or None,
                                "encerrada_em": ended.isoformat(),
                                "message_limit": limit,
                                "history_complete": message_page.get("hasMorePages") is False,
                                "timezone": "America/Sao_Paulo",
                                "classificacao_flw": None,
                            },
                            items,
                        )
                        result.collected += 1
                        result.messages += len(items)
                    except AppError as exc:
                        if exc.status not in (502, 503):
                            raise
                        result.failed += 1
                return result
