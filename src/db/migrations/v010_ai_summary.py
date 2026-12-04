"""Configuração de resumos de conversas por empresa."""

from sqlalchemy.engine import Connection

from src.models.tables import company_ai_summary

VERSION = 10


def upgrade(connection: Connection) -> None:
    company_ai_summary.create(connection, checkfirst=True)
