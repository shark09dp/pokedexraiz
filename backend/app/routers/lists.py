from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from .. import pipelines
from ..auth import current_user, get_my_list
from ..db import get_session
from ..images import media_url
from ..importer import create_list
from ..models import CardList, CatalogCard, ListCard, Set, User
from ..parser import normalize_number
from ..resolver import enrich_cards
from ..serialize import Lookup, ref_price, serialize_card, serialize_cards
from ..species import format_slots, parse_slots

router = APIRouter(prefix="/api/lists", tags=["lists"], dependencies=[Depends(current_user)])

Kind = Literal["collection", "wishlist", "priority", "substitution", "custom"]


class ListIn(BaseModel):
    name: str
    kind: Kind = "custom"
    description: str | None = None
    icon: str | None = None
    color: str | None = None
    collection_id: int | None = None
    dex_slots: str | None = None


class ListPatch(BaseModel):
    name: str | None = None
    kind: Kind | None = None
    description: str | None = None
    icon: str | None = None
    color: str | None = None
    collection_id: int | None = None
    dex_slots: str | None = None


def clean_dex_slots(kind: str, text: str | None) -> str | None:
    """Faixa de espaços vazios na forma canônica; só coleções têm. Vazio desliga."""
    if not (text or "").strip():
        return None
    if kind != "collection":
        raise HTTPException(422, "Espaços vazios da Pokédex são só para coleções.")
    try:
        return format_slots(parse_slots(text))
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


async def check_collection_link(session: AsyncSession, user: User, lst_kind: str, collection_id: int | None, self_id: int | None = None) -> None:
    """A coleção ligada precisa ser uma coleção do próprio usuário; coleções não se ligam a outra."""
    if collection_id is None:
        return
    if lst_kind == "collection":
        raise HTTPException(422, "Uma coleção não pode ser ligada a outra coleção.")
    target = await session.get(CardList, collection_id)
    if target is None or target.owner_id != user.id or target.id == self_id:
        raise HTTPException(404, "coleção não encontrada")
    if target.kind != "collection":
        raise HTTPException(422, "A lista escolhida não é uma coleção.")


class ReorderIn(BaseModel):
    ids: list[int]


class AddCardIn(BaseModel):
    card_cache_id: str | None = None
    display_name: str | None = None
    pokedex_number: int | None = None
    card_number: str | None = None
    printed_total: str | None = None
    set_alias: str | None = None
    status: Literal["owned", "wanted"] | None = None
    to_print: bool = False
    notes: str | None = None


def list_dict(lst: CardList, stats: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "id": lst.id,
        "name": lst.name,
        "slug": lst.slug,
        "kind": lst.kind,
        "icon": lst.icon,
        "color": lst.color,
        "description": lst.description,
        "collection_id": lst.collection_id,
        "dex_slots": lst.dex_slots,
        "position": lst.position,
        "source_file": lst.source_file,
        "created_at": lst.created_at.isoformat() if lst.created_at else None,
        "updated_at": lst.updated_at.isoformat() if lst.updated_at else None,
        **(stats or {}),
    }


@router.get("")
async def get_lists(session: AsyncSession = Depends(get_session), user: User = Depends(current_user)) -> list[dict[str, Any]]:
    lists = list((await session.execute(select(CardList).where(CardList.owner_id == user.id).order_by(CardList.position, CardList.id))).scalars())
    ids = [l.id for l in lists]
    items = list((await session.execute(select(ListCard).where(ListCard.list_id.in_(ids)).order_by(ListCard.position))).scalars()) if ids else []
    lk = await Lookup.build(session, items, user.id)
    out = []
    for lst in lists:
        mine = [i for i in items if i.list_id == lst.id]
        have = [i for i in mine if lk.in_collection(i)]
        missing = [i for i in mine if not lk.in_collection(i)]
        covers = []
        for i in mine:
            img, _ = lk.image_of(i)
            if img:
                covers.append(media_url(img))
            if len(covers) == 4:
                break
        out.append(
            list_dict(
                lst,
                {
                    "count": len(mine),
                    "have_count": len(have),
                    "to_print_count": sum(1 for i in mine if i.to_print),
                    "pending_count": sum(1 for i in mine if i.resolution_status in ("pending", "ambiguous", "not_found")),
                    "value_total": round(sum(ref_price(i) or 0 for i in mine), 2),
                    "value_missing": round(sum(ref_price(i) or 0 for i in missing), 2),
                    "paid_total": round(sum(float(i.paid_price or 0) for i in mine), 2),
                    "covers": covers,
                },
            )
        )
    return out


