"""Decide se a amostra contém troca suficiente para justificar uma chamada à IA."""

from dataclasses import dataclass

from src.schemas.collection import MessageView


@dataclass(frozen=True)
class InteractionAssessment:
    message_count: int
    has_both_sides: bool
    use_ai: bool


def assess_interaction(messages: list[MessageView], minimum: int) -> InteractionAssessment:
    relevant = [
        message
        for message in messages
        if message.direction in ("TO_HUB", "FROM_HUB")
        and message.text.strip()
        and message.text != "[mensagem sem texto]"
    ]
    both_sides = {message.direction for message in relevant} == {"TO_HUB", "FROM_HUB"}
    return InteractionAssessment(
        message_count=len(relevant),
        has_both_sides=both_sides,
        use_ai=both_sides and len(relevant) > minimum,
    )
