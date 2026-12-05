import asyncio
import json
from datetime import datetime
from uuid import uuid4

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError

from src.models.tables import (
    analyses,
    company_ai_settings,
    conversas,
    conversation_classifications,
    conversation_decisions,
)
from src.schemas.settings import ProviderUpdate
from src.services.auth import hash_password
from src.services.flw_collection import BRASILIA


@pytest.fixture
def native_headers(client):
    client.app.state.native_repository.create_first_admin(
        "native-admin", hash_password("native-password-123")
    )
    login = client.post(
        "/api/auth/login",
        json={"usuario": "native-admin", "senha": "native-password-123", "origem": "local"},
    )
    return {"Authorization": "Bearer " + login.json()["token"]}


def prepare(client, headers, provider="openai", *, history_complete=False):
    labels = client.post(
        "/api/companies/1/classifications",
        headers=headers,
        json={"name": "Acordo", "description": "Cliente aceitou negociar."},
    )
    assert labels.status_code == 201
    label_id = labels.json()["id"]
    client.put(
        "/api/companies/1/ai-instructions",
        headers=headers,
        json={"provider": provider, "instructions": "Classifique conforme evidências explícitas."},
    )
    client.app.state.provider_repository.save(
        provider,
        ProviderUpdate(
            model="test-model", api_key=SecretStr("synthetic-provider-key"), enabled=True
        ),
        1,
    )
    reference = str(uuid4())
    client.app.state.collection_repository.save(
        1,
        reference,
        {
            "nome": "Pessoa Teste",
            "telefone": "+5511999990000",
            "operador": "Operador Teste",
            "history_complete": history_complete,
        },
        [
            (
                str(uuid4()),
                "FROM_HUB",
                "Pessoa Teste: aceito negociar. CPF 123.456.789-00, x@example.org",
                datetime.now(BRASILIA),
            ),
            (str(uuid4()), "TO_HUB", "Vamos combinar o acordo.", datetime.now(BRASILIA)),
        ],
    )
    rows = client.get("/api/companies/1/collection/conversations", headers=headers).json()
    return label_id, rows["items"][0]["id"], reference


def mock(client, provider, choice, reason="Cliente aceitou negociar."):
    calls = []

    def handler(request):
        calls.append(request)
        answer = json.dumps({"classification_id": str(choice), "reason": reason})
        if provider == "openai":
            return httpx.Response(
                200,
                json={
                    "status": "completed",
                    "output": [
                        {"type": "message", "content": [{"type": "output_text", "text": answer}]}
                    ],
                },
            )
        return httpx.Response(
            200,
            json={
                "candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": answer}]}}]
            },
        )

    client.app.state.ai_client.transport = httpx.MockTransport(handler)
    return calls