@router.post("")
async def new_list(body: ListIn, session: AsyncSession = Depends(get_session), user: User = Depends(current_user)) -> dict[str, Any]:
    await check_collection_link(session, user, body.kind, body.collection_id)
    dex_slots = clean_dex_slots(body.kind, body.dex_slots)
    lst = await create_list(session, user.id, body.name.strip() or "Nova lista", body.kind, body.icon, body.color, body.description)
    lst.collection_id = body.collection_id
    lst.dex_slots = dex_slots
    await session.commit()
    await session.refresh(lst)
    if dex_slots:
        pipelines.start("sprites")
    return list_dict(lst, {"count": 0, "have_count": 0})


@router.post("/reorder")
async def reorder_lists(body: ReorderIn, session: AsyncSession = Depends(get_session), user: User = Depends(current_user)) -> dict[str, bool]:
    lists = {l.id: l for l in (await session.execute(select(CardList).where(CardList.owner_id == user.id))).scalars()}
    for pos, lid in enumerate(body.ids):
        if lid in lists:
            lists[lid].position = pos
    await session.commit()
    return {"ok": True}


@router.get("/{list_id}")
async def get_list(
    list_id: int,
    status: Literal["owned", "missing", "to_print"] | None = None,
    set: str | None = None,
    dex_min: int | None = None,
    dex_max: int | None = None,
    price_min: float | None = None,
    price_max: float | None = None,
    q: str | None = None,
    tag: str | None = None,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(current_user),
) -> dict[str, Any]:
    lst = await get_my_list(session, user, list_id)
    items = list(
        (await session.execute(select(ListCard).where(ListCard.list_id == list_id).order_by(ListCard.position, ListCard.id))).scalars()
    )
    cards = await serialize_cards(session, items, user.id)

    def keep(c: dict[str, Any]) -> bool:
        if status == "owned" and not c["in_collection"]:
            return False
        if status == "missing" and c["in_collection"]:
            return False
        if status == "to_print" and not c["to_print"]:
            return False
        if set and set not in (c["set_id"], c["set_alias"]):
            return False
        if dex_min is not None and (c["pokedex_number"] or 0) < dex_min:
            return False
        if dex_max is not None and (c["pokedex_number"] or 10**6) > dex_max:
            return False
        p = c["price_ref"]
        if price_min is not None and (p is None or p < price_min):
            return False
        if price_max is not None and (p is None or p > price_max):
            return False
        if tag and tag not in c["variant_tags"]:
            return False
        if q and q.lower() not in (c["raw_name"] + " " + (c["notes"] or "")).lower():
            return False
        return True

    return {"list": list_dict(lst), "cards": [c for c in cards if keep(c)]}


@router.patch("/{list_id}")
async def patch_list(list_id: int, body: ListPatch, session: AsyncSession = Depends(get_session),
                     user: User = Depends(current_user)) -> dict[str, Any]:
    lst = await get_my_list(session, user, list_id)
    data = body.model_dump(exclude_unset=True)
    kind = data.get("kind") or lst.kind
    if kind == "collection":
        data["collection_id"] = None  # virou coleção: deixa de apontar para outra
    if "dex_slots" in data:
        data["dex_slots"] = clean_dex_slots(kind, data["dex_slots"])
    elif kind != "collection":
        data["dex_slots"] = None  # deixou de ser coleção
    new_slots = data.get("dex_slots") not in (None, lst.dex_slots)
    await check_collection_link(session, user, kind, data.get("collection_id", lst.collection_id), lst.id)
    if lst.kind == "collection" and kind != "collection":
        # deixou de ser coleção: as listas que apontavam para ela voltam a contar todas as coleções
        await session.execute(update(CardList).where(CardList.collection_id == lst.id).values(collection_id=None))
    for k, v in data.items():
        setattr(lst, k, v)
    await session.commit()
    await session.refresh(lst)
    if new_slots:
        pipelines.start("sprites")  # nomes e sprites da faixa nova
    return list_dict(lst)


@router.delete("/{list_id}")
async def delete_list(list_id: int, session: AsyncSession = Depends(get_session), user: User = Depends(current_user)) -> dict[str, bool]:
    await get_my_list(session, user, list_id)
    await session.execute(delete(CardList).where(CardList.id == list_id))
    await session.commit()
    return {"ok": True}


