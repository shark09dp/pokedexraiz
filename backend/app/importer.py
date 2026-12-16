"""Importação de listas JSON (upload, seed automático e backup)."""

from __future__ import annotations

import hashlib
import json
import logging
import re
import unicodedata
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .config import settings
from .models import CardList, ImportRun, ListCard, User
from .parser import extract_items, item_fields, normalize_text, parse_name, parse_owned_hint
from .resolver import ResolveContext

log = logging.getLogger(__name__)

LIST_PRESETS: dict[str, tuple[str, str, str, str]] = {
    "lista-desejos": ("Lista de Desejos", "wishlist", "heart", "rose"),
    "lista-alternativa": ("Lista Alternativa", "wishlist", "sparkles", "violet"),
    "colecao-atual": ("Coleção Atual", "collection", "library", "emerald"),
    "prioridades-compra": ("Prioridades de Compra", "priority", "flame", "amber"),
    "substituicoes": ("Substituições", "substitution", "repeat", "sky"),
}
KIND_DEFAULTS = {
    "collection": ("library", "emerald"),
    "wishlist": ("heart", "rose"),
    "priority": ("flame", "amber"),
    "substitution": ("repeat", "sky"),
    "custom": ("list", "zinc"),
}


def slugify(text: str) -> str:
    t = unicodedata.normalize("NFKD", text)
    t = "".join(ch for ch in t if not unicodedata.combining(ch)).lower()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-") or "lista"


def guess_list_meta(file_name: str) -> dict[str, str]:
    stem = Path(file_name).stem
    key = slugify(re.sub(r"^\d+[-_ ]*", "", stem))
    if key in LIST_PRESETS:
        name, kind, icon, color = LIST_PRESETS[key]
    else:
        kind = "custom"
        if "colec" in key or "collection" in key:
            kind = "collection"
        elif "desej" in key or "wish" in key:
            kind = "wishlist"
        elif "prior" in key:
            kind = "priority"
        elif "subst" in key:
            kind = "substitution"
        name = key.replace("-", " ").strip().capitalize() or stem
        icon, color = KIND_DEFAULTS[kind]
    return {"name": name, "kind": kind, "icon": icon, "color": color}


def file_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _dec(v: float | None) -> Decimal | None:
    return Decimal(str(round(v, 2))) if v is not None else None


def build_item(raw: dict[str, Any], list_id: int, position: int, status: str) -> ListCard:
    f = item_fields(raw)
    p = parse_name(f["name"])
    warnings = list(p.warnings)
    printed_total = p.printed_total
    if not printed_total and f["set_printed_total"]:
        printed_total = str(f["set_printed_total"])
    return ListCard(
        list_id=list_id,
        position=position,
        raw_name=f["name"],
        pokedex_number=p.pokedex_number,
        display_name=p.display_name or f["name"] or "(sem nome)",
        pokemon_name=p.pokemon_name or None,
        variant_tags=p.variant_tags,
        card_number=p.card_number,
        number_lookup=p.number_lookup,
        number_alternatives=p.number_alternatives,
        printed_total=printed_total,
        set_alias=f["set_alias"],
        set_name_raw=f["set_name_raw"],
        status=status,
        to_print=False,
        price_min=_dec(p.price_min),
        price_avg=_dec(p.price_avg),
        price_max=_dec(p.price_max),
        price_currency=p.price_currency,
        price_raw_note=p.price_raw_note,
        owned_hint=p.owned_hint,
        resolution_status="pending",
        parse_warnings=warnings,
        original_json=raw,
    )


def preview_items(raw_items: list[dict[str, Any]], ctx: ResolveContext | None) -> dict[str, Any]:
    rows = []
    summary = {"total": 0, "ok": 0, "warn": 0, "error": 0}
    for i, raw in enumerate(raw_items):
        f = item_fields(raw)
        p = parse_name(f["name"])
        set_id = ctx.resolve_set(f["set_alias"], p.number_lookup, p.printed_total, p.variant_tags) if ctx else None
        warnings = list(p.warnings)
        if f["set_alias"] and ctx and not set_id:
            warnings.append(f"coleção '{f['set_alias']}' sem mapeamento automático")
        state = "error" if not f["name"] else ("warn" if warnings else "ok")
        summary["total"] += 1
        summary[state] += 1
        rows.append(
            {
                "index": i,
                "raw_name": f["name"],
                "pokedex_number": p.pokedex_number,
                "display_name": p.display_name,
                "variant_tags": p.variant_tags,
                "card_number": p.card_number,
                "printed_total": p.printed_total or (str(f["set_printed_total"]) if f["set_printed_total"] else None),
                "set_alias": f["set_alias"],
                "set_name_raw": f["set_name_raw"],
                "set_id": set_id,
                "set_label": ctx.set_label(set_id) if ctx else None,
                "price_min": p.price_min,
                "price_avg": p.price_avg,
                "price_max": p.price_max,
                "price_raw_note": p.price_raw_note,
                "owned_hint": p.owned_hint,
                "warnings": warnings,
                "state": state,
            }
        )
    return {"summary": summary, "items": rows}


async def next_list_position(session: AsyncSession, owner_id: int | None) -> int:
    stmt = select(func.coalesce(func.max(CardList.position), -1)).where(CardList.owner_id.is_(owner_id) if owner_id is None else CardList.owner_id == owner_id)
    return int((await session.execute(stmt)).scalar_one()) + 1


