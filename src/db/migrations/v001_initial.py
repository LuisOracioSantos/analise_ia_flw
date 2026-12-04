"""Migração inicial do banco próprio. Nunca modifica o SQLite do integrador."""

from sqlalchemy.engine import Connection

from src.models.tables import metadata

VERSION = 1


def upgrade(connection: Connection) -> None:
    metadata.create_all(connection)
