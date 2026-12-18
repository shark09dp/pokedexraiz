"""Primeiro acesso, login e sessão.

Não há cadastro aberto: `POST /api/auth/setup` só funciona enquanto não existe nenhum usuário. Quem faz o primeiro
acesso vira administrador e assume os dados que já estavam no sistema (listas do seed, presets, importações).
"""

from __future__ import annotations

import asyncio
import hmac
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import (
    TOO_MANY,
    clear_attempts,
    current_user,
    end_session,
    hash_password,
    register_attempt,
    register_login,
    session_user,
    start_session,
    verify_password,
)
from ..config import settings
from ..db import get_session
from ..models import CardList, ImportRun, PrintPreset, User

router = APIRouter(prefix="/api/auth", tags=["auth"])

# A API roda com um processo só: a trava impede dois primeiros acessos simultâneos.
_setup_lock = asyncio.Lock()


def fits_bcrypt(value: str) -> str:
    if len(value.encode()) > 72:
        raise ValueError("A senha pode ter no máximo 72 bytes.")
    return value


class SetupIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    password: str = Field(min_length=8)
    setup_code: str = Field(default="", max_length=100)

    _fits = field_validator("password")(fits_bcrypt)


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(max_length=200)


class PasswordIn(BaseModel):
    current_password: str = Field(max_length=200)
    new_password: str = Field(min_length=8)

    _fits = field_validator("new_password")(fits_bcrypt)


def user_out(user: User) -> dict[str, Any]:
    return {
        "id": user.id,
        "name": user.name,
        "email": user.email,
        "role": user.role,
        "must_change_password": user.must_change_password,
        "favorites": list(user.favorites or []),
        "accent_type": user.accent_type,  # cor do app pelo tipo do 1º favorito (nulo = padrão)
    }


async def _has_user(session: AsyncSession) -> bool:
    return bool(await session.scalar(select(func.count()).select_from(User)))


@router.get("/status")
async def status(session: AsyncSession = Depends(get_session)) -> dict[str, bool]:
    return {"needs_setup": not await _has_user(session), "setup_code_required": bool(settings.setup_code)}


@router.post("/setup", status_code=201)
async def setup(body: SetupIn, request: Request, response: Response, session: AsyncSession = Depends(get_session)) -> dict[str, Any]:
    async with _setup_lock:
        if await _has_user(session):
            raise HTTPException(409, "O primeiro acesso já foi feito. Entre com seu e-mail e senha.")
        if settings.setup_code:
            if not register_login("setup", request):
                raise HTTPException(429, TOO_MANY)
            if not hmac.compare_digest(body.setup_code.encode(), settings.setup_code.encode()):
                raise HTTPException(403, "Código de instalação incorreto.")
        user = User(name=body.name.strip(), email=body.email.lower(), password_hash=hash_password(body.password),
                    role="admin", last_login_at=datetime.now(UTC))
        session.add(user)
        await session.flush()
        for model in (CardList, PrintPreset, ImportRun):
            await session.execute(update(model).where(model.owner_id.is_(None)).values(owner_id=user.id))
        await session.commit()
        await session.refresh(user)
    start_session(response, user)
    return user_out(user)


@router.post("/login")
async def login(body: LoginIn, request: Request, response: Response, session: AsyncSession = Depends(get_session)) -> dict[str, Any]:
    email = body.email.lower()
    if not register_login(email, request):
        raise HTTPException(429, TOO_MANY)
    user = await session.scalar(select(User).where(User.email == email))
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(401, "E-mail ou senha inválidos.")
    if not user.is_active:
        raise HTTPException(403, "Esta conta está desativada. Fale com o administrador.")
    clear_attempts(email)
    user.last_login_at = datetime.now(UTC)
    await session.commit()
    await session.refresh(user)
    start_session(response, user)
    return user_out(user)


@router.post("/logout", status_code=204)
async def logout(response: Response) -> None:
    end_session(response)


@router.post("/password")
async def change_password(body: PasswordIn, response: Response, user: User = Depends(session_user),
                          session: AsyncSession = Depends(get_session)) -> dict[str, Any]:
    if not register_attempt(f"password:{user.id}"):
        raise HTTPException(429, TOO_MANY)
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(422, "A senha atual não confere.")
    if verify_password(body.new_password, user.password_hash):
        raise HTTPException(422, "A nova senha precisa ser diferente da atual.")
    user.password_hash = hash_password(body.new_password)
    user.must_change_password = False
    await session.commit()
    await session.refresh(user)
    start_session(response, user)  # esta sessão continua; as outras caem (a marca da senha mudou)
    return user_out(user)


@router.get("/me")
async def me(user: User = Depends(session_user)) -> dict[str, Any]:
    return user_out(user)


@router.get("/check", dependencies=[Depends(current_user)], status_code=204)
async def check() -> None:
    """Sessão completa (sem troca de senha pendente). Usado pelo frontend para decidir o redirecionamento."""
