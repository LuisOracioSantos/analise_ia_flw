import hashlib
import sqlite3
from datetime import UTC, datetime

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import select

from src.core.errors import AppError
from src.models.tables import analyses, crms, empresas, usuarios
from src.repositories.settings import SettingsRepository
from src.schemas.analyses import AnalysisResult
from src.services.auth import LOCAL_SOURCE_ID, hash_password, verify_password
from src.services.legacy_migration import LegacyMigration


def legacy_files(tmp_path, key):
    config = tmp_path / "old-config.db"
    records = tmp_path / "old-records.db"
    cipher = Fernet(key.encode())
    with sqlite3.connect(records) as db:
        db.executescript("""CREATE TABLE empresas(id INTEGER PRIMARY KEY,nome TEXT,slug TEXT,flw_token TEXT,crm_id INTEGER);
            CREATE TABLE usuarios(id INTEGER PRIMARY KEY,nome TEXT,usuario TEXT,senha_hash TEXT,perfil TEXT,empresa_id INTEGER);
            CREATE TABLE crms(id INTEGER PRIMARY KEY,empresa_id INTEGER,tipo TEXT,configuracao_json TEXT,segredos_json TEXT);
            INSERT INTO empresas VALUES(5,'Empresa legada','legada','flw-legacy-secret',8);
            INSERT INTO crms VALUES(8,5,'vcom','{}','{"senha":"crm-secret"}');""")
        db.execute(
            "INSERT INTO usuarios VALUES(9,'Admin legado','legado',?,'admin',5)",
            (hash_password("legacy-password-123"),),
        )
    value = AnalysisResult(
        empresa_id=5,
        conversa_id="old-conversation",
        nome="Nome privado",
        telefone="55000000",
        tabulacao_ia="Acordo",
        provedor="openai",
        modelo="test-model",
    )
    with sqlite3.connect(config) as db:
        db.executescript(
            "CREATE TABLE ai_providers(provider TEXT PRIMARY KEY,model TEXT,encrypted_key TEXT,enabled INTEGER,timeout_seconds INTEGER); CREATE TABLE analises_conversas(id INTEGER PRIMARY KEY,source_id TEXT,empresa_id INTEGER,conversa_id TEXT,dados_criptografados TEXT,atualizado_em TEXT);"
        )
        db.execute(
            "INSERT INTO ai_providers VALUES (?,?,?,?,?)",
            ("openai", "test-model", cipher.encrypt(b"legacy-api-key").decode(), 1, 30),
        )
        scope = hashlib.sha256(("standalone:" + str(records.resolve())).encode()).hexdigest()
        db.execute(
            "INSERT INTO analises_conversas VALUES (?,?,?,?,?,?)",
            (
                3,
                scope,
                5,
                "old-conversation",
                cipher.encrypt(value.model_dump_json().encode()).decode(),
                datetime.now(UTC).isoformat(),
            ),
        )
    return config, records


def test_legacy_import_preserves_encryption_links_and_passwords(tmp_path):
    key = Fernet.generate_key().decode()
    source, records = legacy_files(tmp_path, key)
    before = [hashlib.sha256(p.read_bytes()).hexdigest() for p in (source, records)]
    local = SettingsRepository(tmp_path / "target.db", key)
    migration = LegacyMigration(local, None)
    counts = migration.run(source, records)
    assert (
        counts["usuarios"] == 1
        and counts["ai_providers"] == 1
        and counts["analises_conversas"] == 1
    )
    assert local.key("openai") == "legacy-api-key"
    with local.database.connection() as db:
        assert db.execute(select(empresas.c.crm_id)).scalar_one() == 8
        assert verify_password(
            "legacy-password-123", db.execute(select(usuarios.c.senha_hash)).scalar_one()
        )
        assert db.execute(select(analyses.c.source_id)).scalar_one() == LOCAL_SOURCE_ID
        assert "crm-secret" not in db.execute(select(crms.c.segredos_json)).scalar_one()
    assert migration.run(source, records) == {}
    assert before == [hashlib.sha256(p.read_bytes()).hexdigest() for p in (source, records)]
    local.database.close()


def test_integrator_is_rejected_as_import_source(tmp_path):
    source = tmp_path / "external.db"
    sqlite3.connect(source).close()
    local = SettingsRepository(tmp_path / "target.db", Fernet.generate_key().decode())
    with pytest.raises(AppError):
        LegacyMigration(local, source).run(source)
    local.database.close()
