from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth import current_user, get_my_card, get_my_list, my_list_ids
from ..catalog import display_code, thumb_url
from ..db import get_session
from ..images import media_url, store_image
from ..models import CardList, CatalogCard, Image, ListCard, Set, User
from ..parser import normalize_number, normalize_text
from ..resolver import MECHANIC_WORDS, enrich_cards
from ..serialize import serialize_card, serialize_cards
from ..sources import get_client
from .lists import add_catalog_card

router = APIRouter(prefix="/api/cards", tags=["cards"], dependencies=[Depends(current_user)])


Condition = Literal["NM", "LP", "MP", "HP", "DMG"]


class CardPatch(BaseModel):
    status: Literal["owned", "wanted"] | None = None
    to_print: bool | None = None
    display_name: str | None = None
    pokedex_number: int | None = None
    card_number: str | None = None
    printed_total: str | None = None
    price_min: float | None = None
    price_avg: float | None = None
    price_max: float | None = None
    paid_price: float | None = None
    notes: str | None = None
    variant_tags: list[str] | None = None
    resolution_status: Literal["manual"] | None = None  # "conferida" sem carta do catálogo
    condition: Condition | None = None
    language: str | None = Field(default=None, max_length=10)
    finish: str | None = Field(default=None, max_length=20)
    grade_company: str | None = Field(default=None, max_length=20)
    grade: str | None = Field(default=None, max_length=10)
    acquired_at: date | None = None
    acquired_from: str | None = Field(default=None, max_length=120)


class BoughtIn(BaseModel):
    """"Comprei": uma cópia nova entra na coleção, com os detalhes da compra."""

    collection_id: int | None = None  # vazio: a coleção ligada à lista ou a primeira coleção
    paid_price: float | None = None
    acquired_at: date | None = None
    acquired_from: str | None = Field(default=None, max_length=120)
    condition: Condition | None = None
    language: str | None = Field(default=None, max_length=10)
    finish: str | None = Field(default=None, max_length=20)
    grade_company: str | None = Field(default=None, max_length=20)
    grade: str | None = Field(default=None, max_length=10)
    notes: str | None = None


class BulkPatch(BaseModel):
    ids: list[int]
    status: Literal["owned", "wanted"] | None = None
    to_print: bool | None = None


class ResolveIn(BaseModel):
    card_cache_id: str | None


class CopyIn(BaseModel):
    list_id: int
    move: bool = False


async def target_collection(session: AsyncSession, src_list: CardList) -> CardList | None:
    """A coleção ligada à lista; sem ligação, a primeira coleção do dono."""
    if src_list.collection_id:
        linked = await session.get(CardList, src_list.collection_id)
        if linked is not None and linked.kind == "collection" and linked.owner_id == src_list.owner_id:
            return linked
    return (await session.execute(
        select(CardList).where(CardList.kind == "collection", CardList.owner_id == src_list.owner_id).order_by(CardList.position, CardList.id)
    )).scalars().first()


# Campos que só fazem sentido na lista de origem e não vão para uma cópia nova.
NOT_CLONED = {"id", "created_at", "updated_at", "list_id", "position", "owned_hint", "owned_ref_id"}


async def clone_card(session: AsyncSession, item: ListCard, target: CardList, **overrides: Any) -> ListCard:
    next_pos = (
        await session.execute(select(func.coalesce(func.max(ListCard.position), -1)).where(ListCard.list_id == target.id))
    ).scalar_one() + 1
    cols = {c.key: getattr(item, c.key) for c in ListCard.__table__.columns if c.key not in NOT_CLONED}
    new = ListCard(**{**cols, "list_id": target.id, "position": next_pos, **overrides})
    session.add(new)
    await session.flush()
    return new


async def ensure_in_collection(session: AsyncSession, item: ListCard) -> bool:
    """Marcar 'Tenho' numa lista de desejos adiciona a carta à coleção (se ainda não estiver lá)."""
    if not item.card_cache_id:
        return False
    src_list = await session.get(CardList, item.list_id)
    if not src_list or src_list.kind == "collection":
        return False
    coll = await target_collection(session, src_list)
    if not coll:
        return False
    exists = (await session.execute(
        select(ListCard.id).where(ListCard.list_id == coll.id, ListCard.card_cache_id == item.card_cache_id)
    )).first()
    if exists:
        row = await session.get(ListCard, exists[0])
        if row and row.status != "owned":
            row.status = "owned"
            return True
        return False
    cat = await session.get(CatalogCard, item.card_cache_id)
    if not cat:
        return False
    new = await add_catalog_card(session, coll, cat, "owned")
    new.display_name = item.display_name
    new.pokemon_name = item.pokemon_name
    new.variant_tags = item.variant_tags
    new.pokedex_number = item.pokedex_number or new.pokedex_number
    new.card_number = item.card_number or new.card_number
    new.printed_total = item.printed_total or new.printed_total
    new.raw_name = item.raw_name
    new.paid_price = item.paid_price
    new.custom_image_id = item.custom_image_id
    return True


