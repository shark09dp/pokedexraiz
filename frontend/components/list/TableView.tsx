"use client";

import { DndContext, PointerSensor, closestCenter, useSensor, useSensors, type DragEndEvent } from "@dnd-kit/core";
import { SortableContext, useSortable, verticalListSortingStrategy } from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";
import clsx from "clsx";
import { AlertTriangle, ArrowDown, ArrowUp, GripVertical, Plus } from "lucide-react";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { isSlot } from "@/lib/dex";
import { dex, fmtBRL, fmtEUR, fmtUSD, parseBRNumber, priceRange } from "@/lib/format";
import type { Card, DexSlot } from "@/lib/types";
import { CardThumb } from "../CardImage";
import { PrintToggle, StatusPill } from "./StatusPill";

export type SortKey = "position" | "dex" | "name" | "set" | "number" | "rarity" | "status" | "acquired" | "price" | "paid" | "online";

export const SORT_LABELS: Record<SortKey, string> = {
  position: "Ordem da lista",
  dex: "Nº da Pokédex",
  name: "Nome",
  set: "Coleção",
  number: "Nº na coleção",
  rarity: "Raridade",
  status: "Tenho / falta",
  acquired: "Data de aquisição",
  price: "Preço ref.",
  paid: "Pago",
  online: "Preço online",
};

interface Props {
  /** cartas e, ordenando pela Pokédex, os espaços vazios da coleção */
  items: (Card | DexSlot)[];
  canReorder: boolean;
  selected: Set<number>;
  onSelect: (ids: Set<number>) => void;
  onOpen: (c: Card) => void;
  onToggleOwned: (c: Card) => void;
  onUpdate: (c: Card, patch: Record<string, unknown>) => void;
  onReorder: (activeId: number, overId: number) => void;
  sort: { key: SortKey; dir: 1 | -1 };
  onSort: (s: { key: SortKey; dir: 1 | -1 }) => void;
  slotHref?: (s: DexSlot) => string;
}

const collator = new Intl.Collator("pt-BR", { numeric: true, sensitivity: "base" });

function sortValue(c: Card, key: SortKey): string | number | null {
  switch (key) {
    case "position":
      return c.position;
    case "dex":
      return c.pokedex_number;
    case "name":
      return c.display_name || null;
    case "set":
      return c.set_name ?? c.set_alias ?? null;
    case "number":
      return c.card_number ?? c.catalog?.local_id ?? null;
    case "rarity":
      return c.catalog?.rarity ?? null;
    case "status":
      return c.in_collection ? 0 : 1;
    case "acquired":
      return c.acquired_at;
    case "price":
      return c.price_ref;
    case "paid":
      return c.paid_price;
    case "online":
      return c.catalog?.online_price?.cardmarket_avg ?? c.catalog?.online_price?.tcgplayer_market ?? null;
  }
}

const compare = (va: string | number | null, vb: string | number | null) =>
  typeof va === "string" && typeof vb === "string" ? collator.compare(va, vb) : va! < vb! ? -1 : va! > vb! ? 1 : 0;

/** ordena pela chave escolhida (vazios sempre no fim); empates caem em Pokédex, coleção, número e ordem da lista */
export function sortCards(cards: Card[], sort: { key: SortKey; dir: 1 | -1 }): Card[] {
  if (sort.key === "position") return sort.dir === 1 ? cards : [...cards].reverse();
  const tie: SortKey[] = ["dex", "set", "number", "position"];
  return [...cards].sort((a, b) => {
    const va = sortValue(a, sort.key), vb = sortValue(b, sort.key);
    if (va == null && vb != null) return 1;
    if (vb == null && va != null) return -1;
    const main = va == null || vb == null ? 0 : compare(va, vb) * sort.dir;
    if (main) return main;
    for (const k of tie) {
      if (k === sort.key) continue;
      const ta = sortValue(a, k), tb = sortValue(b, k);
      if (ta == null && tb == null) continue;
      if (ta == null) return 1;
      if (tb == null) return -1;
      const r = compare(ta, tb);
      if (r) return r;
    }
    return 0;
  });
}

