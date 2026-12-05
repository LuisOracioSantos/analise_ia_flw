"""Aceitação com PostgreSQL real, em schemas isolados descartáveis."""

import hashlib
import os
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine, func, inspect, select, text, update
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from src.core.config import Settings
from src.main import create_app
from src.models.tables import analyses, conversation_classifications, migrations, providers
from src.schemas.analyses import AnalysisResult


@pytest.fixture
def pg_settings(tmp_path):
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Defina TEST_DATABASE_URL para executar aceitação no PostgreSQL real.")
    parsed = make_url(url)
    assert parsed.get_backend_name() == "postgresql"
    schema = "test_analise_" + uuid4().hex
    engine = create_engine(parsed, hide_parameters=True)
    try:
        with engine.begin() as db:
            db.execute(text("CREATE SCHEMA " + schema))
    except SQLAlchemyError:
        engine.dispose()
        pytest.fail(
            "PostgreSQL indisponível para o teste. Verifique a conexão e as permissões.",
            pytrace=False,
        )
    isolated = parsed.update_query_dict({"options": "-csearch_path=" + schema})
    settings = Settings(
        _env_file=None,
        database_url=SecretStr(isolated.render_as_string(hide_password=False)),
        encryption_key=SecretStr(Fernet.generate_key().decode()),
        source_db_path=None,
        initial_admin_username="native-admin",
        initial_admin_password=SecretStr("native-password-123"),
    )
    try:
        yield settings
    finally:
        with engine.begin() as db:
            db.execute(text("DROP SCHEMA " + schema + " CASCADE"))
        engine.dispose()


def auth(client):
    response = client.post(
        "/api/auth/login", json={"usuario": "native-admin", "senha": "native-password-123"}
    )
    assert response.status_code == 200
    return {"Authorization": "Bearer " + response.json()["token"]}


def test_postgres_schedule_claim_is_unique_and_persistent(pg_settings):
    with TestClient(create_app(pg_settings)) as client:
        headers = auth(client)
        company_id = client.post(
            "/api/companies",
            headers=headers,
            json={"nome": "Agendada", "slug": "agendada"},
        ).json()["id"]
        path = f"/api/companies/{company_id}/collection/automation"
        saved = client.put(
            path,
            headers=headers,
            json={"minimum_messages_for_ai": 8, "enabled": True, "days": [0, 3], "time": "19:15"},
        )
        assert saved.status_code == 200
        repo = client.app.state.schedule_repository
        now = datetime.now(UTC)
        assert repo.claim(company_id, now.date(), now) is not None
        assert repo.claim(company_id, now.date(), now) is None
        repo.finish(company_id, now.date(), now, 0)
        assert repo.claim(company_id, now.date(), now) is None
    with TestClient(create_app(pg_settings)) as client:
        status = client.get(path, headers=auth(client)).json()
        assert status["enabled"] is True
        assert status["days"] == [0, 3]
        assert status["minimum_messages_for_ai"] == 8
        assert status["last_status"] == "completed"


def test_postgres_standalone_end_to_end(pg_settings):
    with TestClient(create_app(pg_settings)) as client:
        assert client.app.state.database.is_postgres
        headers = auth(client)
        company = client.post(
            "/api/companies", headers=headers, json={"nome": "Empresa própria", "slug": "propria"}
        )
        assert company.status_code == 201
        company_id = company.json()["id"]
        assert (
            client.post(
                "/api/users",
                headers=headers,
                json={
                    "nome": "Gestor local",
                    "usuario": "gestor",
                    "senha": "gestor-password-123",
                    "perfil": "gestor",
                    "empresa_id": company_id,
                },
            ).status_code
            == 201
        )
        assert (
            client.put(
                "/api/settings/providers/gemini",
                headers=headers,
                json={"model": "test-model", "api_key": "synthetic-postgres-key", "enabled": True},
            ).status_code
            == 200
        )
        repo = client.app.state.analysis_repository
        repo.save_result(
            AnalysisResult(
                empresa_id=company_id,
                conversa_id="one",
                nome="Pessoa sintética",
                telefone="+5500000000",
                operador="Agente sintético",
                tabulacao_ia="Acordo",
                provedor="gemini",
                modelo="test-model",
            )
        )
        body = client.get("/api/analyses", headers=headers).json()
        assert body["items"][0]["tabulacao_ia"] == "Acordo"
        with client.app.state.database.connection() as db:
            assert "Pessoa" not in db.execute(select(analyses.c.dados_criptografados)).scalar_one()
            assert (
                "synthetic-postgres-key"
                not in db.execute(select(providers.c.encrypted_key)).scalar_one()
            )
            assert set(db.execute(select(migrations.c.version)).scalars()) == {
                1,
                2,
                3,
                4,
                5,
                6,
                7,
                8,
                9,
                10,
                11,
                12,
                13,
            }
        tables = set(inspect(client.app.state.database.engine).get_table_names())
        assert {
            "usuarios",
            "empresas",
            "crms",
            "tabulacoes_mapeamento",
            "camposintegracao",
            "auth_sessions",
            "ai_providers",
            "conversas",
            "mensagens",
            "analises_conversas",
        } <= tables
        assert not client.get("/api/auth/context").json()["integrator_configured"]
    with TestClient(create_app(pg_settings)) as client:
        headers = auth(client)
        assert client.get("/api/analyses", headers=headers).json()["total"] == 1
        assert client.get("/api/companies", headers=headers).json()["total"] == 1
        assert client.get("/api/settings/providers", headers=headers).json()[1]["has_api_key"]


