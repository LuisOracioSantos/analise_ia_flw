from datetime import UTC, date, datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


class CollectionSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message_limit: int = Field(default=10, ge=1, le=100, strict=True)


class AiThreshold(BaseModel):
    model_config = ConfigDict(extra="forbid")
    minimum_messages_for_ai: int = Field(default=0, ge=0, le=99, strict=True)


class CollectionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    page: int = Field(default=1, ge=1, le=10000, strict=True)
    day: date | None = None


class CollectionResult(BaseModel):
    day: date
    page: int
    has_next: bool
    examined: int
    collected: int
    skipped: int
    failed: int
    messages: int
    message_limit: int


class CollectedRow(BaseModel):
    id: int
    status: str
    messages: int
    collected_at: datetime
    nome: str | None = None
    telefone: str | None = None
    operador: str | None = None
    classification: str | None = None

    @field_validator("collected_at")
    @classmethod
    def utc_collected_at(cls, value: datetime) -> datetime:
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


class CollectedPage(BaseModel):
    items: list[CollectedRow]
    total: int
    page: int
    size: int
    has_next: bool


class MessageView(BaseModel):
    id: int
    direction: str
    text: str
    created_at: datetime

    @field_validator("created_at")
    @classmethod
    def utc_created_at(cls, value: datetime) -> datetime:
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


class MessagePage(BaseModel):
    items: list[MessageView]
    total: int
    page: int
    size: int
    has_next: bool


class ConversationDetail(BaseModel):
    id: int
    reference: str
    nome: str | None = None
    telefone: str | None = None
    operador: str | None = None
    sample: str
    history_complete: bool = False
    status: str


class CollectionMetrics(BaseModel):
    missing_classification_criteria: int = 0
    messages: int
    ai_tabulations: int
    default_tabulations: int
    tabulation_errors: int
    summary_errors: int
    summaries: int
