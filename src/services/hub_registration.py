from pydantic import SecretStr
from sqlalchemy import or_, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from src.core.errors import AppError
from src.models.tables import conversation_classifications, empresas, tabulacoes
from src.repositories.hub_companies import hub_company_snapshot
from src.repositories.settings import SettingsRepository


def register_hub_company(
    url: SecretStr, local: SettingsRepository, company_id: int
) -> dict[str, int]:
    company, mappings = hub_company_snapshot(url, company_id, include_token=True)
    token = company.pop("flw_token")
    insert = pg_insert if local.database.is_postgres else sqlite_insert
    with local.database.connection() as db:
        if local.database.is_postgres:
            db.execute(text("SELECT pg_advisory_xact_lock(724935620)"))
        account = company["flw_company_id"]
        match = empresas.c.slug == company["slug"]
        if account:
            match = or_(match, empresas.c.flw_company_id == account)
        existing = db.execute(select(empresas.c.id, empresas.c.flw_company_id).where(match)).all()
        if len(existing) > 1 or (existing and existing[0].flw_company_id != account):
            raise AppError("A empresa do Hub conflita com um cadastro local.", 409)
        if existing:
            local_id = int(existing[0].id)
        else:
            company["flw_token"] = local.cipher.encrypt(token.encode()).decode() if token else None
            local_id = int(
                db.execute(insert(empresas).values(**company).returning(empresas.c.id)).scalar_one()
            )
        if mappings:
            statement = (
                insert(tabulacoes)
                .values([{"empresa_id": local_id, **row} for row in mappings])
                .on_conflict_do_nothing(index_elements=["empresa_id", "tabulacao_flw"])
            )
            created = len(db.execute(statement.returning(tabulacoes.c.id)).all())
        else:
            created = 0
        labels = conversation_classifications
        names = {
            name.strip().casefold()
            for name in db.execute(
                select(labels.c.name).where(labels.c.company_id == local_id)
            ).scalars()
        }
        pending = []
        for row in mappings:
            name = row["tabulacao_flw"].strip()
            key = name.casefold()
            if name and key not in names:
                names.add(key)
                pending.append(
                    {
                        "company_id": local_id,
                        "name": name,
                        "description": "",
                        "active": 1,
                        "is_default": 0,
                    }
                )
        classifications = 0
        if pending:
            statement = (
                insert(labels)
                .values(pending)
                .on_conflict_do_nothing(index_elements=["company_id", "name"])
            )
            classifications = len(db.execute(statement.returning(labels.c.id)).all())
    return {
        "empresa_id": local_id,
        "tabulacoes_cadastradas": created,
        "classificacoes_cadastradas": classifications,
    }
