from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from .. import pipelines
from ..db import get_session
from ..jobs import jobs
from ..models import CardList, CatalogCard, Image, ListCard, Set

router = APIRouter(prefix="/api", tags=["system"])


@router.get("/health")
async def health(session: AsyncSession = Depends(get_session)) -> dict[str, Any]:
    await session.execute(text("select 1"))
    return {"ok": True}


@router.get("/stats")
async def stats(session: AsyncSession = Depends(get_session)) -> dict[str, Any]:
    async def count(stmt: Any) -> int:
        return int((await session.execute(stmt)).scalar_one())

    by_status = dict((await session.execute(select(ListCard.resolution_status, func.count()).group_by(ListCard.resolution_status))).all())
    return {
        "lists": await count(select(func.count()).select_from(CardList)),
        "cards": await count(select(func.count()).select_from(ListCard)),
        "resolution": by_status,
        "sets": await count(select(func.count()).select_from(Set)),
        "catalog_cards": await count(select(func.count()).select_from(CatalogCard)),
        "images": await count(select(func.count()).select_from(Image)),
        "last_sync": (await session.execute(select(func.max(Set.synced_at)))).scalar_one(),
    }


@router.get("/jobs")
async def list_jobs() -> list[dict[str, Any]]:
    return [j.to_dict() for j in jobs.recent()]


@router.get("/jobs/{job_id}")
async def get_job(job_id: str) -> dict[str, Any]:
    job = jobs.jobs.get(job_id)
    if not job:
        raise HTTPException(404, "tarefa não encontrada")
    return job.to_dict()


@router.post("/jobs/{kind}")
async def start_job(kind: Literal["bootstrap", "sync", "seed", "resolve", "retry", "images", "prices"]) -> dict[str, Any]:
    return pipelines.start(kind).to_dict()
