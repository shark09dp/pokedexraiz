from __future__ import annotations

import re
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import and_, delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from .. import pipelines
from ..auth import current_user, my_list_ids
from ..catalog import display_code, thumb_url
from ..db import get_session
from ..images import media_url
from ..models import CardList, CatalogCard, Image, ListCard, Set, SetAlias, User
from ..parser import normalize_number

router = APIRouter(prefix="/api", tags=["catalog"], dependencies=[Depends(current_user)])


class AliasIn(BaseModel):
    alias: str
    set_id: str
    note: str | None = None


async def catalog_results(session: AsyncSession, rows: Any) -> list[dict[str, Any]]:
    """Cartas do catálogo no formato da busca (com a melhor imagem disponível)."""
    img_ids = {c.image_id for c, _ in rows if c.image_id}
    images = {i.id: i for i in (await session.execute(select(Image).where(Image.id.in_(img_ids)))).scalars()} if img_ids else {}
    results = []
    for c, s in rows:
        remote = c.image_base_pt or c.image_base_en
        results.append(
            {
                "id": c.id,
                "name": c.name_pt or c.name_en,
                "name_en": c.name_en,
                "name_pt": c.name_pt,
                "set_id": c.set_id,
                "set_name": s.name_pt or s.name_en,
                "set_code": display_code(s),
                "lang": s.lang,
                "name_local": c.name_local,
                "series": s.series_name,
                "release_date": s.release_date,
                "local_id": c.local_id,
                "printed_total": s.printed_total,
                "rarity": c.rarity,
                "dex_ids": c.dex_ids,
                "image": media_url(images.get(c.image_id or "")) or thumb_url(c, s),
                "image_local": bool(c.image_id and c.image_id in images),
                "has_remote_image": bool(remote) or bool(thumb_url(c, s)),
            }
        )
    return results


@router.get("/catalog/search")
async def search_catalog(
    q: str | None = None,
    set: str | None = None,
    number: str | None = None,
    dex: int | None = None,
    limit: int = 60,
    session: AsyncSession = Depends(get_session),
) -> dict[str, Any]:
    conds = []
    text = (q or "").strip()
    m = re.fullmatch(r"#\s*(\d{1,4})", text)
    if m:
        dex, text = int(m.group(1)), ""
    want_total: int | None = None
    m = re.search(r"\b([A-Za-z]{0,5}\d{1,4})\s*/\s*([A-Za-z]{0,3}\d{1,4})\b", text)
    if m and not number:
        number = m.group(1)
        if m.group(2).isdigit():
            want_total = int(m.group(2))
        text = (text[: m.start()] + text[m.end() :]).strip()
    for word in text.split():
        like = f"%{word}%"
        conds.append(or_(CatalogCard.name_en.ilike(like), CatalogCard.name_pt.ilike(like), CatalogCard.name_local.ilike(like)))
    if set:
        s_low = set.strip()
        ids = list((await session.execute(
            select(Set.id).where(or_(Set.id == s_low, func.upper(Set.code) == s_low.upper(), func.upper(Set.id) == f"JA-{s_low.upper()}"))
        )).scalars())
        alias = await session.get(SetAlias, s_low.lower())
        if alias:
            ids.append(alias.set_id)
        conds.append(CatalogCard.set_id.in_(ids or [s_low]))
    if number:
        conds.append(CatalogCard.number_norm == normalize_number(number))
    if dex:
        conds.append(CatalogCard.dex_ids.any(dex))
    if not conds:
        return {"results": [], "total": 0}
    stmt = (
        select(CatalogCard, Set)
        .join(Set, Set.id == CatalogCard.set_id)
        .where(and_(*conds))
        .order_by(
            *([(Set.printed_total == want_total).desc()] if want_total else []),
            Set.release_date.desc().nullslast(),
            CatalogCard.number_norm,
        )
        .limit(min(max(limit, 1), 200))
    )
    results = await catalog_results(session, (await session.execute(stmt)).all())
    return {"results": results, "total": len(results)}


