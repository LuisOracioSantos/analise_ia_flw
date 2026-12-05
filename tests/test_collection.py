import asyncio
from datetime import datetime
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import func, select, update

from src.core.errors import AppError
from src.models.tables import conversas, empresas, mensagens
from src.schemas.collection import CollectionSettings
from src.services.flw_collection import BRASILIA, redact


def session(**changes):
    value = {
        "id": str(uuid4()),
        "classification": None,
        "status": "COMPLETED",
        "statusDescription": "Concluído",
        "companyId": "flw-a",
        "endAt": datetime.now(BRASILIA).isoformat(),
        "contactDetails": {"name": "Pessoa Teste"},
        "agentDetails": {"name": "Operador Teste"},
    }
    value.update(changes)
    return value


def transport(client, sessions, messages=None):
    calls = []

    def handler(request):
        calls.append(request)
        assert request.headers["authorization"] == "Bearer FLW_SECRET"
        assert request.headers.get("x-request-id")
        if request.url.path == "/chat/v2/session":
            return httpx.Response(200, json={"items": sessions, "hasMorePages": False})
        assert request.url.path.endswith("/message")
        return httpx.Response(200, json={"items": messages or [], "hasMorePages": False})

    client.app.state.collection_service.transport = httpx.MockTransport(handler)
    return calls


def test_collects_today_completed_null_and_latest_messages(client, headers):
    repo = client.app.state.collection_repository
    repo.configure(1, CollectionSettings(message_limit=2))
    now = datetime.now(BRASILIA)
    message_list = [
        {
            "id": str(uuid4()),
            "text": "Pessoa Teste, envie para x@example.org ou 11999998888",
            "direction": "FROM_HUB",
            "createdAt": now.isoformat(),
        }
    ]
    values = [
        session(),
        session(classification={"id": "classified"}),
        session(status="IN_PROGRESS", statusDescription="Em atendimento"),
        session(endAt="2000-01-01T10:00:00Z"),
        session(companyId="flw-b"),
    ]
    values.append({"id": str(uuid4()), "status": "COMPLETED"})
    calls = transport(client, values, message_list)
    for _ in range(2):
        result = client.post("/api/companies/1/collection/today", headers=headers, json={})
        assert result.status_code == 200
        assert result.json()["collected"] == 1
        assert result.json()["skipped"] == 5
        assert result.json()["messages"] == 1
    assert calls[0].url.params["Status"] == "COMPLETED"
    assert calls[0].url.params["EndAt.After"].endswith("03:00:00+00:00")
    assert calls[1].url.params["OrderDirection"] == "DESCENDING"
    assert calls[1].url.params["PageSize"] == "2"
    assert "/chat/v1/session/" in calls[1].url.path
    with repo.database.connection() as db:
        assert db.execute(select(func.count()).select_from(conversas)).scalar_one() == 1
        assert db.execute(select(func.count()).select_from(mensagens)).scalar_one() == 1
        encrypted = db.execute(select(mensagens.c.conteudo_criptografado)).scalar_one()
        assert "example" not in encrypted
        content = repo.cipher.decrypt(encrypted.encode()).decode()
        assert "Pessoa Teste" not in content and "11999998888" not in content
        assert "[email]" in content
    result = client.get("/api/companies/1/collection/conversations", headers=headers).json()
    assert result["total"] == 1 and result["items"][0]["status"] == "aguardando_ia"
    assert repo.detail(1, result["items"][0]["id"]).history_complete is True


def test_settings_validation_authorization_and_defaults(client, headers):
    path = "/api/companies/1/collection/settings"
    assert client.get(path).status_code == 401
    assert client.get(path, headers=headers).json() == {"message_limit": 10}
    for value in [0, 101, 1.5, "10", True]:
        assert client.put(path, headers=headers, json={"message_limit": value}).status_code == 422
    assert (
        client.put(path, headers=headers, json={"message_limit": 17}).json()["message_limit"] == 17
    )
    assert client.get(path, headers=headers).json()["message_limit"] == 17
    login = client.post("/api/auth/login", json={"usuario": "gestor", "senha": "test-password"})
    restricted = {"Authorization": "Bearer " + login.json()["token"]}
    assert client.get(path, headers=restricted).status_code == 403
    assert (
        client.post("/api/companies/1/collection/today", headers=restricted, json={}).status_code
        == 403
    )
    assert (
        client.post(
            "/api/companies/1/collection/today", headers=headers, json={"day": "2000-01-01"}
        ).status_code
        == 422
    )


def test_failed_messages_preserve_previous_sample(client, headers):
    repo = client.app.state.collection_repository
    candidate = session()
    repo.save(
        1, candidate["id"], {}, [(str(uuid4()), "FROM_HUB", "texto seguro", datetime.now(BRASILIA))]
    )

    def handler(request):
        if request.url.path == "/chat/v2/session":
            return httpx.Response(200, json={"items": [candidate], "hasMorePages": False})
        return httpx.Response(200, json={"items": [{"id": "invalid", "text": "bad"}]})

    client.app.state.collection_service.transport = httpx.MockTransport(handler)
    response = client.post("/api/companies/1/collection/today", headers=headers, json={})
    assert response.json()["failed"] == 1
    with repo.database.connection() as db:
        assert db.execute(select(func.count()).select_from(mensagens)).scalar_one() == 1


