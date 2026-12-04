from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from src.schemas.settings import Provider


class ClassificationInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=2000)
    active: bool = True
    is_default: bool = False


class ClassificationView(ClassificationInput):
    id: int


class ClassificationPage(BaseModel):
    items: list[ClassificationView]
    total: int
    page: int
    size: int
    has_next: bool


class AiInstructions(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: Provider = "openai"
    instructions: str = Field(default="", max_length=8000)
    content: str = Field(default="", max_length=8000)


class AiContent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    content: str = Field(default="", max_length=8000)


class ProcessInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reprocess: bool = False


class Decision(BaseModel):
    classification_id: int | None
    classification: str
    reason: str
    provider: Provider | Literal["local"]
    model: str
    processed_at: datetime
    fingerprint: str
    tabulation_mode: Literal["ai", "default", "review"] | None = None
    summary: str | None = None
    summary_fingerprint: str | None = None

    def effective_tabulation_mode(self) -> Literal["ai", "default", "review"]:
        if self.tabulation_mode is not None:
            return self.tabulation_mode
        if self.classification_id is None:
            return "review"
        if self.provider == "local" or self.reason.startswith("Classificação padrão aplicada. "):
            return "default"
        return "ai"


class ProcessResult(BaseModel):
    decision: Decision
    cached: bool


class ModelDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    classification_id: str = Field(min_length=1, max_length=20)
    reason: str = Field(min_length=1, max_length=1000)


class AiSummarySettings(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    enabled: bool = False
    minimum_messages: int = Field(default=5, ge=1, le=10000)
    instructions: str = Field(default="", max_length=8000)
