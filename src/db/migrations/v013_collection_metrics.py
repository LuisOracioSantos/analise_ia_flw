"""Metadados consultáveis para os indicadores da coleta."""

from sqlalchemy import inspect, text
from sqlalchemy.engine import Connection

VERSION = 13


def upgrade(connection: Connection) -> None:
    columns = {
        "conversas": {"tabulation_error": "INTEGER NOT NULL DEFAULT 0"},
        "conversation_decisions": {
            "tabulation_mode": "VARCHAR(12)",
            "has_summary": "INTEGER NOT NULL DEFAULT 0",
        },
    }
    for table, additions in columns.items():
        existing = {column["name"] for column in inspect(connection).get_columns(table)}
        for name, definition in additions.items():
            if name not in existing:
                connection.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {definition}"))
    connection.execute(
        text(
            "CREATE INDEX IF NOT EXISTS ix_decisions_metrics_backfill "
            "ON conversation_decisions(conversation_id) WHERE tabulation_mode IS NULL"
        )
    )
    connection.execute(
        text(
            "CREATE INDEX IF NOT EXISTS ix_summary_jobs_failed_company "
            "ON conversation_summary_jobs(company_id) WHERE state = 'failed'"
        )
    )
