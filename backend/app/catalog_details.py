"""Completa o catálogo inteiro com o número da Pokédex e a raridade, sem buscar carta por carta.

Até aqui esses dados só vinham do detalhe do TCGdex, buscado apenas para as cartas das listas. Agora:
1. coleções em inglês com par no PokemonTCG Data: um arquivo por coleção traz `nationalPokedexNumbers` e `rarity`;
2. o resto (coleções sem par e japonesas sem número): a espécie sai do nome da carta (`species.SpeciesMatcher`).
Só preenche o que está vazio: o detalhe do TCGdex, quando existir, continua valendo.
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select, update

from .catalog import gather_progress
from .config import settings
from .db import SessionLocal
from .jobs import Job
from .models import CatalogCard, Set
from .parser import normalize_number
from .sources import get_client
from .species import ensure_species_data, matcher

log = logging.getLogger(__name__)


async def _ptcg_set(ptcg_id: str) -> list[tuple[str, list[int], str | None]]:
    """(número normalizado, números da Pokédex, raridade) de cada carta; sem guardar o JSON inteiro em memória."""
    data = await get_client().get_json(f"{settings.ptcg_raw_base}/cards/en/{ptcg_id}.json") or []
    return [
        (normalize_number(str(c.get("number"))) or str(c.get("number")), list(c.get("nationalPokedexNumbers") or []), c.get("rarity"))
        for c in data
    ]


async def fill_catalog_details(job: Job | None = None) -> dict[str, int]:
    await ensure_species_data(job)
    async with SessionLocal() as s:
        sets = list((await s.execute(select(Set.id, Set.ptcg_id).where(Set.ptcg_id.is_not(None)))).all())
    if job:
        job.set_step("Lendo PokemonTCG Data", len(sets))
    per_set = await gather_progress([p for _, p in sets], _ptcg_set, job)

    async with SessionLocal() as s:
        cards = (await s.execute(select(CatalogCard.id, CatalogCard.set_id, CatalogCard.number_norm, CatalogCard.name_en,
                                        CatalogCard.dex_ids, CatalogCard.rarity))).all()
    by_key = {(c.set_id, c.number_norm): c for c in cards}
    changes: dict[str, dict[str, Any]] = {}

    def change(card_id: str, **values: Any) -> None:
        changes.setdefault(card_id, {"id": card_id}).update(values)

    for (set_id, _), rows in zip(sets, per_set):
        for number, dex, rarity in rows or []:
            c = by_key.get((set_id, number))
            if c is None:
                continue
            if dex and not c.dex_ids:
                change(c.id, dex_ids=dex)
            if rarity and not c.rarity:
                change(c.id, rarity=rarity)

    if job:
        job.set_step("Reconhecendo o Pokémon pelo nome da carta")
    m = await matcher()
    for c in cards:
        if c.dex_ids or "dex_ids" in changes.get(c.id, {}):
            continue
        dex = m.find(c.name_en)
        if dex:
            change(c.id, dex_ids=dex)

    rows = list(changes.values())
    if job:
        job.set_step("Gravando catálogo", len(rows))
    async with SessionLocal() as s:
        for i in range(0, len(rows), 1000):
            chunk = rows[i : i + 1000]
            for keys in {tuple(sorted(r)) for r in chunk}:  # o UPDATE em lote exige as mesmas colunas
                same = [r for r in chunk if tuple(sorted(r)) == keys]
                await s.execute(update(CatalogCard), same)
            if job:
                job.tick(len(chunk))
        await s.commit()
    out = {
        "dex": sum(1 for r in rows if "dex_ids" in r),
        "rarity": sum(1 for r in rows if "rarity" in r),
    }
    if job:
        job.message = f"{out['dex']} cartas ganharam o nº da Pokédex e {out['rarity']} a raridade"
    return out
