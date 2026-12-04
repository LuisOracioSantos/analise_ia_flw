"""Isola a configuração de provedores por empresa."""

from sqlalchemy import insert, select, true
from sqlalchemy.engine import Connection

from src.models.tables import company_providers, empresas, providers

VERSION = 12


def upgrade(connection: Connection) -> None:
    company_providers.create(connection, checkfirst=True)
    fields = ("provider", "model", "encrypted_key", "enabled", "timeout_seconds")
    existing = select(empresas.c.id, *(providers.c[field] for field in fields)).select_from(
        empresas.join(providers, true())
    )
    connection.execute(insert(company_providers).from_select(("company_id", *fields), existing))
