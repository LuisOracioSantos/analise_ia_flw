from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import insert, select

from src.core.config import Settings
from src.main import create_app
from src.models.tables import empresas, usuarios
from src.services.auth import hash_password


def local_settings(tmp_path, **kwargs):
    return Settings(
        _env_file=None,
        environment="test",
        database_url=SecretStr("sqlite+pysqlite:///" + str(tmp_path / "primary.db")),
        encryption_key=SecretStr(Fernet.generate_key().decode()),
        auth_mode="local",
        **kwargs,
    )


def test_local_login_and_ai_work_without_sqlite(tmp_path):
    config = local_settings(tmp_path, initial_admin_password=SecretStr("local-password-123"))
    with TestClient(create_app(config)) as client:
        value = client.post(
            "/api/auth/login", json={"usuario": "admin", "senha": "local-password-123"}
        ).json()
        headers = {"Authorization": "Bearer " + value["token"]}
        assert value["usuario"]["origem"] == "local"
        assert client.get("/api/companies", headers=headers).json()["total"] == 0
        assert (
            client.put(
                "/api/settings/providers/openai",
                headers=headers,
                json={"model": "model-a", "api_key": "synthetic-api-key"},
            ).status_code
            == 200
        )
        assert client.get("/api/analyses", headers=headers).json()["items"] == []
        assert not client.get("/api/auth/context").json()["integrator_configured"]


def test_missing_optional_sqlite_does_not_block_local_login(tmp_path):
    config = local_settings(
        tmp_path,
        source_db_path=tmp_path / "missing.db",
        initial_admin_password=SecretStr("local-password-123"),
    )
    with TestClient(create_app(config)) as client:
        response = client.post(
            "/api/auth/login", json={"usuario": "admin", "senha": "local-password-123"}
        )
        assert response.status_code == 200
        headers = {"Authorization": "Bearer " + response.json()["token"]}
        status = client.get("/api/source", headers=headers).json()
        assert (
            status["connected"]
            and status["integrator_configured"]
            and not status["integrator_connected"]
        )
        assert client.get("/health").status_code == 200
        assert (
            client.post(
                "/api/auth/login",
                json={"usuario": "admin", "senha": "local-password-123", "origem": "integrador"},
            ).status_code
            == 503
        )
    assert not config.source_db_path.exists()


def test_bootstrap_preserves_admin_and_data(tmp_path):
    config = local_settings(tmp_path, initial_admin_password=SecretStr("original-password-123"))
    with TestClient(create_app(config)) as client, client.app.state.database.connection() as db:
        db.execute(insert(empresas).values(nome="Empresa local", slug="local"))
        original = db.execute(select(usuarios.c.senha_hash)).scalar_one()
    config.initial_admin_password = SecretStr("changed-password-123")
    with TestClient(create_app(config)) as client:
        assert (
            client.post(
                "/api/auth/login", json={"usuario": "admin", "senha": "original-password-123"}
            ).status_code
            == 200
        )
        assert (
            client.post(
                "/api/auth/login", json={"usuario": "admin", "senha": "changed-password-123"}
            ).status_code
            == 401
        )
        with client.app.state.database.connection() as db:
            assert db.execute(select(empresas.c.nome)).scalar_one() == "Empresa local"
            assert db.execute(select(usuarios.c.senha_hash)).scalar_one() == original


def test_admin_created_through_local_configurator_can_login_without_restart(tmp_path):
    config = local_settings(tmp_path)
    with TestClient(create_app(config)) as client:
        assert client.get("/api/auth/context").json()["setup_required"]
        assert client.app.state.native_repository.create_first_admin(
            "chosen", hash_password("chosen-password-123")
        )
        assert (
            client.post(
                "/api/auth/login", json={"usuario": "chosen", "senha": "chosen-password-123"}
            ).status_code
            == 200
        )
        assert not client.get("/api/auth/context").json()["setup_required"]


def test_native_company_and_user_api_do_not_need_integrator(tmp_path):
    config = local_settings(tmp_path, initial_admin_password=SecretStr("local-password-123"))
    with TestClient(create_app(config)) as client:
        token = client.post(
            "/api/auth/login", json={"usuario": "admin", "senha": "local-password-123"}
        ).json()["token"]
        headers = {"Authorization": "Bearer " + token}
        company = client.post(
            "/api/companies",
            headers=headers,
            json={"nome": "Empresa local", "slug": "empresa-local"},
        )
        assert company.status_code == 201
        identifier = company.json()["id"]
        user = client.post(
            "/api/users",
            headers=headers,
            json={
                "nome": "Gestor",
                "usuario": "gestor",
                "senha": "gestor-password-123",
                "perfil": "gestor",
                "empresa_id": identifier,
            },
        )
        assert user.status_code == 201
        token = client.post(
            "/api/auth/login", json={"usuario": "gestor", "senha": "gestor-password-123"}
        ).json()["token"]
        headers = {"Authorization": "Bearer " + token}
        assert client.get("/api/companies", headers=headers).json()["total"] == 1
        assert client.get("/api/integrator/companies", headers=headers).status_code == 403


def test_initial_password_is_ignored_after_admin_already_exists(tmp_path):
    config = local_settings(tmp_path, initial_admin_password=SecretStr("original-password-123"))
    with TestClient(create_app(config)):
        pass
    config.initial_admin_password = SecretStr("short")
    with TestClient(create_app(config)) as client:
        assert (
            client.post(
                "/api/auth/login", json={"usuario": "admin", "senha": "original-password-123"}
            ).status_code
            == 200
        )
