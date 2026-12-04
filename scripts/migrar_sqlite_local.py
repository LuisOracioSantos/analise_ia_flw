import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.core.config import Settings
from src.db.database import Database
from src.repositories.settings import SettingsRepository
from src.services.legacy_migration import LegacyMigration


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Migra somente os SQLite antigos do Analise_ia_flw para PostgreSQL vazio."
    )
    parser.add_argument("--configuracoes", type=Path)
    parser.add_argument("--cadastros", type=Path)
    args = parser.parse_args()
    config = Settings()
    database = Database(config.database_url.get_secret_value())
    try:
        database.migrate()
        local = SettingsRepository(database, config.encryption_key.get_secret_value())
        counts = LegacyMigration(local, config.source_db_path).run(
            args.configuracoes or config.app_db_path, args.cadastros or config.standalone_db_path
        )
        print("Importação concluída. Registros por tabela:", counts)
        print(
            "Arquivos SQLite originais e suas sessões foram preservados; sessões não são importadas."
        )
    finally:
        database.close()


if __name__ == "__main__":
    main()