export function TableView({ items, canReorder, selected, onSelect, onOpen, onToggleOwned, onUpdate, onReorder, sort, onSort, slotHref }: Props) {
  const cards = useMemo(() => items.filter((c): c is Card => !isSlot(c)), [items]);
  const sensors = useSensors(useSensor(PointerSensor, { activationConstraint: { distance: 4 } }));
  const ids = useMemo(() => cards.map((c) => c.id), [cards]);
  const allSelected = cards.length > 0 && cards.every((c) => selected.has(c.id));

  const onDragEnd = (e: DragEndEvent) => {
    if (e.over && e.active.id !== e.over.id) onReorder(Number(e.active.id), Number(e.over.id));
  };

  const Th = ({ k, children, className }: { k?: SortKey; children: React.ReactNode; className?: string }) => (
    <th className={clsx("px-2 py-2 text-left text-[11px] font-medium uppercase tracking-wide text-zinc-500", className)}>
      {k ? (
        <button
          className="inline-flex items-center gap-1 hover:text-zinc-900 dark:hover:text-zinc-100"
          onClick={() => onSort({ key: k, dir: sort.key === k ? (sort.dir === 1 ? -1 : 1) : 1 })}
        >
          {children}
          {sort.key === k && (sort.dir === 1 ? <ArrowUp className="h-3 w-3" /> : <ArrowDown className="h-3 w-3" />)}
        </button>
      ) : (
        children
      )}
    </th>
  );

  return (
    <div className="panel overflow-x-auto">
      <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={onDragEnd}>
        <table className="w-full min-w-[1080px] border-collapse text-[13px]">
          <thead className="sticky top-0 z-10 border-b border-zinc-200 bg-zinc-50/95 backdrop-blur dark:border-zinc-800 dark:bg-zinc-900/95">
            <tr>
              <th className="w-8 px-2">
                <input
                  type="checkbox"
                  checked={allSelected}
                  onChange={() => onSelect(allSelected ? new Set() : new Set(ids))}
                  className="accent-accent-600"
                />
              </th>
              <Th k="position" className="w-10">#</Th>
              <Th k="dex" className="w-14">Dex</Th>
              <Th k="name">Carta</Th>
              <Th k="set">Coleção</Th>
              <Th k="status">Status</Th>
              <Th k="price">Preço ref.</Th>
              <Th k="paid" className="w-24">Pago</Th>
              <Th k="online">Online</Th>
              <Th className="w-[22%]">Notas</Th>
              <Th className="w-8"> </Th>
            </tr>
          </thead>
          <SortableContext items={ids} strategy={verticalListSortingStrategy} disabled={!canReorder}>
            <tbody>
              {items.map((c) =>
                isSlot(c) ? (
                  <SlotRow key={`slot-${c.dex}`} slot={c} href={slotHref?.(c)} />
                ) : (
                <Row
                  key={c.id}
                  card={c}
                  canReorder={canReorder}
                  selected={selected.has(c.id)}
                  onSelect={() => {
                    const next = new Set(selected);
                    if (next.has(c.id)) next.delete(c.id);
                    else next.add(c.id);
                    onSelect(next);
                  }}
                  onOpen={onOpen}
                  onToggleOwned={onToggleOwned}
                  onUpdate={onUpdate}
                />
                ),
              )}
            </tbody>
          </SortableContext>
        </table>
      </DndContext>
      {items.length === 0 && <div className="p-10 text-center text-[13px] text-zinc-400">Nenhuma carta com esses filtros.</div>}
    </div>
  );
}

function Row({
  card: c,
  canReorder,
  selected,
  onSelect,
  onOpen,
  onToggleOwned,
  onUpdate,
}: {
  card: Card;
  canReorder: boolean;
  selected: boolean;
  onSelect: () => void;
  onOpen: (c: Card) => void;
  onToggleOwned: (c: Card) => void;
  onUpdate: (c: Card, patch: Record<string, unknown>) => void;
}) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({ id: c.id, disabled: !canReorder });
  const online = c.catalog?.online_price;
  const review = ["ambiguous", "not_found", "pending"].includes(c.resolution_status);
  return (
    <tr
      ref={setNodeRef}
      style={{ transform: CSS.Translate.toString(transform), transition }}
      className={clsx(
        "group border-b border-zinc-100 last:border-0 hover:bg-zinc-50 dark:border-zinc-800/70 dark:hover:bg-zinc-800/40",
        selected && "bg-accent-50/60 dark:bg-accent-500/10",
        isDragging && "relative z-20 bg-white shadow-pop dark:bg-zinc-800",
      )}
    >
      <td className="px-2">
        <input type="checkbox" checked={selected} onChange={onSelect} className="accent-accent-600" />
      </td>
      <td className="px-1 text-[11px] tabular-nums text-zinc-400">
        <span className="flex items-center">
          {canReorder ? (
            <button className="cursor-grab touch-none text-zinc-300 hover:text-zinc-600 active:cursor-grabbing dark:text-zinc-600" {...attributes} {...listeners} title="Arraste para reordenar">
              <GripVertical className="h-4 w-4" />
            </button>
          ) : null}
          {c.position + 1}
        </span>
      </td>
      <td className="px-2 tabular-nums text-zinc-500">{dex(c.pokedex_number)}</td>
      <td className="px-2 py-1.5">
        <button onClick={() => onOpen(c)} className="flex items-center gap-2.5 text-left">
          <CardThumb card={c} className="w-8" />
          <span className="min-w-0">
            <span className="flex items-center gap-1.5 font-medium">
              {c.display_name}
              {review && <AlertTriangle className="h-3.5 w-3.5 text-amber-500" />}
            </span>
            <span className="flex flex-wrap gap-1 text-[11px] text-zinc-500">
              <span className="tabular-nums">{c.number_full ?? "?"}</span>
              {c.variant_tags.slice(0, 3).map((t) => (
                <span key={t} className="chip py-0">
                  {t}
                </span>
              ))}
            </span>
          </span>
        </button>
      </td>
      <td className="max-w-[180px] truncate px-2 text-zinc-600 dark:text-zinc-400" title={c.set_name_raw ?? ""}>
        <span className="chip mr-1">{c.set_code ?? c.set_alias}</span>
        {c.set_name}
      </td>
      <td className="px-2">
        <div className="flex items-center gap-1.5">
          <StatusPill card={c} size="sm" onClick={() => onToggleOwned(c)} />
          <PrintToggle card={c} onClick={() => onUpdate(c, { to_print: !c.to_print })} className="h-5 w-5" />
        </div>
      </td>
      <td className="px-2 tabular-nums" title={c.price_raw_note ?? ""}>
        {priceRange(c)}
      </td>
      <td className="px-1">
        <InlineMoney value={c.paid_price} onSave={(v) => onUpdate(c, { paid_price: v })} />
      </td>
      <td className="px-2 text-[12px] tabular-nums text-zinc-500" title={online?.updated ? `Atualizado em ${new Date(online.updated).toLocaleDateString("pt-BR")}` : ""}>
        {online ? (
          <>
            {online.cardmarket_avg != null && <div>{fmtEUR(online.cardmarket_avg)}</div>}
            {online.tcgplayer_market != null && <div>{fmtUSD(online.tcgplayer_market)}</div>}
          </>
        ) : (
          "—"
        )}
      </td>
      <td className="px-1">
        <InlineText value={c.notes} placeholder="Adicionar nota…" onSave={(v) => onUpdate(c, { notes: v })} />
      </td>
      <td />
    </tr>
  );
}

