"""Senha (bcrypt), sessão (JWT HS256 em cookie httpOnly), limite de tentativas e quem pode o quê.

A autorização é sempre do servidor: toda rota de dados depende de `current_user` e filtra pelo dono.
Recurso de outro usuário responde 404, como se não existisse.
"""

from __future__ import annotations

import hashlib
import hmac
import time
from datetime import UTC, datetime, timedelta

import bcrypt
import jwt
from fastapi import Cookie, Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .config import settings
from .db import get_session
from .models import CardList, ListCard, User

SESSION_COOKIE = "pokedex_session"
ALGORITHM = "HS256"


# ---------- senha e token ----------


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(password: str, password_hash: str) -> bool:
    raw = password.encode()
    # bcrypt só aceita 72 bytes; nenhuma senha maior pode ter sido cadastrada.
    return len(raw) <= 72 and bcrypt.checkpw(raw, password_hash.encode())


def _password_mark(password_hash: str, version: int) -> str:
    """Muda quando a senha muda ou `token_version` sobe: as sessões abertas deixam de valer."""
    return hashlib.sha256(f"{password_hash}:{version}".encode()).hexdigest()[:16]


def create_token(user: User) -> str:
    claims = {
        "sub": str(user.id),
        "pv": _password_mark(user.password_hash, user.token_version),
        "exp": datetime.now(UTC) + timedelta(hours=settings.session_hours),
    }
    return jwt.encode(claims, settings.secret_key, algorithm=ALGORITHM)


def read_token(token: str) -> tuple[int, str] | None:
    try:
        payload = jwt.decode(token, settings.secret_key, algorithms=[ALGORITHM], options={"require": ["sub", "pv", "exp"]})
        return int(payload["sub"]), str(payload["pv"])
    except (jwt.InvalidTokenError, ValueError):
        return None


def start_session(response: Response, user: User) -> None:
    # `secure` só com HTTPS: em http://<ip-local> o navegador descartaria o cookie.
    response.set_cookie(
        SESSION_COOKIE, create_token(user), max_age=settings.session_hours * 3600,
        httponly=True, samesite="strict", path="/", secure=settings.cookie_secure,
    )


def end_session(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/")


# ---------- limite de tentativas (em memória: a API roda com um processo só) ----------

MAX_ATTEMPTS = 5
MAX_ATTEMPTS_PER_IP = 20
WINDOW_SECONDS = 15 * 60
_attempts: dict[str, list[float]] = {}


def register_attempt(key: str, limit: int = MAX_ATTEMPTS) -> bool:
    """Conta a tentativa e diz se ela pode prosseguir."""
    now = time.monotonic()
    recent = [t for t in _attempts.get(key, []) if now - t < WINDOW_SECONDS]
    allowed = len(recent) < limit
    if allowed:
        recent.append(now)
    _attempts[key] = recent
    if len(_attempts) > 1000:
        _attempts.pop(next(iter(_attempts)))
    return allowed


def client_ip(request: Request) -> str | None:
    if settings.trust_proxy:
        forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
        if forwarded:
            return forwarded
    return request.client.host if request.client else None


def register_login(email: str, request: Request) -> bool:
    by_email = register_attempt(f"email:{email}")
    ip = client_ip(request)
    by_ip = register_attempt(f"ip:{ip}", MAX_ATTEMPTS_PER_IP) if ip else True
    return by_email and by_ip


def clear_attempts(email: str) -> None:
    _attempts.pop(f"email:{email}", None)


def reset_attempts() -> None:
    _attempts.clear()


TOO_MANY = "Muitas tentativas. Aguarde 15 minutos e tente de novo."


# ---------- dependências ----------


async def session_user(
    token: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    session: AsyncSession = Depends(get_session),
) -> User:
    """Sessão válida de uma conta ativa. Não exige a troca da senha provisória (só para /auth)."""
    claims = read_token(token) if token else None
    user = await session.get(User, claims[0]) if claims else None
    if user is None or not hmac.compare_digest(claims[1], _password_mark(user.password_hash, user.token_version)):
        raise HTTPException(401, "Faça login para continuar.")
    if not user.is_active:
        raise HTTPException(401, "Esta conta está desativada. Fale com o administrador.")
    return user


async def current_user(user: User = Depends(session_user)) -> User:
    if user.must_change_password:
        raise HTTPException(403, "Troque a senha provisória para continuar.")
    return user


async def require_admin(user: User = Depends(current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(403, "Esta área é só para administradores.")
    return user


# ---------- dono dos dados ----------


def my_list_ids(user: User):
    """Subconsulta com os ids das listas do usuário (para filtrar cartas)."""
    return select(CardList.id).where(CardList.owner_id == user.id)


async def get_my_list(session: AsyncSession, user: User, list_id: int) -> CardList:
    lst = await session.get(CardList, list_id)
    if lst is None or lst.owner_id != user.id:
        raise HTTPException(404, "lista não encontrada")
    return lst


async def get_my_card(session: AsyncSession, user: User, card_id: int) -> ListCard:
    item = await session.get(ListCard, card_id)
    if item is not None:
        owner = await session.scalar(select(CardList.owner_id).where(CardList.id == item.list_id))
        if owner == user.id:
            return item
    raise HTTPException(404, "carta não encontrada")
