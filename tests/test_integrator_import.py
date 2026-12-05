import hashlib
import sqlite3

from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import func, insert, select

from src.main import create_app
from src.models.tables import (
    campos,
    conversation_classifications,
    crms,
    empresas,
    integrator_companies,
    integrator_imports,
    tabulacoes,
)
from src.services.auth import hash_password
from src.services.integrator_import import IntegratorImport


def native_headers(client):
    client.app.state.native_repository.create_first_admin(
        "local-admin", hash_password("local-password-123")
    )
    response = client.post(
        "/api/auth/login",
        json={"usuario": "local-admin", "senha": "local-password-123", "origem": "local"},
    )
    assert response.status_code == 200
    return {"Authorization": "Bearer " + response.json()["token"]}


def test_import_is_idempotent_and_secrets_are_ciphered(client, source):
    headers = native_headers(client)
    before = hashlib.sha256(source.read_bytes()).hexdigest()
    # conftest importa a base de teste uma vez; a repetição atualiza e não duplica.
    response = client.post("/api/integrator/import", headers=headers)
    assert response.status_code == 200
    assert response.json()["empresas_criadas"] == 0 and response.json()["empresas_atualizadas"] == 2
    assert response.json()["tabulacoes"] == 2 and response.json()["campos"] == 2
    assert "SECRET" not in response.text
    with client.app.state.database.connection() as db:
        assert db.execute(select(func.count()).select_from(empresas)).scalar_one() == 2
        for table, column in [
            (empresas, empresas.c.flw_token),
            (crms, crms.c.segredos_json),
            (crms, crms.c.configuracao_json),
            (integrator_companies, integrator_companies.c.snapshot_encrypted),
        ]:
            for value in db.execute(select(column)).scalars():
                if value:
                    assert "SECRET" not in str(value)
        assert db.execute(select(func.count()).select_from(integrator_imports)).scalar_one() == 2
    assert hashlib.sha256(source.read_bytes()).hexdigest() == before
    credentials = client.app.state.native_repository.runtime_connection(1)
    assert credentials.flw_token.get_secret_value() == "FLW_SECRET"
    assert "CRM_SECRET" in credentials.crm_secrets_json.get_secret_value()
    assert credentials.crm_configuration["apiKey"] == "MISPLACED_SECRET"
    assert "FLW_SECRET" in credentials.configuracao_importada_json.get_secret_value()
    assert "FLW_SECRET" not in repr(credentials)


def test_import_requires_local_administrator(client, headers):
    assert client.post("/api/integrator/import").status_code == 401
    assert client.post("/api/integrator/import", headers=headers).status_code == 403
    token = client.post(
        "/api/auth/login", json={"usuario": "gestor", "senha": "test-password"}
    ).json()["token"]
    assert (
        client.post(
            "/api/integrator/import", headers={"Authorization": "Bearer " + token}
        ).status_code
        == 403
    )


def test_failure_rolls_back_every_company(client, source):
    headers = native_headers(client)
    with sqlite3.connect(source) as db:
        db.execute("UPDATE empresas SET nome='Changed before failure' WHERE id=1")
        db.execute("UPDATE crms SET segredos_json='invalid SECRET' WHERE id=2")
    response = client.post("/api/integrator/import", headers=headers)
    assert response.status_code == 409 and "SECRET" not in response.text
    with client.app.state.database.connection() as db:
        assert (
            db.execute(select(empresas.c.nome).where(empresas.c.id == 1)).scalar_one()
            == "Empresa A"
        )
        assert db.execute(select(func.count()).select_from(integrator_imports)).scalar_one() == 1


def test_reimport_refreshes_mappings_and_preserves_local_rows(client, source):
    headers = native_headers(client)
    with client.app.state.database.connection() as db:
        db.execute(
            insert(tabulacoes).values(empresa_id=1, tabulacao_flw="Local only", descricao="Keep")
        )
    with sqlite3.connect(source) as db:
        db.execute("UPDATE tabulacoes_mapeamento SET descricao='Novo acordo' WHERE empresa_id=1")
        db.execute("UPDATE camposintegracao SET flw_key='new-doc-key' WHERE empresa_id=1")
    assert client.post("/api/integrator/import", headers=headers).status_code == 200
    with client.app.state.database.connection() as db:
        assert (
            db.execute(
                select(func.count()).select_from(tabulacoes).where(tabulacoes.c.empresa_id == 1)
            ).scalar_one()
            == 2
        )
        assert (
            db.execute(select(campos.c.flw_key).where(campos.c.empresa_id == 1)).scalar_one()
            == "new-doc-key"
        )


def test_imported_data_work_after_sqlite_disappears(client, source):
    headers = native_headers(client)
    with sqlite3.connect(source) as db:
        db.execute("DROP TABLE empresas")
    for url in [
        "/api/companies",
        "/api/companies/1",
        "/api/companies/1/tabulacoes",
        "/api/companies/1/campos",
    ]:
        assert client.get(url, headers=headers).status_code == 200
    assert client.get("/api/source", headers=headers).json()["integrator_connected"] is False


