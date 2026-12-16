"""Gestão de usuários (só administradores): criar com senha provisória, mudar papel, desativar,
redefinir senha e encerrar sessões. O último administrador ativo não pode ser removido nem rebaixado."""

from __future__ import annotations

import secrets
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import hash_password, require_admin
from ..db import get_session
from ..models import CardList, ListCard, User
from .auth import fits_bcrypt

router = APIRouter(prefix="/api/admin/users", tags=["users"])

Role = Literal["admin", "user"]


class UserCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    role: Role = "user"
    temporary_password: str | None = Field(default=None, min_length=8)  # vazio: o sistema gera

    @field_validator("temporary_password")
    @classmethod
    def _fits(cls, v: str | None) -> str | None:
        return fits_bcrypt(v) if v else None


class UserUpdate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    role: Role
    is_active: bool
    ai_daily_limit: int | None = Field(default=None, ge=0, le=10000)  # vazio = o limite geral da IA


async def _get(session: AsyncSession, user_id: int) -> User:
    user = await session.get(User, user_id)
    if user is None:
        raise HTTPException(404, "Usuário não encontrado.")
    return user


async def _out(session: AsyncSession, user: User) -> dict[str, Any]:
    lists = await session.scalar(select(func.count()).select_from(CardList).where(CardList.owner_id == user.id))
    cards = await session.scalar(
        select(func.count()).select_from(ListCard).join(CardList, CardList.id == ListCard.list_id).where(CardList.owner_id == user.id)
    )
    return {
        "id": user.id,
        "name": user.name,
        "email": user.email,
        "role": user.role,
        "is_active": user.is_active,
        "must_change_password": user.must_change_password,
        "ai_daily_limit": user.ai_daily_limit,
        "last_login_at": user.last_login_at.isoformat() if user.last_login_at else None,
        "created_at": user.created_at.isoformat() if user.created_at else None,
        "lists": lists or 0,
        "cards": cards or 0,
    }


async def _other_active_admins(session: AsyncSession, user: User) -> int:
    return await session.scalar(
        select(func.count()).select_from(User).where(User.role == "admin", User.is_active, User.id != user.id)
    ) or 0


def _temporary() -> str:
    return secrets.token_urlsafe(9)  # 12 caracteres


@router.get("")
async def list_users(session: AsyncSession = Depends(get_session), _: User = Depends(require_admin)) -> list[dict[str, Any]]:
    users = (await session.scalars(select(User).order_by(User.created_at, User.id))).all()
    return [await _out(session, u) for u in users]


@router.post("", status_code=201)
async def create_user(body: UserCreate, session: AsyncSession = Depends(get_session), _: User = Depends(require_admin)) -> dict[str, Any]:
    email = body.email.lower()
    if await session.scalar(select(User.id).where(User.email == email)):
        raise HTTPException(409, "Já existe um usuário com este e-mail.")
    password = body.temporary_password or _temporary()
    user = User(name=body.name.strip(), email=email, role=body.role, password_hash=hash_password(password), must_change_password=True)
    session.add(user)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(409, "Já existe um usuário com este e-mail.") from None
    await session.refresh(user)
    return {**await _out(session, user), "temporary_password": password}


@router.put("/{user_id}")
async def update_user(user_id: int, body: UserUpdate, session: AsyncSession = Depends(get_session),
                      admin: User = Depends(require_admin)) -> dict[str, Any]:
    user = await _get(session, user_id)
    if user.id == admin.id and (body.role != user.role or not body.is_active):
        raise HTTPException(409, "Você não pode rebaixar nem desativar a si mesmo. Peça a outro administrador.")
    losing_admin = user.role == "admin" and user.is_active and (body.role != "admin" or not body.is_active)
    if losing_admin and await _other_active_admins(session, user) == 0:
        raise HTTPException(409, "Precisa restar ao menos um administrador ativo.")
    if (body.role, body.is_active) != (user.role, user.is_active):
        user.token_version += 1  # o novo papel ou a desativação valem na hora
    user.name, user.role, user.is_active = body.name.strip(), body.role, body.is_active
    user.ai_daily_limit = body.ai_daily_limit
    await session.commit()
    await session.refresh(user)
    return await _out(session, user)


@router.post("/{user_id}/reset-password")
async def reset_password(user_id: int, session: AsyncSession = Depends(get_session), admin: User = Depends(require_admin)) -> dict[str, Any]:
    user = await _get(session, user_id)
    if user.id == admin.id:
        raise HTTPException(409, "Para trocar a sua senha, use Minha conta.")
    password = _temporary()
    user.password_hash = hash_password(password)
    user.must_change_password = True
    user.token_version += 1
    await session.commit()
    await session.refresh(user)
    return {**await _out(session, user), "temporary_password": password}


@router.post("/{user_id}/revoke-sessions")
async def revoke_sessions(user_id: int, session: AsyncSession = Depends(get_session), _: User = Depends(require_admin)) -> dict[str, Any]:
    user = await _get(session, user_id)
    user.token_version += 1
    await session.commit()
    await session.refresh(user)
    return await _out(session, user)


@router.delete("/{user_id}", status_code=204)
async def delete_user(user_id: int, session: AsyncSession = Depends(get_session), admin: User = Depends(require_admin)) -> None:
    """Exclui a conta e todas as listas dela (o banco apaga em cascata)."""
    user = await _get(session, user_id)
    if user.id == admin.id:
        raise HTTPException(409, "Você não pode excluir a si mesmo.")
    if user.role == "admin" and user.is_active and await _other_active_admins(session, user) == 0:
        raise HTTPException(409, "Precisa restar ao menos um administrador ativo.")
    await session.delete(user)
    await session.commit()
