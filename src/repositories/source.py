import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Literal, cast

from pydantic import SecretStr

from src.core.errors import AppError
from src.schemas.settings import Page, SourceConnection, SourceStatus

REQUIRED = {
    "empresas": {"id", "nome", "slug", "flw_company_id", "flw_token", "crm_id", "ativo"},
    "crms": {"id", "empresa_id", "tipo", "configuracao_json", "segredos_json"},
    "tabulacoes_mapeamento": {
        "id",
        "empresa_id",
        "tabulacao_flw",
        "descricao",
        "codigo_ocorrencia_vcom",
        "codigo_ocorrencia_cobmais",
        "codigos_crm_json",
    },
    "camposintegracao": {"id", "empresa_id", "campo_destino", "flw_key", "flw_nome", "ativo"},
}
# Nunca selecionamos colunas desconhecidas do CRM: segredos podem surgir em versões futuras.
PUBLIC_CRM_KEYS = {
    "baseUrl",
    "tenant",
    "credor",
    "cobmaisLimiteLoteHora",
    "cobmaisImportacaoJanelaDias",
    "cobmaisImportacaoLimiteItens",
    "limiteLoteHora",
}


def json_object(value: str | None) -> dict[str, object]:
    try:
        parsed: object = json.loads(value or "{}")
    except (ValueError, TypeError) as exc:
        raise AppError(
            "A configuração do CRM contém JSON inválido. Revise-a no integrador.", 409
        ) from exc
    if not isinstance(parsed, dict):
        raise AppError("A configuração do CRM precisa ser um objeto JSON.", 409)
    return cast(dict[str, object], parsed)


