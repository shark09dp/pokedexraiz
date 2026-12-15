"use client";

import clsx from "clsx";
import { Check, Circle, Printer } from "lucide-react";
import type { Card } from "@/lib/types";

export function StatusPill({ card, onClick, size = "md" }: { card: Card; onClick?: () => void; size?: "sm" | "md" }) {
  const have = card.in_collection;
  return (
    <button
      type="button"
      onClick={(e) => {
        e.stopPropagation();
        onClick?.();
      }}
      title={have ? "Tenho — clique para desmarcar" : "Falta — clique para marcar como adquirida"}
      className={clsx(
        "inline-flex items-center gap-1 rounded-full border font-medium transition",
        size === "sm" ? "h-5 px-1.5 text-[10.5px]" : "h-6 px-2 text-[11.5px]",
        have
          ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-700 hover:bg-emerald-500/20 dark:text-emerald-300"
          : "border-zinc-300 bg-white text-zinc-500 hover:border-zinc-400 hover:text-zinc-700 dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-400 dark:hover:text-zinc-200",
      )}
    >
      {have ? <Check className="h-3 w-3" strokeWidth={3} /> : <Circle className="h-3 w-3" />}
      {have ? "Tenho" : "Falta"}
    </button>
  );
}

export function PrintToggle({ card, onClick, className }: { card: Card; onClick: () => void; className?: string }) {
  return (
    <button
      type="button"
      onClick={(e) => {
        e.stopPropagation();
        onClick();
      }}
      title={card.to_print ? "Marcada para imprimir" : "Marcar para imprimir"}
      className={clsx(
        "inline-flex h-6 w-6 items-center justify-center rounded-full border transition",
        card.to_print
          ? "border-accent-500/40 bg-accent-500 text-white"
          : "border-zinc-300 bg-white/90 text-zinc-400 hover:text-zinc-700 dark:border-zinc-700 dark:bg-zinc-900/90 dark:hover:text-zinc-200",
        className,
      )}
    >
      <Printer className="h-3 w-3" />
    </button>
  );
}
