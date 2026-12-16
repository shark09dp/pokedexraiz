"""IA: situação para qualquer usuário e configuração/uso para o administrador.

As chaves entram por aqui e nunca voltam: a resposta traz só os 4 últimos caracteres.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..ai import providers
from ..ai.client import generate, used_today, user_limit
from ..ai.config import (
    DEFAULT_MODELS,
    FEATURES,
    MODEL_SUGGESTIONS,
    AiConfig,
    encrypt_key,
    env_key,
    load_config,
    public_feature_info,
    read_key,
    resolve,
    save_config,
)
from ..ai.errors import PROVIDER_NAME, AiUnavailable
from ..ai.importing import IMPORT_PROMPT, MAX_TEXT_CHARS, Extraction, file_parts, to_raw_items
from ..auth import current_user, require_admin
from ..db import get_session
from ..importer import preview_items
from ..models import AiCredential, AiUsage, User
from ..resolver import ResolveContext

router = APIRouter(tags=["ai"])

Provider = Literal["google", "anthropic"]


@router.get("/api/ai/status")
async def ai_status(session: AsyncSession = Depends(get_session), user: User = Depends(current_user)) -> dict[str, Any]:
    config = await load_config(session)
    features: dict[str, Any] = {}
    for name in FEATURES:
        try:
            await resolve(session, name, config)
            ready, problem = True, None
        except AiUnavailable as error:
            ready, problem = False, error.message
        features[name] = {**public_feature_info(config, name), "ready": ready and not config.paused, "problem": problem}
    limit = user_limit(user, config)
    used = await used_today(session, user.id)
    return {"paused": config.paused, "daily_limit": limit, "used_today": used, "remaining": max(limit - used, 0), "features": features}


@router.post("/api/ai/import/extract")
async def ai_import(text: str = Form(""), file: UploadFile | None = File(None), session: AsyncSession = Depends(get_session),
                    user: User = Depends(current_user)) -> dict[str, Any]:
    """A IA extrai as cartas; a resposta tem o mesmo formato do preview de JSON. Nada é gravado aqui."""
    parts: list[providers.Part] = []
    if text.strip():
        parts.append(f"Texto colado pelo usuário:\n{text.strip()[:MAX_TEXT_CHARS]}")
    if file is not None and file.filename:
        parts.extend(file_parts(file.filename, file.content_type, await file.read()))
    if not parts:
        raise HTTPException(422, "Cole um texto ou envie um arquivo.")
    extraction = await generate(session, user, "import", IMPORT_PROMPT, parts, Extraction)
    raw_items = to_raw_items(extraction)
    if not raw_items:
        raise HTTPException(422, "A IA não encontrou cartas neste conteúdo." + (f" {' '.join(extraction.warnings)}" if extraction.warnings else ""))
    ctx = await ResolveContext.load(session, with_cards=False)
    base = (file.filename.rsplit(".", 1)[0] if file is not None and file.filename else "texto colado")
    return {
        "file_name": f"IA: {base}",
        "file_hash": "",
        "suggested": {"name": (extraction.list_name or base).strip()[:120] or "Lista importada", "kind": "wishlist"},
        "existing_list": None,
        "already_imported": False,
        "raw_items": raw_items,
        "ai_warnings": extraction.warnings,
        **preview_items(raw_items, ctx),
    }


# ---------- administrador ----------


def _credential_out(c: AiCredential) -> dict[str, Any]:
    return {
        "id": c.id, "provider": c.provider, "label": c.label, "key_hint": c.key_hint, "status": c.status,
        "status_message": c.status_message,
        "last_tested_at": c.last_tested_at.isoformat() if c.last_tested_at else None,
        "created_at": c.created_at.isoformat() if c.created_at else None,
    }


@router.get("/api/admin/ai")
async def admin_config(session: AsyncSession = Depends(get_session), _: User = Depends(require_admin)) -> dict[str, Any]:
    credentials = (await session.scalars(select(AiCredential).order_by(AiCredential.id))).all()
    return {
        "config": (await load_config(session)).model_dump(),
        "features": FEATURES,
        "providers": {p: {"name": n, "default_model": DEFAULT_MODELS[p], "suggestions": MODEL_SUGGESTIONS[p], "env_key": bool(env_key(p))}
                      for p, n in PROVIDER_NAME.items()},
        "credentials": [_credential_out(c) for c in credentials],
    }


@router.put("/api/admin/ai")
async def admin_save_config(body: AiConfig, session: AsyncSession = Depends(get_session), _: User = Depends(require_admin)) -> dict[str, Any]:
    unknown = set(body.features) - set(FEATURES)
    if unknown:
        raise HTTPException(422, f"Recurso desconhecido: {', '.join(sorted(unknown))}.")
    for fc in body.features.values():
        if fc.credential_id is not None:
            cred = await session.get(AiCredential, fc.credential_id)
            if cred is None or cred.provider != fc.provider:
                raise HTTPException(422, "A chave escolhida não é deste provedor.")
    await save_config(session, body)
    await session.commit()
    return body.model_dump()


class CredentialIn(BaseModel):
    provider: Provider
    label: str = Field(min_length=1, max_length=80)
    key: str = Field(min_length=10, max_length=500)


class CredentialPatch(BaseModel):
    label: str | None = Field(default=None, min_length=1, max_length=80)
    key: str | None = Field(default=None, min_length=10, max_length=500)


async def _credential(session: AsyncSession, credential_id: int) -> AiCredential:
    cred = await session.get(AiCredential, credential_id)
    if cred is None:
        raise HTTPException(404, "Chave não encontrada.")
    return cred


@router.post("/api/admin/ai/credentials", status_code=201)
async def add_credential(body: CredentialIn, session: AsyncSession = Depends(get_session), _: User = Depends(require_admin)) -> dict[str, Any]:
    key = body.key.strip()
    cred = AiCredential(provider=body.provider, label=body.label.strip(), encrypted_key=encrypt_key(key), key_hint=key[-4:])
    session.add(cred)
    await session.commit()
    await session.refresh(cred)
    return _credential_out(cred)


@router.patch("/api/admin/ai/credentials/{credential_id}")
async def edit_credential(credential_id: int, body: CredentialPatch, session: AsyncSession = Depends(get_session),
                          _: User = Depends(require_admin)) -> dict[str, Any]:
    cred = await _credential(session, credential_id)
    if body.label is not None:
        cred.label = body.label.strip()
    if body.key is not None:
        key = body.key.strip()
        cred.encrypted_key, cred.key_hint = encrypt_key(key), key[-4:]
        cred.status, cred.status_message, cred.last_tested_at = "untested", None, None
    await session.commit()
    await session.refresh(cred)
    return _credential_out(cred)


@router.delete("/api/admin/ai/credentials/{credential_id}", status_code=204)
async def delete_credential(credential_id: int, session: AsyncSession = Depends(get_session), _: User = Depends(require_admin)) -> None:
    cred = await _credential(session, credential_id)
    config = await load_config(session)
    for fc in config.features.values():
        if fc.credential_id == cred.id:
            fc.credential_id = None  # o recurso volta a usar a primeira chave do provedor
    await save_config(session, config)
    await session.delete(cred)
    await session.commit()


@router.post("/api/admin/ai/credentials/{credential_id}/test")
async def test_credential(credential_id: int, session: AsyncSession = Depends(get_session), _: User = Depends(require_admin)) -> dict[str, Any]:
    cred = await _credential(session, credential_id)
    try:
        await providers.check_key(cred.provider, read_key(cred), DEFAULT_MODELS[cred.provider])
        cred.status, cred.status_message = "ok", None
    except AiUnavailable as error:
        cred.status, cred.status_message = "error", error.message
    cred.last_tested_at = datetime.now(UTC)
    await session.commit()
    await session.refresh(cred)
    return _credential_out(cred)


@router.get("/api/admin/ai/usage")
async def usage_report(days: int = 30, session: AsyncSession = Depends(get_session), _: User = Depends(require_admin)) -> dict[str, Any]:
    days = min(max(days, 1), 365)
    since = datetime.now(UTC) - timedelta(days=days)
    cols = (
        func.count().label("calls"),
        func.count().filter(AiUsage.success.is_(False)).label("errors"),
        func.coalesce(func.sum(AiUsage.input_tokens), 0).label("input_tokens"),
        func.coalesce(func.sum(AiUsage.output_tokens), 0).label("output_tokens"),
    )

    async def grouped(*keys: Any) -> list[dict[str, Any]]:
        stmt = select(*keys, *cols).where(AiUsage.created_at >= since).group_by(*keys).order_by(func.count().desc())
        return [dict(row._mapping) for row in await session.execute(stmt)]

    by_user = await grouped(AiUsage.user_id)
    names = dict((await session.execute(select(User.id, User.name))).all())
    for row in by_user:
        row["name"] = names.get(row["user_id"], "Usuário excluído")
    recent_errors = (await session.scalars(
        select(AiUsage).where(AiUsage.created_at >= since, AiUsage.success.is_(False)).order_by(AiUsage.id.desc()).limit(20)
    )).all()
    return {
        "days": days,
        "totals": (await grouped())[0] if by_user else {"calls": 0, "errors": 0, "input_tokens": 0, "output_tokens": 0},
        "by_user": by_user,
        "by_feature": await grouped(AiUsage.feature),
        "by_model": await grouped(AiUsage.provider, AiUsage.model),
        "recent_errors": [{"created_at": e.created_at.isoformat(), "user": names.get(e.user_id, "—"), "feature": e.feature,
                           "provider": e.provider, "model": e.model, "reason": e.error_reason, "code": e.error_code} for e in recent_errors],
    }
