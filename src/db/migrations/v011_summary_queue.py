"""Fila persistente de resumos e reservas temporárias por empresa."""

from sqlalchemy.engine import Connection

from src.models.tables import company_work_leases, conversation_summary_jobs

VERSION = 11


def upgrade(connection: Connection) -> None:
    company_work_leases.create(connection, checkfirst=True)
    conversation_summary_jobs.create(connection, checkfirst=True)
