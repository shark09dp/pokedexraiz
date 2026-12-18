"""Fluxos compostos executados como tarefas em segundo plano."""

from __future__ import annotations

import logging

from sqlalchemy import func, select, update

from .catalog import fetch_card_detail, gather_progress, seed_aliases, sync_catalog
from .catalog_details import fill_catalog_details
from .db import SessionLocal
from .importer import link_owned_refs, seed_from_dir
from .japanese import has_japanese_catalog, sync_japanese
from .jobs import Job, jobs
from .models import CatalogCard, ImportRun, Set, Species, User
from .resolver import download_custom_images, enrich_cards, resolve_items, validate_by_dex
from .species import MAX_DEX, configured_dexes, ensure, ensure_species_data, job_message

log = logging.getLogger(__name__)


async def _resolve_and_enrich(job: Job, statuses: tuple[str, ...] = ("pending",)) -> None:
    await resolve_items(job, statuses)
    async with SessionLocal() as s:
        job.set_step("Ligando 'tenho hoje' à coleção")
        await link_owned_refs(s)
    res = await enrich_cards(job)
    await download_custom_images(job)
    job.message = f"{res['images']} imagens novas; {res['missing_images']} sem imagem nas fontes"
    await validate_by_dex(job)


async def bootstrap(job: Job) -> None:
    async with SessionLocal() as s:
        n_sets = (await s.execute(select(func.count()).select_from(Set))).scalar_one()
        n_runs = (await s.execute(select(func.count()).select_from(ImportRun))).scalar_one()
    if n_sets == 0:
        try:
            await sync_catalog(job)
        except Exception as e:  # noqa: BLE001
            log.warning("sincronização inicial falhou (offline?): %s", e)
            job.message = f"Catálogo indisponível ({type(e).__name__}: {e}). As listas foram importadas e serão resolvidas na próxima sincronização."
    else:
        async with SessionLocal() as s:
            await seed_aliases(s)
    if n_runs == 0:
        job.set_step("Importando listas da pasta seed")
        async with SessionLocal() as s:
            await seed_from_dir(s)
    async with SessionLocal() as s:
        n_sets = (await s.execute(select(func.count()).select_from(Set))).scalar_one()
    retry: tuple[str, ...] = ("pending",)
    if n_sets and not await has_japanese_catalog():
        # primeira vez com o catálogo japonês: tenta de novo as cartas que não tinham sido identificadas
        try:
            await sync_japanese(job)
            retry = ("pending", "not_found", "ambiguous")
        except Exception as e:  # noqa: BLE001
            log.warning("catálogo japonês indisponível: %s", e)
    if n_sets:
        await _resolve_and_enrich(job, retry)
    else:
        async with SessionLocal() as s:
            await link_owned_refs(s)


async def full_sync(job: Job) -> None:
    await sync_catalog(job)
    try:
        await sync_japanese(job)
    except Exception as e:  # noqa: BLE001
        log.warning("catálogo japonês indisponível: %s", e)
    await _resolve_and_enrich(job, ("pending", "not_found", "ambiguous"))
    try:
        await fill_catalog_details(job)  # coleções novas já entram com nº da Pokédex e raridade
    except Exception as e:  # noqa: BLE001
        log.warning("dados extras do catálogo indisponíveis: %s", e)


async def catalog_details(job: Job) -> None:
    await fill_catalog_details(job)


async def reseed(job: Job) -> None:
    job.set_step("Reimportando a pasta seed")
    async with SessionLocal() as s:
        reports = await seed_from_dir(s)
    job.message = "; ".join(
        f"{r.get('file')}: " + (r.get("skipped") or r.get("error") or f"+{r.get('added', 0)}") for r in reports
    )
    await _resolve_and_enrich(job)


async def resolve_pending(job: Job) -> None:
    await _resolve_and_enrich(job)


async def retry_unresolved(job: Job) -> None:
    await _resolve_and_enrich(job, ("pending", "not_found", "ambiguous"))


async def refresh_images(job: Job) -> None:
    res = await enrich_cards(job)
    await download_custom_images(job)
    job.message = f"{res['images']} imagens novas; {res['missing_images']} sem imagem nas fontes"


async def refresh_prices(job: Job) -> None:
    res = await enrich_cards(job, force_details=True)
    job.message = f"preços atualizados de {res['details']} cartas"


async def sprites(job: Job) -> None:
    """Nomes e sprites dos números usados como espaços vazios nas coleções."""
    job.message = job_message(await ensure(await configured_dexes(), job))


async def sprites_all(job: Job) -> None:
    job.message = job_message(await ensure(list(range(1, MAX_DEX + 1)), job))


async def taste(job: Job) -> None:
    """Depois de salvar o gosto: dados da Pokédex, catálogo completo, sprites e detalhes (raridade e preço) das cartas
    das famílias dos favoritos, sem baixar as imagens grandes."""
    await ensure_species_data(job)
    async with SessionLocal() as s:
        if (await s.execute(select(func.count(CatalogCard.rarity)))).scalar_one() < 5000:
            await fill_catalog_details(job)
        favs = {d for (f,) in (await s.execute(select(User.favorites))).all() for d in (f or [])}
        chains = set((await s.execute(select(Species.evolution_chain).where(Species.dex.in_(favs)))).scalars()) - {None}
        family = set((await s.execute(select(Species.dex).where(Species.evolution_chain.in_(chains)))).scalars()) | favs
        cards = list((await s.execute(
            select(CatalogCard).where(CatalogCard.dex_ids.overlap(sorted(family)), CatalogCard.detail_synced_at.is_(None)).limit(600)
        )).scalars()) if family else []
        has_pt = {i for (i,) in (await s.execute(select(Set.id).where(Set.has_pt))).all()}
    await ensure(list(range(1, MAX_DEX + 1)), job)
    job.set_step("Buscando raridade e preço das cartas dos favoritos", len(cards))
    details = await gather_progress(cards, lambda c: fetch_card_detail(c, c.set_id in has_pt), job)
    async with SessionLocal() as s:
        for c, d in zip(cards, details):
            if d:
                await s.execute(update(CatalogCard).where(CatalogCard.id == c.id).values(**d))
        await s.commit()
    job.message = f"{len(cards)} cartas dos favoritos atualizadas"


def start(kind: str, meta: dict | None = None) -> Job:
    table = {
        "bootstrap": ("Preparando o sistema", bootstrap),
        "sync": ("Sincronizando catálogo", full_sync),
        "seed": ("Reimportando pasta seed", reseed),
        "resolve": ("Identificando cartas importadas", resolve_pending),
        "retry": ("Tentando resolver pendências", retry_unresolved),
        "images": ("Baixando imagens", refresh_images),
        "prices": ("Atualizando preços online", refresh_prices),
        "catalog_details": ("Completando dados do catálogo", catalog_details),
        "sprites": ("Baixando sprites da Pokédex", sprites),
        "sprites_all": ("Baixando todos os sprites da Pokédex", sprites_all),
        "taste": ("Preparando suas sugestões", taste),
    }
    label, fn = table[kind]
    return jobs.start(kind, label, fn, meta)
