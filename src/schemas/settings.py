from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator

Provider = Literal["openai", "gemini"]


class ProviderUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model: str = Field(min_length=1, max_length=120, pattern=r"^[a-zA-Z0-9._-]+$")
    api_key: SecretStr | None = None
    enabled: bool = False
    timeout_seconds: int = Field(default=30, ge=5, le=60)

    @field_validator("api_key")
    @classmethod
    def validate_api_key(cls, value: SecretStr | None) -> SecretStr | None:
        if value is not None:
            key = value.get_secret_value().strip()
            if not 10 <= len(key) <= 512 or any(c.isspace() for c in key):
                raise ValueError("Informe uma chave de API válida, sem espaços.")
            return SecretStr(key)
        return None


class ProviderView(BaseModel):
    provider: Provider
    model: str
    enabled: bool
    has_api_key: bool
    timeout_seconds: int


class TestResult(BaseModel):
    ok: bool
    message: str


class SourceStatus(BaseModel):
    backend: str = "sqlite"
    hub_configured: bool = False
    integrator_configured: bool = False
    integrator_connected: bool = False
    integrator_message: str | None = None
    mode: Literal["external", "standalone"] = "external"
    connected: bool
    path: str
    message: str


class Page(BaseModel):
    items: list[dict[str, object]]
    total: int
    page: int
    size: int
    has_next: bool


class SourceConnection(BaseModel):
    configuracao_importada_json: SecretStr | None = None
    """Uso interno: segredos são mascarados inclusive na representação do modelo."""

    company_id: int
    flw_company_id: str | None
    flw_token: SecretStr | None
    crm_type: str | None
    crm_configuration: dict[str, object]
    crm_secrets_json: SecretStr
