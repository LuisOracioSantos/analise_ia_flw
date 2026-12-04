import hashlib
import sqlite3
import time

from src.services.auth import verify_password


def login(client, username="admin", password="test-password"):
    return client.post("/api/auth/login", json={"usuario": username, "senha": password})


def test_login_session_restore_logout(client):
    response = login(client)
    assert response.status_code == 200
    value = response.json()
    assert value["usuario"]["perfil"] == "admin"
    assert value["empresa"] is None
    headers = {"Authorization": "Bearer " + value["token"]}
    assert client.get("/api/auth/me", headers=headers).json()["usuario"] == "admin"
    assert client.post("/api/auth/logout", headers=headers).status_code == 200
    assert client.get("/api/auth/me", headers=headers).status_code == 401


def test_invalid_inactive_and_company_disabled_users(client):
    for user, password in [
        ("admin", "wrong"),
        ("missing", "test-password"),
        ("inativo", "test-password"),
        ("empresa-inativa", "test-password"),
    ]:
        response = login(client, user, password)
        assert response.status_code == 401
        assert response.json()["message"] == "Usuário ou senha inválidos."
        assert password not in response.text


def test_login_rate_limit(client):
    for _ in range(5):
        assert login(client, password="wrong").status_code == 401
    assert login(client).status_code == 429


def test_company_isolation_and_admin_only_configuration(client):
    response = login(client, "gestor")
    assert response.json()["empresa"]["id"] == 1
    headers = {"Authorization": "Bearer " + response.json()["token"]}
    assert client.get("/api/companies", headers=headers).json()["total"] == 1
    assert client.get("/api/companies", headers=headers).json()["items"][0]["id"] == 1
    assert client.get("/api/companies/1", headers=headers).status_code == 200
    for path in (
        "/api/companies/2",
        "/api/companies/2/tabulacoes",
        "/api/companies/2/campos",
        "/api/source",
        "/api/settings/providers",
    ):
        assert client.get(path, headers=headers).status_code == 403
    assert (
        client.put(
            "/api/settings/providers/openai", headers=headers, json={"model": "test-model"}
        ).status_code
        == 403
    )
    assert client.post("/api/settings/providers/openai/test", headers=headers).status_code == 403
    assert client.delete("/api/settings/providers/openai", headers=headers).status_code == 403


def test_session_expiration_and_deactivation(client, settings, source):
    value = login(client).json()
    token = value["token"]
    headers = {"Authorization": "Bearer " + token}
    with sqlite3.connect(settings.app_db_path) as db:
        stored = db.execute("SELECT token_hash FROM auth_sessions").fetchone()[0]
        assert stored == hashlib.sha256(token.encode()).hexdigest()
        assert token.encode() not in settings.app_db_path.read_bytes()
        db.execute("UPDATE auth_sessions SET expires_at=?", (time.time() - 1,))
    assert client.get("/api/auth/me", headers=headers).status_code == 401
    value = login(client).json()
    with sqlite3.connect(source) as db:
        db.execute("UPDATE usuarios SET ativo=0 WHERE usuario='admin'")
    assert (
        client.get(
            "/api/auth/me", headers={"Authorization": "Bearer " + value["token"]}
        ).status_code
        == 401
    )


def test_password_hash_is_compatible_with_scrypt_and_invalid_hashes_fail():
    for stored in ("", "malformed", "salt:not-hex", "a" * 32 + ":" + "ff" * 64):
        assert not verify_password("password", stored)


def test_node_scrypt_vector():
    # Vetor gerado com crypto.scryptSync do projeto de referência.
    stored = (
        "a" * 32
        + ":09726b6ecbaacb9639287c7636c97ef787bb8616e22928560f6db1da21971af417f6fe47c7f3b66e3d1621ca2af1380c3f0790deeb89a5494075bce991d3da1d"
    )
    assert verify_password("test-password", stored)
