"use client";

import clsx from "clsx";
import useSWR from "swr";
import type { SpeciesData } from "@/lib/types";

/** Sprite em pixel art de um Pokémon (pelo nº da Pokédex), ampliado sem borrar; "?" enquanto não foi baixado. */
export function Sprite({ dex, src, className, title }: { dex: number; src?: string | null; className?: string; title?: string }) {
  const { data } = useSWR<SpeciesData>(src === undefined ? "/api/species" : null);
  const info = data?.species[dex - 1];
  const url = src === undefined ? info?.sprite : src;
  return url ? (
    // eslint-disable-next-line @next/next/no-img-element
    <img src={url} alt={info?.name ?? ""} title={title ?? info?.name ?? undefined} className={clsx("[image-rendering:pixelated]", className)} loading="lazy" />
  ) : (
    <span className={clsx("inline-flex items-center justify-center font-semibold text-zinc-300 dark:text-zinc-600", className)} title={title}>
      ?
    </span>
  );
}
