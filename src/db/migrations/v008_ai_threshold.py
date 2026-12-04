"""Limite de interação para decidir entre IA e classificação padrão."""

from sqlalchemy import inspect, text
from sqlalchemy.engine import Connection

VERSION = 8


def upgrade(connection: Connection) -> None:
    columns = {
        column["name"] for column in inspect(connection).get_columns("flw_collection_settings")
    }
    if "minimum_messages_for_ai" not in columns:
        connection.execute(
            text(
                "ALTER TABLE flw_collection_settings "
                "ADD COLUMN minimum_messages_for_ai INTEGER NOT NULL DEFAULT 0"
            )
        )
