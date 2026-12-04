import hashlib
import sqlite3

import pytest

from src.core.errors import AppError
from src.repositories.source import SourceRepository


def test_source_is_read_only_and_does_not_change_file(source):
    before = hashlib.sha256(source.read_bytes()).hexdigest()
    repository = SourceRepository(source)
    with repository.connection() as db, pytest.raises(sqlite3.OperationalError):
        db.execute("DELETE FROM empresas")
    assert hashlib.sha256(source.read_bytes()).hexdigest() == before


def test_missing_source_does_not_create_database(tmp_path):
    path = tmp_path / "missing.db"
    assert not SourceRepository(path).status().connected
    assert not path.exists()


def test_schema_mismatch_is_actionable(tmp_path):
    path = tmp_path / "wrong.db"
    sqlite3.connect(path).close()
    status = SourceRepository(path).status()
    assert not status.connected
    assert "empresas" in status.message


def test_pagination_search_and_tenant_isolation(source):
    repository = SourceRepository(source)
    first = repository.companies(1, 1, "")
    assert first.total == 2 and first.has_next
    assert len(first.items) == 1
    assert repository.companies(1, 20, "%").total == 0
    assert repository.companies(1, 20, "Empresa A").total == 1
    assert repository.mapping(1, "tabulacoes", 1, 20).items[0]["tabulacao_flw"] == "Acordo"
    assert repository.mapping(1, "campos", 1, 20).total == 1
    with pytest.raises(AppError) as exc:
        repository.company(999)
    assert exc.value.status == 404


def test_cross_company_crm_link_is_not_exposed(source):
    with sqlite3.connect(source) as db:
        db.execute("UPDATE empresas SET crm_id=2 WHERE id=1")
    assert SourceRepository(source).company(1)["crm"] is None


def test_runtime_credentials_are_available_only_internally(source):
    connection = SourceRepository(source).runtime_connection(1)
    assert connection.flw_token.get_secret_value() == "FLW_SECRET"
    assert "CRM_SECRET" in connection.crm_secrets_json.get_secret_value()
    assert "CRM_SECRET" not in repr(connection)
    assert "FLW_SECRET" not in connection.model_dump_json()
