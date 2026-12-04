from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator, model_validator


class CompanyCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    nome: str = Field(min_length=1, max_length=200)
    slug: str | None = Field(
        default=None, min_length=1, max_length=100, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$"
    )
    flw_company_id: str | None = Field(
        default=None, min_length=1, max_length=200, pattern=r"^[A-Za-z0-9_-]+$"
    )
    flw_token: SecretStr | None = Field(default=None, min_length=1, max_length=8192)

    @field_validator("flw_token")
    @classmethod
    def valid_token(cls, value: SecretStr | None) -> SecretStr | None:
        if value is not None and any(
            not 33 <= ord(char) <= 126 for char in value.get_secret_value()
        ):
            raise ValueError("Informe o token sem espaços ou quebras de linha.")
        return value

    @model_validator(mode="after")
    def flw_pair(self) -> "CompanyCreate":
        if (self.flw_company_id is None) != (self.flw_token is None):
            raise ValueError("Informe o Company ID e o token FLW juntos.")
        return self
