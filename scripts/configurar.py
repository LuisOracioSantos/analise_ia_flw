"""Configura PostgreSQL próprio e o conector SQLite opcional."""

import argparse
import getpass
import sys
from pathlib import Path

from dotenv import set_key

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.core.config import Settings
from src.db.database import Database
from src.repositories.native import NativeRepository
from src.repositories.source import SourceRepository
from src.services.auth import hash_password


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Configure o banco PostgreSQL e o administrador local."
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--independente",
        action="store_true",
        help="Cria o administrador PostgreSQL e usa login local; preserva o conector SQLite.",
    )
    group.add_argument(
        "--integrador",
        type=Path,
        help="Configura consulta opcional ao SQLite, sem alterar o login local.",
    )
    group.add_argument(
        "--sem-integrador",
        action="store_true",
        help="Desativa o conector SQLite, mantendo PostgreSQL e cadastros.",
    )
    args = parser.parse_args()
    env = ROOT / ".env"
    if not env.exists():
        raise SystemExit("Execute primeiro scripts/preparar_postgres.py e inicie o PostgreSQL.")
    config = Settings()
    if args.integrador is not None:
        source = (ROOT / args.integrador).resolve()
        status = SourceRepository(source).status()
        if not status.connected:
            raise SystemExit(status.message)
        set_key(env, "SOURCE_DB_PATH", str(source))
        print(
            "Conector SQLite configurado. O PostgreSQL e os usuários locais foram preservados. Reinicie a aplicação."
        )
        return
    if args.sem_integrador:
        set_key(env, "SOURCE_DB_PATH", "")
        set_key(env, "AUTH_MODE", "local")
        print(
            "Conector desativado. O PostgreSQL e todos os dados próprios foram preservados. Reinicie a aplicação."
        )
        return
    database = Database(config.database_url.get_secret_value())
    try:
        database.migrate()
        users = NativeRepository(database)
        if not users.admin_exists():
            username = input("Usuário do primeiro administrador local [admin]: ").strip() or "admin"
            if len(username) > 100:
                raise SystemExit("Informe um usuário com até 100 caracteres.")
            password = getpass.getpass("Senha do administrador local (mínimo 12 caracteres): ")
            confirmation = getpass.getpass("Confirme a senha: ")
            if password != confirmation or not 12 <= len(password) <= 1024:
                raise SystemExit("Senhas precisam ser iguais e ter entre 12 e 1024 caracteres.")
            if not users.create_first_admin(username, hash_password(password)):
                raise SystemExit(
                    "Existem usuários. Nenhuma senha foi alterada; revise os administradores locais."
                )
        set_key(env, "AUTH_MODE", "local")
        env.chmod(0o600)
        print(
            "PostgreSQL e administrador local configurados. O SQLite opcional foi preservado. Reinicie a aplicação."
        )
    finally:
        database.close()


if __name__ == "__main__":
    main()
