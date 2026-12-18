"""Fluxos compostos executados como tarefas em segundo plano."""

from __future__ import annotations

import logging

from sqlalchemy import func, select

from .catalog import seed_aliases, sync_catalog
from .db import SessionLocal
from .importer import link_owned_refs, seed_from_dir
from .japanese import has_japanese_catalog, sync_japanese
from .jobs import Job, jobs
from .models import ImportRun, Set
from .resolver import download_custom_images, enrich_cards, resolve_items, validate_by_dex
from .species import MAX_DEX, configured_dexes, ensure, job_message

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


def start(kind: str, meta: dict | None = None) -> Job:
    table = {
        "bootstrap": ("Preparando o sistema", bootstrap),
        "sync": ("Sincronizando catálogo", full_sync),
        "seed": ("Reimportando pasta seed", reseed),
        "resolve": ("Identificando cartas importadas", resolve_pending),
        "retry": ("Tentando resolver pendências", retry_unresolved),
        "images": ("Baixando imagens", refresh_images),
        "prices": ("Atualizando preços online", refresh_prices),
        "sprites": ("Baixando sprites da Pokédex", sprites),
        "sprites_all": ("Baixando todos os sprites da Pokédex", sprites_all),
    }
    label, fn = table[kind]
    return jobs.start(kind, label, fn, meta)