def test_postgres_and_sqlite_together_and_sqlite_failure(pg_settings, source):
    before = hashlib.sha256(source.read_bytes()).hexdigest()
    pg_settings.source_db_path = source
    with TestClient(create_app(pg_settings)) as client:
        headers = auth(client)
        status = client.get("/api/source", headers=headers).json()
        assert (
            status["backend"] == "postgresql"
            and status["connected"]
            and status["integrator_connected"]
        )
        assert client.get("/api/integrator/companies", headers=headers).json()["total"] == 2
        assert client.get("/api/companies", headers=headers).json()["total"] == 0
        external = client.post(
            "/api/auth/login",
            json={"usuario": "admin", "senha": "test-password", "origem": "integrador"},
        )
        assert external.status_code == 200 and external.json()["usuario"]["origem"] == "integrador"
    assert hashlib.sha256(source.read_bytes()).hexdigest() == before
    pg_settings.source_db_path = source.parent / "missing.db"
    with TestClient(create_app(pg_settings)) as client:
        headers = auth(client)
        status = client.get("/api/source", headers=headers).json()
        assert status["connected"] and not status["integrator_connected"]
        assert client.get("/api/analyses", headers=headers).status_code == 200
        assert client.get("/health").status_code == 200
    assert not pg_settings.source_db_path.exists()


def test_migrate_own_sqlite_into_postgres_without_losing_credentials(pg_settings, tmp_path):
    from src.services.legacy_migration import LegacyMigration
    from tests.test_legacy_migration import legacy_files

    key = pg_settings.encryption_key.get_secret_value()
    config, records = legacy_files(tmp_path, key)
    pg_settings.initial_admin_password = None
    with TestClient(create_app(pg_settings)) as client:
        repository = client.app.state.provider_repository
        migration = LegacyMigration(repository, None)
        counts = migration.run(config, records)
        assert counts["usuarios"] == 1 and counts["analises_conversas"] == 1
        assert repository.key("openai") == "legacy-api-key"
        response = client.post(
            "/api/auth/login", json={"usuario": "legado", "senha": "legacy-password-123"}
        )
        assert response.status_code == 200
        headers = {"Authorization": "Bearer " + response.json()["token"]}
        assert (
            client.get("/api/analyses", headers=headers).json()["items"][0]["nome"]
            == "Nome privado"
        )
        credentials = client.app.state.native_repository.runtime_connection(5)
        assert credentials.flw_token.get_secret_value() == "flw-legacy-secret"
        assert "crm-secret" in credentials.crm_secrets_json.get_secret_value()
        created = client.post(
            "/api/companies", headers=headers, json={"nome": "Nova empresa", "slug": "nova"}
        )
        assert created.status_code == 201 and created.json()["id"] > 5
        assert migration.run(config, records) == {}


