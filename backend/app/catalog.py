"""Sincronização do catálogo local (coleções + cartas) a partir do TCGdex e PokemonTCG Data."""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Awaitable, Callable, Iterable
from datetime import UTC, datetime
from typing import Any, TypeVar

from rapidfuzz import fuzz
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from .db import SessionLocal
from .jobs import Job
from .models import CatalogCard, Set, SetAlias
from .parser import normalize_number, normalize_text
from .sources import get_client

log = logging.getLogger(__name__)
T = TypeVar("T")

# Apelidos usados nas listas do usuário que não batem (ou batem errado) com o código oficial.
SEED_ALIASES: dict[str, tuple[str, str]] = {
    # subsets Trainer Gallery / Galarian Gallery
    "sittg": ("swsh12tg", "Tempestade Prateada – Galeria"),
    "lortg": ("swsh11tg", "Origem Perdida – Galeria"),
    "artg": ("swsh10tg", "Estrelas Radiantes – Galeria (Astral Radiance TG)"),
    "brstg": ("swsh9tg", "Astros Brilhantes – Galeria"),
    "czgg": ("swsh12.5gg", "Realeza Absoluta – Galeria de Galar"),
    "crzgg": ("swsh12.5gg", "Crown Zenith Galarian Gallery"),
    # promos e códigos sem equivalente oficial
    "sspr": ("swshp", "Promos Espada e Escudo"),
    "sv1": ("sv01", "Escarlate e Violeta"),
    "svi": ("sv01", "Scarlet & Violet"),
    "tr": ("base5", "Team Rocket (WotC) — no TCGdex o código TR é EX Team Rocket Returns"),
    "trr": ("ex7", "EX Team Rocket Returns"),
    "tm": ("hgss4", "Triumphant"),
    "ex1": ("ecard1", "Expedition — código oficial é EX"),
    "gen": ("g1", "Generations"),
    "cel": ("cel25", "Celebrations"),
    "si": ("si1", "Southern Islands"),
    # clássicas (mapeamento explícito, evita colisões como g1 = Generations no PokemonTCG)
    "bs": ("base1", "Base Set"),
    "ju": ("base2", "Jungle"),
    "fo": ("base3", "Fossil"),
    "g1": ("gym1", "Gym Heroes"),
    "g2": ("gym2", "Gym Challenge"),
    "n4": ("neo4", "Neo Destiny"),
    "aq": ("ecard2", "Aquapolis"),
    "sk": ("ecard3", "Skyridge"),
    "ma": ("ex4", "EX Team Magma vs Team Aqua"),
    "la": ("dp6", "Legends Awakened"),
    "ul": ("hgss2", "Unleashed"),
    "mew": ("sv03.5", "151"),
    "30c": ("30th", "Celebração de 30 Anos"),
}

# número com prefixo TG/GG redireciona para o subset correspondente
SUBSET_REDIRECT: dict[str, dict[str, str]] = {
    "TG": {"swsh9": "swsh9tg", "swsh10": "swsh10tg", "swsh11": "swsh11tg", "swsh12": "swsh12tg"},
    "GG": {"swsh12.5": "swsh12.5gg"},
}

PTCG_MANUAL = {"30th": "me55", "30th-c": "me55c", "swsh10.5": "pgo", "sm7.5": "sm75", "sm3.5": "sm35"}


def _now() -> datetime:
    return datetime.now(UTC)


async def gather_progress(items: Iterable[T], fn: Callable[[T], Awaitable[Any]], job: Job | None) -> list[Any]:
    async def run(x: T) -> Any:
        try:
            return await fn(x)
        except Exception as e:  # noqa: BLE001
            log.warning("falha em %s: %s", x, e)
            return None
        finally:
            if job:
                job.tick()

    return await asyncio.gather(*(run(x) for x in items))


def _ptcg_candidates(tid: str) -> list[str]:
    base = re.sub(r"(?<=[a-z])0+(?=\d)", "", tid)
    out = [PTCG_MANUAL.get(tid, ""), tid, base, base.replace(".", "pt"), base.replace(".", "")]
    return [c for i, c in enumerate(out) if c and c not in out[:i]]


def match_ptcg_set(tset: dict[str, Any], ptcg_by_id: dict[str, dict[str, Any]]) -> dict[str, Any] | None:
    official = (tset.get("cardCount") or {}).get("official")
    name = normalize_text(tset.get("name"))
    for cand in _ptcg_candidates(tset["id"]):
        p = ptcg_by_id.get(cand)
        if not p:
            continue
        same_total = official and p.get("printedTotal") == official
        similar = fuzz.token_set_ratio(name, normalize_text(p.get("name"))) >= 70
        if same_total or similar:
            return p
    return None


