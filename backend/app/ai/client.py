"""O ponto único de chamada à IA: pausa, limite diário, resolução, chamada, validação e registro de uso."""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta
from typing import Any, TypeVar

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import AiUsage, User
from . import providers
from .config import AiConfig, Resolved, load_config, resolve
from .errors import AiUnavailable
from .prompts import Prompt
from .providers import Part, Reply

T = TypeVar("T", bound=BaseModel)


def user_limit(user: User, config: AiConfig) -> int:
    return user.ai_daily_limit if user.ai_daily_limit is not None else config.daily_limit


async def used_today(session: AsyncSession, user_id: int) -> int:
    since = datetime.now(UTC) - timedelta(hours=24)
    return await session.scalar(
        select(func.count()).select_from(AiUsage).where(AiUsage.user_id == user_id, AiUsage.created_at >= since)
    ) or 0


async def _admit(session: AsyncSession, user: User, feature: str, check_limit: bool) -> tuple[AiConfig, Resolved]:
    config = await load_config(session)
    if config.paused:
        raise AiUnavailable("paused", "A IA está pausada pelo administrador.")
    if check_limit and await used_today(session, user.id) >= user_limit(user, config):
        raise AiUnavailable("daily_limit", "Você atingiu o limite diário de uso da IA. Tente de novo amanhã.")
    return config, await resolve(session, feature, config)


async def _log(session: AsyncSession, user: User, feature: str, resolved: Resolved, prompt: Prompt,
               started: float, reply: Reply | None, error: AiUnavailable | None) -> None:
    session.add(AiUsage(
        user_id=user.id, feature=feature, provider=resolved.provider, model=resolved.model,
        prompt_version=prompt.version, success=error is None,
        error_reason=error.reason if error else None, error_code=error.code if error else None,
        input_tokens=reply.input_tokens if reply else 0, output_tokens=reply.output_tokens if reply else 0,
        duration_ms=int((time.monotonic() - started) * 1000),
    ))
    await session.commit()


async def generate(session: AsyncSession, user: User, feature: str, prompt: Prompt, parts: list[Part], schema: type[T]) -> T:
    """Saída estruturada validada pelo schema. Toda falha vira AiUnavailable, já registrada."""
    _, resolved = await _admit(session, user, feature, check_limit=True)
    started = time.monotonic()
    try:
        reply = await providers.structured(resolved, prompt.system, parts, schema)
    except AiUnavailable as error:
        await _log(session, user, feature, resolved, prompt, started, None, error)
        raise
    await _log(session, user, feature, resolved, prompt, started, reply, None)
    return reply.parsed  # type: ignore[return-value]


async def prepare(session: AsyncSession, user: User, feature: str) -> Resolved:
    """Confere pausa e limite antes de uma conversa com ferramentas (conferido uma vez por pergunta; cada rodada conta no uso)."""
    return (await _admit(session, user, feature, check_limit=True))[1]


async def tool_turn(session: AsyncSession, user: User, feature: str, prompt: Prompt, resolved: Resolved, history: list[Any],
                    tools: list[dict[str, Any]]) -> Reply:
    """Uma rodada do assistente com ferramentas, registrada como qualquer chamada."""
    started = time.monotonic()
    try:
        reply = await providers.tool_turn(resolved, prompt.system, history, tools)
    except AiUnavailable as error:
        await _log(session, user, feature, resolved, prompt, started, None, error)
        raise
    await _log(session, user, feature, resolved, prompt, started, reply, None)
    return reply
