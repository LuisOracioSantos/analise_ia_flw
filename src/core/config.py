from pathlib import Path
from typing import Literal

from cryptography.fernet import Fernet
from pydantic import SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ROOT / ".env", extra="ignore", hide_input_in_errors=True
    )
    environment: Literal["local", "test"] = "local"
    database_url: SecretStr
    auth_mode: Literal["local", "integrador"] = "local"
    encryption_key: SecretStr
    hub_database_url: SecretStr | None = None
    source_db_path: Path | None = None
    standalone_db_path: Path = ROOT / "data" / "cadastros.db"
    initial_admin_username: str = "admin"
    initial_admin_password: SecretStr | None = None
    app_db_path: Path = ROOT / "data" / "analise_ia.db"

    @field_validator("hub_database_url", mode="before")
    @classmethod
    def empty_hub_url(cls, value: object) -> object:
        return None if isinstance(value, str) and not value.strip() else value

    @field_validator("database_url")
    @classmethod
    def valid_database_url(cls, value: SecretStr) -> SecretStr:
        try:
            url = make_url(value.get_secret_value())
            if url.drivername not in ("postgresql", "postgresql+psycopg", "sqlite+pysqlite"):
                raise ValueError()
            if url.get_backend_name() == "postgresql" and (
                not url.host or not url.database or not url.username
            ):
                raise ValueError()
        except (ArgumentError, ValueError):
            raise ValueError(
                "Informe DATABASE_URL no formato postgresql+psycopg://usuario:senha@servidor:5432/banco."
            ) from None
        return value

    @field_validator("encryption_key")
    @classmethod
    def validate_key(cls, value: SecretStr) -> SecretStr:
        Fernet(value.get_secret_value().encode())
        return value

    @field_validator("source_db_path", mode="before")
    @classmethod
    def empty_source(cls, value: object) -> object:
        return None if isinstance(value, str) and not value.strip() else value

    @field_validator("initial_admin_password", mode="before")
    @classmethod
    def empty_initial_password(cls, value: object) -> object:
        return None if value == "" else value

    @field_validator("initial_admin_username")
    @classmethod
    def valid_username(cls, value: str) -> str:
        if not value.strip() or len(value.strip()) > 100:
            raise ValueError("Informe um usuário inicial com até 100 caracteres.")
        return value.strip()

    @model_validator(mode="after")
    def validate_paths(self) -> "Settings":
        if (
            make_url(self.database_url.get_secret_value()).get_backend_name() != "postgresql"
            and self.environment != "test"
        ):
            raise ValueError(
                "O banco próprio deve ser PostgreSQL. SQLite é permitido apenas nos testes isolados."
            )
        if self.auth_mode == "integrador" and self.source_db_path is None:
            raise ValueError(
                "O login do integrador exige SOURCE_DB_PATH. Para funcionar sem SQLite, use AUTH_MODE=local."
            )
        for name in ("source_db_path", "standalone_db_path", "app_db_path"):
            value = getattr(self, name)
            if value is not None:
                setattr(
                    self,
                    name,
                    (ROOT / value).resolve() if not value.is_absolute() else value.resolve(),
                )
        paths = [self.app_db_path, self.standalone_db_path]
        if self.source_db_path is not None:
            paths.append(self.source_db_path)
        if len(set(paths)) != len(paths):
            raise ValueError(
                "Os bancos de configurações, cadastros locais e integrador devem usar caminhos diferentes."
            )
        return self
