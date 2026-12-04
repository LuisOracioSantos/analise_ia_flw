from sqlalchemy.engine import Connection

from src.models.tables import legacy_imports

VERSION = 2


def upgrade(connection: Connection) -> None:
    legacy_imports.create(connection, checkfirst=True)