@router.get("/sets")
async def list_sets(session: AsyncSession = Depends(get_session), user: User = Depends(current_user)) -> list[dict[str, Any]]:
    sets = list((await session.execute(select(Set).order_by(Set.release_date.desc().nullslast()))).scalars())
    aliases: dict[str, list[dict[str, Any]]] = {}
    for a in (await session.execute(select(SetAlias))).scalars():
        aliases.setdefault(a.set_id, []).append({"alias": a.alias, "source": a.source, "note": a.note})
    used = dict((await session.execute(
        select(ListCard.set_id, func.count()).where(ListCard.list_id.in_(my_list_ids(user))).group_by(ListCard.set_id)
    )).all())
    return [
        {
            "id": s.id,
            "code": display_code(s),
            "lang": s.lang,
            "name": s.name_pt or s.name_en,
            "name_en": s.name_en,
            "series": s.series_name,
            "release_date": s.release_date,
            "printed_total": s.printed_total,
            "total": s.total,
            "logo": s.logo_url,
            "ptcg_id": s.ptcg_id,
            "has_pt": s.has_pt,
            "aliases": aliases.get(s.id, []),
            "used_by": used.get(s.id, 0),
        }
        for s in sets
    ]


@router.get("/sets/unmapped")
async def unmapped_aliases(session: AsyncSession = Depends(get_session), user: User = Depends(current_user)) -> list[dict[str, Any]]:
    """setIds usados nas listas do usuário que não resolveram para nenhuma coleção."""
    rows = (await session.execute(
        select(ListCard.set_alias, func.max(ListCard.set_name_raw), func.count())
        .where(ListCard.set_id.is_(None), ListCard.set_alias.is_not(None), ListCard.list_id.in_(my_list_ids(user)))
        .group_by(ListCard.set_alias)
        .order_by(func.count().desc())
    )).all()
    return [{"alias": a, "set_name_raw": n, "count": c} for a, n, c in rows]


@router.post("/sets/aliases")
async def upsert_alias(body: AliasIn, session: AsyncSession = Depends(get_session)) -> dict[str, Any]:
    alias = body.alias.strip().lower()
    if not await session.get(Set, body.set_id):
        raise HTTPException(404, "coleção não encontrada")
    stmt = insert(SetAlias).values(alias=alias, set_id=body.set_id, source="user", note=body.note)
    stmt = stmt.on_conflict_do_update(index_elements=[SetAlias.alias], set_={"set_id": body.set_id, "source": "user", "note": body.note})
    await session.execute(stmt)
    res = await session.execute(
        update(ListCard)
        .where(ListCard.set_alias == alias, ListCard.resolution_status != "manual")
        .values(resolution_status="pending", card_cache_id=None, candidates=None)
    )
    await session.commit()
    job = pipelines.start("resolve")
    return {"ok": True, "affected": res.rowcount, "job": job.to_dict()}


@router.delete("/sets/aliases/{alias}")
async def delete_alias(alias: str, session: AsyncSession = Depends(get_session)) -> dict[str, bool]:
    await session.execute(delete(SetAlias).where(SetAlias.alias == alias.lower()))
    await session.commit()
    return {"ok": True}


@router.get("/pending")
async def pending(session: AsyncSession = Depends(get_session), user: User = Depends(current_user)) -> list[dict[str, Any]]:
    from ..serialize import serialize_cards

    items = list(
        (await session.execute(
            select(ListCard)
            .join(CardList, CardList.id == ListCard.list_id)
            .where(ListCard.resolution_status.in_(("pending", "ambiguous", "not_found")), CardList.owner_id == user.id)
            .order_by(CardList.position, ListCard.position)
        )).scalars()
    )
    cards = await serialize_cards(session, items, user.id)
    for c, it in zip(cards, items):
        c["candidates"] = it.candidates or []
    return cards




@router.get("/search")
async def search_my_cards(q: str, limit: int = 30, session: AsyncSession = Depends(get_session),
                          user: User = Depends(current_user)) -> list[dict[str, Any]]:
    """Busca nas cartas das listas do usuário (paleta de comandos)."""
    from ..serialize import serialize_cards

    term = q.strip()
    if not term:
        return []
    conds = [ListCard.raw_name.ilike(f"%{w}%") for w in term.split()]
    m = re.fullmatch(r"#?\s*(\d{1,4})", term)
    stmt = select(ListCard).where(ListCard.list_id.in_(my_list_ids(user)))
    if m:
        stmt = stmt.where(or_(ListCard.pokedex_number == int(m.group(1)), and_(*conds)))
    else:
        stmt = stmt.where(and_(*conds))
    items = list((await session.execute(stmt.order_by(ListCard.pokedex_number, ListCard.list_id).limit(min(limit, 100)))).scalars())
    return await serialize_cards(session, items, user.id)
