"use client";

import clsx from "clsx";
import { useState } from "react";
import { dex } from "@/lib/format";
import type { Card } from "@/lib/types";

type CardLike = Pick<Card, "image_url" | "display_name" | "pokedex_number" | "number_full" | "set_code">;

/** Imagem da carta na proporção oficial 63×88, com placeholder elegante quando não houver arte. */
export function CardImage({
  card,
  className,
  dim = false,
  priority = false,
}: {
  card: CardLike;
  className?: string;
  dim?: boolean;
  priority?: boolean;
}) {
  const [failed, setFailed] = useState(false);
  const src = !failed ? card.image_url : null;
  return (
    <div className={clsx("card-frame shadow-card", className)}>
      {src ? (
        // eslint-disable-next-line @next/next/no-img-element
        <img
          src={src}
          alt={card.display_name}
          loading={priority ? "eager" : "lazy"}
          decoding="async"
          onError={() => setFailed(true)}
          className={clsx("h-full w-full object-cover transition duration-300", dim && "opacity-55 grayscale-[.75] group-hover:opacity-90 group-hover:grayscale-0")}
        />
      ) : (
        <Placeholder card={card} dim={dim} />
      )}
    </div>
  );
}

function Placeholder({ card, dim }: { card: CardLike; dim: boolean }) {
  return (
    <div
      className={clsx(
        "flex h-full w-full flex-col items-center justify-center gap-1 bg-gradient-to-br from-zinc-100 to-zinc-200 p-2 text-center dark:from-zinc-800 dark:to-zinc-900",
        dim && "opacity-70",
      )}
    >
      <span className="text-[clamp(14px,2.2vw,22px)] font-bold tabular-nums text-zinc-400 dark:text-zinc-500">
        {dex(card.pokedex_number) || "?"}
      </span>
      <span className="line-clamp-2 text-[11px] font-medium leading-tight text-zinc-600 dark:text-zinc-300">{card.display_name}</span>
      <span className="text-[10px] text-zinc-400">
        {card.set_code} {card.number_full}
      </span>
    </div>
  );
}

export function CardThumb({ card, className }: { card: CardLike; className?: string }) {
  return (
    <div className={clsx("aspect-card shrink-0 overflow-hidden rounded-[3px] bg-zinc-200 dark:bg-zinc-800", className)}>
      {card.image_url ? (
        // eslint-disable-next-line @next/next/no-img-element
        <img src={card.image_url} alt="" loading="lazy" className="h-full w-full object-cover" />
      ) : (
        <div className="flex h-full items-center justify-center text-[8px] text-zinc-400">{card.pokedex_number ?? "?"}</div>
      )}
    </div>
  );
}
