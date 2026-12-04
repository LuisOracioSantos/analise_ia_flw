from src.schemas.collection import MessageView
from src.services.flw_collection import redact


def model_messages(messages: list[MessageView], names: list[str]) -> list[dict[str, str]]:
    return [
        {
            "author": "operador"
            if m.direction == "TO_HUB"
            else "cliente"
            if m.direction == "FROM_HUB"
            else "não identificado",
            "text": redact(m.text, names),
        }
        for m in messages
    ]