def _dec(v: float | None) -> Decimal | None:
    return Decimal(str(round(v, 2))) if v is not None else None


@router.get("/{card_id}")
async def get_card(card_id: int, session: AsyncSession = Depends(get_session), user: User = Depends(current_user)) -> dict[str, Any]:
    return await serialize_card(session, await get_my_card(session, user, card_id), user.id)


@router.patch("/{card_id}")
async def patch_card(card_id: int, body: CardPatch, session: AsyncSession = Depends(get_session), user: User = Depends(current_user)) -> dict[str, Any]:
    item = await get_my_card(session, user, card_id)
    data = body.model_dump(exclude_unset=True)
    added = False
    for k, v in data.items():
        if k in ("price_min", "price_avg", "price_max", "paid_price"):
            v = _dec(v)
            if k != "paid_price" and v is not None and not item.price_currency:
                item.price_currency = "BRL"
        setattr(item, k, v)
    if "card_number" in data:
        item.number_lookup = normalize_number((data["card_number"] or "").split(" ")[-1]) if data["card_number"] else None
    if data.get("status") == "owned":
        added = await ensure_in_collection(session, item)
    await session.commit()
    await session.refresh(item)
    out = await serialize_card(session, item, user.id)
    out["added_to_collection"] = added
    return out


@router.post("/bulk")
async def bulk_patch(body: BulkPatch, session: AsyncSession = Depends(get_session), user: User = Depends(current_user)) -> dict[str, Any]:
    items = list((await session.execute(select(ListCard).where(ListCard.id.in_(body.ids), ListCard.list_id.in_(my_list_ids(user))))).scalars())
    for it in items:
        if body.to_print is not None:
            it.to_print = body.to_print
        if body.status is not None:
            it.status = body.status
            if body.status == "owned":
                await ensure_in_collection(session, it)
    await session.commit()
    return {"updated": len(items)}


@router.delete("/{card_id}")
async def delete_card(card_id: int, session: AsyncSession = Depends(get_session), user: User = Depends(current_user)) -> dict[str, bool]:
    await get_my_card(session, user, card_id)
    await session.execute(delete(ListCard).where(ListCard.id == card_id))
    await session.commit()
    return {"ok": True}


@router.post("/{card_id}/copy")
async def copy_card(card_id: int, body: CopyIn, session: AsyncSession = Depends(get_session), user: User = Depends(current_user)) -> dict[str, Any]:
    item = await get_my_card(session, user, card_id)
    target = await get_my_list(session, user, body.list_id)
    if body.move:
        item.list_id = target.id
        item.position = (
            await session.execute(select(func.coalesce(func.max(ListCard.position), -1)).where(ListCard.list_id == target.id))
        ).scalar_one() + 1
        await session.commit()
        await session.refresh(item)
        return await serialize_card(session, item, user.id)
    status = "owned" if target.kind == "collection" else item.status
    new = await clone_card(session, item, target, status=status, owned_hint=item.owned_hint if target.id == item.list_id else None)
    await session.commit()
    await session.refresh(new)
    return await serialize_card(session, new, user.id)


@router.post("/{card_id}/bought")
async def bought(card_id: int, body: BoughtIn, session: AsyncSession = Depends(get_session), user: User = Depends(current_user)) -> dict[str, Any]:
    """Registra a compra de uma carta da lista: uma cópia nova entra na coleção e o desejo fica como conquistado."""
    item = await get_my_card(session, user, card_id)
    src = await session.get(CardList, item.list_id)
    if body.collection_id is not None:
        coll = await get_my_list(session, user, body.collection_id)
        if coll.kind != "collection":
            raise HTTPException(422, "A lista escolhida não é uma coleção.")
    else:
        coll = await target_collection(session, src)
    if coll is None:
        raise HTTPException(409, "Crie uma coleção antes (uma lista do tipo Coleção).")
    details = body.model_dump(exclude={"collection_id", "paid_price"})
    copy = await clone_card(session, item, coll, status="owned", to_print=False, paid_price=_dec(body.paid_price), **details)
    if src.kind != "collection":
        item.status = "owned"
    await session.commit()
    await session.refresh(item)
    await session.refresh(copy)
    return {"card": await serialize_card(session, item, user.id), "copy": await serialize_card(session, copy, user.id),
            "collection": {"id": coll.id, "name": coll.name}}


def _base_name(name: str | None) -> str:
    words = [w for w in normalize_text(name).split() if w not in MECHANIC_WORDS]
    return " ".join(words)