def test_import_button_copies_configs_and_survives_sqlite_loss(pg_settings, source):
    from src.models.tables import crms, integrator_companies, integrator_imports

    before = hashlib.sha256(source.read_bytes()).hexdigest()
    pg_settings.source_db_path = source
    with TestClient(create_app(pg_settings)) as client:
        headers = auth(client)
        response = client.post("/api/integrator/import", headers=headers)
        assert response.status_code == 200 and response.json()["empresas_criadas"] == 2
        again = client.post("/api/integrator/import", headers=headers)
        assert again.status_code == 200 and again.json()["empresas_criadas"] == 0
        assert again.json()["empresas_atualizadas"] == 2
        assert client.get("/api/companies", headers=headers).json()["total"] == 2
        with client.app.state.database.connection() as db:
            assert (
                db.execute(select(func.count()).select_from(integrator_companies)).scalar_one() == 2
            )
            assert (
                db.execute(select(func.count()).select_from(integrator_imports)).scalar_one() == 2
            )
            raw = db.execute(
                select(crms.c.segredos_json).where(crms.c.tipo == "cobmais")
            ).scalar_one()
            assert "CRM_SECRET" not in raw
        assert hashlib.sha256(source.read_bytes()).hexdigest() == before
    pg_settings.source_db_path = source.parent / "not-present.db"
    with TestClient(create_app(pg_settings)) as client:
        headers = auth(client)
        rows = client.get("/api/companies", headers=headers).json()["items"]
        assert len(rows) == 2
        first = rows[0]["id"]
        assert (
            client.get(f"/api/companies/{first}/tabulacoes", headers=headers).json()["total"] == 1
        )
        assert client.get(f"/api/companies/{first}/campos", headers=headers).json()["total"] == 1
        credentials = client.app.state.native_repository.runtime_connection(first)
        assert credentials.flw_token.get_secret_value() == "FLW_SECRET"


def test_import_rejects_concurrent_execution(pg_settings, source):
    pg_settings.source_db_path = source
    with TestClient(create_app(pg_settings)) as client:
        headers = auth(client)
        with client.app.state.database.connection() as db:
            db.execute(text("SELECT pg_advisory_xact_lock(724935620)"))
            response = client.post("/api/integrator/import", headers=headers)
            assert response.status_code == 409
            assert "andamento" in response.json()["message"]
        assert client.get("/api/companies", headers=headers).json()["total"] == 0


def test_collection_works_without_sqlite_and_prevents_overlap(pg_settings):
    from datetime import datetime
    from uuid import uuid4

    import httpx
    from sqlalchemy import update

    from src.models.tables import empresas, mensagens
    from src.services.flw_collection import BRASILIA

    with TestClient(create_app(pg_settings)) as client:
        headers = auth(client)
        company = client.post(
            "/api/companies",
            headers=headers,
            json={
                "nome": "FLW independente",
                "slug": "flw-independente",
            },
        ).json()["id"]
        repo = client.app.state.collection_repository
        with repo.database.connection() as db:
            db.execute(
                update(empresas)
                .where(empresas.c.id == company)
                .values(
                    flw_company_id="test-flw",
                    flw_token=repo.cipher.encrypt(b"synthetic-flw-token").decode(),
                )
            )
        reference = str(uuid4())
        message_id = str(uuid4())

        def handler(request):
            if request.url.path == "/chat/v2/session":
                return httpx.Response(
                    200,
                    json={
                        "items": [
                            {
                                "id": reference,
                                "classification": None,
                                "status": "COMPLETED",
                                "endAt": datetime.now(BRASILIA).isoformat(),
                                "companyId": "test-flw",
                            }
                        ],
                        "hasMorePages": False,
                    },
                )
            return httpx.Response(
                200,
                json={
                    "items": [
                        {
                            "id": message_id,
                            "direction": "FROM_HUB",
                            "text": "Aceito negociar",
                            "createdAt": datetime.now(BRASILIA).isoformat(),
                        }
                    ],
                    "hasMorePages": False,
                },
            )

        client.app.state.collection_service.transport = httpx.MockTransport(handler)
        endpoint = f"/api/companies/{company}/collection"
        from src.repositories.collection import CollectionRepository

        other = CollectionRepository(repo.database, repo.cipher)
        with other.collecting(company):
            assert client.post(endpoint + "/today", headers=headers, json={}).status_code == 409
        for _ in range(2):
            response = client.post(endpoint + "/today", headers=headers, json={})
            assert response.status_code == 200
            assert response.json()["collected"] == 1
        assert client.get(endpoint + "/conversations", headers=headers).json()["total"] == 1
        with repo.database.connection() as db:
            assert db.execute(select(func.count()).select_from(mensagens)).scalar_one() == 1


