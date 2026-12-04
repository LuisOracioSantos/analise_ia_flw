from contextlib import AbstractContextManager
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import Table, and_, delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.engine import Connection
from sqlalchemy.sql import ColumnElement

from src.core.errors import AppError
from src.db.database import Database
from src.models.tables import company_providers, providers
from src.schemas.settings import Provider, ProviderUpdate, ProviderView


class SettingsRepository:
    def __init__(self, database: Database | Path, encryption_key: str) -> None:
        self.database = Database(database) if isinstance(database, Path) else database
        self.database.migrate()
        self.cipher = Fernet(encryption_key.encode())
        if not self.database.is_postgres and self.database.engine.url.database not in (
            None,
            ":memory:",
        ):
            Path(str(self.database.engine.url.database)).chmod(0o600)

    def connection(self) -> AbstractContextManager[Connection]:
        return self.database.connection()

    @staticmethod
    def scope(provider: Provider, company_id: int | None) -> tuple[Table, ColumnElement[bool]]:
        if company_id is None:
            return providers, providers.c.provider == provider
        return company_providers, and_(
            company_providers.c.company_id == company_id, company_providers.c.provider == provider
        )

    def get(self, provider: Provider, company_id: int | None = None) -> ProviderView:
        table, condition = self.scope(provider, company_id)
        with self.database.connection() as db:
            row = db.execute(select(table).where(condition)).mappings().first()
        if row is None:
            return ProviderView(
                provider=provider, model="", enabled=False, has_api_key=False, timeout_seconds=30
            )
        return ProviderView(
            provider=provider,
            model=row["model"],
            enabled=bool(row["enabled"]),
            has_api_key=bool(row["encrypted_key"]),
            timeout_seconds=row["timeout_seconds"],
        )

    def key(self, provider: Provider, company_id: int | None = None) -> str:
        table, condition = self.scope(provider, company_id)
        with self.database.connection() as db:
            encrypted = db.execute(
                select(table.c.encrypted_key).where(condition)
            ).scalar_one_or_none()
        if not encrypted:
            raise AppError("Cadastre a chave de API antes de testar a conexão.", 409)
        try:
            return self.cipher.decrypt(str(encrypted).encode()).decode()
        except InvalidToken:
            raise AppError(
                "A chave de criptografia mudou. Restaure ENCRYPTION_KEY ou recadastre a API.", 409
            ) from None

    def save(
        self, provider: Provider, value: ProviderUpdate, company_id: int | None = None
    ) -> ProviderView:
        table, condition = self.scope(provider, company_id)
        key = (
            self.cipher.encrypt(value.api_key.get_secret_value().encode()).decode()
            if value.api_key
            else None
        )
        with self.database.connection() as db:
            old = db.execute(select(table).where(condition).with_for_update()).mappings().first()
            key = key or (str(old["encrypted_key"]) if old and old["encrypted_key"] else None)
            if value.enabled and not key:
                raise AppError("Cadastre uma chave de API para habilitar este provedor.", 409)
            insert = pg_insert(table) if self.database.is_postgres else sqlite_insert(table)
            values = {
                "provider": provider,
                "model": value.model,
                "encrypted_key": key,
                "enabled": int(value.enabled),
                "timeout_seconds": value.timeout_seconds,
            }
            if company_id is not None:
                values["company_id"] = company_id
            statement = insert.values(**values)
            db.execute(
                statement.on_conflict_do_update(
                    index_elements=["provider"]
                    if company_id is None
                    else ["company_id", "provider"],
                    set_={k: v for k, v in values.items() if k not in ("provider", "company_id")},
                )
            )
        return self.get(provider, company_id)

    def delete(self, provider: Provider, company_id: int | None = None) -> None:
        table, condition = self.scope(provider, company_id)
        with self.database.connection() as db:
            db.execute(delete(table).where(condition))
