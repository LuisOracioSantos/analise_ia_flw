"""Configuração por empresa da recuperação de mensagens FLW."""

from sqlalchemy.engine import Connection

from src.models.tables import collection_settings

VERSION = 4


def upgrade(connection: Connection) -> None:
    collection_settings.create(connection, checkfirst=True)
