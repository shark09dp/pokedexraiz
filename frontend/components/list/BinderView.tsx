"use client";

import {
  DndContext,
  DragOverlay,
  KeyboardSensor,
  PointerSensor,
  closestCenter,
  useSensor,
  useSensors,
  type DragEndEvent,
  type DragStartEvent,
} from "@dnd-kit/core";
import { SortableContext, rectSortingStrategy, sortableKeyboardCoordinates, useSortable } from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";
import clsx from "clsx";
import { AlertTriangle, ChevronLeft, ChevronRight } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { dex } from "@/lib/format";
import type { Card } from "@/lib/types";
import { CardImage } from "../CardImage";
import { PrintToggle, StatusPill } from "./StatusPill";

interface Props {
  cards: Card[];
  perPage: 9 | 12;
  canReorder: boolean;
  onOpen: (c: Card) => void;
  onToggleOwned: (c: Card) => void;
  onTogglePrint: (c: Card) => void;
  onReorder: (activeId: number, overId: number) => void;
}

export function BinderView({ cards, perPage, canReorder, onOpen, onToggleOwned, onTogglePrint, onReorder }: Props) {
  const cols = perPage === 9 ? 3 : 4;
  const pages = useMemo(() => {
    const out: Card[][] = [];
    for (let i = 0; i < cards.length; i += perPage) out.push(cards.slice(i, i + perPage));
    return out.length ? out : [[]];
  }, [cards, perPage]);
  const [spread, setSpread] = useState(0); // índice da página esquerda (par)
  const [wide, setWide] = useState(true);
  const [dragging, setDragging] = useState<Card | null>(null);

  useEffect(() => {
    const mq = window.matchMedia("(min-width: 1280px)");
    const on = () => setWide(mq.matches);
    on();
    mq.addEventListener("change", on);
    return () => mq.removeEventListener("change", on);
  }, []);

  const step = wide ? 2 : 1;
  const maxStart = Math.max(0, Math.floor((pages.length - 1) / step) * step);
  const start = Math.min(spread - (spread % step), maxStart);
  const visible = pages.slice(start, start + step);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement;
      if (t && ["INPUT", "TEXTAREA", "SELECT"].includes(t.tagName)) return;
      if (document.querySelector("[data-drawer-open]")) return;
      if (e.key === "ArrowRight") setSpread((s) => Math.min(s + step, maxStart));
      if (e.key === "ArrowLeft") setSpread((s) => Math.max(s - step, 0));
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [step, maxStart]);

  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 6 } }),
    useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates }),
  );
  const visibleIds = visible.flat().map((c) => c.id);

  const onDragStart = (e: DragStartEvent) => setDragging(cards.find((c) => c.id === e.active.id) ?? null);
  const onDragEnd = (e: DragEndEvent) => {
    setDragging(null);
    if (e.over && e.active.id !== e.over.id) onReorder(Number(e.active.id), Number(e.over.id));
  };

  return (
    <div>
      <DndContext sensors={sensors} collisionDetection={closestCenter} onDragStart={onDragStart} onDragEnd={onDragEnd} onDragCancel={() => setDragging(null)}>
        <SortableContext items={visibleIds} strategy={rectSortingStrategy} disabled={!canReorder}>
          <div className={clsx("grid gap-6", wide ? "grid-cols-2" : "grid-cols-1")}>
            {visible.map((page, pi) => (
              <div
                key={start + pi}
                className="relative rounded-2xl border border-zinc-200 bg-gradient-to-b from-zinc-100 to-zinc-200/70 p-4 shadow-inner dark:border-zinc-800 dark:from-zinc-900 dark:to-zinc-900/60"
              >
                <div className={clsx("grid gap-3", cols === 3 ? "grid-cols-3" : "grid-cols-4")}>
                  {Array.from({ length: perPage }).map((_, i) => {
                    const card = page[i];
                    return card ? (
                      <Pocket
                        key={card.id}
                        card={card}
                        canReorder={canReorder}
                        onOpen={onOpen}
                        onToggleOwned={onToggleOwned}
                        onTogglePrint={onTogglePrint}
                      />
                    ) : (
                      <div key={`empty-${i}`} className="aspect-card rounded-[4.5%/3.2%] border border-dashed border-zinc-300/80 dark:border-zinc-700/60" />
                    );
                  })}
                </div>
                <div className="mt-3 text-center text-[11px] tabular-nums text-zinc-400">Página {start + pi + 1}</div>
              </div>
            ))}
          </div>
        </SortableContext>
        <DragOverlay>{dragging ? <CardImage card={dragging} className="rotate-2 shadow-pop" /> : null}</DragOverlay>
      </DndContext>

      <div className="mt-5 flex items-center justify-center gap-3">
        <button className="btn btn-icon" disabled={start === 0} onClick={() => setSpread(Math.max(start - step, 0))}>
          <ChevronLeft className="h-4 w-4" />
        </button>
        <div className="flex max-w-[60%] flex-wrap justify-center gap-1">
          {pages.map((_, i) =>
            i % step === 0 ? (
              <button
                key={i}
                onClick={() => setSpread(i)}
                className={clsx(
                  "h-6 min-w-6 rounded-md px-1.5 text-[11px] tabular-nums",
                  i === start ? "bg-zinc-900 text-white dark:bg-white dark:text-zinc-900" : "text-zinc-500 hover:bg-zinc-200 dark:hover:bg-zinc-800",
                )}
              >
                {step === 2 ? `${i + 1}–${Math.min(i + 2, pages.length)}` : i + 1}
              </button>
            ) : null,
          )}
        </div>
        <button className="btn btn-icon" disabled={start >= maxStart} onClick={() => setSpread(Math.min(start + step, maxStart))}>
          <ChevronRight className="h-4 w-4" />
        </button>
      </div>
      <p className="mt-2 text-center text-[11px] text-zinc-400">
        Use <span className="kbd">←</span> <span className="kbd">→</span> para virar as páginas
        {canReorder ? " · arraste para reordenar" : " · limpe os filtros para reordenar"}
      </p>
    </div>
  );
}

