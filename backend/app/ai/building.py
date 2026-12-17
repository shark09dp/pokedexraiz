"""F11: montar lista por pedido, completar coleção e pendências por IA.

A IA não inventa cartas: ela traduz o pedido em filtros, e as cartas saem do catálogo local; nas pendências,
ela escolhe entre as sugestões que o identificador já encontrou. O usuário confirma antes de gravar.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import CatalogCard, ListCard, Set
from .prompts import Prompt

MAX_RESULTS = 500

BUILD_PROMPT = Prompt("build_list", """\
Você transforma o pedido de um colecionador brasileiro de Pokémon TCG em filtros para o catálogo local de cartas.
O catálogo está em inglês (nomes e raridades) e você recebe a lista das coleções e das raridades existentes.

Preencha:
- pokedex_numbers: números da Pokédex nacional pedidos (ex.: "iniciais de Kanto" = 1 a 9; "Eevee e evoluções" = 133, 134, 135,
  136, 196, 197, 470, 471, 700). Vazio se o pedido não for por Pokémon.
- names: trechos do nome em inglês para busca (ex.: "Charizard", "Professor's Research", "ex"). Use só quando não der para
  usar pokedex_numbers (treinadores, energias, mecânicas). Vazio caso contrário.
- set_ids: ids de coleções da lista recebida (o valor antes de ":"). Vazio = todas as coleções.
- rarities: raridades exatamente como aparecem na lista recebida. Vazio = todas.
- japanese: true só se o pedido for de cartas japonesas.
- list_name: um nome curto para a lista, em português.
- kind: "wishlist" para cartas que a pessoa quer, "custom" para listas de referência.
- explanation: uma frase em português explicando os filtros escolhidos.

Se o pedido for vago demais para filtrar com segurança, devolva filtros vazios e explique em explanation o que falta.
""")

PENDING_PROMPT = Prompt("pending", """\
Você ajuda a identificar cartas de Pokémon TCG de uma lista pessoal no catálogo oficial.
Para cada carta recebida há o texto original da lista e até 6 candidatas do catálogo (id, nome, coleção, número, total impresso).

Escolha, para cada carta, a candidata que corresponde à carta descrita, considerando nome, número, total impresso,
coleção e variante (IR, SIR, full art, promo, japonesa). Responda com o id exato de uma das candidatas daquela carta.
Se nenhuma corresponder com segurança, devolva candidate_id null. confidence: "alta", "media" ou "baixa".
reason: uma frase curta em português.
""")


class CatalogFilter(BaseModel):
    pokedex_numbers: list[int] = Field(default_factory=list)
    names: list[str] = Field(default_factory=list)
    set_ids: list[str] = Field(default_factory=list)
    rarities: list[str] = Field(default_factory=list)
    japanese: bool = False
    list_name: str = ""
    kind: Literal["wishlist", "custom"] = "wishlist"
    explanation: str = ""

    def empty(self) -> bool:
        return not (self.pokedex_numbers or self.names or self.set_ids or self.rarities)


class PendingChoice(BaseModel):
    item_id: int
    candidate_id: str | None = None
    confidence: Literal["alta", "media", "baixa"] = "baixa"
    reason: str = ""


class PendingChoices(BaseModel):
    choices: list[PendingChoice]


async def catalog_context(session: AsyncSession) -> str:
    """Coleções e raridades do catálogo, enviadas junto com o pedido."""
    sets = (await session.execute(
        select(Set.id, Set.code, Set.name_en, Set.name_pt, Set.release_date, Set.lang).order_by(Set.lang, Set.release_date)
    )).all()
    rarities = [r for r in (await session.scalars(select(CatalogCard.rarity).distinct())).all() if r]
    lines = [f"{s.id}: {s.name_pt or s.name_en}{f' / {s.name_en}' if s.name_pt and s.name_pt != s.name_en else ''}"
             f"{f' [{s.code}]' if s.code else ''} ({(s.release_date or '')[:4]}){' JP' if s.lang == 'ja' else ''}" for s in sets]
    return "Coleções do catálogo (id: nome [código] (ano)):\n" + "\n".join(lines) + "\n\nRaridades do catálogo:\n" + "\n".join(sorted(rarities))


async def run_filter(session: AsyncSession, flt: CatalogFilter, exclude_ids: set[str] | None = None) -> tuple[list[tuple[CatalogCard, Set]], bool]:
    """Cartas do catálogo que atendem aos filtros, da coleção mais antiga para a mais nova. Devolve (linhas, cortado)."""
    if flt.empty():
        return [], False
    conds: list[Any] = [Set.lang == ("ja" if flt.japanese else "en")]
    if flt.pokedex_numbers:
        conds.append(CatalogCard.dex_ids.overlap(flt.pokedex_numbers))
    if flt.names:
        conds.append(or_(*[or_(CatalogCard.name_en.ilike(f"%{n}%"), CatalogCard.name_pt.ilike(f"%{n}%")) for n in flt.names if n.strip()]))
    if flt.set_ids:
        conds.append(or_(CatalogCard.set_id.in_(flt.set_ids), func.upper(Set.code).in_([s.upper() for s in flt.set_ids])))
    if flt.rarities:
        conds.append(func.lower(CatalogCard.rarity).in_([r.lower() for r in flt.rarities]))
    if exclude_ids:
        conds.append(CatalogCard.id.notin_(exclude_ids))
    stmt = (select(CatalogCard, Set).join(Set, Set.id == CatalogCard.set_id).where(and_(*conds))
            .order_by(Set.release_date.nullslast(), Set.id, func.length(CatalogCard.number_norm), CatalogCard.number_norm)
            .limit(MAX_RESULTS + 1))
    rows = [(c, s) for c, s in (await session.execute(stmt)).all()]
    return rows[:MAX_RESULTS], len(rows) > MAX_RESULTS


async def owned_in(session: AsyncSession, collection_id: int) -> set[str]:
    return set((await session.scalars(
        select(ListCard.card_cache_id).where(ListCard.list_id == collection_id, ListCard.card_cache_id.is_not(None))
    )).all())


def pending_payload(items: list[ListCard]) -> str:
    blocks = []
    for it in items:
        cands = "\n".join(
            f"  - {c.get('card_id')}: {c.get('name_en') or c.get('name')} | {c.get('set_name')} [{c.get('set_code') or c.get('set_id')}] "
            f"| nº {c.get('local_id')}/{c.get('printed_total') or '?'}"
            for c in (it.candidates or [])[:6]
        )
        blocks.append(f"Carta item_id={it.id}\n  texto da lista: {it.raw_name}\n  coleção citada: {it.set_alias or '-'} {it.set_name_raw or ''}\n"
                      f"  candidatas:\n{cands}")
    return "\n\n".join(blocks)