async def sync_catalog(job: Job | None = None) -> dict[str, int]:
    client = get_client()
    if job:
        job.set_step("Listando coleções (TCGdex)")
    en_list = await client.tcgdex("en", "sets") or []
    pt_list = await client.tcgdex("pt", "sets") or []
    pt_ids = {s["id"] for s in pt_list}
    ids = [s["id"] for s in en_list]

    if job:
        job.set_step("Baixando coleções em inglês", len(ids))
    en_details = await gather_progress(ids, lambda i: client.tcgdex("en", f"sets/{i}"), job)
    en_details = [d for d in en_details if d and (d.get("serie") or {}).get("id") != "tcgp"]
    keep_ids = {d["id"] for d in en_details}

    pt_fetch = [i for i in ids if i in pt_ids and i in keep_ids]
    if job:
        job.set_step("Baixando coleções em português", len(pt_fetch))
    pt_details = await gather_progress(pt_fetch, lambda i: client.tcgdex("pt", f"sets/{i}"), job)
    pt_by_id = {d["id"]: d for d in pt_details if d}

    if job:
        job.set_step("Cruzando com PokemonTCG Data")
    try:
        ptcg_sets = await client.ptcg_sets()
    except Exception as e:  # noqa: BLE001
        log.warning("PokemonTCG Data indisponível: %s", e)
        ptcg_sets = []
    ptcg_by_id = {p["id"]: p for p in ptcg_sets}

    set_rows: list[dict[str, Any]] = []
    card_rows: dict[str, dict[str, Any]] = {}
    for d in en_details:
        pt = pt_by_id.get(d["id"])
        ptcg = match_ptcg_set(d, ptcg_by_id)
        code = (d.get("abbreviation") or {}).get("official") or d.get("tcgOnline") or (ptcg or {}).get("ptcgoCode")
        cc = d.get("cardCount") or {}
        set_rows.append(
            {
                "id": d["id"],
                "code": code.upper() if code else None,
                "ptcg_id": ptcg["id"] if ptcg else None,
                "name_en": d.get("name") or d["id"],
                "name_pt": pt.get("name") if pt else None,
                "series_id": (d.get("serie") or {}).get("id"),
                "series_name": ((pt or {}).get("serie") or d.get("serie") or {}).get("name"),
                "release_date": d.get("releaseDate"),
                "printed_total": cc.get("official") or None,
                "total": cc.get("total") or None,
                "logo_url": (pt or {}).get("logo") or d.get("logo"),
                "symbol_url": d.get("symbol"),
                "has_pt": pt is not None,
                "synced_at": _now(),
            }
        )
        for c in d.get("cards") or []:
            card_rows[c["id"]] = {
                "id": c["id"],
                "set_id": d["id"],
                "local_id": str(c.get("localId")),
                "number_norm": normalize_number(str(c.get("localId"))) or str(c.get("localId")),
                "name_en": c.get("name") or "",
                "name_pt": None,
                "image_base_en": c.get("image"),
                "image_base_pt": None,
            }
        for c in (pt or {}).get("cards") or []:
            row = card_rows.get(c["id"])
            if row is None:
                row = card_rows[c["id"]] = {
                    "id": c["id"],
                    "set_id": d["id"],
                    "local_id": str(c.get("localId")),
                    "number_norm": normalize_number(str(c.get("localId"))) or str(c.get("localId")),
                    "name_en": c.get("name") or "",
                    "name_pt": None,
                    "image_base_en": None,
                    "image_base_pt": None,
                }
            row["name_pt"] = c.get("name")
            row["image_base_pt"] = c.get("image")

    if job:
        job.set_step("Gravando catálogo", len(set_rows) + len(card_rows))
    async with SessionLocal() as session:
        for chunk in _chunks(set_rows, 500):
            stmt = insert(Set).values(chunk)
            stmt = stmt.on_conflict_do_update(
                index_elements=[Set.id],
                set_={k: stmt.excluded[k] for k in chunk[0] if k != "id"},
            )
            await session.execute(stmt)
            if job:
                job.tick(len(chunk))
        rows = list(card_rows.values())
        for chunk in _chunks(rows, 2000):
            stmt = insert(CatalogCard).values(chunk)
            stmt = stmt.on_conflict_do_update(
                index_elements=[CatalogCard.id],
                set_={k: stmt.excluded[k] for k in chunk[0] if k != "id"},
            )
            await session.execute(stmt)
            if job:
                job.tick(len(chunk))
        await session.commit()
        await seed_aliases(session)
    return {"sets": len(set_rows), "cards": len(card_rows)}