@pytest.mark.parametrize("provider", ["openai", "gemini"])
def test_model_pipeline_privacy_cache_and_results(client, native_headers, provider):
    label, record, _reference = prepare(client, native_headers, provider)
    calls = mock(client, provider, label)
    base = f"/api/companies/1/collection/conversations/{record}"
    response = client.post(base + "/process", headers=native_headers, json={})
    assert response.status_code == 200, response.text
    assert response.json()["decision"]["classification"] == "Acordo"
    assert response.json()["cached"] is False
    body = calls[0].content.decode()
    for private in [
        "Pessoa Teste",
        "+5511999990000",
        "Operador Teste",
        "123.456.789-00",
        "x@example.org",
    ]:
        assert private not in body
    assert "[nome]" in body and "[email]" in body
    assert "synthetic-provider-key" not in str(calls[0].url)
    if provider == "openai":
        assert json.loads(body)["text"]["format"]["strict"] is True
        assert json.loads(body)["store"] is False
    else:
        assert (
            json.loads(body)["generationConfig"]["responseFormat"]["text"]["mimeType"]
            == "APPLICATION_JSON"
        )
    again = client.post(base + "/process", headers=native_headers, json={})
    assert again.json()["cached"] is True and len(calls) == 1
    metrics = client.get("/api/companies/1/collection/metrics", headers=native_headers).json()
    assert metrics == {
        "messages": 2,
        "ai_tabulations": 1,
        "default_tabulations": 0,
        "tabulation_errors": 0,
        "summary_errors": 0,
        "summaries": 0,
        "missing_classification_criteria": 0,
    }
    home = client.get("/api/analyses", headers=native_headers).json()
    assert home["total"] == 1
    row = home["items"][0]
    assert row["nome"] == "Pessoa Teste" and row["telefone"] == "+5511999990000"
    assert row["conversa_registro_id"] == record and row["empresa_id"] == 1
    messages = client.get(base + "/messages?size=1", headers=native_headers).json()
    assert messages["total"] == 2 and messages["has_next"] is True
    assert messages["items"][0]["direction"] == "FROM_HUB"
    assert client.get(base + "/decision", headers=native_headers).json()["provider"] == provider
    with client.app.state.database.connection() as db:
        assert db.execute(select(func.count()).select_from(analyses)).scalar_one() == 1
        raw = db.execute(select(conversas.c.contexto_criptografado)).scalar_one()
        assert "Pessoa Teste" not in raw and "+5511999990000" not in raw
        raw = db.execute(select(company_ai_settings.c.instructions_encrypted)).scalar_one()
        assert "Classifique" not in raw


def test_taxonomy_scoping_and_soft_deactivation(client, native_headers, headers):
    path = "/api/companies/1/classifications"
    one = client.post(path, headers=native_headers, json={"name": "Acordo"}).json()
    assert client.post(path, headers=native_headers, json={"name": "acordo"}).status_code == 409
    assert (
        client.post(
            "/api/companies/2/classifications", headers=native_headers, json={"name": "Acordo"}
        ).status_code
        == 201
    )
    assert client.get(path + "?size=1", headers=native_headers).json()["total"] == 1
    assert (
        client.put(
            f"/api/companies/2/classifications/{one['id']}",
            headers=native_headers,
            json={"name": "Alterado"},
        ).status_code
        == 404
    )
    edited = client.put(
        path + f"/{one['id']}", headers=native_headers, json={"name": "Acordo", "active": False}
    )
    assert edited.status_code == 200 and edited.json()["active"] is False
    token = client.post(
        "/api/auth/login", json={"usuario": "gestor", "senha": "test-password"}
    ).json()["token"]
    restricted = {"Authorization": "Bearer " + token}
    assert client.get("/api/companies/2/classifications", headers=restricted).status_code == 403
    assert client.post(path, headers=restricted, json={"name": "Novo"}).status_code == 403
    assert (
        client.put("/api/companies/1/ai-instructions", headers=restricted, json={}).status_code
        == 403
    )
    assert client.get(path).status_code == 401


def test_foreign_choice_and_failure_preserve_previous_result(client, native_headers):
    label, record, _ = prepare(client, native_headers)
    base = f"/api/companies/1/collection/conversations/{record}"
    mock(client, "openai", label)
    assert client.post(base + "/process", headers=native_headers, json={}).status_code == 200
    mock(client, "openai", 999999)
    failed = client.post(base + "/process", headers=native_headers, json={"reprocess": True})
    assert failed.status_code == 502
    assert (
        client.get(base + "/decision", headers=native_headers).json()["classification_id"] == label
    )
    assert (
        client.get("/api/analyses", headers=native_headers).json()["items"][0]["tabulacao_ia"]
        == "Acordo"
    )
    mock(client, "openai", label, reason="x" * 1001)
    assert (
        client.post(base + "/process", headers=native_headers, json={"reprocess": True}).status_code
        == 502
    )
    for suffix in ["", "/messages", "/decision", "/process"]:
        method = client.post if suffix == "/process" else client.get
        kwargs = {"json": {}} if suffix == "/process" else {}
        assert (
            method(
                f"/api/companies/2/collection/conversations/{record}" + suffix,
                headers=native_headers,
                **kwargs,
            ).status_code
            == 404
        )


