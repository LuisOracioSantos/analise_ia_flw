"""Executa aceitação em schemas temporários no PostgreSQL configurado."""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import pytest

from src.core.config import Settings

if __name__ == "__main__":
    config = Settings()
    os.environ["TEST_DATABASE_URL"] = config.database_url.get_secret_value()
    raise SystemExit(
        pytest.main(["-q", "--tb=short", str(ROOT / "tests" / "test_postgres_integration.py")])
    )
