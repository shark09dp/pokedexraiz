import type { Card, Condition, ListKind } from "./types";

const brl = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" });
const eur = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "EUR" });
const usd = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "USD" });

export const fmtBRL = (v: number | null | undefined) => (v == null ? "—" : brl.format(v));
export const fmtEUR = (v: number | null | undefined) => (v == null ? "—" : eur.format(v));
export const fmtUSD = (v: number | null | undefined) => (v == null ? "—" : usd.format(v));

export const dex = (n: number | null | undefined) => (n == null ? "" : `#${String(n).padStart(3, "0")}`);

export function priceRange(c: Pick<Card, "price_min" | "price_avg" | "price_max">): string {
  const parts = [c.price_min, c.price_avg, c.price_max].filter((v): v is number => v != null);
  if (!parts.length) return "—";
  if (parts.length === 1) return fmtBRL(parts[0]);
  return parts.map((v) => brl.format(v).replace("R$", "").trim()).join(" / ");
}

export function parseBRNumber(text: string): number | null {
  const t = text.trim().replace(/R\$\s*/i, "");
  if (!t) return null;
  const normalized = t.includes(",") ? t.replace(/\./g, "").replace(",", ".") : t;
  const v = Number(normalized);
  return Number.isFinite(v) ? v : null;
}

export const KIND_LABEL: Record<ListKind, string> = {
  collection: "Coleção",
  wishlist: "Desejos",
  priority: "Prioridade",
  substitution: "Substituições",
  custom: "Lista",
};

export const CONDITION_LABEL: Record<Condition, string> = {
  NM: "NM · quase nova",
  LP: "LP · pouco usada",
  MP: "MP · usada",
  HP: "HP · muito usada",
  DMG: "DMG · danificada",
};

export const LANGUAGE_LABEL: Record<string, string> = {
  pt: "Português",
  en: "Inglês",
  ja: "Japonês",
  es: "Espanhol",
  fr: "Francês",
  de: "Alemão",
  it: "Italiano",
  ko: "Coreano",
  zh: "Chinês",
};

export const FINISH_LABEL: Record<string, string> = {
  normal: "Normal",
  holo: "Holo",
  reverse: "Reverse holo",
  "cosmos-holo": "Cosmos holo",
  "full-art": "Full art",
  "1st-edition": "1ª edição",
};

export const COLOR_DOT: Record<string, string> = {
  rose: "bg-rose-500",
  violet: "bg-violet-500",
  emerald: "bg-emerald-500",
  amber: "bg-amber-500",
  sky: "bg-sky-500",
  zinc: "bg-zinc-400",
  indigo: "bg-indigo-500",
  orange: "bg-orange-500",
};

export const COLOR_SOFT: Record<string, string> = {
  rose: "from-rose-500/15 text-rose-600 dark:text-rose-300",
  violet: "from-violet-500/15 text-violet-600 dark:text-violet-300",
  emerald: "from-emerald-500/15 text-emerald-600 dark:text-emerald-300",
  amber: "from-amber-500/15 text-amber-600 dark:text-amber-300",
  sky: "from-sky-500/15 text-sky-600 dark:text-sky-300",
  zinc: "from-zinc-500/15 text-zinc-600 dark:text-zinc-300",
  indigo: "from-indigo-500/15 text-indigo-600 dark:text-indigo-300",
  orange: "from-orange-500/15 text-orange-600 dark:text-orange-300",
};

export const RESOLUTION_LABEL: Record<string, string> = {
  pending: "Aguardando",
  resolved: "Identificada",
  manual: "Escolhida por você",
  ambiguous: "Precisa confirmar",
  not_found: "Não encontrada",
};

export function timeAgo(iso: string | null | undefined): string {
  if (!iso) return "nunca";
  const d = new Date(iso).getTime();
  const s = Math.round((Date.now() - d) / 1000);
  if (s < 60) return "agora";
  if (s < 3600) return `há ${Math.round(s / 60)} min`;
  if (s < 86400) return `há ${Math.round(s / 3600)} h`;
  return `há ${Math.round(s / 86400)} d`;
}