def test_unsupported_and_empty_conversation_make_no_call(client, native_headers):
    label, record, reference = prepare(client, native_headers)
    calls = mock(client, "openai", label)
    base = f"/api/companies/1/collection/conversations/{record}"
    client.app.state.collection_repository.save(1, reference, {}, [])
    assert client.post(base + "/process", headers=native_headers, json={}).status_code == 409
    client.put(
        f"/api/companies/1/classifications/{label}",
        headers=native_headers,
        json={"name": "Acordo", "description": "Acordo confirmado.", "is_default": True},
    )
    result = client.post(base + "/process", headers=native_headers, json={})
    assert result.status_code == 200 and result.json()["decision"]["provider"] == "local"
    assert not calls


def test_sample_change_invalidates_result_but_identical_recollection_preserves_it(
    client, native_headers
):
    label, record, reference = prepare(client, native_headers)
    repo = client.app.state.collection_repository
    info = {"nome": "Pessoa Teste", "telefone": "+5511999990000", "operador": "Operador Teste"}
    items = [
        (str(uuid4()), "FROM_HUB", "Aceito negociar", datetime.now(BRASILIA)),
        (str(uuid4()), "TO_HUB", "Vamos combinar", datetime.now(BRASILIA)),
    ]
    repo.save(1, reference, info, items)
    mock(client, "openai", label)
    path = f"/api/companies/1/collection/conversations/{record}/process"
    assert client.post(path, headers=native_headers, json={}).status_code == 200
    repo.save(1, reference, info, items)
    assert client.get("/api/analyses", headers=native_headers).json()["total"] == 1
    assert (
        client.get("/api/companies/1/collection/conversations", headers=native_headers).json()[
            "items"
        ][0]["status"]
        == "classificada"
    )
    repo.save(
        1,
        reference,
        info,
        [
            (str(uuid4()), "FROM_HUB", "Não aceito", datetime.now(BRASILIA)),
            (str(uuid4()), "TO_HUB", "Entendido", datetime.now(BRASILIA)),
        ],
    )
    assert client.get("/api/analyses", headers=native_headers).json()["total"] == 0
    with repo.database.connection() as db:
        assert (
            db.execute(select(func.count()).select_from(conversation_decisions)).scalar_one() == 0
        )


def test_uncertain_model_signals_review_without_inventing_label(client, native_headers):
    _, record, _ = prepare(client, native_headers)
    mock(client, "openai", 0, reason="Não há evidências suficientes.")
    response = client.post(
        f"/api/companies/1/collection/conversations/{record}/process",
        headers=native_headers,
        json={},
    )
    assert response.status_code == 200
    assert response.json()["decision"]["classification_id"] is None
    assert (
        client.get("/api/companies/1/collection/conversations", headers=native_headers).json()[
            "items"
        ][0]["status"]
        == "revisar"
    )


def test_default_classification_is_unique_per_company_and_used_for_uncertain_answer(
    client, native_headers
):
    first, record, _ = prepare(client, native_headers)
    path = "/api/companies/1/classifications"
    fallback = client.post(
        path,
        headers=native_headers,
        json={
            "name": "Revisão geral",
            "description": "Caso sem evidência suficiente.",
            "is_default": True,
        },
    )
    assert fallback.status_code == 201, fallback.text
    fallback_id = fallback.json()["id"]
    assert fallback.json()["is_default"] is True
    assert (
        client.post(
            path,
            headers=native_headers,
            json={"name": "Inativa", "active": False, "is_default": True},
        ).status_code
        == 422
    )
    mock(client, "openai", 0, reason="Não há evidências suficientes.")
    process_path = f"/api/companies/1/collection/conversations/{record}/process"
    result = client.post(process_path, headers=native_headers, json={})
    assert result.status_code == 200, result.text
    assert result.json()["decision"]["classification_id"] == fallback_id
    assert result.json()["decision"]["classification"] == "Revisão geral"
    assert "padrão" in result.json()["decision"]["reason"].lower()
    switched = client.put(
        f"{path}/{first}",
        headers=native_headers,
        json={"name": "Acordo", "description": "Acordo confirmado.", "is_default": True},
    )
    assert switched.status_code == 200, switched.text
    items = client.get(path, headers=native_headers).json()["items"]
    assert [item["id"] for item in items if item["is_default"]] == [first]
    with pytest.raises(IntegrityError), client.app.state.database.engine.begin() as db:
        db.execute(
            update(conversation_classifications)
            .where(conversation_classifications.c.id == fallback_id)
            .values(is_default=1)
        )
    assert client.post(process_path, headers=native_headers, json={}).json()["cached"] is False
    assert (
        client.get("/api/companies/2/classifications", headers=native_headers).json()["items"] == []
    )


