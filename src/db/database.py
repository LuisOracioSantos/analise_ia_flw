from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import create_engine, insert, select, text
from sqlalchemy.engine import URL, Connection, make_url
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from src.core.errors import AppError
from src.db.migrations import (
    v001_initial,
    v002_legacy_imports,
    v003_integrator_import,
    v004_collection,
    v005_classification,
    v006_ai_context,
    v007_default_classification,
    v008_ai_threshold,
    v009_auto_schedule,
    v010_ai_summary,
    v011_summary_queue,
    v012_company_providers,
    v013_collection_metrics,
)
from src.models.tables import migrations


class Database:
    def __init__(self, url: str | Path) -> None:
        value = (
            URL.create("sqlite+pysqlite", database=str(url))
            if isinstance(url, Path)
            else make_url(url)
        )
        if value.drivername == "postgresql":
            value = value.set(drivername="postgresql+psycopg")
        self.is_postgres = value.get_backend_name() == "postgresql"
        if not self.is_postgres and value.get_backend_name() != "sqlite":
            raise AppError("DATABASE_URL deve apontar para PostgreSQL.", 503)
        if not self.is_postgres and value.database not in (None, ":memory:"):
            Path(str(value.database)).parent.mkdir(parents=True, exist_ok=True)
        # SQLite é usado somente por testes de contrato e migração legada.
        self.engine = create_engine(
            value,
            pool_pre_ping=True,
            hide_parameters=True,
            connect_args={"connect_timeout": 5}
            if self.is_postgres
            else {"check_same_thread": False},
        )

    def migrate(self) -> None:
        try:
            with self.engine.begin() as connection:
                if self.is_postgres:
                    connection.execute(text("SELECT pg_advisory_xact_lock(724935617)"))
                migrations.create(connection, checkfirst=True)
                versions = set(connection.execute(select(migrations.c.version)).scalars())
                if any(v > v013_collection_metrics.VERSION for v in versions):
                    raise AppError(
                        "O banco foi atualizado por uma versão mais recente. Atualize a aplicação.",
                        503,
                    )
                for migration in (
                    v001_initial,
                    v002_legacy_imports,
                    v003_integrator_import,
                    v004_collection,
                    v005_classification,
                    v006_ai_context,
                    v007_default_classification,
                    v008_ai_threshold,
                    v009_auto_schedule,
                    v010_ai_summary,
                    v011_summary_queue,
                    v012_company_providers,
                    v013_collection_metrics,
                ):
                    if migration.VERSION not in versions:
                        migration.upgrade(connection)
                        connection.execute(insert(migrations).values(version=migration.VERSION))
        except SQLAlchemyError:
            raise AppError(
                "Não foi possível preparar o PostgreSQL. Verifique DATABASE_URL e a disponibilidade do serviço.",
                503,
            ) from None

    @contextmanager
    def connection(self) -> Iterator[Connection]:
        try:
            with self.engine.begin() as connection:
                yield connection
        except IntegrityError:
            raise AppError(
                "O registro conflita com um cadastro existente ou uma referência inválida. Revise os dados.",
                409,
            ) from None
        except SQLAlchemyError:
            raise AppError(
                "Não foi possível acessar o banco próprio. Verifique a disponibilidade do PostgreSQL.",
                503,
            ) from None

    def close(self) -> None:
        self.engine.dispose()
