"""Copia um snapshot consistente do SQLite; grava somente no banco próprio."""

import hashlib
import json
import sqlite3
from collections.abc import Iterator
from typing import cast

from sqlalchemy import func, insert, or_, select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.engine import Connection

from src.core.errors import AppError
from src.models.tables import (
    campos,
    crms,
    empresas,
    integrator_companies,
    integrator_crms,
    integrator_imports,
    tabulacoes,
)
from src.repositories.settings import SettingsRepository
from src.repositories.source import SourceRepository, json_object
from src.schemas.integrator_import import ImportSummary


def source_key(source: SourceRepository) -> str:
    return hashlib.sha256(("external:" + str(source.path)).encode()).hexdigest()


class IntegratorImport:
    def __init__(self, source: SourceRepository, local: SettingsRepository) -> None:
        self.source = source
        self.local = local
        self.key = source_key(source)

    def encrypt(self, value: object) -> str:
        return self.local.cipher.encrypt(
            json.dumps(value, ensure_ascii=False, sort_keys=True).encode()
        ).decode()

    def batches(self, source: sqlite3.Connection) -> Iterator[list[dict[str, object]]]:
        cursor = 0
        while True:
            rows = source.execute(
                "SELECT * FROM empresas WHERE id>? ORDER BY id LIMIT 100", (cursor,)
            ).fetchall()
            if not rows:
                break
            yield [dict(r) for r in rows]
            cursor = int(rows[-1]["id"])

    def children(
        self, source: sqlite3.Connection, table: str, ids: list[int], available: set[str]
    ) -> list[dict[str, object]]:
        if table not in available:
            return []
        placeholders = ",".join("?" for _ in ids)
        return [
            dict(r)
            for r in source.execute(
                f"SELECT * FROM {table} WHERE empresa_id IN ({placeholders})", ids
            )
        ]

    def run(self, actor_id: int) -> ImportSummary:
        summary = ImportSummary()
        # O mesmo snapshot SQLite alimenta toda a transação PostgreSQL.
        with self.source.connection() as source, self.local.database.connection() as target:
            if (
                self.local.database.is_postgres
                and not target.execute(
                    text("SELECT pg_try_advisory_xact_lock(724935620)")
                ).scalar_one()
            ):
                raise AppError(
                    "Já existe uma importação em andamento. Aguarde a conclusão antes de importar novamente.",
                    409,
                )
            available = {
                r[0] for r in source.execute("SELECT name FROM sqlite_master WHERE type='table'")
            }
            for batch in self.batches(source):
                self.import_batch(source, target, batch, available, summary)
            target.execute(
                insert(integrator_imports).values(
                    source_key=self.key, actor_id=actor_id, summary_json=summary.model_dump_json()
                )
            )
        return summary

    def import_batch(
        self,
        source: sqlite3.Connection,
        target: Connection,
        batch: list[dict[str, object]],
        available: set[str],
        summary: ImportSummary,
    ) -> None:
        ids = [int(cast(int, row["id"])) for row in batch]
        children = {
            table: self.children(source, table, ids, available)
            for table in ("crms", "tabulacoes_mapeamento", "camposintegracao", "configuracao_flw")
        }
        # Consultas em lote: não há leitura individual de filhos por empresa.
        references = {
            int(r["external_id"]): int(r["company_id"])
            for r in target.execute(
                select(integrator_companies).where(
                    integrator_companies.c.source_key == self.key,
                    integrator_companies.c.external_id.in_(ids),
                )
            ).mappings()
        }
        slugs = [str(r["slug"]) for r in batch]
        fallbacks = [f"{r['slug']}-import-{self.key[:8]}-{r['id']}" for r in batch]
        accounts = [str(r["flw_company_id"]) for r in batch if r.get("flw_company_id")]
        rows = (
            target.execute(
                select(empresas.c.id, empresas.c.slug, empresas.c.flw_company_id).where(
                    or_(
                        empresas.c.id.in_(list(references.values())),
                        empresas.c.slug.in_(slugs + fallbacks),
                        empresas.c.flw_company_id.in_(accounts),
                    )
                )
            )
            .mappings()
            .all()
        )
        by_account = {str(r["flw_company_id"]): int(r["id"]) for r in rows if r["flw_company_id"]}
        by_slug = {str(r["slug"]): int(r["id"]) for r in rows}
        local_ids: dict[int, int] = {}
        for row in batch:
            remote_id = int(cast(int, row["id"]))
            if not row.get("nome") or not row.get("slug"):
                raise AppError(
                    "Uma empresa da origem está sem nome ou identificador. Corrija o cadastro no integrador e importe novamente.",
                    409,
                )
            existing = references.get(remote_id) or by_account.get(str(row.get("flw_company_id")))
            slug = str(row["slug"])
            if slug in by_slug and by_slug[slug] != existing:
                slug = f"{slug}-import-{self.key[:8]}-{remote_id}"
                if slug in by_slug and by_slug[slug] != existing:
                    raise AppError(
                        "Existe um conflito de identificador entre empresas locais e importadas. Revise os cadastros antes de importar.",
                        409,
                    )
            values = {
                k: v
                for k, v in row.items()
                if k in empresas.c and k not in ("id", "crm_id", "flw_token")
            }
            values["slug"] = slug
            token = row.get("flw_token")
            values["flw_token"] = (
                self.local.cipher.encrypt(str(token).encode()).decode() if token else None
            )
            if existing is None:
                existing = int(
                    target.execute(
                        insert(empresas).values(**values).returning(empresas.c.id)
                    ).scalar_one()
                )
                summary.empresas_criadas += 1
            else:
                target.execute(update(empresas).where(empresas.c.id == existing).values(**values))
                summary.empresas_atualizadas += 1
            local_ids[remote_id] = existing
            by_slug[slug] = existing
            snapshot = {
                "empresa": row,
                **{
                    name: [item for item in items if item["empresa_id"] == remote_id]
                    for name, items in children.items()
                },
            }
            statement = (
                pg_insert(integrator_companies)
                if self.local.database.is_postgres
                else sqlite_insert(integrator_companies)
            ).values(
                source_key=self.key,
                external_id=remote_id,
                company_id=existing,
                snapshot_encrypted=self.encrypt(snapshot),
            )
            target.execute(
                statement.on_conflict_do_update(
                    index_elements=["source_key", "external_id"],
                    set_={
                        "company_id": existing,
                        "snapshot_encrypted": statement.excluded.snapshot_encrypted,
                        "imported_at": func.now(),
                    },
                )
            )
        crm_rows = children["crms"]
        crm_ids = [int(cast(int, r["id"])) for r in crm_rows]
        crm_map = {
            int(r["external_id"]): int(r["crm_id"])
            for r in target.execute(
                select(integrator_crms).where(
                    integrator_crms.c.source_key == self.key,
                    integrator_crms.c.external_id.in_(crm_ids),
                )
            ).mappings()
        }
        for row in crm_rows:
            remote_id = int(cast(int, row["id"]))
            config = json_object(cast(str | None, row.get("configuracao_json")))
            secrets = json_object(cast(str | None, row.get("segredos_json")))
            values = {
                "empresa_id": local_ids[int(cast(int, row["empresa_id"]))],
                "tipo": row["tipo"],
                "configuracao_json": self.encrypt(config),
                "segredos_json": self.encrypt(secrets) if any(secrets.values()) else "{}",
            }
            native_id = crm_map.get(remote_id)
            if native_id is None:
                native_id = int(
                    target.execute(insert(crms).values(**values).returning(crms.c.id)).scalar_one()
                )
                target.execute(
                    insert(integrator_crms).values(
                        source_key=self.key, external_id=remote_id, crm_id=native_id
                    )
                )
                crm_map[remote_id] = native_id
            else:
                target.execute(update(crms).where(crms.c.id == native_id).values(**values))
            summary.crms += 1
        for row in batch:
            remote_id = int(cast(int, row["id"]))
            pointer = row.get("crm_id")
            native_crm = None
            if pointer is not None:
                matching = next(
                    (r for r in crm_rows if r["id"] == pointer and r["empresa_id"] == remote_id),
                    None,
                )
                if matching is None:
                    raise AppError(
                        "Uma empresa aponta para um CRM ausente ou de outra empresa. Revise o vínculo no integrador.",
                        409,
                    )
                native_crm = crm_map[int(cast(int, pointer))]
            target.execute(
                update(empresas)
                .where(empresas.c.id == local_ids[remote_id])
                .values(crm_id=native_crm)
            )
        for name, table, natural_key in [
            ("tabulacoes_mapeamento", tabulacoes, "tabulacao_flw"),
            ("camposintegracao", campos, "campo_destino"),
        ]:
            for row in children[name]:
                values = {
                    k: v for k, v in row.items() if k in table.c and k not in ("id", "empresa_id")
                }
                values["empresa_id"] = local_ids[int(cast(int, row["empresa_id"]))]
                if table is tabulacoes:
                    json_object(cast(str | None, values.get("codigos_crm_json")))
                statement = (
                    pg_insert(table) if self.local.database.is_postgres else sqlite_insert(table)
                ).values(**values)
                target.execute(
                    statement.on_conflict_do_update(
                        index_elements=["empresa_id", natural_key], set_=values
                    )
                )
                if table is tabulacoes:
                    summary.tabulacoes += 1
                else:
                    summary.campos += 1
