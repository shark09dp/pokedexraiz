"""Catálogo japonês (TCGdex /ja) com nomes traduzidos para inglês via tabela de espécies da PokeAPI.

As coleções japonesas ficam no catálogo com id prefixado (``ja-M6a``, cartas ``ja-M6a-114``) para não
colidir com as inglesas, e só entram na identificação automática de cartas marcadas como japonesas.
"""

from __future__ import annotations

import csv
import io
import logging
import re
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import case, select
from sqlalchemy.dialects.postgresql import insert

from .db import SessionLocal
from .jobs import Job
from .models import CatalogCard, Set
from .parser import normalize_number
from .sources import get_client

log = logging.getLogger(__name__)

JA_PREFIX = "ja-"
SPECIES_CSV = "https://raw.githubusercontent.com/PokeAPI/pokeapi/master/data/v2/csv/pokemon_species_names.csv"
LANG_JA = {"1", "11"}  # ja-Hrkt (katakana) e ja
LANG_EN = "9"

REGIONS = {"アローラ": "Alolan", "ガラル": "Galarian", "ヒスイ": "Hisuian", "パルデア": "Paldean"}
OWNERS = {
    "ロケット団": "Team Rocket",
    "エリカ": "Erika",
    "ナツメ": "Sabrina",
    "カスミ": "Misty",
    "タケシ": "Brock",
    "マチス": "Lt. Surge",
    "カツラ": "Blaine",
    "キョウ": "Koga",
    "サカキ": "Giovanni",
    "シロナ": "Cynthia",
    "リーリエ": "Lillie",
    "ホップ": "Hop",
    "マリィ": "Marnie",
    "イーサン": "Ethan",
    "N": "N",
    "スティーブン": "Steven",
    "アセロラ": "Acerola",
    "ラクツ": "Lacey",
    "グズマ": "Guzma",
    "カキ": "Kiawe",
    "スイレン": "Lana",
    "マオ": "Mallow",
    "ハウ": "Hau",
    "カイ": "Arven",
    "ネモ": "Nemona",
    "ペパー": "Arven",
}

Species = list[tuple[str, int, str]]  # (nome japonês, dex, nome inglês), do mais longo ao mais curto


async def load_species() -> Species:
    text = await get_client().text(SPECIES_CSV)
    if not text:
        return []
    en: dict[int, str] = {}
    ja: dict[str, int] = {}
    for row in csv.DictReader(io.StringIO(text)):
        dex = int(row["pokemon_species_id"])
        if row["local_language_id"] == LANG_EN:
            en[dex] = row["name"]
        elif row["local_language_id"] in LANG_JA and row["name"]:
            ja[row["name"]] = dex
    out = [(name, dex, en[dex]) for name, dex in ja.items() if dex in en]
    out.sort(key=lambda t: len(t[0]), reverse=True)
    return out


def translate_name(name_ja: str, species: Species) -> tuple[str, list[int] | None]:
    """``ロケット団のダグトリオ`` -> ``Team Rocket's Dugtrio``; ``アローラ ニャース`` -> ``Alolan Meowth``."""
    n = (name_ja or "").strip()
    for ja, dex, en in species:
        idx = n.find(ja)
        if idx < 0:
            continue
        prefix, suffix = n[:idx], n[idx + len(ja) :]
        parts: list[str] = []
        if "の" in prefix:
            owner, prefix = prefix.split("の", 1)
            owner = owner.strip()
            parts.append(f"{OWNERS.get(owner, owner)}'s")
        if "メガ" in prefix:
            parts.append("Mega")
        for k, v in REGIONS.items():
            if k in prefix:
                parts.append(v)
        parts.append(en)
        tail = re.sub(r"[^\x20-\x7E]", " ", suffix)  # mantém ex, V, VMAX, GX, X, Y...
        tail = re.sub(r"\s+", " ", tail).strip()
        if tail:
            parts.append(tail)
        return " ".join(parts), [dex]
    return n, None


def _now() -> datetime:
    return datetime.now(UTC)


async def sync_japanese(job: Job | None = None) -> dict[str, int]:
    from .catalog import _chunks, gather_progress

    client = get_client()
    if job:
        job.set_step("Listando coleções japonesas (TCGdex)")
    listing = await client.tcgdex("ja", "sets") or []
    species = await load_species()
    if not species:
        log.warning("tabela de espécies indisponível: cartas japonesas ficarão sem nome em inglês")
    ids = [s["id"] for s in listing]
    if job:
        job.set_step("Baixando coleções japonesas", len(ids))
    details = [d for d in await gather_progress(ids, lambda i: client.tcgdex("ja", f"sets/{i}"), job) if d]

    set_rows: list[dict[str, Any]] = []
    card_rows: list[dict[str, Any]] = []
    for d in details:
        sid = JA_PREFIX + d["id"]
        cc = d.get("cardCount") or {}
        set_rows.append(
            {
                "id": sid,
                "code": None,
                "ptcg_id": None,
                "name_en": f"{d.get('name') or d['id']} · JP",
                "name_pt": None,
                "series_id": JA_PREFIX + ((d.get("serie") or {}).get("id") or ""),
                "series_name": (d.get("serie") or {}).get("name"),
                "release_date": d.get("releaseDate"),
                "printed_total": cc.get("official") or None,
                "total": cc.get("total") or None,
                "logo_url": d.get("logo"),
                "symbol_url": d.get("symbol"),
                "has_pt": False,
                "lang": "ja",
                "synced_at": _now(),
            }
        )
        for c in d.get("cards") or []:
            local = str(c.get("localId"))
            en, dex = translate_name(c.get("name") or "", species)
            card_rows.append(
                {
                    "id": JA_PREFIX + c["id"],
                    "set_id": sid,
                    "local_id": local,
                    "number_norm": normalize_number(local) or local,
                    "name_en": en,
                    "name_pt": None,
                    "name_local": c.get("name"),
                    "dex_ids": dex,
                    "image_base_en": c.get("image"),
                    "image_base_pt": None,
                }
            )

    if job:
        job.set_step("Gravando catálogo japonês", len(set_rows) + len(card_rows))
    async with SessionLocal() as session:
        for chunk in _chunks(set_rows, 500):
            stmt = insert(Set).values(chunk)
            stmt = stmt.on_conflict_do_update(index_elements=[Set.id], set_={k: stmt.excluded[k] for k in chunk[0] if k != "id"})
            await session.execute(stmt)
            if job:
                job.tick(len(chunk))
        for chunk in _chunks(card_rows, 2000):
            stmt = insert(CatalogCard).values(chunk)
            upd = {k: stmt.excluded[k] for k in chunk[0] if k != "id"}
            # cartas já detalhadas mantêm o dexId oficial do TCGdex
            upd["dex_ids"] = case((CatalogCard.detail_synced_at.is_not(None), CatalogCard.dex_ids), else_=stmt.excluded.dex_ids)
            stmt = stmt.on_conflict_do_update(index_elements=[CatalogCard.id], set_=upd)
            await session.execute(stmt)
            if job:
                job.tick(len(chunk))
        await session.commit()
    return {"sets": len(set_rows), "cards": len(card_rows)}


async def has_japanese_catalog() -> bool:
    async with SessionLocal() as s:
        return (await s.execute(select(Set.id).where(Set.lang == "ja").limit(1))).first() is not None
