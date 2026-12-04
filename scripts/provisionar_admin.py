"""Gera o primeiro acesso local sem senha padrão e sem sobrescrever usuários."""

import secrets
import sys
from pathlib import Path

from dotenv import set_key

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.core.config import Settings
from src.core.errors import AppError
from src.db.database import Database
from src.repositories.native import NativeRepository
from src.services.auth import hash_password


def provision(config: Settings, env: Path) -> bool:
    database = Database(config.database_url.get_secret_value())
    try:
        database.migrate()
        users = NativeRepository(database)
        if users.admin_exists():
            return False
        password = (
            config.initial_admin_password.get_secret_value()
            if config.initial_admin_password
            else secrets.token_urlsafe(24)
        )
        if not 12 <= len(password) <= 1024:
            raise AppError("A senha inicial precisa ter entre 12 e 1024 caracteres.", 422)
        set_key(env, "INITIAL_ADMIN_USERNAME", config.initial_admin_username)
        set_key(env, "INITIAL_ADMIN_PASSWORD", password)
        env.chmod(0o600)
        if not users.create_first_admin(config.initial_admin_username, hash_password(password)):
            raise AppError(
                "Já existem usuários. Nenhuma senha foi modificada; revise o administrador local.",
                409,
            )
        return True
    finally:
        database.close()


if __name__ == "__main__":
    created = provision(Settings(), ROOT / ".env")
    print(
        "Administrador local criado. Consulte INITIAL_ADMIN_USERNAME e INITIAL_ADMIN_PASSWORD no .env."
        if created
        else "Administrador local já existe. Nenhuma credencial foi alterada."
    )
