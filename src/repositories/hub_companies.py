from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from psycopg import Connection, Error, connect
from psycopg.rows import dict_row
from pydantic import SecretStr

from src.core.errors import AppError
from src.schemas.settings import Page


@contextmanager
def hub_connection(url: SecretStr) -> Iterator[Connection[dict[str, Any]]]:
    try:
        with connect(
            url.get_secret_value(),
            row_factory=dict_row,
            connect_timeout=3,
            options="-c default_transaction_read_only=on -c statement_timeout=5000",
        ) as db:
            db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            yield db
    except Error:
        raise AppError("Não foi possível consultar o PostgreSQL do Hub Integrador.", 503) from None


def search_hub_companies(url: SecretStr, page: int, size: int, search: str) -> Page:
    term = "%" + search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    with hub_connection(url) as db:
        count = db.execute(
            "SELECT count(*) AS total FROM empresas WHERE nome ILIKE %s OR slug ILIKE %s",
            (term, term),
        ).fetchone()
        rows = db.execute(
            """SELECT e.id, e.nome, e.slug, e.ativo, e.flw_company_id,
                      CASE WHEN nullif(trim(e.flw_token), '') IS NULL THEN 0 ELSE 1 END
                          AS flw_token_configurado,
                      c.tipo AS crm_tipo
                 FROM empresas e
                 LEFT JOIN crms c ON c.id = e.crm_id AND c.empresa_id = e.id
                WHERE e.nome ILIKE %s OR e.slug ILIKE %s
                ORDER BY e.nome, e.id LIMIT %s OFFSET %s""",
            (term, term, size, (page - 1) * size),
        ).fetchall()
    total = int(count["total"]) if count else 0
    return Page(items=rows, total=total, page=page, size=size, has_next=page * size < total)


TABULATION_COLUMNS = (
    "tabulacao_flw",
    "descricao",
    "codigo_ocorrencia_vcom",
    "codigo_ocorrencia_cobmais",
    "codigos_crm_json",
)


def hub_company_snapshot(
    url: SecretStr, company_id: int, *, include_token: bool = False
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    columns = "nome, slug, ativo, flw_company_id"
    if include_token:
        columns += ", flw_token"
    with hub_connection(url) as db:
        company = db.execute(
            f"SELECT {columns} FROM empresas WHERE id = %s", (company_id,)
        ).fetchone()
        if company is None:
            raise AppError("Empresa não encontrada no Hub Integrador.", 404)
        rows = db.execute(
            f"""SELECT {", ".join(TABULATION_COLUMNS)}
                FROM tabulacoes_mapeamento WHERE empresa_id = %s ORDER BY id""",
            (company_id,),
        ).fetchall()
    return company, rows
