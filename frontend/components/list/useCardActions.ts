"use client";

import { useCallback } from "react";
import { useSWRConfig } from "swr";
import { patchCard } from "@/lib/api";
import type { Card, ListDetail } from "@/lib/types";
import { useToast } from "../Toast";

/** Atualizações otimistas de cartas dentro da lista aberta. */
export function useCardActions(listKey: string) {
  const { mutate } = useSWRConfig();
  const toast = useToast();

  const replace = useCallback(
    (card: Card) =>
      mutate<ListDetail>(
        listKey,
        (d) => (d ? { ...d, cards: d.cards.map((c) => (c.id === card.id ? { ...c, ...card } : c)) } : d),
        { revalidate: false },
      ),
    [listKey, mutate],
  );

  const update = useCallback(
    async (card: Card, patch: Record<string, unknown>) => {
      const optimistic = { ...card, ...patch } as Card;
      if ("status" in patch) optimistic.in_collection = patch.status === "owned" || (card.in_collection && card.list_kind !== "collection");
      replace(optimistic);
      try {
        const fresh = await patchCard(card.id, patch);
        replace(fresh);
        if (fresh.added_to_collection) toast("Adicionada à sua coleção ✓");
        else if (patch.status === "owned" && !fresh.in_collection)
          toast("Confirme qual é a carta (em Pendências ou “Trocar arte”) para que ela entre na coleção.", "info");
        if ("status" in patch || "to_print" in patch) mutate("/api/lists");
        return fresh;
      } catch (e) {
        replace(card);
        toast(`Não foi possível salvar: ${(e as Error).message}`, "error");
        return card;
      }
    },
    [replace, toast, mutate],
  );

  /** Clique no selo Tenho/Falta. */
  const toggleOwned = useCallback(
    async (card: Card) => {
      if (card.list_kind === "collection") return update(card, { status: card.status === "owned" ? "wanted" : "owned" });
      if (card.in_collection) {
        toast("Essa carta já está na sua lista de coleção — para desmarcar, faça por lá.", "info");
        return card;
      }
      return update(card, { status: "owned" });
    },
    [update, toast],
  );

  return { update, replace, toggleOwned };
}