def test_short_or_one_sided_conversation_uses_default_without_calling_ai(client, native_headers):
    label, record, _ = prepare(client, native_headers)
    base = "/api/companies/1"
    configured = client.put(
        base + "/collection/ai-threshold",
        headers=native_headers,
        json={"minimum_messages_for_ai": 10},
    )
    assert configured.status_code == 200
    assert configured.json()["minimum_messages_for_ai"] == 10
    assert client.get(base + "/collection/ai-threshold", headers=native_headers).json() == {
        "minimum_messages_for_ai": 10
    }
    calls = mock(client, "openai", label)
    path = base + f"/collection/conversations/{record}/process"
    assert client.post(path, headers=native_headers, json={}).status_code == 409
    assert calls == []
    client.put(
        base + f"/classifications/{label}",
        headers=native_headers,
        json={"name": "Acordo", "description": "Acordo confirmado.", "is_default": True},
    )
    result = client.post(path, headers=native_headers, json={})
    assert result.status_code == 200, result.text
    assert result.json()["decision"]["classification_id"] == label
    assert result.json()["decision"]["model"] == "regra-local"
    assert calls == []
    assert client.post(path, headers=native_headers, json={}).json()["cached"] is True

    reference = str(uuid4())
    client.app.state.collection_repository.save(
        1,
        reference,
        {"nome": "Contato", "operador": "Operador"},
        [
            (str(uuid4()), "TO_HUB", f"Mensagem {index}", datetime.now(BRASILIA))
            for index in range(11)
        ],
    )
    rows = client.get(base + "/collection/conversations", headers=native_headers).json()["items"]
    one_sided = next(row["id"] for row in rows if row["id"] != record)
    result = client.post(
        base + f"/collection/conversations/{one_sided}/process",
        headers=native_headers,
        json={},
    )
    assert result.status_code == 200 and result.json()["decision"]["model"] == "regra-local"
    assert calls == []


def test_ai_is_used_only_above_configured_interaction_limit(client, native_headers):
    label, _, _ = prepare(client, native_headers)
    base = "/api/companies/1"
    client.put(
        base + "/collection/ai-threshold",
        headers=native_headers,
        json={"minimum_messages_for_ai": 10},
    )
    client.put(
        base + f"/classifications/{label}",
        headers=native_headers,
        json={"name": "Acordo", "description": "Acordo confirmado.", "is_default": True},
    )
    calls = mock(client, "openai", label)
    client.app.state.collection_repository.save(
        1,
        str(uuid4()),
        {"nome": "Contato", "operador": "Operador"},
        [
            (
                str(uuid4()),
                "FROM_HUB" if index % 2 else "TO_HUB",
                f"Mensagem {index}",
                datetime.now(BRASILIA),
            )
            for index in range(10)
        ],
    )
    rows = client.get(base + "/collection/conversations", headers=native_headers).json()["items"]
    boundary = next(row["id"] for row in rows if row["messages"] == 10)
    result = client.post(
        base + f"/collection/conversations/{boundary}/process",
        headers=native_headers,
        json={},
    )
    assert result.status_code == 200 and result.json()["decision"]["provider"] == "local"
    assert calls == []
    client.app.state.collection_repository.save(
        1,
        str(uuid4()),
        {"nome": "Contato", "operador": "Operador"},
        [
            (
                str(uuid4()),
                "FROM_HUB" if index % 2 else "TO_HUB",
                f"Mensagem {index}",
                datetime.now(BRASILIA),
            )
            for index in range(11)
        ],
    )
    rows = client.get(base + "/collection/conversations", headers=native_headers).json()["items"]
    record = next(row["id"] for row in rows if row["messages"] == 11)
    result = client.post(
        base + f"/collection/conversations/{record}/process",
        headers=native_headers,
        json={},
    )
    assert result.status_code == 200, result.text
    assert result.json()["decision"]["model"] == "test-model"
    assert len(calls) == 1


