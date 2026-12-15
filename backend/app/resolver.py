"""Resolução: item da lista -> carta do catálogo -> imagem em cache."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any

from rapidfuzz import fuzz, process
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from .catalog import SUBSET_REDIRECT, display_code, fetch_card_detail, gather_progress, limitless_url, ptcg_image_url
from .db import SessionLocal
from .images import image_path, store_image
from .jobs import Job
from .models import CatalogCard, Image, ListCard, Set, SetAlias
from .parser import normalize_text
from .sources import get_client

log = logging.getLogger(__name__)

MECHANIC_WORDS = {"ex", "v", "vmax", "vstar", "gx", "break", "lv", "x", "prime", "legend", "star", "delta"}


@dataclass
class LiteCard:
    id: str
    set_id: str
    local_id: str
    number_norm: str
    name_en: str
    name_pt: str | None
    dex_ids: list[int] | None
    image_base: str | None
    norm_names: tuple[str, ...] = field(default=())
    lang: str = "en"


@dataclass
class ResolveContext:
    alias_map: dict[str, str]
    code_map: dict[str, list[str]]
    sets: dict[str, Set]
    cards: list[LiteCard]
    by_set: dict[str, list[LiteCard]]
    by_number: dict[str, list[LiteCard]]
    name_index: list[str]
    jp_code_map: dict[str, str] = field(default_factory=dict)

    @classmethod
    async def load(cls, session: AsyncSession, with_cards: bool = True) -> ResolveContext:
        sets = {s.id: s for s in (await session.execute(select(Set))).scalars()}
        alias_map = {a.alias.lower(): a.set_id for a in (await session.execute(select(SetAlias))).scalars()}
        code_map: dict[str, list[str]] = {}
        jp_code_map = {s.id[3:].upper(): s.id for s in sets.values() if s.lang == "ja"}
        for s in sets.values():
            if s.code:
                code_map.setdefault(s.code.upper(), []).append(s.id)
        for ids in code_map.values():
            # prefere a coleção principal (sem sufixo tg/gg/c) e o id mais curto
            ids.sort(key=lambda i: (i.endswith(("tg", "gg")) or i.endswith("-c"), len(i), i))
        cards: list[LiteCard] = []
        if with_cards:
            rows = await session.execute(
                select(
                    CatalogCard.id,
                    CatalogCard.set_id,
                    CatalogCard.local_id,
                    CatalogCard.number_norm,
                    CatalogCard.name_en,
                    CatalogCard.name_pt,
                    CatalogCard.dex_ids,
                    CatalogCard.image_base_pt,
                    CatalogCard.image_base_en,
                )
            )
            for r in rows:
                names = tuple(n for n in {normalize_text(r.name_en), normalize_text(r.name_pt)} if n)
                cards.append(
                    LiteCard(r.id, r.set_id, r.local_id, r.number_norm, r.name_en, r.name_pt, r.dex_ids,
                             r.image_base_pt or r.image_base_en, names, "ja" if r.id.startswith("ja-") else "en")
                )
        by_set: dict[str, list[LiteCard]] = {}
        by_number: dict[str, list[LiteCard]] = {}
        for c in cards:
            by_set.setdefault(c.set_id, []).append(c)
            by_number.setdefault(c.number_norm, []).append(c)
        name_index = [c.norm_names[0] if c.norm_names else "" for c in cards]
        return cls(alias_map, code_map, sets, cards, by_set, by_number, name_index, jp_code_map)

    def resolve_set(
        self,
        alias: str | None,
        number_lookup: str | None,
        printed_total: str | None = None,
        tags: list[str] | None = None,
    ) -> str | None:
        if not alias:
            return None
        a = alias.lower().strip()
        sid = self.alias_map.get(a)
        if not sid:
            ids = self.code_map.get(a.upper())
            if ids:
                sid = ids[0]
                # mesmo código para mais de uma coleção (ex.: HIF = Hidden Fates e Shiny Vault): desempata pelo total
                total = _printed_total_int(printed_total)
                if total and len(ids) > 1:
                    same = [i for i in ids if self.sets[i].printed_total == total]
                    if same:
                        sid = same[0]
        if not sid and a in self.sets:
            sid = a
        if sid:
            for prefix, mapping in SUBSET_REDIRECT.items():
                by_number = bool(number_lookup and number_lookup.startswith(prefix))
                by_tag = bool(tags and prefix in tags)
                if (by_number or by_tag) and sid in mapping:
                    sid = mapping[sid]
        return sid

    def resolve_jp_set(self, *texts: str | None) -> str | None:
        """Acha a coleção japonesa por um código citado no apelido/nome (ex.: "M6a", "mega-dream-ex-m2a-ja")."""
        for t in texts:
            for tok in re.split(r"[^a-z0-9]+", (t or "").lower()):
                if tok and any(ch.isdigit() for ch in tok) and tok.upper() in self.jp_code_map:
                    return self.jp_code_map[tok.upper()]
        return None

    def set_label(self, set_id: str | None) -> str | None:
        s = self.sets.get(set_id or "")
        return (s.name_pt or s.name_en) if s else None


def name_score(pokemon_name: str | None, card: LiteCard) -> float:
    target = normalize_text(pokemon_name)
    if not target or not card.norm_names:
        return 0.0
    best = 0.0
    for n in card.norm_names:
        best = max(best, fuzz.token_sort_ratio(target, n) / 100, fuzz.ratio(target, n) / 100)
    # recompensa quando o Pokémon base (sem ex/V/GX) está contido no nome
    base = " ".join(w for w in target.split() if w not in MECHANIC_WORDS)
    if base and any(f" {base} " in f" {n} " for n in card.norm_names):
        best = max(best, 0.85)
    return best


def candidate_dict(ctx: ResolveContext, c: LiteCard, score: float) -> dict[str, Any]:
    s = ctx.sets.get(c.set_id)
    return {
        "card_id": c.id,
        "name": c.name_pt or c.name_en,
        "name_en": c.name_en,
        "set_id": c.set_id,
        "set_name": ctx.set_label(c.set_id),
        "set_code": display_code(s),
        "local_id": c.local_id,
        "number_norm": c.number_norm,
        "printed_total": s.printed_total if s else None,
        "score": round(score, 3),
        "image": f"{c.image_base}/low.webp" if c.image_base else limitless_url(s, c.local_id, "_SM"),
        "lang": c.lang,
    }


JP_MARK = re.compile(r"japon|japanese|\bjp\b|-ja$|\bja\b")


def is_japanese(item: ListCard) -> bool:
    text = " ".join([item.display_name or "", item.set_alias or "", item.set_name_raw or "", *(item.variant_tags or [])]).lower()
    return bool(JP_MARK.search(text))


def _printed_total_int(v: str | None) -> int | None:
    if not v:
        return None
    digits = "".join(ch for ch in v if ch.isdigit())
    return int(digits) if digits and not any(ch.isalpha() for ch in v) else None


def resolve_item(ctx: ResolveContext, item: ListCard) -> dict[str, Any]:
    """Decide carta do catálogo para o item. Retorna os campos a atualizar."""
    lookups = [n for n in [item.number_lookup, *(item.number_alternatives or [])] if n]
    japanese = is_japanese(item)
    sid = ctx.resolve_set(item.set_alias, item.number_lookup, item.printed_total, item.variant_tags)
    if japanese:
        sid = ctx.resolve_jp_set(item.set_alias, item.set_name_raw) or (sid if sid and sid.startswith("ja-") else None)
    want_lang = "ja" if japanese else "en"
    result: dict[str, Any] = {"set_id": sid}
    scored: list[tuple[float, LiteCard]] = []

    def dex_ok(c: LiteCard) -> bool:
        return bool(item.pokedex_number and c.dex_ids and item.pokedex_number in c.dex_ids)

    def dex_conflict(c: LiteCard) -> bool:
        return bool(item.pokedex_number and c.dex_ids and item.pokedex_number not in c.dex_ids)

    if sid and sid in ctx.by_set:
        pool = ctx.by_set[sid]
        matches = [c for c in pool if c.number_norm in lookups]
        for c in matches:
            s = name_score(item.pokemon_name, c)
            if dex_ok(c):
                s = max(s, 0.9)
            elif dex_conflict(c):
                s *= 0.5
            scored.append((s, c))
        scored.sort(key=lambda t: t[0], reverse=True)
        if scored and scored[0][0] >= 0.6 and (len(scored) == 1 or scored[0][0] - scored[1][0] > 0.05):
            best_s, best = scored[0]
            ambiguous_alt = len(lookups) > 1
            if not ambiguous_alt:
                return {
                    **result,
                    "card_cache_id": best.id,
                    "resolution_status": "resolved",
                    "confidence": round(0.6 + 0.4 * best_s, 3),
                    "candidates": [candidate_dict(ctx, c, s) for s, c in scored[:5]],
                }
        # sem número ou nome não bate: candidatos por nome dentro da coleção
        if item.pokemon_name:
            taken = {x.id for _, x in scored}
            for c in pool:
                if c.id in taken:
                    continue
                s = name_score(item.pokemon_name, c)
                if s >= 0.75:
                    scored.append((s * 0.9, c))
        scored.sort(key=lambda t: t[0], reverse=True)
        if not item.number_lookup and len([1 for s, _ in scored if s >= 0.8]) == 1:
            best_s, best = scored[0]
            return {
                **result,
                "card_cache_id": best.id,
                "resolution_status": "resolved",
                "confidence": round(0.5 + 0.3 * best_s, 3),
                "candidates": [candidate_dict(ctx, c, s) for s, c in scored[:5]],
            }

    # busca global: mesmo número em qualquer coleção + nome parecido
    seen = {c.id for _, c in scored}
    want_total = _printed_total_int(item.printed_total)
    global_hits: list[tuple[float, LiteCard]] = []
    for n in lookups:
        for c in ctx.by_number.get(n, []):
            if c.id in seen or c.lang != want_lang:
                continue
            s = name_score(item.pokemon_name, c)
            if s < 0.6:
                continue
            st = ctx.sets.get(c.set_id)
            if want_total and st and st.printed_total == want_total:
                s += 0.1
            global_hits.append((s, c))
            seen.add(c.id)
    global_hits.sort(key=lambda t: t[0], reverse=True)
    if not sid and global_hits:
        top = [h for h in global_hits if h[0] >= 0.95]
        if len(top) == 1:
            s, c = top[0]
            return {
                **result,
                "set_id": c.set_id,
                "card_cache_id": c.id,
                "resolution_status": "resolved",
                "confidence": 0.75,
                "candidates": [candidate_dict(ctx, c2, s2) for s2, c2 in global_hits[:5]],
            }
    scored.extend(global_hits)

    if len(scored) < 3 and item.pokemon_name and ctx.name_index:
        target = normalize_text(item.pokemon_name)
        for _, score, idx in process.extract(target, ctx.name_index, scorer=fuzz.ratio, limit=30, score_cutoff=80):
            c = ctx.cards[idx]
            if c.id not in seen and c.lang == want_lang:
                scored.append((score / 100 * 0.7, c))
                seen.add(c.id)

    scored.sort(key=lambda t: t[0], reverse=True)
    cands = [candidate_dict(ctx, c, s) for s, c in scored[:8]]
    return {
        **result,
        "card_cache_id": None,
        "resolution_status": "ambiguous" if cands else "not_found",
        "confidence": round(scored[0][0], 3) if scored else None,
        "candidates": cands,
    }


async def resolve_items(job: Job | None, statuses: tuple[str, ...] = ("pending",), item_ids: list[int] | None = None) -> int:
    async with SessionLocal() as session:
        ctx = await ResolveContext.load(session)
        q = select(ListCard)
        if item_ids:
            q = q.where(ListCard.id.in_(item_ids))
        else:
            q = q.where(ListCard.resolution_status.in_(statuses))
        items = list((await session.execute(q)).scalars())
        if job:
            job.set_step("Identificando cartas no catálogo", len(items))
        for item in items:
            if item.resolution_status == "manual" and not item_ids:
                continue
            for k, v in resolve_item(ctx, item).items():
                setattr(item, k, v)
            if job:
                job.tick()
        await session.commit()

        # 2ª passada: número bate na coleção certa mas o nome não (ex.: nome PT x EN) -> confirma pelo dexId
        to_check: dict[str, list[ListCard]] = {}
        for item in items:
            if item.resolution_status != "ambiguous" or not item.set_id or not item.pokedex_number:
                continue
            if item.number_alternatives:  # "196/214 ou 197/214": o usuário escolhe
                continue
            lookups = {n for n in [item.number_lookup, *(item.number_alternatives or [])] if n}
            for cand in item.candidates or []:
                if cand.get("set_id") == item.set_id and cand.get("number_norm") in lookups:
                    to_check.setdefault(cand["card_id"], []).append(item)
        if to_check:
            cards = {c.id: c for c in (await session.execute(select(CatalogCard).where(CatalogCard.id.in_(list(to_check))))).scalars()}
            if job:
                job.set_step("Confirmando pelo número da Pokédex", len(cards))

            async def detail(c: CatalogCard) -> tuple[str, dict[str, Any]]:
                s = ctx.sets.get(c.set_id)
                return c.id, await fetch_card_detail(c, bool(s and s.has_pt))

            for got in await gather_progress(list(cards.values()), detail, job):
                if not got:
                    continue
                cid, values = got
                for k, v in values.items():
                    setattr(cards[cid], k, v)
                dex = values.get("dex_ids") or []
                for item in to_check[cid]:
                    if item.resolution_status == "ambiguous" and item.pokedex_number in dex:
                        item.card_cache_id = cid
                        item.resolution_status = "resolved"
                        item.confidence = 0.85
            await session.commit()
        return len(items)


async def enrich_cards(
    job: Job | None, card_ids: list[str] | None = None, force_details: bool = False, force_images: bool = False
) -> dict[str, int]:
    """Detalhes (dex/preços/nome PT) + download da imagem para as cartas usadas nas listas."""
    async with SessionLocal() as session:
        if card_ids is None:
            card_ids = list(
                (await session.execute(select(ListCard.card_cache_id).where(ListCard.card_cache_id.is_not(None)).distinct())).scalars()
            )
        cards = list((await session.execute(select(CatalogCard).where(CatalogCard.id.in_(card_ids)))).scalars())
        sets = {s.id: s for s in (await session.execute(select(Set))).scalars()}
        images = {i.id: i for i in (await session.execute(select(Image).where(Image.id.in_([c.image_id for c in cards if c.image_id])))).scalars()}

    need_detail = [c for c in cards if force_details or c.detail_synced_at is None]
    if job:
        job.set_step("Buscando detalhes e preços", len(need_detail))

    async def detail(c: CatalogCard) -> tuple[str, dict[str, Any]]:
        s = sets.get(c.set_id)
        return c.id, await fetch_card_detail(c, bool(s and s.has_pt))

    details = await gather_progress(need_detail, detail, job)
    async with SessionLocal() as session:
        for d in details:
            if d:
                await session.execute(update(CatalogCard).where(CatalogCard.id == d[0]).values(**d[1]))
        await session.commit()
        cards = list((await session.execute(select(CatalogCard).where(CatalogCard.id.in_(card_ids)))).scalars())

    def has_file(c: CatalogCard) -> bool:
        img = images.get(c.image_id or "")
        return bool(img and image_path(img).exists())

    need_image = [c for c in cards if force_images or not has_file(c)]
    if job:
        job.set_step("Baixando imagens em alta resolução", len(need_image))
    client = get_client()

    async def fetch_image(c: CatalogCard) -> tuple[str, bytes, str, str, str] | None:
        urls: list[tuple[str, str]] = []
        if c.image_base_pt:
            urls.append((f"{c.image_base_pt}/high.png", "tcgdex-pt"))
        if c.image_base_en:
            urls.append((f"{c.image_base_en}/high.png", "tcgdex-en"))
        for url, src in urls:
            got = await client.download(url)
            if got:
                return c.id, got[0], got[1], url, src
        ptcg = await ptcg_image_url(sets.get(c.set_id), c.number_norm)
        if ptcg:
            got = await client.download(ptcg)
            if got:
                return c.id, got[0], got[1], ptcg, "pokemontcg"
        lim = limitless_url(sets.get(c.set_id), c.local_id)
        if lim:
            got = await client.download(lim)
            if got:
                return c.id, got[0], got[1], lim, "limitless"
        return None

    ok = 0
    results = await gather_progress(need_image, fetch_image, job)
    async with SessionLocal() as session:
        for r in results:
            if not r:
                continue
            cid, data, mime, url, src = r
            try:
                img = await store_image(session, data, mime, url, src)
            except ValueError:
                continue
            await session.execute(update(CatalogCard).where(CatalogCard.id == cid).values(image_id=img.id, image_source=src))
            ok += 1
        await session.commit()
    return {"details": len(need_detail), "images": ok, "missing_images": len(need_image) - ok}


async def download_custom_images(job: Job | None) -> int:
    """Itens importados com images.defaultImage preenchido viram imagem personalizada."""
    async with SessionLocal() as session:
        items = list(
            (await session.execute(select(ListCard).where(ListCard.custom_image_id.is_(None), ListCard.original_json.is_not(None)))).scalars()
        )
        todo = []
        for it in items:
            imgs = (it.original_json or {}).get("images") or {}
            url = (imgs.get("defaultImage") or "").strip() if isinstance(imgs, dict) else ""
            if url.startswith("http"):
                todo.append((it, url))
        if job and todo:
            job.set_step("Baixando imagens informadas no JSON", len(todo))
        n = 0
        for it, url in todo:
            got = await get_client().download(url)
            if job:
                job.tick()
            if got:
                img = await store_image(session, got[0], got[1], url, "json")
                it.custom_image_id = img.id
                n += 1
        await session.commit()
        return n


async def validate_by_dex(job: Job | None) -> int:
    """Rede de segurança: resolução automática cujo dexId oficial não bate com o #NNN volta para pendências."""
    async with SessionLocal() as session:
        rows = (await session.execute(
            select(ListCard, CatalogCard.dex_ids)
            .join(CatalogCard, CatalogCard.id == ListCard.card_cache_id)
            .where(ListCard.resolution_status == "resolved", ListCard.pokedex_number.is_not(None))
        )).all()
        n = 0
        for item, dex in rows:
            if dex and item.pokedex_number not in dex:
                item.resolution_status = "ambiguous"
                item.confidence = 0.3
                item.card_cache_id = None
                n += 1
        await session.commit()
        if job and n:
            job.message = (job.message + " · " if job.message else "") + f"{n} cartas devolvidas às pendências (Pokédex não confere)"
        return n
