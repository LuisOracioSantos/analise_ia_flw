from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from src.schemas.settings import Provider


class AnalysisResult(BaseModel):
    """Contrato interno para resultados concluídos pela IA ou pela regra local."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    empresa_id: int = Field(gt=0)
    conversa_id: str = Field(min_length=1, max_length=200)
    nome: str | None = Field(default=None, max_length=200)
    telefone: str | None = Field(default=None, max_length=40)
    operador: str | None = Field(default=None, max_length=200)
    tabulacao_ia: str = Field(min_length=1, max_length=300)
    provedor: Provider | Literal["local"]
    modelo: str = Field(min_length=1, max_length=120)


class AnalysisRow(BaseModel):
    empresa_id: int | None = None
    conversa_registro_id: int | None = None
    id: int
    nome: str | None
    telefone: str | None
    operador: str | None
    tabulacao_ia: str


class AnalysisPage(BaseModel):
    items: list[AnalysisRow]
    total: int
    page: int
    size: int
    has_next: bool
