"""Agendamentos e checkpoints da execução automática por empresa."""

from sqlalchemy.engine import Connection

from src.models.tables import auto_runs, auto_schedules

VERSION = 9


def upgrade(connection: Connection) -> None:
    auto_schedules.create(connection, checkfirst=True)
    auto_runs.create(connection, checkfirst=True)
