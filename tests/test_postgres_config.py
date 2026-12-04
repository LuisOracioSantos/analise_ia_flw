import importlib.util

import pytest
from cryptography.fernet import Fernet
from dotenv import dotenv_values
from pydantic import SecretStr, ValidationError

from src.core.config import ROOT, Settings


def test_production_never_falls_back_to_own_sqlite():
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            database_url=SecretStr("sqlite+pysqlite:///:memory:"),
            encryption_key=SecretStr(Fernet.generate_key().decode()),
        )


def test_invalid_url_does_not_print_password():
    secret = "private-url-password"
    with pytest.raises(ValidationError) as caught:
        Settings(
            _env_file=None,
            database_url=SecretStr("invalid://user:" + secret + "@host/db"),
            encryption_key=SecretStr(Fernet.generate_key().decode()),
        )
    assert secret not in str(caught.value)


def test_preparing_postgres_preserves_keys_and_optional_sqlite(tmp_path, capsys):
    spec = importlib.util.spec_from_file_location(
        "prepare", ROOT / "scripts" / "preparar_postgres.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    env = tmp_path / ".env"
    key = Fernet.generate_key().decode()
    env.write_text(f"ENCRYPTION_KEY={key}\nSOURCE_DB_PATH=external.db\n")
    module.prepare(tmp_path)
    first = dotenv_values(env)
    module.prepare(tmp_path)
    second = dotenv_values(env)
    assert first == second
    assert first["SOURCE_DB_PATH"] == "external.db" and first["ENCRYPTION_KEY"] == key
    assert first["DATABASE_URL"].startswith("postgresql+psycopg://")
    assert first["POSTGRES_PASSWORD"] not in capsys.readouterr().out
    assert env.stat().st_mode & 0o777 == 0o600


def test_generated_initial_admin_is_persistent_and_not_overwritten(tmp_path):
    from fastapi.testclient import TestClient

    from scripts.provisionar_admin import provision
    from src.main import create_app

    env = tmp_path / ".env"
    env.write_text("")
    config = Settings(
        _env_file=None,
        environment="test",
        database_url=SecretStr("sqlite+pysqlite:///" + str(tmp_path / "primary.db")),
        encryption_key=SecretStr(Fernet.generate_key().decode()),
        initial_admin_username="local-admin",
    )
    assert provision(config, env)
    values = dotenv_values(env)
    assert len(values["INITIAL_ADMIN_PASSWORD"]) >= 12
    before = env.read_bytes()
    assert not provision(config, env)
    assert env.read_bytes() == before
    with TestClient(create_app(config)) as client:
        assert (
            client.post(
                "/api/auth/login",
                json={"usuario": "local-admin", "senha": values["INITIAL_ADMIN_PASSWORD"]},
            ).status_code
            == 200
        )
