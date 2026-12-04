import sqlite3

from src.repositories.analyses import AnalysisRepository
from src.schemas.analyses import AnalysisResult


def result(company=1, conversation="conversation-a", **kwargs):
    return AnalysisResult(
        empresa_id=company,
        conversa_id=conversation,
        nome="Cliente de teste",
        telefone="+5511999990000",
        operador="Operador de teste",
        tabulacao_ia=kwargs.get("tabulacao", "Acordo realizado"),
        provedor="openai",
        modelo="test-model",
    )


def test_results_are_paginated_and_ciphered(client, headers, settings):
    repository = client.app.state.analysis_repository
    repository.save_result(result())
    repository.save_result(result(conversation="conversation-b"))
    response = client.get("/api/analyses?size=1", headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 2 and body["has_next"] and len(body["items"]) == 1
    assert body["items"][0]["nome"] == "Cliente de teste"
    assert body["items"][0]["telefone"] == "+5511999990000"
    assert body["items"][0]["operador"] == "Operador de teste"
    assert body["items"][0]["tabulacao_ia"] == "Acordo realizado"
    assert set(body["items"][0]) == {"id", "nome", "telefone", "operador", "tabulacao_ia"}
    content = settings.app_db_path.read_bytes()
    for value in (b"Cliente de teste", b"+5511999990000", b"Operador de teste"):
        assert value not in content
    with sqlite3.connect(settings.app_db_path) as db:
        encrypted = db.execute(
            "SELECT dados_criptografados FROM analises_conversas LIMIT 1"
        ).fetchone()[0]
        assert "Acordo realizado" not in encrypted
    assert not client.get("/api/analyses?size=1&page=2", headers=headers).json()["has_next"]


def test_reanalysis_updates_result_without_duplicate(client, headers):
    repository = client.app.state.analysis_repository
    repository.save_result(result())
    repository.save_result(result(tabulacao="Boleto enviado"))
    body = client.get("/api/analyses", headers=headers).json()
    assert body["total"] == 1
    assert body["items"][0]["tabulacao_ia"] == "Boleto enviado"


def test_company_and_source_boundaries(client, headers):
    repository = client.app.state.analysis_repository
    repository.save_result(result(company=1))
    repository.save_result(result(company=2, conversation="private-b"))
    other = AnalysisRepository(client.app.state.provider_repository, "another-source")
    other.save_result(result(conversation="another-source"))
    assert client.get("/api/analyses", headers=headers).json()["total"] == 2
    token = client.post(
        "/api/auth/login", json={"usuario": "gestor", "senha": "test-password"}
    ).json()["token"]
    response = client.get("/api/analyses", headers={"Authorization": "Bearer " + token})
    assert response.status_code == 200 and response.json()["total"] == 1


def test_unassigned_non_admin_sees_no_records(client, source):
    client.app.state.analysis_repository.save_result(result())
    with sqlite3.connect(source) as db:
        db.execute("UPDATE usuarios SET empresa_id=NULL WHERE usuario='gestor'")
    token = client.post(
        "/api/auth/login", json={"usuario": "gestor", "senha": "test-password"}
    ).json()["token"]
    assert (
        client.get("/api/analyses", headers={"Authorization": "Bearer " + token}).json()["total"]
        == 0
    )


def test_empty_results_authentication_and_pagination_bounds(client, headers):
    assert client.get("/api/analyses").status_code == 401
    assert client.get("/api/analyses", headers=headers).json()["items"] == []
    assert client.get("/api/analyses?size=101", headers=headers).status_code == 422
    assert client.get("/api/analyses?page=0", headers=headers).status_code == 422
    # Nenhuma inserção manual fica disponível como se tivesse sido produzida por IA.
    assert client.post("/api/analyses", headers=headers, json={}).status_code == 405


def test_corrupt_ciphertext_does_not_leak_data(client, headers, settings):
    client.app.state.analysis_repository.save_result(result())
    with sqlite3.connect(settings.app_db_path) as db:
        db.execute("UPDATE analises_conversas SET dados_criptografados='secret-invalid-data'")
    response = client.get("/api/analyses", headers=headers)
    assert response.status_code == 409
    assert "secret-invalid-data" not in response.text