def test_provider_unavailability_retries_without_discarding_decision(
    client, native_headers, monkeypatch
):
    label, record, _ = prepare(client, native_headers)
    mock(client, "openai", label)
    path = f"/api/companies/1/collection/conversations/{record}/process"
    assert client.post(path, headers=native_headers, json={}).status_code == 200
    delays = []

    async def sleep(delay):
        delays.append(delay)

    monkeypatch.setattr("src.ai.classifier.asyncio.sleep", sleep)
    calls = []

    def unavailable(request):
        calls.append(request)
        return httpx.Response(503)

    client.app.state.ai_client.transport = httpx.MockTransport(unavailable)
    for _ in range(3):
        assert (
            client.post(path, headers=native_headers, json={"reprocess": True}).status_code == 503
        )
    assert len(calls) == 9 and delays == [1, 2] * 3
    assert client.post(path, headers=native_headers, json={"reprocess": True}).status_code == 503
    assert len(calls) == 9
    assert (
        client.get("/api/analyses", headers=native_headers).json()["items"][0]["tabulacao_ia"]
        == "Acordo"
    )


def test_gemini_model_not_available_explains_404_without_leaking_upstream_body(
    client, native_headers
):
    _, record, _ = prepare(client, native_headers, "gemini")
    client.app.state.ai_client.transport = httpx.MockTransport(
        lambda request: httpx.Response(404, json={"error": {"message": "PRIVATE_UPSTREAM_DATA"}})
    )
    response = client.post(
        f"/api/companies/1/collection/conversations/{record}/process",
        headers=native_headers,
        json={},
    )
    assert response.status_code == 422
    assert response.json()["message"] == (
        "O modelo Gemini não está disponível para esta chave. Escolha um modelo acessível em Provedores de IA e teste a conexão."
    )
    assert "PRIVATE_UPSTREAM_DATA" not in response.text


def test_integrator_user_reads_only_mapped_native_history(client, native_headers):
    label, record, _ = prepare(client, native_headers)
    mock(client, "openai", label)
    base = f"/api/companies/1/collection/conversations/{record}"
    assert client.post(base + "/process", headers=native_headers, json={}).status_code == 200
    token = client.post(
        "/api/auth/login", json={"usuario": "gestor", "senha": "test-password"}
    ).json()["token"]
    headers = {"Authorization": "Bearer " + token}
    assert client.get(base + "/messages", headers=headers).status_code == 200
    results = client.get("/api/analyses", headers=headers).json()
    assert results["total"] == 1 and results["items"][0]["conversa_registro_id"] == record
    assert (
        client.get(
            f"/api/companies/2/collection/conversations/{record}/messages", headers=headers
        ).status_code
        == 403
    )
    assert client.post(base + "/process", headers=headers, json={}).status_code == 403


