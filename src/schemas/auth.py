from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr

AuthOrigin = Literal["local", "integrador"]


class LoginInput(BaseModel):
    origem: AuthOrigin | None = None
    model_config = ConfigDict(extra="forbid")
    usuario: str = Field(min_length=1, max_length=100)
    senha: SecretStr = Field(min_length=1, max_length=1024)


class User(BaseModel):
    origem: AuthOrigin = "local"
    id: int
    nome: str
    usuario: str
    perfil: Literal["admin", "gestor", "operador"]
    empresaId: int | None


class LoginResult(BaseModel):
    sucesso: bool = True
    token: str
    usuario: User
    empresa: dict[str, object] | None


class UserCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    nome: str = Field(min_length=1, max_length=200)
    usuario: str = Field(min_length=1, max_length=100)
    senha: SecretStr = Field(min_length=12, max_length=1024)
    perfil: Literal["admin", "gestor", "operador"] = "operador"
    empresa_id: int | None = Field(default=None, gt=0)
