from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from .. import pipelines
from ..auth import current_user, my_list_ids
from ..db import get_session
from ..jobs import jobs
from ..models import CardList, CatalogCard, Image, ListCard, Set, User

router = APIRouter(prefix="/api", tags=["system"])


@router.get("/health")
async def health(session: AsyncSession = Depends(get_session)) -> dict[str, Any]:
    await session.execute(text("select 1"))
    return {"ok": True}


# Tarefas que mexem no catálogo de todos ou baixam muito: só o administrador dispara.
ADMIN_JOBS = {"bootstrap", "sync", "seed", "prices", "catalog_details"}


@router.get("/stats")
async def stats(session: AsyncSession = Depends(get_session), user: User = Depends(current_user)) -> dict[str, Any]:
    async def count(stmt: Any) -> int:
        return int((await session.execute(stmt)).scalar_one())

    mine = ListCard.list_id.in_(my_list_ids(user))
    by_status = dict((await session.execute(
        select(ListCard.resolution_status, func.count()).where(mine).group_by(ListCard.resolution_status)
    )).all())
    return {
        "lists": await count(select(func.count()).select_from(CardList).where(CardList.owner_id == user.id)),
        "cards": await count(select(func.count()).select_from(ListCard).where(mine)),
        "resolution": by_status,
        "sets": await count(select(func.count()).select_from(Set)),
        "catalog_cards": await count(select(func.count()).select_from(CatalogCard)),
        "images": await count(select(func.count()).select_from(Image)),
        "last_sync": (await session.execute(select(func.max(Set.synced_at)))).scalar_one(),
    }


@router.get("/jobs", dependencies=[Depends(current_user)])
async def list_jobs() -> list[dict[str, Any]]:
    return [j.to_dict() for j in jobs.recent()]


@router.get("/jobs/{job_id}", dependencies=[Depends(current_user)])
async def get_job(job_id: str) -> dict[str, Any]:
    job = jobs.jobs.get(job_id)
    if not job:
        raise HTTPException(404, "tarefa não encontrada")
    return job.to_dict()


@router.post("/jobs/{kind}")
async def start_job(
    kind: Literal["bootstrap", "sync", "seed", "resolve", "retry", "images", "prices", "sprites", "sprites_all", "catalog_details", "taste"],
    user: User = Depends(current_user)
) -> dict[str, Any]:
    if kind in ADMIN_JOBS and user.role != "admin":
        raise HTTPException(403, "Esta tarefa é só para administradores.")
    return pipelines.start(kind).to_dict()