@pytest.mark.parametrize("provider", ["openai", "gemini"])
def test_content_and_active_company_options_are_automatic(client, native_headers, provider):
    label, record, _ = prepare(client, native_headers, provider)
    disabled = client.post(
        "/api/companies/1/classifications",
        headers=native_headers,
        json={"name": "Inativa", "description": "Critério arquivado.", "active": False},
    ).json()["id"]
    foreign = client.post(
        "/api/companies/2/classifications", headers=native_headers, json={"name": "Outra empresa"}
    ).json()["id"]
    path = "/api/companies/1/ai-instructions"
    content = "Atendimento de negociação de contratos da empresa."
    response = client.put(
        path,
        headers=native_headers,
        json={"provider": provider, "instructions": "", "content": content},
    )
    assert response.status_code == 200 and response.json()["content"] == content
    assert (
        client.get("/api/companies/2/ai-instructions", headers=native_headers).json()["content"]
        == ""
    )
    calls = mock(client, provider, label)
    process_path = f"/api/companies/1/collection/conversations/{record}/process"
    assert client.post(process_path, headers=native_headers, json={}).status_code == 200
    payload = json.loads(calls[0].content)
    user_text = (
        payload["input"] if provider == "openai" else payload["contents"][0]["parts"][0]["text"]
    )
    sent = json.loads(user_text)
    assert sent["content"] == content
    assert [option["id"] for option in sent["classifications"]] == [str(label)]
    assert str(disabled) not in [option["id"] for option in sent["classifications"]]
    assert str(foreign) not in [option["id"] for option in sent["classifications"]]
    assert sent["classifications"][0]["name"] == "Acordo"
    assert "description" in sent["classifications"][0]
    assert client.post(process_path, headers=native_headers, json={}).json()["cached"] is True
    client.put(
        path,
        headers=native_headers,
        json={"provider": provider, "content": "Novo contexto de negócio."},
    )
    assert client.post(process_path, headers=native_headers, json={}).json()["cached"] is False
    assert len(calls) == 2
    active = client.get(
        "/api/companies/1/classifications?active_only=true&size=1", headers=native_headers
    ).json()
    assert active["total"] == 1 and active["items"][0]["id"] == label
    from src.models.tables import company_ai_context

    with client.app.state.database.connection() as db:
        raw = db.execute(select(company_ai_context.c.content_encrypted)).scalar_one()
    assert "Novo contexto" not in raw
    client.put(
        path,
        headers=native_headers,
        json={"provider": provider, "instructions": "Novas instruções."},
    )
    assert client.get(path, headers=native_headers).json()["content"] == "Novo contexto de negócio."


def test_ai_content_route_preserves_company_instructions(client, native_headers):
    instructions_path = "/api/companies/1/ai-instructions"
    content_path = "/api/companies/1/ai-content"
    assert (
        client.put(
            instructions_path,
            headers=native_headers,
            json={"provider": "gemini", "instructions": "Critérios específicos."},
        ).status_code
        == 200
    )
    response = client.put(
        content_path,
        headers=native_headers,
        json={"content": "Negociação de contratos."},
    )
    assert response.status_code == 200
    assert response.json() == {"content": "Negociação de contratos."}
    assert client.get(content_path, headers=native_headers).json() == response.json()
    assert client.get(instructions_path, headers=native_headers).json() == {
        "provider": "gemini",
        "instructions": "Critérios específicos.",
        "content": "Negociação de contratos.",
    }
    assert client.get("/api/companies/2/ai-content", headers=native_headers).json() == {
        "content": ""
    }
    assert client.put(content_path, headers=native_headers, json={"content": ""}).status_code == 200
    assert (
        client.get(instructions_path, headers=native_headers).json()["instructions"]
        == "Critérios específicos."
    )


def test_summary_settings_defaults_and_round_trip(client, native_headers):
    path = "/api/companies/1/ai-summary"
    initial = client.get(path, headers=native_headers)
    assert initial.status_code == 200
    assert initial.json() == {"enabled": False, "minimum_messages": 5, "instructions": ""}
    value = {"enabled": True, "minimum_messages": 12, "instructions": "Resuma as pendências."}
    saved = client.put(path, headers=native_headers, json=value)
    assert saved.status_code == 200
    assert client.get(path, headers=native_headers).json() == value
    invalid = client.put(path, headers=native_headers, json={**value, "minimum_messages": 0})
    assert invalid.status_code == 422