class SourceRepository:
    def __init__(self, path: Path, mode: Literal["external", "standalone"] = "external") -> None:
        self.mode = mode
        self.path = path.resolve()

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        if not self.path.is_file():
            raise AppError("Banco não encontrado. Ajuste SOURCE_DB_PATH no .env e reinicie.", 503)
        db: sqlite3.Connection | None = None
        try:
            db = sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True, timeout=3)
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA query_only=ON")
            db.execute("BEGIN")
            self.validate(db)
            yield db
        except sqlite3.Error as exc:
            raise AppError(
                "Não foi possível ler o SQLite. Verifique permissões, WAL/SHM e disponibilidade do arquivo.",
                503,
            ) from exc
        finally:
            if db is not None:
                db.close()

    def validate(self, db: sqlite3.Connection) -> None:
        for table, required in REQUIRED.items():
            columns = {row["name"] for row in db.execute(f"PRAGMA table_info({table})")}
            if not required <= columns:
                raise AppError(
                    f"Esquema incompatível na tabela {table}. Atualize o integrador antes de conectar.",
                    409,
                )

    def status(self) -> SourceStatus:
        try:
            with self.connection():
                pass
            return SourceStatus(
                connected=True,
                path=str(self.path),
                message=(
                    "Banco próprio ativo. A aplicação funciona sem o integrador."
                    if self.mode == "standalone"
                    else "Conectado ao integrador em modo somente leitura."
                ),
                mode=self.mode,
            )
        except AppError as exc:
            return SourceStatus(
                connected=False, path=str(self.path), message=exc.message, mode=self.mode
            )

    def companies(self, page: int, size: int, search: str, company_id: int | None = None) -> Page:
        with self.connection() as db:
            # Escape LIKE: os caracteres do usuário não são curingas SQL.
            term = "%" + search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
            condition = "WHERE e.nome LIKE ? ESCAPE '\\' OR e.slug LIKE ? ESCAPE '\\'"
            condition = "WHERE (" + condition.removeprefix("WHERE ") + ") AND (? IS NULL OR e.id=?)"
            params = (term, term, company_id, company_id)
            total = db.execute(f"SELECT count(*) FROM empresas e {condition}", params).fetchone()[0]
            rows = db.execute(
                f"""SELECT e.id,e.nome,e.slug,e.ativo,e.flw_company_id,
                CASE WHEN e.flw_token IS NOT NULL AND trim(e.flw_token)<>'' THEN 1 ELSE 0 END AS flw_token_configurado,
                c.tipo AS crm_tipo FROM empresas e LEFT JOIN crms c
                ON c.id=e.crm_id AND c.empresa_id=e.id {condition}
                ORDER BY e.nome,e.id LIMIT ? OFFSET ?""",
                (*params, size, (page - 1) * size),
            ).fetchall()
            return Page(
                items=[dict(row) for row in rows],
                total=total,
                page=page,
                size=size,
                has_next=page * size < total,
            )

    def company(self, company_id: int) -> dict[str, object]:
        with self.connection() as db:
            columns = {row["name"] for row in db.execute("PRAGMA table_info(empresas)")}
            optional = [
                name
                for name in (
                    "flw_auto_conclusao_ativa",
                    "flw_auto_conclusao_minutos",
                    "flw_auto_conclusao_categoria",
                    "flw_auto_conclusao_descricao",
                    "flw_auto_conclusao_dias",
                    "flw_auto_conclusao_inicio",
                    "flw_auto_conclusao_fim",
                )
                if name in columns
            ]
            select = ",".join(
                ["id", "nome", "slug", "ativo", "flw_company_id", "crm_id"] + optional
            )
            row = db.execute(
                f"SELECT {select}, (flw_token IS NOT NULL AND trim(flw_token)<>'') AS flw_token_configurado FROM empresas WHERE id=?",
                (company_id,),
            ).fetchone()
            if row is None:
                raise AppError("Empresa não encontrada no integrador.", 404)
            result: dict[str, object] = dict(row)
            crm = db.execute(
                "SELECT id,tipo,configuracao_json,segredos_json FROM crms WHERE id=? AND empresa_id=?",
                (row["crm_id"], company_id),
            ).fetchone()
            result["crm"] = None
            if crm:
                config = json_object(crm["configuracao_json"])
                public_config = {k: v for k, v in config.items() if k in PUBLIC_CRM_KEYS}
                imports = config.get("importacao")
                if isinstance(imports, dict):
                    for name in (
                        "dataInicial",
                        "janelaDias",
                        "limiteItens",
                        "retroativaAtiva",
                        "diariaAtiva",
                        "mesesSemCadastros",
                    ):
                        value = imports.get(name)
                        if value is None or isinstance(value, (str, bool, int, float)):
                            public_config["importacao." + name] = value
                secrets = json_object(crm["segredos_json"])
                # Somente flags de presença são expostas; nenhuma credencial vai ao navegador.
                result["crm"] = {
                    "id": crm["id"],
                    "tipo": crm["tipo"],
                    "configuracao": public_config,
                    "segredos_configurados": any(bool(v) for v in secrets.values()),
                    "campos_configurados": sorted(config.keys()),
                }
            return result

    def mapping(self, company_id: int, kind: str, page: int, size: int) -> Page:
        self.company(company_id)
        queries = {
            "tabulacoes": (
                "tabulacoes_mapeamento",
                "id,tabulacao_flw,codigo_ocorrencia_vcom,codigo_ocorrencia_cobmais,codigos_crm_json,descricao",
            ),
            "campos": ("camposintegracao", "id,campo_destino,flw_key,flw_nome,ativo"),
        }
        table, columns = queries[kind]
        with self.connection() as db:
            total = db.execute(
                f"SELECT count(*) FROM {table} WHERE empresa_id=?", (company_id,)
            ).fetchone()[0]
            rows = db.execute(
                f"SELECT {columns} FROM {table} WHERE empresa_id=? ORDER BY id LIMIT ? OFFSET ?",
                (company_id, size, (page - 1) * size),
            ).fetchall()
            return Page(
                items=[dict(row) for row in rows],
                total=total,
                page=page,
                size=size,
                has_next=page * size < total,
            )

    def runtime_connection(self, company_id: int) -> SourceConnection:
        """Carrega credenciais para serviços futuros; nunca ligado a uma rota HTTP."""
        with self.connection() as db:
            company = db.execute(
                "SELECT flw_company_id,flw_token,crm_id FROM empresas WHERE id=?", (company_id,)
            ).fetchone()
            if company is None:
                raise AppError("Empresa não encontrada no integrador.", 404)
            crm = db.execute(
                "SELECT tipo,configuracao_json,segredos_json FROM crms WHERE id=? AND empresa_id=?",
                (company["crm_id"], company_id),
            ).fetchone()
            configuration = json_object(crm["configuracao_json"]) if crm else {}
            secret_object = json_object(crm["segredos_json"]) if crm else {}
            return SourceConnection(
                company_id=company_id,
                flw_company_id=company["flw_company_id"],
                flw_token=SecretStr(company["flw_token"]) if company["flw_token"] else None,
                crm_type=crm["tipo"] if crm else None,
                crm_configuration=configuration,
                crm_secrets_json=SecretStr(json.dumps(secret_object)),
            )