def test_classification_pipeline_in_postgres(pg_settings):
    import json
    from datetime import UTC, datetime
    from uuid import uuid4

    import httpx
    from pydantic import SecretStr

    from src.schemas.settings import ProviderUpdate

    with TestClient(create_app(pg_settings)) as client:
        headers = auth(client)
        company = client.post(
            "/api/companies",
            headers=headers,
            json={
                "nome": "Análise independente",
                "slug": "analise-independente",
            },
        ).json()["id"]
        base = f"/api/companies/{company}"
        label = client.post(
            base + "/classifications",
            headers=headers,
            json={"name": "Negociação", "description": "Cliente deseja negociar."},
        ).json()["id"]
        assert (
            client.put(
                base + "/ai-instructions",
                headers=headers,
                json={
                    "provider": "openai",
                    "instructions": "Classifique conforme evidências.",
                    "content": "Contexto de negociação.",
                },
            ).status_code
            == 200
        )
        client.app.state.provider_repository.save(
            "openai",
            ProviderUpdate(
                model="test-model", enabled=True, api_key=SecretStr("synthetic-provider-key")
            ),
            company,
        )
        client.app.state.collection_repository.save(
            company,
            str(uuid4()),
            {
                "nome": "Contato sintético",
                "telefone": "+5511999990000",
                "operador": "Operador sintético",
            },
            [
                (str(uuid4()), "FROM_HUB", "Quero negociar.", datetime.now(UTC)),
                (str(uuid4()), "TO_HUB", "Vamos conversar.", datetime.now(UTC)),
            ],
        )
        row = client.get(base + "/collection/conversations", headers=headers).json()["items"][0]

        def handler(request):
            assert client.app.state.database.engine.pool.checkedout() == 0
            return httpx.Response(
                200,
                json={
                    "status": "completed",
                    "output": [
                        {
                            "type": "message",
                            "content": [
                                {
                                    "type": "output_text",
                                    "text": json.dumps(
                                        {
                                            "classification_id": str(label),
                                            "reason": "Cliente pediu negociação.",
                                        }
                                    ),
                                }
                            ],
                        }
                    ],
                },
            )

        client.app.state.ai_client.transport = httpx.MockTransport(handler)
        endpoint = base + f"/collection/conversations/{row['id']}/process"
        assert client.post(endpoint, headers=headers, json={}).status_code == 200
        assert client.post(endpoint, headers=headers, json={}).json()["cached"] is True
        home = client.get("/api/analyses", headers=headers).json()
        assert home["total"] == 1 and home["items"][0]["tabulacao_ia"] == "Negociação"


def test_only_one_default_classification_per_company_in_postgres(pg_settings):
    with TestClient(create_app(pg_settings)) as client:
        headers = auth(client)
        company = client.post(
            "/api/companies", headers=headers, json={"nome": "Padrões", "slug": "padroes"}
        ).json()["id"]
        path = f"/api/companies/{company}/classifications"
        first = client.post(path, headers=headers, json={"name": "Primeira", "is_default": True})
        second = client.post(path, headers=headers, json={"name": "Segunda", "is_default": True})
        assert first.status_code == 201 and second.status_code == 201
        items = client.get(path, headers=headers).json()["items"]
        assert [item["id"] for item in items if item["is_default"]] == [second.json()["id"]]
        with pytest.raises(IntegrityError), client.app.state.database.engine.begin() as db:
            db.execute(
                update(conversation_classifications)
                .where(conversation_classifications.c.id == first.json()["id"])
                .values(is_default=1)
            )


def test_ai_threshold_is_independent_of_collection_limit_in_postgres(pg_settings):
    with TestClient(create_app(pg_settings)) as client:
        headers = auth(client)
        company = client.post(
            "/api/companies",
            headers=headers,
            json={"nome": "Controle de IA", "slug": "controle-ia"},
        ).json()["id"]
        base = f"/api/companies/{company}/collection"
        assert client.get(base + "/ai-threshold", headers=headers).json() == {
            "minimum_messages_for_ai": 0
        }
        assert (
            client.put(
                base + "/ai-threshold", headers=headers, json={"minimum_messages_for_ai": 10}
            ).status_code
            == 200
        )
        assert (
            client.put(base + "/settings", headers=headers, json={"message_limit": 20}).status_code
            == 200
        )
        assert client.get(base + "/ai-threshold", headers=headers).json() == {
            "minimum_messages_for_ai": 10
        }
        assert (
            client.put(
                base + "/ai-threshold", headers=headers, json={"minimum_messages_for_ai": 100}
            ).status_code
            == 422
        )


