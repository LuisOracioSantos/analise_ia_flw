import hashlib
import hmac
import secrets
import time
from collections import defaultdict, deque
from typing import cast

from sqlalchemy import delete, insert, select

from src.core.errors import AppError
from src.models.tables import sessions
from src.repositories.native import NativeRepository
from src.repositories.settings import SettingsRepository
from src.repositories.source import SourceRepository
from src.schemas.auth import AuthOrigin, LoginInput, LoginResult, User

DURATION = 12 * 60 * 60


def verify_password(password: str, stored: str) -> bool:
    try:
        salt, encoded = stored.split(":")
        expected = bytes.fromhex(encoded)
        if len(salt) != 32 or len(expected) != 64:
            return False
        actual = hashlib.scrypt(
            password.encode(),
            salt=salt.encode(),
            n=16384,
            r=8,
            p=1,
            dklen=64,
            maxmem=64 * 1024 * 1024,
        )
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    encoded = hashlib.scrypt(
        password.encode(), salt=salt.encode(), n=16384, r=8, p=1, dklen=64, maxmem=64 * 1024 * 1024
    ).hex()
    return salt + ":" + encoded


LOCAL_SOURCE_ID = hashlib.sha256(b"analise_ia_flw:local").hexdigest()


class AuthService:
    def __init__(
        self,
        source: SourceRepository | None,
        local: SettingsRepository,
        default_origin: AuthOrigin = "local",
    ) -> None:
        self.source = source
        self.local = local
        self.users = NativeRepository(local.database, local.cipher)
        self.default_origin = default_origin
        self.source_id = self.scope_for(default_origin)
        self.attempts: dict[str, deque[float]] = defaultdict(deque)
        self.dummy_hash = "0" * 32 + ":" + "0" * 128

    def scope_for(self, origin: AuthOrigin) -> str:
        if origin == "local":
            return LOCAL_SOURCE_ID
        if self.source is None:
            raise AppError("A conexão ao integrador não está configurada.", 409)
        return hashlib.sha256(("external:" + str(self.source.path)).encode()).hexdigest()

    def user_row(
        self,
        *,
        username: str | None = None,
        user_id: int | None = None,
        origin: AuthOrigin | None = None,
    ) -> dict[str, object] | None:
        if (origin or self.default_origin) == "local":
            return self.users.user_row(username=username, user_id=user_id)
        return self.external_user_row(username=username, user_id=user_id)

    def external_user_row(
        self, *, username: str | None = None, user_id: int | None = None
    ) -> dict[str, object] | None:
        if self.source is None:
            raise AppError("A conexão ao integrador não está configurada.", 409)
        with self.source.connection() as db:
            columns = {r["name"] for r in db.execute("PRAGMA table_info(usuarios)")}
            if (
                not {"id", "nome", "usuario", "senha_hash", "perfil", "empresa_id", "ativo"}
                <= columns
            ):
                raise AppError(
                    "A tabela de usuários do integrador não está disponível neste banco.", 503
                )
            field, value = ("u.usuario", username) if username is not None else ("u.id", user_id)
            row = db.execute(
                f"""SELECT u.id,u.nome,u.usuario,u.senha_hash,u.perfil,u.empresa_id,
                e.nome AS empresa_nome,e.slug AS empresa_slug
                FROM usuarios u LEFT JOIN empresas e ON e.id=u.empresa_id
                WHERE {field}=? AND u.ativo=1
                AND (u.empresa_id IS NULL OR e.ativo=1)""",
                (value,),
            ).fetchone()
            return dict(row) if row else None

    def user(self, row: dict[str, object], origin: AuthOrigin) -> User:
        return User.model_validate(
            {
                "id": row["id"],
                "nome": row["nome"],
                "usuario": row["usuario"],
                "perfil": row["perfil"],
                "empresaId": row["empresa_id"],
                "origem": origin,
            }
        )

    def login(self, value: LoginInput, peer: str) -> LoginResult:
        now = time.time()
        for key in list(self.attempts):
            if not self.attempts[key] or self.attempts[key][-1] < now - 900:
                del self.attempts[key]
        bucket = self.attempts[peer]
        while bucket and bucket[0] < now - 900:
            bucket.popleft()
        if len(bucket) >= 5 or len(self.attempts) > 10000:
            raise AppError("Muitas tentativas de login. Aguarde 15 minutos e tente novamente.", 429)
        bucket.append(now)
        origin = value.origem or self.default_origin
        scope = self.scope_for(origin)
        row = self.user_row(username=value.usuario.strip(), origin=origin)
        valid = verify_password(
            value.senha.get_secret_value(), cast(str, row["senha_hash"]) if row else self.dummy_hash
        )
        if not row or not valid:
            raise AppError("Usuário ou senha inválidos.", 401)
        user = self.user(row, origin)
        token = secrets.token_hex(32)
        with self.local.database.connection() as db:
            db.execute(delete(sessions).where(sessions.c.expires_at <= now))
            db.execute(
                insert(sessions).values(
                    token_hash=hashlib.sha256(token.encode()).hexdigest(),
                    user_id=user.id,
                    expires_at=now + DURATION,
                    source_id=scope,
                )
            )
        company = (
            {"id": user.empresaId, "nome": row["empresa_nome"], "slug": row["empresa_slug"]}
            if user.empresaId is not None
            else None
        )
        return LoginResult(token=token, usuario=user, empresa=company)

    def authenticate(self, token: str) -> User:
        with self.local.database.connection() as db:
            row = (
                db.execute(
                    select(sessions.c.user_id, sessions.c.source_id).where(
                        sessions.c.token_hash == hashlib.sha256(token.encode()).hexdigest(),
                        sessions.c.expires_at > time.time(),
                    )
                )
                .mappings()
                .first()
            )
        if row is None:
            raise AppError("Sessão inválida ou expirada. Faça login novamente.", 401)
        origin: AuthOrigin = "local"
        if row["source_id"] != LOCAL_SOURCE_ID:
            if self.source is None or row["source_id"] != self.scope_for("integrador"):
                raise AppError("Sessão inválida ou expirada. Faça login novamente.", 401)
            origin = "integrador"
        user = self.user_row(user_id=row["user_id"], origin=origin)
        if user is None:
            raise AppError("Sessão inválida ou expirada. Faça login novamente.", 401)
        return self.user(user, origin)

    def logout(self, token: str) -> None:
        with self.local.database.connection() as db:
            db.execute(
                delete(sessions).where(
                    sessions.c.token_hash == hashlib.sha256(token.encode()).hexdigest()
                )
            )
