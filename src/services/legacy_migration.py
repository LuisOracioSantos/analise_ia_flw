"""Importação explícita e transacional apenas dos SQLite antigos desta aplicação."""

import hashlib
import json
import sqlite3
from contextlib import ExitStack, closing
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import insert, select, text, update

from src.core.errors import AppError
from src.models.tables import (
    analyses,
    campos,
    crms,
    empresas,
    legacy_imports,
    providers,
    tabulacoes,
    usuarios,
)
from src.repositories.settings import SettingsRepository
from src.services.auth import LOCAL_SOURCE_ID


class LegacyMigration:
    def __init__(self, local: SettingsRepository, external: Path | None) -> None:
        self.local = local
        self.external = external.resolve() if external else None

    def run(self, settings_path: Path, records_path: Path | None = None) -> dict[str, int]:
        paths = [
            p.resolve() for p in (settings_path, records_path) if p is not None and p.is_file()
        ]
        if not paths:
            return {}
        if self.external in paths:
            raise AppError(
                "A migração aceita somente os bancos antigos do Analise_ia_flw, nunca o SQLite do integrador.",
                409,
            )
        if (
            not self.local.database.is_postgres
            and Path(str(self.local.database.engine.url.database)).resolve() in paths
        ):
            raise AppError("Origem e destino da migração precisam ser diferentes.", 409)
        fingerprint = hashlib.sha256("|".join(str(p) for p in paths).encode()).hexdigest()
        counts: dict[str, int] = {}
        tables = [empresas, usuarios, crms, tabulacoes, campos, providers, analyses]
        links: list[tuple[int, int]] = []
        try:
            with ExitStack() as stack, self.local.database.connection() as target:
                if self.local.database.is_postgres:
                    target.execute(text("SELECT pg_advisory_xact_lock(724935619)"))
                if target.execute(
                    select(legacy_imports).where(legacy_imports.c.fingerprint == fingerprint)
                ).first():
                    return {}
                sources = []
                for path in paths:
                    source = stack.enter_context(
                        closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True))
                    )
                    source.row_factory = sqlite3.Row
                    source.execute("BEGIN")
                    available = {
                        r[0]
                        for r in source.execute("SELECT name FROM sqlite_master WHERE type='table'")
                    }
                    sources.append((source, available))
                for table in tables:
                    selected = [(db, names) for db, names in sources if table.name in names]
                    if not selected:
                        continue
                    if target.execute(select(table).limit(1)).first():
                        raise AppError(
                            f"O destino {table.name} já possui dados. A migração não sobrescreve registros; revise antes de importar.",
                            409,
                        )
                    for source, _ in selected:
                        cursor = source.execute("SELECT * FROM " + table.name)
                        while batch := cursor.fetchmany(100):
                            for row in batch:
                                value = {k: row[k] for k in list(row.keys()) if k in table.c}
                                if table is empresas:
                                    if value.get("crm_id") is not None:
                                        links.append((int(value["id"]), int(value["crm_id"])))
                                        value["crm_id"] = None
                                    if value.get("flw_token"):
                                        value["flw_token"] = self.local.cipher.encrypt(
                                            str(value["flw_token"]).encode()
                                        ).decode()
                                if table is crms and value.get("segredos_json") not in (
                                    None,
                                    "{}",
                                    "",
                                ):
                                    json.loads(str(value["segredos_json"]))
                                    value["segredos_json"] = self.local.cipher.encrypt(
                                        str(value["segredos_json"]).encode()
                                    ).decode()
                                if table is analyses:
                                    if records_path is not None:
                                        old = hashlib.sha256(
                                            ("standalone:" + str(records_path.resolve())).encode()
                                        ).hexdigest()
                                        if value.get("source_id") == old:
                                            value["source_id"] = LOCAL_SOURCE_ID
                                    raw = value.get("atualizado_em")
                                    parsed = (
                                        datetime.fromisoformat(str(raw))
                                        if raw
                                        else datetime.now(UTC)
                                    )
                                    value["atualizado_em"] = (
                                        parsed.replace(tzinfo=UTC)
                                        if parsed.tzinfo is None
                                        else parsed.astimezone(UTC)
                                    )
                                target.execute(insert(table).values(**value))
                                counts[table.name] = counts.get(table.name, 0) + 1
                for company, crm in links:
                    target.execute(
                        update(empresas).where(empresas.c.id == company).values(crm_id=crm)
                    )
                if self.local.database.is_postgres:
                    for table in tables:
                        if "id" in table.c:
                            target.execute(
                                text(
                                    f"SELECT setval(pg_get_serial_sequence('{table.name}','id'),COALESCE((SELECT MAX(id) FROM {table.name}),1),EXISTS(SELECT 1 FROM {table.name}))"
                                )
                            )
                target.execute(insert(legacy_imports).values(fingerprint=fingerprint))
        except sqlite3.Error:
            raise AppError(
                "Não foi possível ler o backup SQLite da aplicação. Verifique os arquivos e seus auxiliares WAL/SHM.",
                409,
            ) from None
        return counts
