import re
import unicodedata
from uuid import uuid4

from cryptography.fernet import Fernet, InvalidToken
from pydantic import SecretStr
from sqlalchemy import and_, case, func, insert, or_, select

from src.core.errors import AppError
from src.db.database import Database
from src.models.tables import campos, crms, empresas, integrator_companies, tabulacoes, usuarios
from src.repositories.source import PUBLIC_CRM_KEYS, json_object
from src.schemas.settings import Page, SourceConnection, SourceStatus


class NativeRepository:
    def __init__(self, database: Database, cipher: Fernet | None = None) -> None:
        self.database = database
        self.cipher = cipher

    def admin_exists(self) -> bool:
        with self.database.connection() as db:
            return (
                db.execute(
                    select(usuarios.c.id)
                    .where(usuarios.c.perfil == "admin", usuarios.c.ativo == 1)
                    .limit(1)
                ).first()
                is not None
            )

    def create_first_admin(self, username: str, password_hash: str) -> bool:
        with self.database.connection() as db:
            if self.database.is_postgres:
                from sqlalchemy import text

                db.execute(text("SELECT pg_advisory_xact_lock(724935618)"))
            if db.execute(select(usuarios.c.id).limit(1)).first():
                return False
            db.execute(
                insert(usuarios).values(
                    nome="Administrador", usuario=username, senha_hash=password_hash, perfil="admin"
                )
            )
            return True

    def user_row(
        self, *, username: str | None = None, user_id: int | None = None
    ) -> dict[str, object] | None:
        query = (
            select(
                usuarios,
                empresas.c.nome.label("empresa_nome"),
                empresas.c.slug.label("empresa_slug"),
            )
            .select_from(usuarios.outerjoin(empresas, usuarios.c.empresa_id == empresas.c.id))
            .where(
                usuarios.c.ativo == 1, or_(usuarios.c.empresa_id.is_(None), empresas.c.ativo == 1)
            )
        )
        query = (
            query.where(usuarios.c.usuario == username)
            if username is not None
            else query.where(usuarios.c.id == user_id)
        )
        with self.database.connection() as db:
            row = db.execute(query).mappings().first()
            return dict(row) if row else None

    def status(self) -> SourceStatus:
        with self.database.connection() as db:
            db.execute(select(1))
        return SourceStatus(
            mode="standalone",
            connected=True,
            path=self.database.engine.url.database or "",
            message="PostgreSQL próprio conectado. O SQLite do integrador é opcional.",
            backend="postgresql" if self.database.is_postgres else "sqlite-test",
        )

    def companies(self, page: int, size: int, search: str, company_id: int | None = None) -> Page:
        term = "%" + search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        condition = or_(
            empresas.c.nome.ilike(term, escape="\\"), empresas.c.slug.ilike(term, escape="\\")
        )
        if company_id is not None:
            condition = and_(condition, empresas.c.id == company_id)
        query = (
            select(
                empresas.c.id,
                empresas.c.nome,
                empresas.c.slug,
                empresas.c.ativo,
                empresas.c.flw_company_id,
                case((empresas.c.flw_token.is_not(None), 1), else_=0).label(
                    "flw_token_configurado"
                ),
                crms.c.tipo.label("crm_tipo"),
            )
            .select_from(
                empresas.outerjoin(
                    crms, and_(empresas.c.crm_id == crms.c.id, crms.c.empresa_id == empresas.c.id)
                )
            )
            .where(condition)
            .order_by(empresas.c.nome, empresas.c.id)
            .limit(size)
            .offset((page - 1) * size)
        )
        with self.database.connection() as db:
            total = int(
                db.execute(select(func.count()).select_from(empresas).where(condition)).scalar_one()
            )
            items = [dict(row) for row in db.execute(query).mappings()]
        return Page(items=items, total=total, page=page, size=size, has_next=page * size < total)

    def configuration(self, raw: str) -> dict[str, object]:
        if raw.lstrip().startswith("{"):
            return json_object(raw)
        if self.cipher is None:
            raise AppError("A chave de criptografia não está disponível.", 503)
        try:
            return json_object(self.cipher.decrypt(raw.encode()).decode())
        except InvalidToken:
            raise AppError(
                "Não foi possível ler a configuração importada. Verifique ENCRYPTION_KEY.", 409
            ) from None

    def company(self, company_id: int) -> dict[str, object]:
        with self.database.connection() as db:
            row = db.execute(select(empresas).where(empresas.c.id == company_id)).mappings().first()
            if row is None:
                raise AppError("Empresa não encontrada na aplicação.", 404)
            result = dict(row)
            result["flw_token_configurado"] = bool(result.pop("flw_token"))
            crm = (
                db.execute(
                    select(crms).where(crms.c.id == row["crm_id"], crms.c.empresa_id == company_id)
                )
                .mappings()
                .first()
            )
            result["crm"] = None
            if crm:
                config = self.configuration(crm["configuracao_json"])
                result["crm"] = {
                    "id": crm["id"],
                    "tipo": crm["tipo"],
                    "configuracao": {k: v for k, v in config.items() if k in PUBLIC_CRM_KEYS},
                    "segredos_configurados": crm["segredos_json"] not in ("{}", "", None),
                    "campos_configurados": list(config),
                }
            return result

    def mapping(self, company_id: int, kind: str, page: int, size: int) -> Page:
        self.company(company_id)
        table = tabulacoes if kind == "tabulacoes" else campos
        with self.database.connection() as db:
            total = int(
                db.execute(
                    select(func.count()).select_from(table).where(table.c.empresa_id == company_id)
                ).scalar_one()
            )
            rows = db.execute(
                select(table)
                .where(table.c.empresa_id == company_id)
                .order_by(table.c.id)
                .limit(size)
                .offset((page - 1) * size)
            ).mappings()
            return Page(
                items=[dict(r) for r in rows],
                total=total,
                page=page,
                size=size,
                has_next=page * size < total,
            )

    def create_company(
        self,
        name: str,
        slug: str | None = None,
        flw_company_id: str | None = None,
        flw_token: SecretStr | None = None,
    ) -> dict[str, object]:
        if slug is None:
            normalized = (
                unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
            )
            base = re.sub(r"[^a-z0-9]+", "-", normalized).strip("-")[:80].rstrip("-") or "empresa"
            slug = base + "-" + uuid4().hex[:12]
        encrypted_token = None
        if flw_token is not None:
            if self.cipher is None:
                raise AppError("A chave de criptografia não está disponível.", 503)
            encrypted_token = self.cipher.encrypt(flw_token.get_secret_value().encode()).decode()
        with self.database.connection() as db:
            if (
                flw_company_id is not None
                and db.execute(
                    select(empresas.c.id).where(empresas.c.flw_company_id == flw_company_id)
                ).first()
            ):
                raise AppError(
                    "Este Company ID já está cadastrado. Consulte a empresa existente.", 409
                )
            identifier = int(
                db.execute(
                    insert(empresas)
                    .values(
                        nome=name,
                        slug=slug,
                        flw_company_id=flw_company_id,
                        flw_token=encrypted_token,
                    )
                    .returning(empresas.c.id)
                ).scalar_one()
            )
        return self.company(identifier)

    def create_user(
        self, name: str, username: str, password_hash: str, role: str, company_id: int | None
    ) -> int:
        if role != "admin" and company_id is None:
            raise AppError("Selecione a empresa para este usuário.", 422)
        if company_id is not None:
            self.company(company_id)
        with self.database.connection() as db:
            return int(
                db.execute(
                    insert(usuarios)
                    .values(
                        nome=name,
                        usuario=username,
                        senha_hash=password_hash,
                        perfil=role,
                        empresa_id=company_id,
                    )
                    .returning(usuarios.c.id)
                ).scalar_one()
            )

    def runtime_connection(self, company_id: int) -> SourceConnection:
        if self.cipher is None:
            raise AppError("A chave de criptografia não está disponível.", 503)
        with self.database.connection() as db:
            company = (
                db.execute(select(empresas).where(empresas.c.id == company_id)).mappings().first()
            )
            if company is None:
                raise AppError("Empresa não encontrada na aplicação.", 404)
            crm = (
                db.execute(
                    select(crms).where(
                        crms.c.id == company["crm_id"], crms.c.empresa_id == company_id
                    )
                )
                .mappings()
                .first()
            )
            try:
                token = (
                    self.cipher.decrypt(company["flw_token"].encode()).decode()
                    if company["flw_token"]
                    else None
                )
                raw = crm["segredos_json"] if crm else "{}"
                secrets = (
                    "{}" if raw in ("{}", "", None) else self.cipher.decrypt(raw.encode()).decode()
                )
            except InvalidToken:
                raise AppError(
                    "Não foi possível ler as credenciais locais. Verifique ENCRYPTION_KEY.", 409
                ) from None
            snapshot = db.execute(
                select(integrator_companies.c.snapshot_encrypted)
                .where(integrator_companies.c.company_id == company_id)
                .order_by(integrator_companies.c.imported_at.desc())
                .limit(1)
            ).scalar_one_or_none()
            imported = None
            if snapshot:
                try:
                    imported = SecretStr(self.cipher.decrypt(str(snapshot).encode()).decode())
                except InvalidToken:
                    raise AppError(
                        "Não foi possível ler a configuração importada. Verifique ENCRYPTION_KEY.",
                        409,
                    ) from None
            return SourceConnection(
                configuracao_importada_json=imported,
                company_id=company_id,
                flw_company_id=company["flw_company_id"],
                flw_token=SecretStr(token) if token else None,
                crm_type=crm["tipo"] if crm else None,
                crm_configuration=self.configuration(crm["configuracao_json"]) if crm else {},
                crm_secrets_json=SecretStr(secrets),
            )
