"""Referências e auditoria da importação explícita do integrador."""

from sqlalchemy.engine import Connection

from src.models.tables import integrator_companies, integrator_crms, integrator_imports

VERSION = 3


def upgrade(connection: Connection) -> None:
    for table in (integrator_companies, integrator_crms, integrator_imports):
        table.create(connection, checkfirst=True)