async def seed_aliases(session) -> None:
    existing = set((await session.execute(select(Set.id))).scalars())
    rows = [
        {"alias": a, "set_id": sid, "source": "seed", "note": note}
        for a, (sid, note) in SEED_ALIASES.items()
        if sid in existing
    ]
    missing = [a for a, (sid, _) in SEED_ALIASES.items() if sid not in existing]
    if missing:
        log.warning("apelidos sem coleção correspondente no catálogo: %s", missing)
    if rows:
        await session.execute(insert(SetAlias).values(rows).on_conflict_do_nothing(index_elements=[SetAlias.alias]))
        await session.commit()


def _chunks(rows: list[T], size: int) -> Iterable[list[T]]:
    for i in range(0, len(rows), size):
        yield rows[i : i + size]


async def fetch_card_detail(card: CatalogCard, has_pt: bool) -> dict[str, Any]:
    """Busca detalhes (dexId, raridade, preços, nome PT) de uma carta no TCGdex."""
    client = get_client()
    if card.id.startswith("ja-"):
        ja = await client.tcgdex("ja", f"cards/{card.id[3:]}")
        out_ja: dict[str, Any] = {"detail_synced_at": _now()}
        if ja:
            out_ja["dex_ids"] = ja.get("dexId") or card.dex_ids
            out_ja["rarity"] = ja.get("rarity") or card.rarity
            if ja.get("image"):
                out_ja["image_base_en"] = ja["image"]
        return out_ja
    en, pt = await asyncio.gather(
        client.tcgdex("en", f"cards/{card.id}"),
        client.tcgdex("pt", f"cards/{card.id}") if has_pt else asyncio.sleep(0, None),
    )
    out: dict[str, Any] = {"detail_synced_at": _now()}
    if en:
        out["dex_ids"] = en.get("dexId") or card.dex_ids
        out["rarity"] = en.get("rarity") or card.rarity
        out["pricing"] = en.get("pricing") or card.pricing
        if en.get("image"):
            out["image_base_en"] = en["image"]
        if en.get("name"):
            out["name_en"] = en["name"]
    if pt:
        if pt.get("name"):
            out["name_pt"] = pt["name"]
        if pt.get("image"):
            out["image_base_pt"] = pt["image"]
        if not out.get("dex_ids") and pt.get("dexId"):
            out["dex_ids"] = pt["dexId"]
    return out


LIMITLESS_BASE = "https://limitlesstcg.nyc3.cdn.digitaloceanspaces.com"


def limitless_url(set_row: Set | None, local_id: str, size: str = "") -> str | None:
    """Imagem da carta no Limitless TCG (fallback para promos e cartas japonesas sem imagem no TCGdex).

    ``size``: "" (original, alta resolução), "_LG" ou "_SM" (miniatura).
    """
    if not set_row or not local_id:
        return None
    if set_row.lang == "ja":
        code = set_row.id[3:]
        num = str(int(local_id)) if local_id.isdigit() else local_id
        return f"{LIMITLESS_BASE}/tpc/{code}/{code}_{num}_R_JP{size}.png"
    if not set_row.code:
        return None
    num = local_id.zfill(3) if local_id.isdigit() else local_id
    return f"{LIMITLESS_BASE}/tpci/{set_row.code}/{set_row.code}_{num}_R_EN{size}.png"


def display_code(set_row: Set | None) -> str | None:
    if not set_row:
        return None
    return set_row.code or (set_row.id[3:] if set_row.lang == "ja" else None)


def thumb_url(card: CatalogCard, set_row: Set | None) -> str | None:
    remote = card.image_base_pt or card.image_base_en
    if remote:
        return f"{remote}/low.webp"
    return limitless_url(set_row, card.local_id, "_SM")


async def ptcg_image_url(set_row: Set | None, number_norm: str) -> str | None:
    if not set_row or not set_row.ptcg_id:
        return None
    cards = await get_client().ptcg_cards(set_row.ptcg_id)
    for c in cards:
        if normalize_number(str(c.get("number"))) == number_norm:
            return (c.get("images") or {}).get("large")
    return None