@router.get("/{card_id}/arts")
async def card_arts(card_id: int, q: str | None = None, session: AsyncSession = Depends(get_session), user: User = Depends(current_user)) -> dict[str, Any]:
    """Candidatos do resolvedor + outras artes do mesmo Pokémon no catálogo."""
    item = await get_my_card(session, user, card_id)
    sets = {s.id: s for s in (await session.execute(select(Set))).scalars()}
    term = (q or "").strip() or (item.pokemon_name or item.display_name)
    base = _base_name(term) or term
    first_word = base.split()[0] if base else ""
    conds = []
    if first_word:
        conds += [
            CatalogCard.name_en.ilike(f"%{first_word}%"),
            CatalogCard.name_pt.ilike(f"%{first_word}%"),
            CatalogCard.name_local.ilike(f"%{first_word}%"),
        ]
    if item.pokedex_number and not q:
        conds.append(CatalogCard.dex_ids.any(item.pokedex_number))
    rows: list[CatalogCard] = []
    if conds:
        rows = list((await session.execute(select(CatalogCard).where(or_(*conds)).limit(800))).scalars())
    if base:
        rows = [r for r in rows if base in normalize_text(r.name_en) or base in normalize_text(r.name_pt) or
                (item.pokedex_number and r.dex_ids and item.pokedex_number in r.dex_ids)]
    img_ids = {r.image_id for r in rows if r.image_id}
    images = {i.id: i for i in (await session.execute(select(Image).where(Image.id.in_(img_ids)))).scalars()} if img_ids else {}

    def card_out(r: CatalogCard) -> dict[str, Any]:
        s = sets.get(r.set_id)
        return {
            "card_id": r.id,
            "name": r.name_pt or r.name_en,
            "set_id": r.set_id,
            "set_name": (s.name_pt or s.name_en) if s else r.set_id,
            "set_code": display_code(s),
            "lang": s.lang if s else "en",
            "name_local": r.name_local,
            "release_date": s.release_date if s else None,
            "local_id": r.local_id,
            "printed_total": s.printed_total if s else None,
            "rarity": r.rarity,
            "image": media_url(images.get(r.image_id or "")) or thumb_url(r, s),
            "selected": r.id == item.card_cache_id,
        }

    rows.sort(key=lambda r: ((sets.get(r.set_id).release_date if sets.get(r.set_id) else "") or ""), reverse=True)
    return {
        "candidates": item.candidates or [],
        "arts": [card_out(r) for r in rows[:120]],
        "term": term,
    }


@router.post("/{card_id}/resolve")
async def resolve_card(card_id: int, body: ResolveIn, session: AsyncSession = Depends(get_session), user: User = Depends(current_user)) -> dict[str, Any]:
    item = await get_my_card(session, user, card_id)
    if body.card_cache_id is None:
        item.card_cache_id = None
        item.resolution_status = "pending"
        item.confidence = None
        await session.commit()
        await session.refresh(item)
        return await serialize_card(session, item, user.id)
    cat = await session.get(CatalogCard, body.card_cache_id)
    if not cat:
        raise HTTPException(404, "carta não está no catálogo")
    item.card_cache_id = cat.id
    item.set_id = cat.set_id
    item.resolution_status = "manual"
    item.confidence = 1.0
    if not item.card_number:
        item.card_number = cat.local_id
        item.number_lookup = cat.number_norm
    if not item.pokedex_number and cat.dex_ids:
        item.pokedex_number = cat.dex_ids[0]
    await session.commit()
    try:
        await enrich_cards(None, [cat.id])
    except Exception:  # noqa: BLE001
        pass
    session.expire_all()
    item = await get_my_card(session, user, card_id)
    return await serialize_card(session, item, user.id)


@router.post("/{card_id}/image")
async def upload_image(
    card_id: int,
    file: UploadFile | None = File(None),
    url: str | None = Form(None),
    session: AsyncSession = Depends(get_session),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    item = await get_my_card(session, user, card_id)
    if file is not None:
        data = await file.read()
        if len(data) > 25 * 1024 * 1024:
            raise HTTPException(413, "imagem muito grande (máx. 25 MB)")
        mime, source_url, source = file.content_type, None, "upload"
    elif url:
        got = await get_client().download(url.strip())
        if not got:
            raise HTTPException(400, "não foi possível baixar uma imagem dessa URL")
        data, mime = got
        source_url, source = url.strip(), "url"
    else:
        raise HTTPException(422, "envie um arquivo ou uma URL")
    try:
        img = await store_image(session, data, mime, source_url, source)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    item.custom_image_id = img.id
    await session.commit()
    await session.refresh(item)
    return await serialize_card(session, item, user.id)


@router.delete("/{card_id}/image")
async def clear_image(card_id: int, session: AsyncSession = Depends(get_session), user: User = Depends(current_user)) -> dict[str, Any]:
    item = await get_my_card(session, user, card_id)
    item.custom_image_id = None
    await session.commit()
    await session.refresh(item)
    return await serialize_card(session, item, user.id)


@router.post("/by-ids")
async def cards_by_ids(ids: list[int], session: AsyncSession = Depends(get_session), user: User = Depends(current_user)) -> list[dict[str, Any]]:
    items = list((await session.execute(select(ListCard).where(ListCard.id.in_(ids), ListCard.list_id.in_(my_list_ids(user))))).scalars())
    order = {cid: i for i, cid in enumerate(ids)}
    items.sort(key=lambda it: order.get(it.id, 0))
    return await serialize_cards(session, items, user.id)
