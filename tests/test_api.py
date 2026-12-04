import sqlite3


def test_admin_authentication_required(client, headers):
    assert client.get("/api/companies").status_code == 401
    assert client.get("/api/settings/providers", headers=headers).status_code == 200
    assert client.get("/health").status_code == 200


def test_secrets_never_leave_api(client, headers):
    combined = ""
    for path in (
        "/api/companies",
        "/api/companies/1",
        "/api/companies/1/tabulacoes",
        "/api/companies/1/campos",
    ):
        response = client.get(path, headers=headers)
        assert response.status_code == 200
        combined += response.text
    for secret in (
        "FLW_SECRET",
        "OTHER_SECRET",
        "CRM_SECRET",
        "MISPLACED_SECRET",
        "sensitive-login",
    ):
        assert secret not in combined
    value = client.get("/api/companies/1", headers=headers).json()
    assert value["flw_token_configurado"] == 1
    assert value["crm"]["segredos_configurados"]
    assert value["crm"]["configuracao"]["limiteLoteHora"] == 50


def test_api_validation_omits_raw_input(client, headers):
    secret = "SECRET WITH SPACES"
    response = client.put(
        "/api/settings/providers/openai",
        headers=headers,
        json={"model": "good-model", "api_key": secret},
    )
    assert response.status_code == 422 and secret not in response.text
    assert response.json()["message"] == "A chave de API não pode conter espaços internos e deve ter entre 10 e 512 caracteres."
    assert client.get("/api/companies?size=999", headers=headers).status_code == 422
    assert client.get("/api/companies?page=1&page=2", headers=headers).status_code == 400
    assert (
        client.put(
            "/api/settings/providers/unknown", headers=headers, json={"model": "good"}
        ).status_code
        == 422
    )


def test_gemini_key_with_pasted_outer_whitespace_is_saved(client, headers):
    key = "synthetic-gemini-api-key"
    response = client.put(
        "/api/settings/providers/gemini",
        headers=headers,
        json={"model": "gemini-2.5-flash", "api_key": f"\n {key} \n", "enabled": True},
    )
    assert response.status_code == 200
    assert response.json()["has_api_key"]
    assert client.app.state.provider_repository.key("gemini") == key
    assert key not in response.text


def test_key_encryption_preservation_and_delete(client, settings, headers):
    key = "synthetic-provider-key"
    path = "/api/settings/providers/openai"
    response = client.put(
        path, headers=headers, json={"model": "model-a", "api_key": key, "enabled": True}
    )
    assert response.status_code == 200 and response.json()["has_api_key"]
    assert key not in response.text
    assert key.encode() not in settings.app_db_path.read_bytes()
    response = client.put(path, headers=headers, json={"model": "model-b", "enabled": False})
    assert response.status_code == 200
    assert client.app.state.provider_repository.key("openai") == key
    assert client.delete(path, headers=headers).status_code == 204
    assert not client.get("/api/settings/providers", headers=headers).json()[0]["has_api_key"]


def test_enable_requires_key_and_test_requires_configuration(client, headers):
    assert (
        client.put(
            "/api/settings/providers/gemini",
            headers=headers,
            json={"model": "model", "enabled": True},
        ).status_code
        == 409
    )
    assert client.post("/api/settings/providers/gemini/test", headers=headers).status_code == 409


def test_imported_crm_is_not_affected_by_source_changes(client, headers, source):
    with sqlite3.connect(source) as db:
        db.execute("UPDATE crms SET segredos_json='not-json-SECRET' WHERE id=1")
    response = client.get("/api/companies/1", headers=headers)
    assert response.status_code == 200
    assert "SECRET" not in response.text


def test_security_headers_and_rate_limit(client, headers):
    response = client.get("/api/session", headers=headers)
    assert response.headers["x-request-id"]
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
    for _ in range(88):
        client.get("/api/session", headers=headers)
    response = client.get("/api/session", headers=headers)
    assert response.status_code == 429
    assert response.headers["retry-after"] == "60"