@pytest.mark.parametrize("history_complete", [False, True])
@pytest.mark.parametrize("minimum, expected", [(2, "O cliente aceitou negociar."), (3, None)])
def test_summary_after_classification_uses_complete_paginated_history(
    client, native_headers, monkeypatch, minimum, expected, history_complete
):
    label, record, _ = prepare(client, native_headers, history_complete=history_complete)
    preferences = {"enabled": True, "minimum_messages": minimum, "instructions": "Resuma o acordo."}
    assert (
        client.put(
            "/api/companies/1/ai-summary", headers=native_headers, json=preferences
        ).status_code
        == 200
    )
    classifier = client.app.state.conversation_classifier
    stages = []

    async def structured(
        _provider, _model, _timeout, _request_id, _system, user, _schema, name, _company_id
    ):
        stages.append(name)
        if name == "conversation_summary":
            assert classifier.repository.decision(1, record).classification_id == label
            assert json.loads(user)["messages"][-1]["text"] == (
                "Vamos combinar o acordo." if history_complete else "Aceito negociar."
            )
            answer = {"summary": "O cliente aceitou negociar."}
        else:
            answer = {"classification_id": str(label), "reason": "Cliente aceitou negociar."}
        return {
            "status": "completed",
            "output": [
                {
                    "type": "message",
                    "content": [{"type": "output_text", "text": json.dumps(answer)}],
                }
            ],
        }

    pages = []

    async def flw_get(_client, _path, params, company_id):
        assert company_id == 1
        page = params["PageNumber"]
        pages.append(page)
        return {
            "hasMorePages": page == 1,
            "items": [
                {
                    "id": str(uuid4()),
                    "direction": "FROM_HUB",
                    "text": "Primeira mensagem." if page == 1 else "Aceito negociar.",
                }
            ],
        }

    monkeypatch.setattr(client.app.state.ai_client, "structured_request", structured)
    monkeypatch.setattr(
        client.app.state.collection_service.native,
        "runtime_connection",
        lambda _: type("Connection", (), {"flw_token": SecretStr("test-token")})(),
    )
    monkeypatch.setattr(client.app.state.collection_service, "get", flw_get)
    base = f"/api/companies/1/collection/conversations/{record}"
    response = client.post(base + "/process", headers=native_headers, json={})
    assert response.status_code == 200, response.text
    assert response.json()["decision"]["summary"] is None
    assert stages == ["conversation_classification"]
    assert pages == []
    worker = client.app.state.summary_worker
    assert asyncio.run(worker.run_once()) is True
    assert asyncio.run(worker.run_once()) is False
    assert client.get(base + "/decision", headers=native_headers).json()["summary"] == expected
    assert client.get("/api/companies/1/collection/metrics", headers=native_headers).json()[
        "summaries"
    ] == int(expected is not None)
    assert client.post(base + "/process", headers=native_headers, json={}).json()["cached"] is True
    assert stages == ["conversation_classification"] + (
        ["conversation_summary"] if expected else []
    )
    assert pages == ([] if history_complete else [1, 2])


def test_missing_criteria_blocks_tabulation_until_completed(client, native_headers):
    label_id, conversation_id, _ = prepare(client, native_headers)
    root = "/api/companies/1"
    response = client.post(
        root + "/classifications", headers=native_headers, json={"name": "Pendente"}
    )
    assert response.status_code == 201
    pending = response.json()["id"]
    calls = mock(client, "openai", label_id)
    path = f"{root}/collection/conversations/{conversation_id}/process"
    blocked = client.post(path, headers=native_headers, json={})
    assert blocked.status_code == 409 and "critérios" in blocked.json()["message"]
    assert not calls
    metrics = client.get(root + "/collection/metrics", headers=native_headers).json()
    assert metrics["missing_classification_criteria"] == 1
    assert metrics["tabulation_errors"] == 0
    response = client.put(
        f"{root}/classifications/{pending}",
        headers=native_headers,
        json={"name": "Pendente", "description": "O cliente pediu retorno."},
    )
    assert response.status_code == 200
    assert client.post(path, headers=native_headers, json={}).status_code == 200
    assert len(calls) == 1
