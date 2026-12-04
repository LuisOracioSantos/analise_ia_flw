"""Uma classificação padrão ativa por empresa, com unicidade no banco."""

from sqlalchemy import inspect, text
from sqlalchemy.engine import Connection

VERSION = 7


def upgrade(connection: Connection) -> None:
    columns = {
        column["name"] for column in inspect(connection).get_columns("conversation_classifications")
    }
    if "is_default" not in columns:
        connection.execute(
            text(
                "ALTER TABLE conversation_classifications ADD COLUMN is_default INTEGER NOT NULL DEFAULT 0"
            )
        )
    connection.execute(
        text(
            "CREATE UNIQUE INDEX IF NOT EXISTS ix_classifications_default_company "
            "ON conversation_classifications(company_id) WHERE is_default = 1"
        )
    )
