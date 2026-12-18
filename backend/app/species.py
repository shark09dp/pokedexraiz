"""Pokédex nacional: nomes das espécies, gerações, faixas de espaços vazios e sprites em pixel art.

Os sprites (PokeAPI/sprites, 96x96) ficam em IMAGES_DIR/sprites/<dex>.png: baixados sob demanda, fora do git e do
backup (dá para baixar de novo). Os nomes vêm do mesmo CSV que o catálogo japonês usa.
"""

from __future__ import annotations

import csv
import io
import logging
import re
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from .catalog import gather_progress
from .db import SessionLocal
from .images import images_dir
from .japanese import LANG_EN, SPECIES_CSV
from .jobs import Job
from .models import CardList, Species
from .sources import get_client

log = logging.getLogger(__name__)

MAX_DEX = 1025
SPRITE_URL = "https://raw.githubusercontent.com/PokeAPI/sprites/master/sprites/pokemon/{dex}.png"
# (geração, região, primeiro, último)
GENERATIONS: list[tuple[int, str, int, int]] = [
    (1, "Kanto", 1, 151),
    (2, "Johto", 152, 251),
    (3, "Hoenn", 252, 386),
    (4, "Sinnoh", 387, 493),
    (5, "Unova", 494, 649),
    (6, "Kalos", 650, 721),
    (7, "Alola", 722, 809),
    (8, "Galar", 810, 905),
    (9, "Paldea", 906, 1025),
]


def generation_of(dex: int) -> tuple[int, str]:
    for gen, region, first, last in GENERATIONS:
        if first <= dex <= last:
            return gen, region
    return 0, ""


def generation_dexes(gens: list[int]) -> list[int]:
    return [d for gen, _, first, last in GENERATIONS if gen in gens for d in range(first, last + 1)]


def parse_slots(text: str | None) -> list[int]:
    """``"1-151, 25"`` -> números ordenados, sem repetição. ValueError com a mensagem para a tela."""
    out: set[int] = set()
    for part in re.split(r"[,;\s]+", (text or "").strip()):
        if not part:
            continue
        m = re.fullmatch(r"(\d{1,4})(?:-(\d{1,4}))?", part)
        if not m:
            raise ValueError(f"Faixa inválida: “{part}”. Use números e intervalos, como 1-151, 25.")
        a = int(m.group(1))
        b = int(m.group(2) or a)
        if a > b:
            a, b = b, a
        if a < 1 or b > MAX_DEX:
            raise ValueError(f"Os números da Pokédex vão de 1 a {MAX_DEX}.")
        out.update(range(a, b + 1))
    return sorted(out)


def format_slots(dexes: list[int]) -> str:
    """Forma canônica: ``[1, 2, 3, 25]`` -> ``"1-3, 25"``."""
    parts: list[str] = []
    i = 0
    while i < len(dexes):
        j = i
        while j + 1 < len(dexes) and dexes[j + 1] == dexes[j] + 1:
            j += 1
        parts.append(str(dexes[i]) if i == j else f"{dexes[i]}-{dexes[j]}")
        i = j + 1
    return ", ".join(parts)


def sprite_path(dex: int) -> Path:
    return images_dir() / "sprites" / f"{dex}.png"


def sprite_url(dex: int) -> str | None:
    return f"/media/sprites/{dex}.png" if sprite_path(dex).exists() else None


async def _load_names(session: AsyncSession) -> int:
    text = await get_client().text(SPECIES_CSV)
    if not text:
        return 0
    rows = [
        {"dex": int(r["pokemon_species_id"]), "name": r["name"][:60]}
        for r in csv.DictReader(io.StringIO(text))
        if r["local_language_id"] == LANG_EN and r["name"] and int(r["pokemon_species_id"]) <= MAX_DEX
    ]
    if rows:
        stmt = insert(Species).values(rows)
        await session.execute(stmt.on_conflict_do_update(index_elements=[Species.dex], set_={"name": stmt.excluded.name}))
        await session.commit()
    return len(rows)


async def ensure(dexes: list[int], job: Job | None = None) -> dict[str, int]:
    """Garante nomes e sprites dos números pedidos; baixa só o que falta."""
    out = {"names": 0, "sprites": 0, "missing": 0}
    async with SessionLocal() as s:
        known = set((await s.execute(select(Species.dex).where(Species.dex.in_(dexes)))).scalars()) if dexes else set()
        if len(known) < len(set(dexes)):
            if job:
                job.set_step("Baixando nomes da Pokédex")
            out["names"] = await _load_names(s)
    todo = [d for d in dexes if not sprite_path(d).exists()]
    if job:
        job.set_step("Baixando sprites da Pokédex", len(todo))
    if todo:
        sprite_path(1).parent.mkdir(parents=True, exist_ok=True)

    async def fetch(dex: int) -> bool:
        got = await get_client().download(SPRITE_URL.format(dex=dex), min_bytes=100)
        if not got:
            return False
        target = sprite_path(dex)
        tmp = target.with_suffix(".tmp")
        tmp.write_bytes(got[0])
        tmp.replace(target)
        return True

    results = await gather_progress(todo, fetch, job)
    out["sprites"] = sum(1 for r in results if r)
    out["missing"] = len(todo) - out["sprites"]
    return out


async def configured_dexes() -> list[int]:
    """União das faixas de espaços vazios de todas as coleções (sprites são compartilhados)."""
    async with SessionLocal() as s:
        texts = (await s.execute(select(CardList.dex_slots).where(CardList.dex_slots.is_not(None)))).scalars()
        dexes: set[int] = set()
        for t in texts:
            try:
                dexes.update(parse_slots(t))
            except ValueError:
                continue
    return sorted(dexes)


def job_message(res: dict[str, int]) -> str:
    msg = f"{res['sprites']} sprites novos"
    if res["missing"]:
        msg += f"; {res['missing']} indisponíveis na fonte"
    return msg
