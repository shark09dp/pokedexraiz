"use client";

import clsx from "clsx";
import { ArrowDownWideNarrow, ArrowUpNarrowWide, BookOpen, Filter, ListOrdered, Rows3, Search, SquareDashed, X } from "lucide-react";
import { useMemo, useState } from "react";
import type { Card } from "@/lib/types";
import { SORT_LABELS, type SortKey } from "./TableView";

export type StatusFilter = "all" | "owned" | "missing" | "to_print" | "pending";

export interface Filters {
  q: string;
  status: StatusFilter;
  set: string;
  tag: string;
  dexMin: string;
  dexMax: string;
  priceMin: string;
  priceMax: string;
}

export const EMPTY_FILTERS: Filters = { q: "", status: "all", set: "", tag: "", dexMin: "", dexMax: "", priceMin: "", priceMax: "" };

export function isFiltered(f: Filters) {
  return JSON.stringify(f) !== JSON.stringify(EMPTY_FILTERS);
}

export function applyFilters(cards: Card[], f: Filters): Card[] {
  const q = f.q.trim().toLowerCase();
  const qDex = /^#?\s*(\d{1,4})$/.exec(q);
  const n = (s: string) => (s.trim() === "" ? null : Number(s.replace(",", ".")));
  const dMin = n(f.dexMin), dMax = n(f.dexMax), pMin = n(f.priceMin), pMax = n(f.priceMax);
  return cards.filter((c) => {
    if (f.status === "owned" && !c.in_collection) return false;
    if (f.status === "missing" && c.in_collection) return false;
    if (f.status === "to_print" && !c.to_print) return false;
    if (f.status === "pending" && !["pending", "ambiguous", "not_found"].includes(c.resolution_status)) return false;
    if (f.set && (c.set_id ?? c.set_alias) !== f.set) return false;
    if (f.tag && !c.variant_tags.includes(f.tag)) return false;
    if (dMin != null && (c.pokedex_number ?? -1) < dMin) return false;
    if (dMax != null && (c.pokedex_number ?? 1e9) > dMax) return false;
    if (pMin != null && (c.price_ref == null || c.price_ref < pMin)) return false;
    if (pMax != null && (c.price_ref == null || c.price_ref > pMax)) return false;
    if (q) {
      if (qDex) return c.pokedex_number === Number(qDex[1]);
      const hay = `${c.raw_name} ${c.notes ?? ""} ${c.set_name ?? ""} ${c.catalog?.name_en ?? ""}`.toLowerCase();
      if (!q.split(/\s+/).every((w) => hay.includes(w))) return false;
    }
    return true;
  });
}