function Pocket({
  card,
  canReorder,
  onOpen,
  onToggleOwned,
  onTogglePrint,
}: {
  card: Card;
  canReorder: boolean;
  onOpen: (c: Card) => void;
  onToggleOwned: (c: Card) => void;
  onTogglePrint: (c: Card) => void;
}) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({ id: card.id, disabled: !canReorder });
  const needsReview = ["ambiguous", "not_found", "pending"].includes(card.resolution_status);
  return (
    <div
      ref={setNodeRef}
      style={{ transform: CSS.Transform.toString(transform), transition }}
      className={clsx("group relative", isDragging && "opacity-30")}
      {...attributes}
      {...listeners}
    >
      <button type="button" onClick={() => onOpen(card)} className="block w-full text-left focus:outline-none" title={card.raw_name}>
        <CardImage card={card} dim={!card.in_collection} className="transition duration-200 group-hover:-translate-y-0.5 group-hover:shadow-pop" />
      </button>
      {/* selos ficam na parte de baixo da arte para não cobrir o nome impresso da carta */}
      <div className="pointer-events-none absolute inset-x-1.5 bottom-8 flex items-end justify-between">
        <span className={clsx("pointer-events-auto transition", card.in_collection ? "opacity-100" : "opacity-0 group-hover:opacity-100")}>
          <StatusPill card={card} size="sm" onClick={() => onToggleOwned(card)} />
        </span>
        <span className={clsx("pointer-events-auto transition", card.to_print ? "opacity-100" : "opacity-0 group-hover:opacity-100")}>
          <PrintToggle card={card} onClick={() => onTogglePrint(card)} className="h-5 w-5" />
        </span>
      </div>
      {needsReview && (
        <span className="absolute right-1.5 top-1.5 rounded-full bg-amber-500 p-1 text-white shadow" title="Precisa confirmar a carta">
          <AlertTriangle className="h-3 w-3" />
        </span>
      )}
      <div className="mt-1.5 flex items-baseline justify-between gap-1 px-0.5 text-[11px] leading-tight">
        <span className="truncate font-medium">
          <span className="tabular-nums text-zinc-400">{dex(card.pokedex_number)}</span> {card.display_name}
        </span>
        <span className="shrink-0 tabular-nums text-zinc-400">{card.card_number}</span>
      </div>
    </div>
  );
}
