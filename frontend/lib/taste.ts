import type { Taste, TasteEra, TasteStyle } from "./types";

/** mesmos identificadores de backend/app/species.py (TYPE_PT) */
export const TYPE_LABEL: Record<string, string> = {
  normal: "Normal",
  fire: "Fogo",
  water: "Água",
  grass: "Planta",
  electric: "Elétrico",
  ice: "Gelo",
  fighting: "Lutador",
  poison: "Venenoso",
  ground: "Terrestre",
  flying: "Voador",
  psychic: "Psíquico",
  bug: "Inseto",
  rock: "Pedra",
  ghost: "Fantasma",
  dragon: "Dragão",
  dark: "Sombrio",
  steel: "Aço",
  fairy: "Fada",
};

export const STYLE_LABEL: Record<TasteStyle, string> = {
  illustration: "Artes ilustradas (IR, SIR, AR)",
  fullart: "Full art e secretas",
  ex: "ex, V e GX",
  shiny: "Shiny",
  holo: "Holo clássicas",
};

export const ERA_LABEL: Record<TasteEra, string> = {
  classic: "Clássica (1999–2003)",
  middle: "Intermediária (2003–2016)",
  modern: "Moderna (2017+)",
};

export const JAPANESE_LABEL: Record<Taste["japanese"], string> = {
  no: "Sem japonesas",
  also: "Incluir japonesas",
  only: "Só japonesas",
};

export const BUDGET_LABEL: Record<Taste["budget"], string> = {
  low: "Até € 5 (~R$ 30)",
  mid: "Até € 15 (~R$ 90)",
  high: "Até € 40 (~R$ 250)",
  any: "Sem limite",
};

export const SIZE_LABEL: Record<Taste["size"], string> = {
  small: "Pequena (até 10)",
  medium: "Média (até 30)",
  large: "Grande (até 60)",
};

export const DEFAULT_TASTE: Taste = {
  favorites: [],
  generations: [],
  types: [],
  styles: [],
  japanese: "also",
  eras: [],
  budget: "any",
  size: "medium",
  legendary: true,
  accent_from_favorite: false,
};
