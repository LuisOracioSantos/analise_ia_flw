"""Prepara segredos do PostgreSQL sem sobrescrever configurações existentes."""

import secrets
import sys
from pathlib import Path

from cryptography.fernet import Fernet
from dotenv import dotenv_values, set_key
from sqlalchemy.engine import URL

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def prepare(root: Path = ROOT) -> None:
    env = root / ".env"
    if not env.exists():
        with env.open("x"):
            env.chmod(0o600)
    values = dotenv_values(env)
    generated = {
        "ENCRYPTION_KEY": values.get("ENCRYPTION_KEY") or Fernet.generate_key().decode(),
        "POSTGRES_DB": values.get("POSTGRES_DB") or "analise_ia_flw",
        "POSTGRES_USER": values.get("POSTGRES_USER") or "analise_ia",
        "POSTGRES_PASSWORD": values.get("POSTGRES_PASSWORD") or secrets.token_urlsafe(32),
        "POSTGRES_PORT": values.get("POSTGRES_PORT") or "55432",
    }
    for name, value in generated.items():
        if not values.get(name):
            set_key(env, name, value)
    password = generated["POSTGRES_PASSWORD"]
    for name, host, port in [
        ("DATABASE_URL", "127.0.0.1", int(generated["POSTGRES_PORT"])),
        ("DOCKER_DATABASE_URL", "postgres", 5432),
    ]:
        if not values.get(name):
            url = URL.create(
                "postgresql+psycopg",
                username=generated["POSTGRES_USER"],
                password=password,
                host=host,
                port=port,
                database=generated["POSTGRES_DB"],
            )
            set_key(env, name, url.render_as_string(hide_password=False))
    if "AUTH_MODE" not in values:
        set_key(env, "AUTH_MODE", "local")
    if "SOURCE_DB_PATH" not in values:
        set_key(env, "SOURCE_DB_PATH", "")
    env.chmod(0o600)
    print("PostgreSQL configurado no .env. Chaves existentes e conexão SQLite foram preservadas.")


if __name__ == "__main__":
    prepare()
