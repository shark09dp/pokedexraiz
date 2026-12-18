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

from sqlalchemy import func, select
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
POKEAPI_CSV = "https://raw.githubusercontent.com/PokeAPI/pokeapi/master/data/v2/csv/{name}.csv"
# tipos (identificador da PokeAPI -> nome em português)
TYPE_PT: dict[str, str] = {
    "normal": "Normal", "fire": "Fogo", "water": "Água", "grass": "Planta", "electric": "Elétrico", "ice": "Gelo",
    "fighting": "Lutador", "poison": "Venenoso", "ground": "Terrestre", "flying": "Voador", "psychic": "Psíquico",
    "bug": "Inseto", "rock": "Pedra", "ghost": "Fantasma", "dragon": "Dragão", "dark": "Sombrio", "steel": "Aço",
    "fairy": "Fada",
}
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


async def _csv(url: str) -> list[dict[str, str]]:
    text = await get_client().text(url)
    return list(csv.DictReader(io.StringIO(text))) if text else []


async def _load_species_data(session: AsyncSession) -> int:
    """Nome, geração, tipos, cadeia evolutiva, cor e lendário/mítico das 1025 espécies (CSVs da PokeAPI)."""
    names_csv, species_csv, types_csv, poke_types_csv, colors_csv = [
        await _csv(u) for u in (
            SPECIES_CSV,
            POKEAPI_CSV.format(name="pokemon_species"),
            POKEAPI_CSV.format(name="types"),
            POKEAPI_CSV.format(name="pokemon_types"),
            POKEAPI_CSV.format(name="pokemon_colors"),
        )
    ]
    names = {int(r["pokemon_species_id"]): r["name"][:60] for r in names_csv if r["local_language_id"] == LANG_EN and r["name"]}
    type_ids = {r["id"]: r["identifier"] for r in types_csv}
    colors = {r["id"]: r["identifier"] for r in colors_csv}
    types: dict[int, list[tuple[int, str]]] = {}
    for r in poke_types_csv:  # pokemon_id até 1025 = forma padrão da espécie
        pid = int(r["pokemon_id"])
        if pid <= MAX_DEX and type_ids.get(r["type_id"]) in TYPE_PT:
            types.setdefault(pid, []).append((int(r["slot"]), type_ids[r["type_id"]]))
    rows = []
    for r in species_csv:
        dex = int(r["id"])
        if dex > MAX_DEX or dex not in names:
            continue
        rows.append({
            "dex": dex,
            "name": names[dex],
            "generation": int(r["generation_id"]) if r["generation_id"] else None,
            "types": [t for _, t in sorted(types.get(dex, []))],
            "evolution_chain": int(r["evolution_chain_id"]) if r["evolution_chain_id"] else None,
            "evolves_from": int(r["evolves_from_species_id"]) if r["evolves_from_species_id"] else None,
            "color": colors.get(r["color_id"]),
            "legendary": r["is_legendary"] == "1",
            "mythical": r["is_mythical"] == "1",
        })
    if not rows:  # sem a tabela completa, ao menos os nomes
        rows = [{"dex": d, "name": n} for d, n in names.items() if d <= MAX_DEX]
    if rows:
        for i in range(0, len(rows), 500):
            stmt = insert(Species).values(rows[i : i + 500])
            await session.execute(stmt.on_conflict_do_update(
                index_elements=[Species.dex], set_={k: stmt.excluded[k] for k in rows[0] if k != "dex"},
            ))
        await session.commit()
    return len(rows)


async def ensure_species_data(job: Job | None = None) -> int:
    """Baixa os dados da Pokédex se faltar espécie ou se ainda não tiverem geração (antes da F15 só havia nomes)."""
    async with SessionLocal() as s:
        total, complete = (await s.execute(select(func.count(), func.count(Species.generation)))).one()
        if total >= MAX_DEX and complete >= MAX_DEX:
            return 0
        if job:
            job.set_step("Baixando dados da Pokédex")
        return await _load_species_data(s)


async def ensure(dexes: list[int], job: Job | None = None) -> dict[str, int]:
    """Garante nomes e sprites dos números pedidos; baixa só o que falta."""
    out = {"names": 0, "sprites": 0, "missing": 0}
    if dexes:
        out["names"] = await ensure_species_data(job)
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


class SpeciesMatcher:
    """Acha as espécies citadas no nome de uma carta ("Team Rocket's Mewtwo ex" -> 150), da mais longa para a mais
    curta e com fronteira de palavra (Mew não casa com Mewtwo)."""

    def __init__(self, names: dict[int, str]) -> None:
        by_name = {self.norm(n): d for d, n in names.items() if n}
        alts = sorted(by_name, key=len, reverse=True)
        self.by_name = by_name
        self.rx = re.compile(r"(?<![a-z0-9])(" + "|".join(re.escape(a) for a in alts) + r")(?![a-z0-9])") if alts else None

    @staticmethod
    def norm(text: str) -> str:
        t = text.lower().replace("’", "'").replace("‘", "'")
        return re.sub(r"\s+(?=[♀♂])", "", t)

    def find(self, card_name: str) -> list[int]:
        if not self.rx or not card_name:
            return []
        out: list[int] = []
        for m in self.rx.finditer(self.norm(card_name)):
            d = self.by_name[m.group(1)]
            if d not in out:
                out.append(d)
        return out


async def matcher() -> SpeciesMatcher:
    async with SessionLocal() as s:
        return SpeciesMatcher(dict((await s.execute(select(Species.dex, Species.name))).all()))
