"""Instruções, classificações por empresa e decisões de IA."""

from sqlalchemy.engine import Connection

from src.models.tables import (
    company_ai_settings,
    conversation_classifications,
    conversation_decisions,
)

VERSION = 5


def upgrade(connection: Connection) -> None:
    for table in (company_ai_settings, conversation_classifications, conversation_decisions):
        table.create(connection, checkfirst=True)
