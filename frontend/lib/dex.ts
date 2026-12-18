import type { Card, DexSlot, SpeciesInfo } from "./types";

export const MAX_DEX = 1025;

/** mesmas faixas de backend/app/species.py */
export const GENERATIONS = [
  { gen: 1, region: "Kanto", first: 1, last: 151 },
  { gen: 2, region: "Johto", first: 152, last: 251 },
  { gen: 3, region: "Hoenn", first: 252, last: 386 },
  { gen: 4, region: "Sinnoh", first: 387, last: 493 },
  { gen: 5, region: "Unova", first: 494, last: 649 },
  { gen: 6, region: "Kalos", first: 650, last: 721 },
  { gen: 7, region: "Alola", first: 722, last: 809 },
  { gen: 8, region: "Galar", first: 810, last: 905 },
  { gen: 9, region: "Paldea", first: 906, last: 1025 },
];

/** "1-151, 25" -> números ordenados sem repetição (o servidor já validou e normalizou a faixa) */
export function parseSlots(text: string | null | undefined): number[] {
  const out = new Set<number>();
  for (const part of (text ?? "").split(/[,;\s]+/)) {
    const m = /^(\d{1,4})(?:-(\d{1,4}))?$/.exec(part);
    if (!m) continue;
    let a = Number(m[1]), b = Number(m[2] ?? m[1]);
    if (a > b) [a, b] = [b, a];
    for (let d = Math.max(1, a); d <= Math.min(MAX_DEX, b); d++) out.add(d);
  }
  return [...out].sort((x, y) => x - y);
}

export const isSlot = (x: Card | DexSlot): x is DexSlot => "slot" in x;

/** números da faixa sem nenhuma carta na lista */
export function missingSlots(cards: Card[], numbers: number[], species: SpeciesInfo[] | undefined): DexSlot[] {
  const have = new Set(cards.map((c) => c.pokedex_number));
  return numbers
    .filter((d) => !have.has(d))
    .map((d) => ({ slot: true, dex: d, name: species?.[d - 1]?.name ?? null, sprite: species?.[d - 1]?.sprite ?? null }));
}

/** encaixa os espaços vazios entre as cartas já ordenadas pela Pokédex; cartas sem número seguem no fim */
export function mergeSlots(sorted: Card[], slots: DexSlot[], dir: 1 | -1): (Card | DexSlot)[] {
  const ordered = dir === 1 ? slots : [...slots].reverse();
  const out: (Card | DexSlot)[] = [];
  let i = 0;
  for (const c of sorted) {
    if (c.pokedex_number != null) {
      while (i < ordered.length && (ordered[i].dex - c.pokedex_number) * dir < 0) out.push(ordered[i++]);
    } else {
      while (i < ordered.length) out.push(ordered[i++]);
    }
    out.push(c);
  }
  while (i < ordered.length) out.push(ordered[i++]);
  return out;
}
