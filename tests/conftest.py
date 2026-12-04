import sqlite3
from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from pydantic import SecretStr

from src.core.config import Settings
from src.main import create_app

TOKEN = "local-test-admin-token-with-32-characters"


@pytest.fixture
def source(tmp_path: Path) -> Path:
    path = tmp_path / "source.db"
    db = sqlite3.connect(path)
    db.executescript("""
        CREATE TABLE empresas (id INTEGER PRIMARY KEY, nome TEXT, slug TEXT, ativo INTEGER,
            flw_company_id TEXT, flw_token TEXT, crm_id INTEGER, flw_auto_conclusao_ativa INTEGER,
            flw_auto_conclusao_minutos INTEGER);
        CREATE TABLE crms (id INTEGER PRIMARY KEY, empresa_id INTEGER, tipo TEXT,
            configuracao_json TEXT, segredos_json TEXT);
        CREATE TABLE tabulacoes_mapeamento (id INTEGER PRIMARY KEY,empresa_id INTEGER,
            tabulacao_flw TEXT,codigo_ocorrencia_vcom TEXT,codigo_ocorrencia_cobmais TEXT,
            descricao TEXT,codigos_crm_json TEXT);
        CREATE TABLE camposintegracao (id INTEGER PRIMARY KEY,empresa_id INTEGER,
            campo_destino TEXT,flw_key TEXT,flw_nome TEXT,ativo INTEGER);
        INSERT INTO empresas VALUES (1,'Empresa A','empresa-a',1,'flw-a','FLW_SECRET',1,1,30);
        INSERT INTO empresas VALUES (2,'Empresa B','empresa-b',0,'flw-b','OTHER_SECRET',2,0,60);
        INSERT INTO crms VALUES (1,1,'cobmais','{"limiteLoteHora":50,"apiKey":"MISPLACED_SECRET"}',
            '{"apiKey":"CRM_SECRET","login":"sensitive-login"}');
        INSERT INTO crms VALUES (2,2,'vcom','{}','{}');
        INSERT INTO tabulacoes_mapeamento VALUES (1,1,'Acordo',NULL,'10','Acordo realizado','{"cobmais":"10"}');
        INSERT INTO tabulacoes_mapeamento VALUES (2,2,'Privado B','20',NULL,'B','{"vcom":"20"}');
        INSERT INTO camposintegracao VALUES (1,1,'cpf_cnpj','doc','Documento',1);
        INSERT INTO camposintegracao VALUES (2,2,'contrato','contrato-b','Contrato B',1);
    """)
    db.execute(
        "CREATE TABLE usuarios (id INTEGER PRIMARY KEY,nome TEXT,usuario TEXT,senha_hash TEXT,perfil TEXT,empresa_id INTEGER,ativo INTEGER)"
    )
    import hashlib

    salt = "a" * 32
    encoded = (
        salt
        + ":"
        + hashlib.scrypt(b"test-password", salt=salt.encode(), n=16384, r=8, p=1, dklen=64).hex()
    )
    db.executemany(
        "INSERT INTO usuarios VALUES (?,?,?,?,?,?,?)",
        [
            (1, "Admin", "admin", encoded, "admin", None, 1),
            (2, "Gestor", "gestor", encoded, "gestor", 1, 1),
            (3, "Inativo", "inativo", encoded, "admin", None, 0),
            (4, "Empresa inativa", "empresa-inativa", encoded, "gestor", 2, 1),
        ],
    )
    db.commit()
    db.close()
    return path


@pytest.fixture
def settings(source: Path, tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,
        environment="test",
        database_url=SecretStr("sqlite+pysqlite:///" + str(tmp_path / "local.db")),
        auth_mode="integrador",
        encryption_key=SecretStr(Fernet.generate_key().decode()),
        source_db_path=source,
        app_db_path=tmp_path / "local.db",
    )


@pytest.fixture
def client(settings: Settings):
    with TestClient(create_app(settings)) as client:
        from src.services.integrator_import import IntegratorImport

        IntegratorImport(
            client.app.state.source_repository, client.app.state.provider_repository
        ).run(1)
        yield client


@pytest.fixture
def headers(client) -> dict[str, str]:
    response = client.post("/api/auth/login", json={"usuario": "admin", "senha": "test-password"})
    assert response.status_code == 200
    return {"Authorization": "Bearer " + response.json()["token"]}
