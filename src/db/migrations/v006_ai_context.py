"""Contexto de negócio criptografado por empresa, sem alterar instruções existentes."""

from sqlalchemy.engine import Connection

from src.models.tables import company_ai_context

VERSION = 6


def upgrade(connection: Connection) -> None:
    company_ai_context.create(connection, checkfirst=True)