@router.post("/{list_id}/reorder")
async def reorder_cards(list_id: int, body: ReorderIn, session: AsyncSession = Depends(get_session),
                        user: User = Depends(current_user)) -> dict[str, bool]:
    await get_my_list(session, user, list_id)
    items = {i.id: i for i in (await session.execute(select(ListCard).where(ListCard.list_id == list_id))).scalars()}
    pos = 0
    for cid in body.ids:
        if cid in items:
            items[cid].position = pos
            pos += 1
    for cid, it in items.items():  # itens não enviados vão para o fim, na ordem atual
        if cid not in body.ids:
            it.position = pos
            pos += 1
    await session.commit()
    return {"ok": True}


async def add_catalog_card(
    session: AsyncSession, lst: CardList, cat: CatalogCard, status: str | None = None, to_print: bool = False, notes: str | None = None
) -> ListCard:
    s = await session.get(Set, cat.set_id)
    max_pos = (await session.execute(select(func.coalesce(func.max(ListCard.position), -1)).where(ListCard.list_id == lst.id))).scalar_one()
    dex = (cat.dex_ids or [None])[0]
    name = cat.name_pt or cat.name_en
    item = ListCard(
        list_id=lst.id,
        position=max_pos + 1,
        card_cache_id=cat.id,
        raw_name=f"#{dex:03d} {name} – {cat.local_id}" if dex else f"{name} – {cat.local_id}",
        pokedex_number=dex,
        display_name=name,
        pokemon_name=name,
        variant_tags=[],
        card_number=cat.local_id,
        number_lookup=cat.number_norm,
        number_alternatives=[],
        printed_total=str(s.printed_total) if s and s.printed_total else None,
        set_alias=(s.code or (s.id[3:] if s.lang == "ja" else s.id)).lower() if s else cat.set_id,
        set_name_raw=(s.name_pt or s.name_en) if s else None,
        set_id=cat.set_id,
        status=status or ("owned" if lst.kind == "collection" else "wanted"),
        to_print=to_print,
        notes=notes,
        resolution_status="manual",
        confidence=1.0,
        parse_warnings=[],
    )
    session.add(item)
    await session.flush()
    return item


@router.post("/{list_id}/cards")
async def add_card(list_id: int, body: AddCardIn, session: AsyncSession = Depends(get_session),
                   user: User = Depends(current_user)) -> dict[str, Any]:
    lst = await get_my_list(session, user, list_id)
    if body.card_cache_id:
        cat = await session.get(CatalogCard, body.card_cache_id)
        if not cat:
            raise HTTPException(404, "carta não está no catálogo")
        item = await add_catalog_card(session, lst, cat, body.status, body.to_print, body.notes)
        await session.commit()
        if not cat.image_id or cat.detail_synced_at is None:
            try:
                await enrich_cards(None, [cat.id])
            except Exception:  # noqa: BLE001 — offline: imagem vem depois
                pass
        await session.refresh(item)
        return await serialize_card(session, item, user.id)
    if not body.display_name:
        raise HTTPException(422, "informe card_cache_id ou display_name")
    max_pos = (await session.execute(select(func.coalesce(func.max(ListCard.position), -1)).where(ListCard.list_id == lst.id))).scalar_one()
    item = ListCard(
        list_id=lst.id,
        position=max_pos + 1,
        raw_name=body.display_name,
        pokedex_number=body.pokedex_number,
        display_name=body.display_name,
        pokemon_name=body.display_name,
        variant_tags=[],
        card_number=body.card_number,
        number_lookup=normalize_number(body.card_number),
        number_alternatives=[],
        printed_total=body.printed_total,
        set_alias=body.set_alias.lower() if body.set_alias else None,
        status=body.status or ("owned" if lst.kind == "collection" else "wanted"),
        to_print=body.to_print,
        notes=body.notes,
        resolution_status="pending",
        parse_warnings=[],
    )
    session.add(item)
    await session.commit()
    await session.refresh(item)
    return await serialize_card(session, item, user.id)


@router.get("/{list_id}/images/missing")
async def missing_images(list_id: int, session: AsyncSession = Depends(get_session), user: User = Depends(current_user)) -> dict[str, int]:
    await get_my_list(session, user, list_id)
    items = list((await session.execute(select(ListCard).where(ListCard.list_id == list_id))).scalars())
    lk = await Lookup.build(session, items, user.id)
    return {"missing": sum(1 for i in items if lk.image_of(i)[0] is None)}

