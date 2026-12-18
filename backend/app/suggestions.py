"""Para você: sugestões de coleções a partir dos Pokémon favoritos e do gosto do usuário.

Regras, não IA: cada "receita" escolhe cartas do catálogo local (já completado por `catalog_details`) e devolve os ids.
Aplicar uma sugestão recalcula a receita no servidor: o navegador só manda a chave e as cartas que tirou.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .models import CardList, CatalogCard, ListCard, Set, Species, User
from .serialize import price_summary
from .species import GENERATIONS, MAX_DEX, TYPE_PT

Style = Literal["illustration", "fullart", "ex", "shiny", "holo"]
Era = Literal["classic", "middle", "modern"]

STYLE_LABEL: dict[str, str] = {
    "illustration": "artes ilustradas",
    "fullart": "full art e secretas",
    "ex": "ex, V e GX",
    "shiny": "shiny",
    "holo": "holo",
}
ERA_LABEL = {"classic": "clássica (1999–2003)", "middle": "intermediária (2003–2016)", "modern": "moderna (2017+)"}
BUDGET_EUR = {"low": 5.0, "mid": 15.0, "high": 40.0, "any": None}  # preço médio no Cardmarket
SIZE = {"small": 10, "medium": 30, "large": 60}
REGION = {g: r for g, r, _, _ in GENERATIONS}


class Taste(BaseModel):
    favorites: list[int] = Field(min_length=1, max_length=3)
    generations: list[int] = []
    types: list[str] = []
    styles: list[Style] = []  # vazio = tanto faz
    japanese: Literal["no", "also", "only"] = "also"
    eras: list[Era] = []  # vazio = todas
    budget: Literal["low", "mid", "high", "any"] = "any"
    size: Literal["small", "medium", "large"] = "medium"
    legendary: bool = True
    accent_from_favorite: bool = False

    @field_validator("favorites")
    @classmethod
    def _favorites(cls, v: list[int]) -> list[int]:
        if len(set(v)) != len(v):
            raise ValueError("Os favoritos precisam ser Pokémon diferentes.")
        if any(d < 1 or d > MAX_DEX for d in v):
            raise ValueError(f"Os números da Pokédex vão de 1 a {MAX_DEX}.")
        return v

    @field_validator("generations")
    @classmethod
    def _generations(cls, v: list[int]) -> list[int]:
        if any(g not in REGION for g in v):
            raise ValueError("Gerações vão de 1 a 9.")
        return sorted(set(v))

    @field_validator("types")
    @classmethod
    def _types(cls, v: list[str]) -> list[str]:
        if any(t not in TYPE_PT for t in v):
            raise ValueError("Tipo desconhecido.")
        return list(dict.fromkeys(v))


def card_style(rarity: str | None, name: str) -> str | None:
    """Estilo da carta pela raridade (os nomes variam entre TCGdex e PokemonTCG Data) e, para ex/V/GX, pelo nome."""
    r = (rarity or "").lower()
    if "illustration" in r or "art rare" in r or "character" in r or "trainer gallery" in r:
        return "illustration"
    if "shiny" in r or "shining" in r or "radiant" in r:
        return "shiny"
    if any(k in r for k in ("ultra", "secret", "rainbow", "hyper", "gold", "full art", "amazing")):
        return "fullart"
    if any(k in r for k in ("double rare", "holo ex", "holo v", "vmax", "vstar", "gx", "lv.x", "break", "prime", "legend", "prism", "star")) \
            or re.search(r"(\s|-)(ex|gx|v|vmax|vstar)$", name.strip(), re.I):
        return "ex"
    if "holo" in r:
        return "holo"
    return None


def era_of(release_date: str | None) -> str:
    d = release_date or "9999"
    return "classic" if d < "2003-06" else "middle" if d < "2017-02" else "modern"


@dataclass
class Cand:
    id: str
    dex: list[int]
    name: str
    style: str | None
    era: str
    series: str | None
    release: str
    japanese: bool
    price: float | None


@dataclass
class Suggestion:
    key: str
    title: str
    reason: str
    sprites: list[int]
    cards: list[str]
    owned: int = 0
    dex_slots: str | None = None  # Pokédex da geração: dá para criar a coleção com os espaços vazios
    meta: dict[str, Any] = field(default_factory=dict)


class Engine:
    def __init__(self, taste: Taste, species: dict[int, Species], cands: list[Cand], owned: set[str], owned_dex: set[int]) -> None:
        self.t, self.species, self.owned, self.owned_dex = taste, species, owned, owned_dex
        self.limit = SIZE[taste.size]
        budget = BUDGET_EUR[taste.budget]
        self.by_dex: dict[int, list[Cand]] = {}
        for c in cands:
            if c.japanese and taste.japanese == "no":
                continue
            if taste.eras and c.era not in taste.eras:
                continue
            if budget is not None and c.price is not None and c.price > budget:
                continue
            for d in c.dex:
                self.by_dex.setdefault(d, []).append(c)

    # --- escolha das cartas ---
    def rank(self, c: Cand) -> tuple:
        """Estilo pedido primeiro; depois as mais novas. Japonesas na frente só se a pessoa quer só japonesas."""
        styled = c.style in self.t.styles if self.t.styles else c.style is not None
        jp = c.japanese == (self.t.japanese == "only")
        return (not styled, not jp, c.id in self.owned, _neg(c.release))

    def pool(self, dex: int, japanese_only: bool | None = None, styled_only: bool = False) -> list[Cand]:
        only_jp = self.t.japanese == "only" if japanese_only is None else japanese_only
        out = [c for c in self.by_dex.get(dex, []) if (c.japanese if only_jp else True)]
        if styled_only:
            out = [c for c in out if (c.style in self.t.styles if self.t.styles else c.style is not None)]
        return sorted(out, key=self.rank)

    def best(self, dex: int) -> Cand | None:
        p = self.pool(dex)
        return p[0] if p else None

    def name(self, dex: int) -> str:
        s = self.species.get(dex)
        return s.name if s else f"#{dex:03d}"

    def style_text(self) -> str:
        return " e ".join(STYLE_LABEL[s] for s in self.t.styles) if self.t.styles else "cartas especiais"

    def allowed(self, dex: int) -> bool:
        s = self.species.get(dex)
        return bool(s) and (self.t.legendary or not (s.legendary or s.mythical))

    def make(self, key: str, title: str, reason: str, sprites: list[int], picked: list[Cand], **extra: Any) -> Suggestion | None:
        ids = list(dict.fromkeys(c.id for c in picked))
        new = [i for i in ids if i not in self.owned]
        if len(new) < 3 and not extra.get("dex_slots"):
            return None
        return Suggestion(key=key, title=title, reason=reason, sprites=sprites, cards=new, owned=len(ids) - len(new), **extra)

    # --- receitas ---
    def fav_style(self, dex: int) -> Suggestion | None:
        n = self.name(dex)
        picked = [c for c in self.pool(dex, styled_only=True) if c.id not in self.owned][: self.limit]
        if len(picked) >= 3:
            return self.make(f"fav:{dex}", f"{n}: {self.style_text()}", f"{n} é seu favorito e você curte {self.style_text()}.", [dex], picked)
        # poucas no estilo pedido: completa com as outras cartas especiais (o estilo pedido continua na frente)
        picked = [c for c in self.pool(dex) if c.style is not None][: self.limit]
        return self.make(f"fav:{dex}", f"{n}: cartas especiais", f"{n} é seu favorito: as cartas mais especiais dele.", [dex], picked)

    def family(self, dex: int) -> list[int]:
        s = self.species.get(dex)
        if not s or not s.evolution_chain:
            return [dex]
        fam = [x for x in self.species.values() if x.evolution_chain == s.evolution_chain]
        by_parent: dict[int | None, list[int]] = {}
        for x in fam:
            by_parent.setdefault(x.evolves_from, []).append(x.dex)
        order: list[int] = []

        def walk(parent: int | None) -> None:
            for d in sorted(by_parent.get(parent, [])):
                order.append(d)
                walk(d)

        walk(None)
        return order or [dex]

    def line(self, dex: int) -> Suggestion | None:
        fam = self.family(dex)
        if len(fam) < 2:
            return None
        picked = [c for c in (self.best(d) for d in fam) if c]
        names = " → ".join(self.name(d) for d in fam[:4]) + (" …" if len(fam) > 4 else "")
        return self.make(f"line:{dex}", f"Linha evolutiva: {names}", f"Uma carta de cada estágio da família de {self.name(dex)}.", fam[:3], picked)

    def eras(self, dex: int) -> Suggestion | None:
        seen: dict[str, Cand] = {}
        for c in sorted(self.pool(dex, japanese_only=False), key=lambda c: c.release):
            seen.setdefault(c.series or c.era, c)
        picked = sorted(seen.values(), key=self.rank)[: self.limit]
        picked.sort(key=lambda c: c.release)
        if len(picked) < 4:
            return None
        n = self.name(dex)
        return self.make(f"eras:{dex}", f"{n} através das eras", f"Um {n} de cada série, do mais antigo ao mais novo.", [dex], picked)

    def japanese(self, dex: int) -> Suggestion | None:
        if self.t.japanese == "no":
            return None
        picked = self.pool(dex, japanese_only=True)[: self.limit]
        n = self.name(dex)
        return self.make(f"ja:{dex}", f"{n} japonês", f"As cartas japonesas de {n}.", [dex], picked)

    def trio(self) -> Suggestion | None:
        favs = self.t.favorites
        if len(favs) < 2:
            return None
        each = max(2, self.limit // len(favs))
        picked = [c for d in favs for c in self.pool(d, styled_only=True)[:each]]
        names = ", ".join(self.name(d) for d in favs[:-1]) + f" e {self.name(favs[-1])}"
        return self.make("trio", f"Seu time: {names}", f"Seus favoritos juntos em {self.style_text()}.", favs, picked)

    def type_team(self, type_id: str) -> Suggestion | None:
        gens = set(self.t.generations)
        parents = {s.evolves_from for s in self.species.values() if s.evolves_from}
        members = [  # só a forma final de cada família (Pokémon sem evolução também entram)
            s.dex for s in sorted(self.species.values(), key=lambda s: s.dex)
            if type_id in s.types and self.allowed(s.dex) and (not gens or s.generation in gens) and s.dex not in parents
        ]
        picked: list[Cand] = []
        for d in members:
            p = self.pool(d, styled_only=True)
            if p:
                picked.append(p[0])
            if len(picked) >= self.limit:
                break
        label = TYPE_PT[type_id]
        where = f" de {', '.join(REGION[g] for g in sorted(gens))}" if gens else ""
        return self.make(f"type:{type_id}", f"Time {label}{where} em {self.style_text()}",
                         f"Pokémon do tipo {label}, uma carta de cada.", members[:3], picked)

    def pokedex(self, gen: int) -> Suggestion | None:
        """Só os Pokémon da geração que ainda não têm nenhuma carta nas suas coleções."""
        first, last = next((a, b) for g, _, a, b in GENERATIONS if g == gen)
        missing = [d for d in range(first, last + 1) if d not in self.owned_dex and self.allowed(d)]
        picked = [c for c in (self.best(d) for d in missing) if c]
        if not picked:
            return None
        region, total = REGION[gen], last - first + 1
        if len(missing) == total:
            title, reason = f"Pokédex de {region}", f"Uma carta de cada um dos {total} Pokémon de {region}."
        else:
            title = f"Pokédex de {region}: os {len(missing)} que faltam"
            reason = f"Você já tem {total - len(missing)} dos {total} Pokémon de {region}; uma carta para cada um que falta."
        return self.make(f"dex:{gen}", title, reason, missing[:3], picked, dex_slots=f"{first}-{last}")

    def all(self) -> list[Suggestion]:
        favs = self.t.favorites
        out: list[Suggestion | None] = [self.fav_style(d) for d in favs]
        out += [self.line(d) for d in favs]
        out.append(self.trio())
        out += [self.japanese(d) for d in favs]
        out += [self.eras(d) for d in favs]
        types = self.t.types or (self.species[favs[0]].types[:1] if favs[0] in self.species else [])
        out += [self.type_team(t) for t in types]
        gens = self.t.generations or ([self.species[favs[0]].generation] if favs[0] in self.species else [])
        out += [self.pokedex(g) for g in gens if g]
        seen: set[str] = set()
        result = []
        for s in out:
            if s and s.key not in seen:
                seen.add(s.key)
                result.append(s)
        return result


def _neg(release: str) -> str:
    """Ordem decrescente de data dentro de uma tupla crescente."""
    return "".join(chr(0x10FFFF - ord(ch)) for ch in release)


def taste_of(user: User) -> Taste | None:
    if not user.favorites:
        return None
    return Taste(favorites=user.favorites, **{k: v for k, v in (user.taste or {}).items() if k != "favorites"})


async def build(session: AsyncSession, user: User, taste: Taste) -> list[Suggestion]:
    species = {s.dex: s for s in (await session.execute(select(Species))).scalars()}
    dexes: set[int] = set()
    for d in taste.favorites:
        s = species.get(d)
        dexes.add(d)
        if s and s.evolution_chain:
            dexes.update(x.dex for x in species.values() if x.evolution_chain == s.evolution_chain)
    types = taste.types or (species[taste.favorites[0]].types[:1] if taste.favorites[0] in species else [])
    dexes.update(s.dex for s in species.values() if set(types) & set(s.types))
    gens = taste.generations or ([species[taste.favorites[0]].generation] if taste.favorites[0] in species else [])
    for g, _, a, b in GENERATIONS:
        if g in gens:
            dexes.update(range(a, b + 1))

    rows = (await session.execute(
        select(CatalogCard.id, CatalogCard.dex_ids, CatalogCard.name_en, CatalogCard.rarity, CatalogCard.pricing,
               Set.release_date, Set.series_id, Set.lang)
        .join(Set, Set.id == CatalogCard.set_id)
        .where(CatalogCard.dex_ids.overlap(sorted(dexes)))
    )).all()
    cands = [
        Cand(id=r.id, dex=list(r.dex_ids or []), name=r.name_en, style=card_style(r.rarity, r.name_en), era=era_of(r.release_date),
             series=r.series_id, release=r.release_date or "", japanese=r.lang == "ja",
             price=(price_summary(r.pricing) or {}).get("cardmarket_avg"))
        for r in rows
    ]
    mine = select(CardList.id).where(CardList.owner_id == user.id, CardList.kind == "collection")
    rows_owned = (await session.execute(
        select(ListCard.card_cache_id, ListCard.pokedex_number).where(ListCard.list_id.in_(mine))
    )).all()
    owned = {r.card_cache_id for r in rows_owned if r.card_cache_id}
    owned_dex = {r.pokedex_number for r in rows_owned if r.pokedex_number}
    return Engine(taste, species, cands, owned, owned_dex).all()
