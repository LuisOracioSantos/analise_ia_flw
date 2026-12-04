import json

from cryptography.fernet import InvalidToken
from pydantic import ValidationError
from sqlalchemy import and_, false, func, or_, select, true
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from src.core.errors import AppError
from src.models.tables import analyses, conversas
from src.repositories.settings import SettingsRepository
from src.schemas.analyses import AnalysisPage, AnalysisResult, AnalysisRow
from src.services.auth import LOCAL_SOURCE_ID


class AnalysisRepository:
    def __init__(self, local: SettingsRepository, source_id: str) -> None:
        self.local = local
        self.source_id = source_id

    def save_result(self, result: AnalysisResult) -> None:
        encrypted = self.local.cipher.encrypt(result.model_dump_json().encode()).decode()
        insert = pg_insert(analyses) if self.local.database.is_postgres else sqlite_insert(analyses)
        statement = insert.values(
            source_id=self.source_id,
            empresa_id=result.empresa_id,
            conversa_id=result.conversa_id,
            dados_criptografados=encrypted,
        )
        with self.local.database.connection() as db:
            db.execute(
                statement.on_conflict_do_update(
                    index_elements=["source_id", "empresa_id", "conversa_id"],
                    set_={"dados_criptografados": encrypted, "atualizado_em": func.now()},
                )
            )

    def list_results(
        self,
        page: int,
        size: int,
        company_id: int | None = None,
        source_id: str | None = None,
        scopes: list[tuple[str, int | None]] | None = None,
    ) -> AnalysisPage:
        condition = analyses.c.source_id == (source_id or self.source_id)
        if company_id is not None:
            condition = condition & (analyses.c.empresa_id == company_id)
        if scopes is not None:
            condition = or_(
                false(),
                *[
                    and_(
                        analyses.c.source_id == scope,
                        analyses.c.empresa_id == company if company is not None else true(),
                    )
                    for scope, company in scopes
                ],
            )
        with self.local.database.connection() as db:
            total = int(
                db.execute(select(func.count()).select_from(analyses).where(condition)).scalar_one()
            )
            rows = (
                db.execute(
                    select(
                        analyses.c.id,
                        analyses.c.dados_criptografados,
                        analyses.c.empresa_id,
                        conversas.c.id.label("conversation_record_id"),
                    )
                    .outerjoin(
                        conversas,
                        and_(
                            analyses.c.source_id == LOCAL_SOURCE_ID,
                            conversas.c.empresa_id == analyses.c.empresa_id,
                            conversas.c.referencia_externa == analyses.c.conversa_id,
                        ),
                    )
                    .where(condition)
                    .order_by(analyses.c.atualizado_em.desc(), analyses.c.id.desc())
                    .limit(size)
                    .offset((page - 1) * size)
                )
                .mappings()
                .all()
            )
        items: list[AnalysisRow] = []
        for row in rows:
            try:
                value = AnalysisResult.model_validate_json(
                    self.local.cipher.decrypt(row["dados_criptografados"].encode())
                )
            except (InvalidToken, ValidationError, ValueError, json.JSONDecodeError) as exc:
                raise AppError(
                    "Não foi possível ler os resultados. Confira a chave de criptografia e restaure o backup das análises.",
                    409,
                ) from exc
            items.append(
                AnalysisRow(
                    id=row["id"],
                    empresa_id=row["empresa_id"]
                    if row["conversation_record_id"] is not None
                    else None,
                    conversa_registro_id=row["conversation_record_id"],
                    nome=value.nome,
                    telefone=value.telefone,
                    operador=value.operador,
                    tabulacao_ia=value.tabulacao_ia,
                )
            )
        return AnalysisPage(
            items=items, total=total, page=page, size=size, has_next=page * size < total
        )