async def unique_slug(session: AsyncSession, name: str) -> str:
    base = slugify(name)
    slug, n = base, 2
    while (await session.execute(select(CardList.id).where(CardList.slug == slug))).first():
        slug = f"{base}-{n}"
        n += 1
    return slug


async def create_list(
    session: AsyncSession,
    owner_id: int | None,
    name: str,
    kind: str = "custom",
    icon: str | None = None,
    color: str | None = None,
    description: str | None = None,
    source_file: str | None = None,
    source_hash: str | None = None,
) -> CardList:
    d_icon, d_color = KIND_DEFAULTS.get(kind, KIND_DEFAULTS["custom"])
    lst = CardList(
        owner_id=owner_id,
        name=name,
        slug=await unique_slug(session, name),
        kind=kind,
        icon=icon or d_icon,
        color=color or d_color,
        description=description,
        position=await next_list_position(session, owner_id),
        source_file=source_file,
        source_hash=source_hash,
    )
    session.add(lst)
    await session.flush()
    return lst


async def import_items(
    session: AsyncSession, lst: CardList, raw_items: list[dict[str, Any]], merge: bool = False
) -> dict[str, Any]:
    """Cria itens na lista. Em modo merge só adiciona os que ainda não existem (por nome bruto)."""
    status = "owned" if lst.kind == "collection" else "wanted"
    existing = list((await session.execute(select(ListCard).where(ListCard.list_id == lst.id))).scalars())
    by_raw = {e.raw_name: e for e in existing}
    start = max((e.position for e in existing), default=-1) + 1
    added, unchanged, seen = 0, 0, set()
    for i, raw in enumerate(raw_items):
        name = item_fields(raw)["name"]
        seen.add(name)
        if merge and name in by_raw:
            unchanged += 1
            continue
        session.add(build_item(raw, lst.id, start + i if merge else i, status))
        added += 1
    missing = [e.raw_name for e in existing if e.raw_name not in seen] if merge else []
    await session.flush()
    return {"added": added, "unchanged": unchanged, "not_in_file": missing}


async def seed_owner(session: AsyncSession) -> int | None:
    """O seed é do primeiro administrador; antes do primeiro acesso fica sem dono (o primeiro acesso assume)."""
    return await session.scalar(select(User.id).where(User.role == "admin").order_by(User.id).limit(1))


async def seed_from_dir(session: AsyncSession, seed_dir: str | None = None) -> list[dict[str, Any]]:
    directory = Path(seed_dir or settings.seed_dir)
    reports: list[dict[str, Any]] = []
    if not directory.is_dir():
        return reports
    owner_id = await seed_owner(session)
    for path in sorted(directory.glob("*.json")):
        data = path.read_bytes()
        h = file_hash(data)
        if (await session.execute(select(ImportRun.id).where(ImportRun.file_hash == h))).first():
            reports.append({"file": path.name, "skipped": "sem alterações"})
            continue
        try:
            raw_items = extract_items(json.loads(data.decode("utf-8-sig")))
        except Exception as e:  # noqa: BLE001
            reports.append({"file": path.name, "error": str(e)})
            continue
        owner_filter = CardList.owner_id.is_(None) if owner_id is None else CardList.owner_id == owner_id
        lst = (await session.execute(select(CardList).where(CardList.source_file == path.name, owner_filter))).scalars().first()
        merge = lst is not None
        if lst is None:
            meta = guess_list_meta(path.name)
            lst = await create_list(session, owner_id, meta["name"], meta["kind"], meta["icon"], meta["color"],
                                    source_file=path.name, source_hash=h)
        else:
            lst.source_hash = h
        rep = await import_items(session, lst, raw_items, merge=merge)
        rep.update({"file": path.name, "list_id": lst.id, "list": lst.name, "merge": merge, "count": len(raw_items)})
        session.add(ImportRun(owner_id=owner_id, file_name=path.name, file_hash=h, source="seed", list_id=lst.id, report=rep))
        reports.append(rep)
    await session.commit()
    return reports


async def link_owned_refs(session: AsyncSession) -> int:
    """'[tenho hoje: Bulbasaur IR 133/132]' -> aponta para a carta nas coleções do mesmo dono."""
    coll_items = (await session.execute(
        select(ListCard, CardList.owner_id).join(CardList, CardList.id == ListCard.list_id).where(CardList.kind == "collection")
    )).all()
    by_dex: dict[tuple[int | None, int], list[ListCard]] = {}
    for c, owner in coll_items:
        if c.pokedex_number:
            by_dex.setdefault((owner, c.pokedex_number), []).append(c)
    todo = (await session.execute(
        select(ListCard, CardList.owner_id).join(CardList, CardList.id == ListCard.list_id)
        .where(ListCard.owned_hint.is_not(None), ListCard.owned_ref_id.is_(None))
    )).all()
    linked = 0
    for it, owner in todo:
        pool = by_dex.get((owner, it.pokedex_number or -1), [])
        if not pool:
            continue
        name, number = parse_owned_hint(it.owned_hint or "")
        best = None
        if number:
            best = next((c for c in pool if c.number_lookup == number), None)
        if best is None:
            target = normalize_text(name)
            best = next((c for c in pool if normalize_text(c.display_name) == target), None)
        if best is None and len(pool) == 1:
            best = pool[0]
        if best:
            it.owned_ref_id = best.id
            linked += 1
    await session.commit()
    return linked