def test_local_ids_are_remapped_and_names_do_not_merge_unrelated_companies(settings):
    settings.initial_admin_password = SecretStr("local-password-123")
    settings.auth_mode = "local"
    with TestClient(create_app(settings)) as client:
        native = client.app.state.native_repository
        native.create_company("Outra empresa", "empresa-a")
        summary = IntegratorImport(
            client.app.state.source_repository, client.app.state.provider_repository
        ).run(1)
        assert summary.empresas_criadas == 2
        with client.app.state.database.connection() as db:
            mapped = db.execute(
                select(integrator_companies.c.company_id).where(
                    integrator_companies.c.external_id == 1
                )
            ).scalar_one()
            assert mapped != 1
            assert (
                db.execute(select(empresas.c.nome).where(empresas.c.id == 1)).scalar_one()
                == "Outra empresa"
            )
        token = client.post(
            "/api/auth/login",
            json={"usuario": "gestor", "senha": "test-password", "origem": "integrador"},
        ).json()["token"]
        headers = {"Authorization": "Bearer " + token}
        body = client.get("/api/companies", headers=headers).json()
        assert body["total"] == 1 and body["items"][0]["id"] == mapped
        assert client.get("/api/companies/1", headers=headers).status_code == 403
        assert client.get("/api/companies/" + str(mapped), headers=headers).status_code == 200


def test_register_hub_company_is_explicit_and_preserves_existing_mappings(client, monkeypatch):
    headers = native_headers(client)
    client.app.state.settings.hub_database_url = SecretStr("postgresql://example/hub")

    def snapshot(url, company_id, *, include_token=False):
        assert company_id == 42
        company = {"nome": "Hub Teste", "slug": "hub-teste", "ativo": 1, "flw_company_id": None}
        if include_token:
            company["flw_token"] = "fixture-flw-token"
        return company, [{"tabulacao_flw": "Contato", "descricao": "Da origem"}]

    monkeypatch.setattr("src.api.routers.configuration.hub_company_snapshot", snapshot)
    monkeypatch.setattr("src.services.hub_registration.hub_company_snapshot", snapshot)
    path = "/api/hub/companies/42"
    listing = client.get(path + "/tabulacoes", headers=headers)
    assert listing.json() == {"items": [{"tabulacao_flw": "Contato", "descricao": "Da origem"}]}
    db = client.app.state.database
    with db.connection() as conn:
        assert (
            conn.execute(select(empresas.c.id).where(empresas.c.slug == "hub-teste")).first()
            is None
        )

    first = client.post(path + "/register", headers=headers)
    assert first.status_code == 200
    assert first.json()["tabulacoes_cadastradas"] == 1
    assert first.json()["classificacoes_cadastradas"] == 1
    company_id = first.json()["empresa_id"]
    with db.connection() as conn:
        stored = conn.execute(select(empresas.c.flw_token).where(empresas.c.id == company_id))
        assert stored.scalar_one() != "fixture-flw-token"
        conn.execute(
            tabulacoes.update()
            .where(tabulacoes.c.empresa_id == company_id)
            .values(descricao="Local")
        )

    with db.connection() as conn:
        label = conn.execute(
            select(conversation_classifications).where(
                conversation_classifications.c.company_id == company_id
            )
        ).one()
        assert (label.name, label.description, label.active, label.is_default) == (
            "Contato",
            "",
            1,
            0,
        )
        conn.execute(
            conversation_classifications.delete().where(
                conversation_classifications.c.id == label.id
            )
        )

    # Uma empresa cadastrada antes da correção já tem o mapeamento, mas não a classificação.
    second = client.post(path + "/register", headers=headers)
    assert second.json() == {
        "empresa_id": company_id,
        "tabulacoes_cadastradas": 0,
        "classificacoes_cadastradas": 1,
    }
    third = client.post(path + "/register", headers=headers)
    assert third.json()["classificacoes_cadastradas"] == 0
    with db.connection() as conn:
        assert (
            conn.execute(
                select(tabulacoes.c.descricao).where(tabulacoes.c.empresa_id == company_id)
            ).scalar_one()
            == "Local"
        )


def test_company_deletion_is_scoped_to_local_admin_and_target_company(client, headers, source):
    from src.models import tables
    from src.services.auth import LOCAL_SOURCE_ID

    admin = native_headers(client)
    path = "/api/companies/1"
    db = client.app.state.database
    with db.connection() as conn:
        conversation_id = conn.execute(
            insert(tables.conversas)
            .values(empresa_id=1, referencia_externa="delete-test")
            .returning(tables.conversas.c.id)
        ).scalar_one()
        conn.execute(
            insert(tables.mensagens).values(
                conversa_id=conversation_id,
                referencia_externa="message",
                direcao="FROM_HUB",
                conteudo_criptografado="synthetic",
            )
        )
        conn.execute(insert(tables.conversation_classifications).values(company_id=1, name="Teste"))
        conn.execute(
            insert(tables.analyses),
            [
                {
                    "source_id": LOCAL_SOURCE_ID,
                    "empresa_id": 1,
                    "conversa_id": "delete-test",
                    "dados_criptografados": "synthetic",
                },
                {
                    "source_id": "unrelated-source",
                    "empresa_id": 1,
                    "conversa_id": "keep-test",
                    "dados_criptografados": "synthetic",
                },
            ],
        )

    assert client.delete(path, headers=headers).status_code == 403
    assert client.delete(path, headers=admin).status_code == 204
    assert client.delete(path, headers=admin).status_code == 404
    with db.connection() as conn:
        assert conn.execute(select(empresas.c.id)).scalars().all() == [2]
        assert conn.execute(select(tables.mensagens.c.id)).first() is None
        assert conn.execute(select(tables.conversation_classifications.c.id)).first() is None
        assert conn.execute(select(tables.analyses.c.conversa_id)).scalars().all() == ["keep-test"]
        assert conn.execute(select(crms.c.empresa_id)).scalars().all() == [2]
        assert (
            conn.execute(select(tabulacoes.c.id).where(tabulacoes.c.empresa_id == 1)).first()
            is None
        )
    with sqlite3.connect(source.as_uri() + "?mode=ro", uri=True) as origin:
        assert origin.execute("SELECT count(*) FROM empresas").fetchone()[0] == 2
