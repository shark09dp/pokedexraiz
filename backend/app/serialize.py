"""Montagem das respostas (em lote, sem lazy-loading)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .images import media_url
from .models import CardList, CatalogCard, Image, ListCard, Set


def f(v: Decimal | float | None) -> float | None:
    return float(v) if v is not None else None


def price_summary(pricing: dict[str, Any] | None) -> dict[str, Any] | None:
    if not pricing:
        return None
    cm = pricing.get("cardmarket") or {}
    tp = pricing.get("tcgplayer") or {}
    tp_variant = None
    for k, v in tp.items():
        if isinstance(v, dict) and (v.get("marketPrice") or v.get("midPrice")):
            tp_variant = (k, v)
            break
    out = {
        "cardmarket_avg": cm.get("avg"),
        "cardmarket_trend": cm.get("trend"),
        "cardmarket_low": cm.get("low"),
        "tcgplayer_market": tp_variant[1].get("marketPrice") if tp_variant else None,
        "tcgplayer_low": tp_variant[1].get("lowPrice") if tp_variant else None,
        "tcgplayer_variant": tp_variant[0] if tp_variant else None,
        "updated": cm.get("updated") or tp.get("updated"),
    }
    return out if any(v is not None for k, v in out.items() if k not in ("updated", "tcgplayer_variant")) else None


def ref_price(item: ListCard) -> float | None:
    if item.price_avg is not None:
        return float(item.price_avg)
    if item.price_min is not None and item.price_max is not None:
        return (float(item.price_min) + float(item.price_max)) / 2
    v = item.price_min if item.price_min is not None else item.price_max
    return float(v) if v is not None else None


def format_brl(v: float | None) -> str | None:
    if v is None:
        return None
    s = f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {s}"


class Lookup:
    """Carrega de uma vez tudo o que a serialização precisa."""

    def __init__(self) -> None:
        self.sets: dict[str, Set] = {}
        self.cats: dict[str, CatalogCard] = {}
        self.images: dict[str, Image] = {}
        self.lists: dict[int, CardList] = {}
        # (coleção, carta do catálogo) -> cópias que o usuário tem
        self.copies_by: dict[tuple[int, str], int] = {}
        self.refs: dict[int, ListCard] = {}

    @classmethod
    async def build(cls, session: AsyncSession, items: list[ListCard], owner_id: int) -> Lookup:
        """`items` são todos do mesmo dono; "Tenho" vem só das coleções dele."""
        lk = cls()
        lk.sets = {s.id: s for s in (await session.execute(select(Set))).scalars()}
        lk.lists = {l.id: l for l in (await session.execute(select(CardList).where(CardList.owner_id == owner_id))).scalars()}
        ref_ids = {i.owned_ref_id for i in items if i.owned_ref_id}
        if ref_ids:
            lk.refs = {r.id: r for r in (await session.execute(select(ListCard).where(ListCard.id.in_(ref_ids)))).scalars()}
        cat_ids = {i.card_cache_id for i in [*items, *lk.refs.values()] if i.card_cache_id}
        if cat_ids:
            lk.cats = {c.id: c for c in (await session.execute(select(CatalogCard).where(CatalogCard.id.in_(cat_ids)))).scalars()}
        img_ids = {i.custom_image_id for i in [*items, *lk.refs.values()] if i.custom_image_id} | {
            c.image_id for c in lk.cats.values() if c.image_id
        }
        if img_ids:
            lk.images = {i.id: i for i in (await session.execute(select(Image).where(Image.id.in_(img_ids)))).scalars()}
        coll_ids = lk.collection_ids()
        if coll_ids:
            rows = await session.execute(
                select(ListCard.list_id, ListCard.card_cache_id, func.count())
                .where(ListCard.list_id.in_(coll_ids), ListCard.status == "owned", ListCard.card_cache_id.is_not(None))
                .group_by(ListCard.list_id, ListCard.card_cache_id)
            )
            lk.copies_by = {(lid, cid): n for lid, cid, n in rows}
        return lk

    def collection_ids(self) -> list[int]:
        return [l.id for l in sorted(self.lists.values(), key=lambda l: (l.position, l.id)) if l.kind == "collection"]

    def target_collections(self, lst: CardList | None) -> list[int]:
        """Coleções que contam para o "Tenho" de uma lista: a própria, a ligada ou, sem ligação, todas."""
        if lst is None:
            return []
        if lst.kind == "collection":
            return [lst.id]
        linked = self.lists.get(lst.collection_id or -1)
        if linked is not None and linked.kind == "collection":
            return [linked.id]
        return self.collection_ids()

    def copies(self, item: ListCard) -> int:
        lst = self.lists.get(item.list_id)
        if not item.card_cache_id:
            return 1 if lst and lst.kind == "collection" and item.status == "owned" else 0
        return sum(self.copies_by.get((cid, item.card_cache_id), 0) for cid in self.target_collections(lst))

    def image_of(self, item: ListCard) -> tuple[Image | None, str | None]:
        if item.custom_image_id and item.custom_image_id in self.images:
            return self.images[item.custom_image_id], "custom"
        cat = self.cats.get(item.card_cache_id or "")
        if cat and cat.image_id and cat.image_id in self.images:
            return self.images[cat.image_id], cat.image_source
        return None, None

    def in_collection(self, item: ListCard) -> bool:
        lst = self.lists.get(item.list_id)
        if lst and lst.kind == "collection":
            return item.status == "owned"
        return self.copies(item) > 0

    def set_code(self, item: ListCard) -> str | None:
        s = self.sets.get(item.set_id or "")
        if s and (s.code or s.lang == "ja"):
            return s.code or s.id[3:]
        return item.set_alias.upper() if item.set_alias else None

    def card(self, item: ListCard) -> dict[str, Any]:
        img, img_src = self.image_of(item)
        cat = self.cats.get(item.card_cache_id or "")
        s = self.sets.get(item.set_id or "")
        lst = self.lists.get(item.list_id)
        ref = self.refs.get(item.owned_ref_id or -1)
        ref_img = self.image_of(ref)[0] if ref else None
        number_full = None
        if item.card_number:
            number_full = item.card_number + (f"/{item.printed_total}" if item.printed_total else "")
        return {
            "id": item.id,
            "list_id": item.list_id,
            "list_name": lst.name if lst else None,
            "list_kind": lst.kind if lst else None,
            "position": item.position,
            "raw_name": item.raw_name,
            "pokedex_number": item.pokedex_number,
            "display_name": item.display_name,
            "pokemon_name": item.pokemon_name,
            "variant_tags": item.variant_tags or [],
            "card_number": item.card_number,
            "printed_total": item.printed_total,
            "number_full": number_full,
            "set_alias": item.set_alias,
            "set_name_raw": item.set_name_raw,
            "set_id": item.set_id,
            "set_name": (s.name_pt or s.name_en) if s else item.set_name_raw,
            "set_code": self.set_code(item),
            "set_logo": s.logo_url if s else None,
            "status": item.status,
            "to_print": item.to_print,
            "in_collection": self.in_collection(item),
            "copies": self.copies(item),
            "condition": item.condition,
            "language": item.language,
            "finish": item.finish,
            "grade_company": item.grade_company,
            "grade": item.grade,
            "acquired_at": item.acquired_at.isoformat() if item.acquired_at else None,
            "acquired_from": item.acquired_from,
            "price_min": f(item.price_min),
            "price_avg": f(item.price_avg),
            "price_max": f(item.price_max),
            "price_ref": ref_price(item),
            "price_currency": item.price_currency,
            "price_raw_note": item.price_raw_note,
            "paid_price": f(item.paid_price),
            "notes": item.notes,
            "owned_hint": item.owned_hint,
            "owned_ref": (
                {
                    "id": ref.id,
                    "list_id": ref.list_id,
                    "display_name": ref.display_name,
                    "number_full": (ref.card_number or "?") + (f"/{ref.printed_total}" if ref.printed_total else ""),
                    "image_url": media_url(ref_img),
                }
                if ref
                else None
            ),
            "resolution_status": item.resolution_status,
            "confidence": item.confidence,
            "candidates_count": len(item.candidates or []),
            "parse_warnings": item.parse_warnings or [],
            "image_url": media_url(img),
            "image_source": img_src,
            "has_custom_image": bool(item.custom_image_id),
            "catalog": (
                {
                    "id": cat.id,
                    "name_en": cat.name_en,
                    "name_pt": cat.name_pt,
                    "local_id": cat.local_id,
                    "rarity": cat.rarity,
                    "dex_ids": cat.dex_ids,
                    "online_price": price_summary(cat.pricing),
                }
                if cat
                else None
            ),
            "updated_at": item.updated_at.isoformat() if item.updated_at else None,
        }


async def serialize_cards(session: AsyncSession, items: list[ListCard], owner_id: int) -> list[dict[str, Any]]:
    lk = await Lookup.build(session, items, owner_id)
    return [lk.card(i) for i in items]


async def serialize_card(session: AsyncSession, item: ListCard, owner_id: int) -> dict[str, Any]:
    return (await serialize_cards(session, [item], owner_id))[0]