def test_inactive_company_allows_manual_collection_with_token(client, headers):
    with client.app.state.database.connection() as db:
        db.execute(update(empresas).where(empresas.c.id == 1).values(ativo=0))
    calls = transport(client, [])
    service = client.app.state.collection_service
    with pytest.raises(AppError, match="Ative a empresa"):
        asyncio.run(service.collect(1, 1, None, "automatic-test"))
    assert not calls
    assert (
        client.post("/api/companies/1/collection/today", headers=headers, json={}).status_code
        == 200
    )
    assert len(calls) == 1
    with client.app.state.database.connection() as db:
        db.execute(update(empresas).where(empresas.c.id == 1).values(flw_token=None))
    assert (
        client.post("/api/companies/1/collection/today", headers=headers, json={}).status_code
        == 409
    )
    assert len(calls) == 1


def test_coarse_personal_data_masking():
    assert (
        redact("Nome Teste: 123.456.789-00; a@b.com", ["Nome Teste"])
        == "[nome]: [dado pessoal]; [email]"
    )


@pytest.mark.asyncio
async def test_retries_and_circuit(client, monkeypatch):
    sleeps = []

    async def sleep(delay):
        sleeps.append(delay)

    monkeypatch.setattr("src.services.flw_collection.asyncio.sleep", sleep)
    service = client.app.state.collection_service
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(503)

    from src.core.errors import AppError

    async with httpx.AsyncClient(
        base_url="https://api.wts.chat", transport=httpx.MockTransport(handler)
    ) as external:
        for _ in range(3):
            with pytest.raises(AppError):
                await service.get(external, "/chat/v2/session", {}, 1)
        assert len(calls) == 9
        with pytest.raises(AppError):
            await service.get(external, "/chat/v2/session", {}, 1)
        assert len(calls) == 9 and sleeps == [1, 2] * 3


def test_native_company_creation_encrypts_flw_credentials(client):
    from src.services.auth import hash_password

    native = client.app.state.native_repository
    native.create_first_admin("new-admin", hash_password("new-admin-pass-123"))
    login = client.post(
        "/api/auth/login",
        json={
            "usuario": "new-admin",
            "senha": "new-admin-pass-123",
            "origem": "local",
        },
    )
    headers = {"Authorization": "Bearer " + login.json()["token"]}
    payload = {
        "nome": "Empresa com FLW",
        "flw_company_id": str(uuid4()),
        "flw_token": "synthetic-credential",
    }
    response = client.post("/api/companies", headers=headers, json=payload)
    assert response.status_code == 201
    company = response.json()
    assert company["flw_token_configurado"] is True
    assert "synthetic-credential" not in response.text and "flw_token" not in company
    assert company["slug"].startswith("empresa-com-flw-")
    with native.database.connection() as db:
        raw = db.execute(
            select(empresas.c.flw_token).where(empresas.c.id == company["id"])
        ).scalar_one()
    assert raw != payload["flw_token"]
    assert (
        native.runtime_connection(company["id"]).flw_token.get_secret_value()
        == payload["flw_token"]
    )
    duplicate = client.post("/api/companies", headers=headers, json=payload)
    assert duplicate.status_code == 409
    for changes in [
        {"flw_token": "with spaces"},
        {"flw_token": "line\nbreak"},
        {"flw_company_id": ""},
    ]:
        assert (
            client.post("/api/companies", headers=headers, json=payload | changes).status_code
            == 422
        )


def test_filters_encrypted_conversations_before_pagination(client, headers):
    repo = client.app.state.collection_repository
    for index, name, phone, ended in (
        (1, "João Alves", "+55|11 91234-0000", "2026-11-28T02:59:00Z"),
        (2, "João Silva", "+55|11 91234-0000", "2026-11-28T03:00:00Z"),
        (3, "João Souza", "11912340000", "2026-11-29T02:59:00Z"),
        (4, "João Melo", "21999990000", "2026-11-28T18:00:00Z"),
    ):
        repo.save(
            1, f"filter-{index}", {"nome": name, "telefone": phone, "encerrada_em": ended}, []
        )
    path = "/api/companies/1/collection/conversations"
    filters = {
        "name": "JOAO",
        "phone": "(11) 91234-0000",
        "start": "2026-11-28",
        "end": "2026-11-28",
        "size": 1,
    }
    first = client.get(path, headers=headers, params=filters)
    assert first.status_code == 200, first.text
    assert first.json()["total"] == 2
    assert first.json()["has_next"]
    assert first.json()["items"][0]["nome"] == "João Souza"
    second = client.get(path, headers=headers, params={**filters, "page": 2}).json()
    assert second["items"][0]["nome"] == "João Silva"
    assert not second["has_next"]
    invalid = client.get(path, headers=headers, params={**filters, "start": "2026-11-29"})
    assert invalid.status_code == 422