def test_summary_queue_reservation_and_expired_owner_in_postgres(pg_settings):
    from concurrent.futures import ThreadPoolExecutor
    from datetime import timedelta

    from src.core.errors import AppError
    from src.models.tables import conversation_summary_jobs
    from src.repositories.collection import CollectionRepository
    from src.repositories.summary_queue import SummaryQueue

    with TestClient(create_app(pg_settings)) as client:
        company_id = client.post(
            "/api/companies", headers=auth(client), json={"nome": "Fila", "slug": "fila"}
        ).json()["id"]
        collection = client.app.state.collection_repository
        database = client.app.state.database
        other = CollectionRepository(database, collection.cipher)
        pool = database.engine.pool
        with collection.collecting(company_id):
            assert pool.checkedout() == 0
            with pytest.raises(AppError, match="andamento"), other.collecting(company_id):
                pytest.fail("Reserva duplicada")
        reference = str(uuid4())
        collection.save(company_id, reference, {}, [])
        with database.connection() as db:
            from src.models.tables import conversas

            conversation_id = db.execute(
                select(conversas.c.id).where(conversas.c.referencia_externa == reference)
            ).scalar_one()
            queue = SummaryQueue(database)
            queue.enqueue(db, company_id, conversation_id, True)
        with ThreadPoolExecutor(max_workers=2) as executor:
            claims = list(executor.map(lambda _: queue.claim(), range(2)))
        first = next(job for job in claims if job is not None)
        assert sum(job is not None for job in claims) == 1
        with database.connection() as db:
            db.execute(
                update(conversation_summary_jobs).values(
                    available_at=datetime.now(UTC) - timedelta(seconds=1)
                )
            )
        recovered = SummaryQueue(database).claim()
        assert recovered is not None and recovered.attempts == 2
        assert recovered.owner != first.owner
        queue.finish(first)
        with database.connection() as db:
            assert (
                db.execute(select(conversation_summary_jobs.c.owner)).scalar_one()
                == recovered.owner
            )
        queue.finish(recovered)
        with database.connection() as db:
            assert db.execute(select(conversation_summary_jobs.c.state)).scalar_one() == "done"


def test_company_providers_preserve_legacy_and_isolate_changes(pg_settings):
    from src.models.tables import company_providers
    from src.schemas.settings import ProviderUpdate

    with TestClient(create_app(pg_settings)) as client:
        headers = auth(client)
        ids = [
            client.post(
                "/api/companies", headers=headers, json={"nome": name, "slug": name.lower()}
            ).json()["id"]
            for name in ("Primeira", "Segunda")
        ]
        repository = client.app.state.provider_repository
        repository.save(
            "openai",
            ProviderUpdate(
                model="legacy-model",
                api_key=SecretStr("synthetic-legacy-key"),
                enabled=True,
            ),
        )
        with repository.database.connection() as db:
            company_providers.drop(db)
            db.execute(migrations.delete().where(migrations.c.version == 12))
        repository.database.migrate()
        first, second = [f"/api/companies/{company_id}/providers" for company_id in ids]
        for path in (first, second):
            response = client.get(path, headers=headers)
            assert response.status_code == 200
            assert response.json()[0]["model"] == "legacy-model"
            assert "synthetic-legacy-key" not in response.text
        saved = client.put(
            first + "/openai",
            headers=headers,
            json={
                "model": "new-model",
                "api_key": "synthetic-independent-key",
                "enabled": True,
            },
        )
        assert saved.status_code == 200, saved.text
        assert repository.key("openai", ids[0]) == "synthetic-independent-key"
        assert repository.key("openai", ids[1]) == "synthetic-legacy-key"
        assert client.delete(first + "/openai", headers=headers).status_code == 204
        assert client.get(first, headers=headers).json()[0]["has_api_key"] is False
        assert client.get(second, headers=headers).json()[0]["has_api_key"] is True


def test_postgres_company_deletion_removes_linked_crm_and_work_lease(pg_settings):
    from src.models.tables import company_work_leases, crms, empresas

    with TestClient(create_app(pg_settings)) as client:
        headers = auth(client)
        database = client.app.state.database
        with database.connection() as db:
            company_id = db.execute(
                empresas.insert()
                .values(nome="Empresa teste", slug="empresa-teste")
                .returning(empresas.c.id)
            ).scalar_one()
            crm_id = db.execute(
                crms.insert().values(empresa_id=company_id, tipo="2bfree").returning(crms.c.id)
            ).scalar_one()
            db.execute(empresas.update().where(empresas.c.id == company_id).values(crm_id=crm_id))
        path = f"/api/companies/{company_id}"
        assert client.delete(path, headers=headers).status_code == 204
        with database.connection() as db:
            assert db.execute(select(empresas.c.id)).first() is None
            assert db.execute(select(crms.c.id)).first() is None
            assert db.execute(select(company_work_leases.c.company_id)).first() is None