function SlotRow({ slot, href }: { slot: DexSlot; href?: string }) {
  return (
    <tr className="group border-b border-dashed border-zinc-200 text-zinc-400 last:border-0 dark:border-zinc-800">
      <td />
      <td />
      <td className="px-2 tabular-nums">{dex(slot.dex)}</td>
      <td className="px-2 py-1.5" colSpan={8}>
        <span className="flex items-center gap-2.5">
          <span className="flex w-8 justify-center">
            {slot.sprite ? (
              // eslint-disable-next-line @next/next/no-img-element
              <img src={slot.sprite} alt="" className="h-8 w-8 opacity-70 [image-rendering:pixelated]" loading="lazy" />
            ) : (
              <span className="text-[15px] font-semibold">?</span>
            )}
          </span>
          <span className="font-medium">{slot.name ?? "—"}</span>
          <span className="chip py-0">falta</span>
          {href && (
            <Link href={href} className="btn btn-ghost h-7 text-[12px] opacity-0 transition group-hover:opacity-100">
              <Plus className="h-3.5 w-3.5" /> Adicionar carta
            </Link>
          )}
        </span>
      </td>
    </tr>
  );
}

export function InlineText({ value, onSave, placeholder }: { value: string | null; onSave: (v: string | null) => void; placeholder?: string }) {
  const [v, setV] = useState(value ?? "");
  useEffect(() => setV(value ?? ""), [value]);
  return (
    <input
      className="input-inline"
      value={v}
      placeholder={placeholder}
      onChange={(e) => setV(e.target.value)}
      onBlur={() => v !== (value ?? "") && onSave(v.trim() || null)}
      onKeyDown={(e) => {
        if (e.key === "Enter") (e.target as HTMLInputElement).blur();
        if (e.key === "Escape") {
          setV(value ?? "");
          (e.target as HTMLInputElement).blur();
        }
      }}
    />
  );
}

export function InlineMoney({ value, onSave, placeholder = "R$ —" }: { value: number | null; onSave: (v: number | null) => void; placeholder?: string }) {
  const fmt = (n: number | null) => (n == null ? "" : n.toFixed(2).replace(".", ","));
  const [v, setV] = useState(fmt(value));
  const [focus, setFocus] = useState(false);
  useEffect(() => setV(fmt(value)), [value]);
  return (
    <input
      className="input-inline tabular-nums"
      value={focus ? v : value != null ? fmtBRL(value) : ""}
      placeholder={placeholder}
      inputMode="decimal"
      onFocus={() => setFocus(true)}
      onChange={(e) => setV(e.target.value)}
      onBlur={() => {
        setFocus(false);
        const parsed = parseBRNumber(v);
        if (parsed !== value) onSave(parsed);
      }}
      onKeyDown={(e) => e.key === "Enter" && (e.target as HTMLInputElement).blur()}
    />
  );
}
