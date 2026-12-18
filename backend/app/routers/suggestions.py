from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import pipelines
from ..auth import current_user
from ..db import get_session
from ..importer import create_list
from ..models import CatalogCard, Set, Species, User
from ..serialize import price_summary
from ..species import sprite_url
from ..suggestions import Taste, build, taste_of
from .catalog import catalog_results
from .lists import add_catalog_card, check_collection_link

router = APIRouter(prefix="/api", tags=["suggestions"], dependencies=[Depends(current_user)])


class ApplyItem(BaseModel):
    key: str
    exclude: list[str] = []  # cartas que a pessoa tirou na prévia
    name: str | None = Field(None, max_length=120)
    create_collection: bool = False  # Pokédex da geração: cria a coleção com os espaços vazios e liga o desejo a ela


class ApplyIn(BaseModel):
    items: list[ApplyItem] = Field(min_length=1, max_length=20)
    collection_id: int | None = None


@router.get("/me/taste")
async def get_taste(user: User = Depends(current_user)) -> dict[str, Any]:
    t = taste_of(user)
    return {"taste": t.model_dump() if t else None}


@router.put("/me/taste")
async def put_taste(body: Taste, session: AsyncSession = Depends(get_session), user: User = Depends(current_user)) -> dict[str, Any]:
    first = await session.get(Species, body.favorites[0])
    user.favorites = body.favorites
    user.taste = body.model_dump(exclude={"favorites"})
    user.accent_type = (first.types[0] if first and first.types else None) if body.accent_from_favorite else None
    await session.commit()
    pipelines.start("taste")  # dados da Pokédex, sprites e detalhes das cartas dos favoritos
    return {"taste": body.model_dump(), "accent_type": user.accent_type}


@router.get("/suggestions")
async def get_suggestions(session: AsyncSession = Depends(get_session), user: User = Depends(current_user)) -> dict[str, Any]:
    taste = taste_of(user)
    if taste is None:
        return {"taste": None, "suggestions": []}
    items = await build(session, user, taste)
    ids = {i for s in items for i in s.cards}
    rows = (await session.execute(
        select(CatalogCard, Set).join(Set, Set.id == CatalogCard.set_id).where(CatalogCard.id.in_(ids))
    )).all() if ids else []
    cards = {c["id"]: c for c in await catalog_results(session, rows)}
    prices = {c.id: c.pricing for c, _ in rows}
    out = []
    for s in items:
        known = [p for p in ((price_summary(prices.get(i)) or {}).get("cardmarket_avg") for i in s.cards) if p is not None]
        out.append({
            "key": s.key,
            "title": s.title,
            "reason": s.reason,
            "sprites": [{"dex": d, "sprite": sprite_url(d)} for d in s.sprites],
            "count": len(s.cards),
            "owned": s.owned,
            "dex_slots": s.dex_slots,
            "price_eur": round(sum(known), 2) if known else None,
            "priced": len(known),
            "cards": [cards[i] for i in s.cards if i in cards],
        })
    return {"taste": taste.model_dump(), "suggestions": out}


@router.post("/suggestions/apply")
async def apply_suggestions(body: ApplyIn, session: AsyncSession = Depends(get_session), user: User = Depends(current_user)) -> dict[str, Any]:
    """Cria uma lista de desejos por sugestão escolhida, com as cartas recalculadas aqui no servidor."""
    taste = taste_of(user)
    if taste is None:
        raise HTTPException(422, "Cadastre seus Pokémon favoritos primeiro.")
    await check_collection_link(session, user, "wishlist", body.collection_id)
    by_key = {s.key: s for s in await build(session, user, taste)}
    created: list[dict[str, Any]] = []
    new_slots = False
    for item in body.items:
        s = by_key.get(item.key)
        if s is None:
            raise HTTPException(404, "Sugestão não encontrada: atualize a página.")
        ids = [i for i in s.cards if i not in set(item.exclude)]
        if not ids:
            continue
        collection_id = body.collection_id
        if item.create_collection and s.dex_slots:
            col = await create_list(session, user.id, s.title, "collection")
            col.dex_slots = s.dex_slots
            await session.flush()
            collection_id, new_slots = col.id, True
        lst = await create_list(session, user.id, (item.name or s.title).strip() or s.title, "wishlist", description=s.reason)
        lst.collection_id = collection_id
        cats = {c.id: c for c in (await session.execute(select(CatalogCard).where(CatalogCard.id.in_(ids)))).scalars()}
        for i in ids:
            if i in cats:
                await add_catalog_card(session, lst, cats[i])
        await session.flush()
        created.append({"id": lst.id, "name": lst.name, "collection_id": collection_id, "count": len(ids)})
    await session.commit()
    if created:
        pipelines.start("images", {"list_ids": [c["id"] for c in created]})  # imagens e preços das cartas novas
    if new_slots:
        pipelines.start("sprites")
    return {"lists": created}
