from datetime import date

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class ScheduleInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool = Field(strict=True)
    days: list[int] = Field(max_length=7)
    time: str = Field(pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")

    @field_validator("days")
    @classmethod
    def valid_days(cls, days: list[int]) -> list[int]:
        if any(type(day) is not int or day < 0 or day > 6 for day in days):
            raise ValueError("Escolha dias válidos da semana.")
        if len(set(days)) != len(days):
            raise ValueError("Não repita dias da semana.")
        return sorted(days)

    @model_validator(mode="after")
    def enabled_needs_days(self) -> "ScheduleInput":
        if self.enabled and not self.days:
            raise ValueError("Escolha ao menos um dia para ativar o agendamento.")
        return self


class ScheduleView(ScheduleInput):
    timezone: str = "America/Sao_Paulo"
    last_run_date: date | None = None
    last_status: str | None = None
    last_collected: int = 0
    last_processed: int = 0
    last_failed: int = 0
    last_error: str | None = None


class AutomationInput(ScheduleInput):
    minimum_messages_for_ai: int = Field(ge=0, le=99, strict=True)
    message_limit: int | None = Field(default=None, ge=1, le=100, strict=True)


class AutomationView(ScheduleView):
    minimum_messages_for_ai: int
    message_limit: int
