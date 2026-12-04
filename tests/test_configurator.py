import importlib.util
import sqlite3
import sys

import pytest
from cryptography.fernet import Fernet
from dotenv import dotenv_values

from src.core.config import ROOT, Settings
from src.services.auth import verify_password


def configurator(monkeypatch, tmp_path, args):
    spec = importlib.util.spec_from_file_location(
        "configurator", ROOT / "scripts" / "configurar.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.ROOT = tmp_path
    module.Settings = lambda **kwargs: Settings(
        _env_file=tmp_path / ".env",
        environment="test",
        database_url="sqlite+pysqlite:///" + str(tmp_path / "settings.db"),
        app_db_path=tmp_path / "settings.db",
        standalone_db_path=tmp_path / "cadastros.db",
        **kwargs,
    )
    monkeypatch.setattr(sys, "argv", ["configurar.py", *args])
    return module


def test_local_configurator_preserves_encryption_and_existing_admin(monkeypatch, tmp_path):
    key = Fernet.generate_key().decode()
    env = tmp_path / ".env"
    env.write_text(f"ENCRYPTION_KEY={key}\nSOURCE_DB_PATH=external.db\nKEEP_VALUE=keep\n")
    module = configurator(monkeypatch, tmp_path, ["--independente"])
    monkeypatch.setattr("builtins.input", lambda _: "chosen-admin")
    monkeypatch.setattr(module.getpass, "getpass", lambda _: "chosen-password-123")
    module.main()
    values = dotenv_values(env)
    assert values["SOURCE_DB_PATH"] == "external.db"
    assert values["AUTH_MODE"] == "local"
    assert values["ENCRYPTION_KEY"] == key
    assert values["KEEP_VALUE"] == "keep"
    assert "chosen-password-123" not in env.read_text()
    with sqlite3.connect(tmp_path / "settings.db") as db:
        row = db.execute("SELECT usuario,senha_hash FROM usuarios").fetchone()
    assert row[0] == "chosen-admin"
    assert verify_password("chosen-password-123", row[1])
    monkeypatch.setattr(
        "builtins.input", lambda _: pytest.fail("Não deve pedir credenciais novamente")
    )
    module.main()
    assert env.stat().st_mode & 0o777 == 0o600


def test_invalid_external_path_does_not_replace_configuration(monkeypatch, tmp_path):
    env = tmp_path / ".env"
    env.write_text(f"ENCRYPTION_KEY={Fernet.generate_key().decode()}\nSOURCE_DB_PATH=original.db\n")
    before = env.read_bytes()
    module = configurator(monkeypatch, tmp_path, ["--integrador", str(tmp_path / "missing.db")])
    with pytest.raises(SystemExit):
        module.main()
    assert env.read_bytes() == before
