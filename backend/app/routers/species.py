from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import current_user
from ..db import get_session
from ..models import Species
from ..species import GENERATIONS, MAX_DEX, generation_of, sprite_url

router = APIRouter(prefix="/api/species", tags=["species"], dependencies=[Depends(current_user)])


@router.get("")
async def get_species(session: AsyncSession = Depends(get_session)) -> dict[str, Any]:
    """Pokédex nacional inteira: nome (quando já baixado), geração e sprite (quando já baixado)."""
    names = dict((await session.execute(select(Species.dex, Species.name))).all())
    return {
        "generations": [{"gen": g, "region": r, "first": a, "last": b} for g, r, a, b in GENERATIONS],
        "species": [
            {"dex": d, "name": names.get(d), "generation": generation_of(d)[0], "sprite": sprite_url(d)}
            for d in range(1, MAX_DEX + 1)
        ],
    }