export function FilterBar({
  cards,
  filters,
  onChange,
  view,
  onView,
  binderSize,
  onBinderSize,
  shown,
  sort,
  onSort,
  onApplySort,
  slots,
}: {
  cards: Card[];
  filters: Filters;
  onChange: (f: Filters) => void;
  view: "binder" | "table";
  onView: (v: "binder" | "table") => void;
  binderSize: 9 | 12;
  onBinderSize: (n: 9 | 12) => void;
  shown: number;
  sort: { key: SortKey; dir: 1 | -1 };
  onSort: (s: { key: SortKey; dir: 1 | -1 }) => void;
  /** grava a ordenação atual como ordem da lista (só quando há ordenação ativa) */
  onApplySort?: () => void;
  /** coleções com faixa da Pokédex: mostrar/ocultar os espaços vazios */
  slots?: { active: boolean; count: number; onToggle: () => void };
}) {
  const [more, setMore] = useState(false);
  const set = (patch: Partial<Filters>) => onChange({ ...filters, ...patch });

  const counts = useMemo(
    () => ({
      all: cards.length,
      owned: cards.filter((c) => c.in_collection).length,
      missing: cards.filter((c) => !c.in_collection).length,
      to_print: cards.filter((c) => c.to_print).length,
      pending: cards.filter((c) => ["pending", "ambiguous", "not_found"].includes(c.resolution_status)).length,
    }),
    [cards],
  );
  const sets = useMemo(() => {
    const m = new Map<string, { label: string; n: number; date: string }>();
    for (const c of cards) {
      const k = c.set_id ?? c.set_alias ?? "";
      if (!k) continue;
      const cur = m.get(k) ?? { label: `${c.set_name ?? c.set_alias}${c.set_code ? ` (${c.set_code})` : ""}`, n: 0, date: "" };
      cur.n++;
      m.set(k, cur);
    }
    return [...m.entries()].sort((a, b) => a[1].label.localeCompare(b[1].label));
  }, [cards]);
  const tags = useMemo(() => {
    const m = new Map<string, number>();
    cards.forEach((c) => c.variant_tags.forEach((t) => m.set(t, (m.get(t) ?? 0) + 1)));
    return [...m.entries()].sort((a, b) => b[1] - a[1]);
  }, [cards]);

  const advancedActive = filters.set || filters.tag || filters.dexMin || filters.dexMax || filters.priceMin || filters.priceMax;

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        <div className="relative w-64">
          <Search className="pointer-events-none absolute left-2.5 top-2 h-4 w-4 text-zinc-400" />
          <input
            value={filters.q}
            onChange={(e) => set({ q: e.target.value })}
            placeholder="Filtrar (nome, #106, nota…)"
            className="input pl-8"
          />
        </div>
        <div className="seg">
          {(
            [
              ["all", "Todas"],
              ["owned", "Tenho"],
              ["missing", "Falta"],
              ["to_print", "Para imprimir"],
              ["pending", "A conferir"],
            ] as const
          ).map(([k, label]) => (
            <button key={k} data-active={filters.status === k} onClick={() => set({ status: k })}>
              {label}
              <span className="text-[10.5px] tabular-nums opacity-60">{counts[k]}</span>
            </button>
          ))}
        </div>
        <button className={clsx("btn", advancedActive && "border-accent-500 text-accent-600 dark:text-accent-400")} onClick={() => setMore((m) => !m)}>
          <Filter className="h-3.5 w-3.5" /> Filtros
        </button>
        {(isFiltered(filters)) && (
          <button className="btn btn-ghost" onClick={() => onChange(EMPTY_FILTERS)}>
            <X className="h-3.5 w-3.5" /> Limpar
          </button>
        )}
        <span className="text-[12px] text-zinc-400">{shown} cartas</span>
        {slots && (
          <button
            className={clsx("btn h-8", slots.active && "border-accent-500 text-accent-600 dark:text-accent-400")}
            onClick={slots.onToggle}
            title={
              isFiltered(filters)
                ? "Limpe os filtros para ver os espaços vazios"
                : slots.active
                  ? "Ocultar os espaços dos Pokémon que faltam"
                  : "Mostrar, em ordem de Pokédex, os espaços dos Pokémon que faltam"
            }
          >
            <SquareDashed className="h-3.5 w-3.5" /> Espaços vazios
            <span className="text-[10.5px] tabular-nums opacity-60">{slots.count}</span>
          </button>
        )}
        <div className="ml-auto flex items-center gap-2">
          <div className="flex items-center gap-1">
            <select
              className="input h-8 w-auto text-[12.5px]"
              value={sort.key}
              onChange={(e) => onSort({ key: e.target.value as SortKey, dir: 1 })}
              title="Ordenar por"
            >
              {(Object.keys(SORT_LABELS) as SortKey[]).map((k) => (
                <option key={k} value={k}>
                  {SORT_LABELS[k]}
                </option>
              ))}
            </select>
            <button
              className="btn h-8 w-8 px-0"
              onClick={() => onSort({ ...sort, dir: sort.dir === 1 ? -1 : 1 })}
              title={sort.dir === 1 ? "Crescente (clique para inverter)" : "Decrescente (clique para inverter)"}
            >
              {sort.dir === 1 ? <ArrowUpNarrowWide className="h-3.5 w-3.5" /> : <ArrowDownWideNarrow className="h-3.5 w-3.5" />}
            </button>
            {onApplySort && (
              <button className="btn h-8" onClick={onApplySort} title="Grava esta ordenação como a ordem manual da lista">
                <ListOrdered className="h-3.5 w-3.5" /> Aplicar como ordem
              </button>
            )}
          </div>
          {view === "binder" && (
            <div className="seg">
              <button data-active={binderSize === 9} onClick={() => onBinderSize(9)}>3×3</button>
              <button data-active={binderSize === 12} onClick={() => onBinderSize(12)}>4×3</button>
            </div>
          )}
          <div className="seg">
            <button data-active={view === "binder"} onClick={() => onView("binder")}>
              <BookOpen className="h-3.5 w-3.5" /> Fichário
            </button>
            <button data-active={view === "table"} onClick={() => onView("table")}>
              <Rows3 className="h-3.5 w-3.5" /> Tabela
            </button>
          </div>
        </div>
      </div>
      {more && (
        <div className="panel flex flex-wrap items-end gap-3 p-3 animate-pop-in">
          <label className="w-64">
            <span className="label">Coleção</span>
            <select className="input mt-1" value={filters.set} onChange={(e) => set({ set: e.target.value })}>
              <option value="">Todas</option>
              {sets.map(([k, v]) => (
                <option key={k} value={k}>
                  {v.label} — {v.n}
                </option>
              ))}
            </select>
          </label>
          <label className="w-44">
            <span className="label">Variante</span>
            <select className="input mt-1" value={filters.tag} onChange={(e) => set({ tag: e.target.value })}>
              <option value="">Todas</option>
              {tags.map(([t, n]) => (
                <option key={t} value={t}>
                  {t} — {n}
                </option>
              ))}
            </select>
          </label>
          <div>
            <span className="label">Pokédex</span>
            <div className="mt-1 flex items-center gap-1">
              <input className="input w-20" placeholder="#1" value={filters.dexMin} onChange={(e) => set({ dexMin: e.target.value })} />
              <span className="text-zinc-400">–</span>
              <input className="input w-20" placeholder="#151" value={filters.dexMax} onChange={(e) => set({ dexMax: e.target.value })} />
            </div>
          </div>
          <div>
            <span className="label">Preço ref. (R$)</span>
            <div className="mt-1 flex items-center gap-1">
              <input className="input w-20" placeholder="mín" value={filters.priceMin} onChange={(e) => set({ priceMin: e.target.value })} />
              <span className="text-zinc-400">–</span>
              <input className="input w-20" placeholder="máx" value={filters.priceMax} onChange={(e) => set({ priceMax: e.target.value })} />
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
