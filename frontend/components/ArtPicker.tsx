"use client";

import clsx from "clsx";
import { Check, Loader2, Search, X } from "lucide-react";
import { useEffect, useState } from "react";
import useSWR from "swr";
import { api } from "@/lib/api";
import type { Candidate, Card } from "@/lib/types";
import { useToast } from "./Toast";

interface ArtsResponse {
  candidates: Candidate[];
  arts: Candidate[];
  term: string;
}

/** Modal para escolher a carta/arte correta no catálogo (candidatos do resolvedor + outras artes). */
export function ArtPicker({ card, onClose, onResolved }: { card: Card; onClose: () => void; onResolved: (c: Card) => void }) {
  const toast = useToast();
  const [q, setQ] = useState("");
  const [term, setTerm] = useState("");
  const [saving, setSaving] = useState<string | null>(null);
  const { data, isLoading } = useSWR<ArtsResponse>(`/api/cards/${card.id}/arts${term ? `?q=${encodeURIComponent(term)}` : ""}`);

  useEffect(() => {
    const t = setTimeout(() => setTerm(q.trim()), 300);
    return () => clearTimeout(t);
  }, [q]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const choose = async (cand: Candidate) => {
    setSaving(cand.card_id);
    try {
      const fresh = await api<Card>(`/api/cards/${card.id}/resolve`, { method: "POST", json: { card_cache_id: cand.card_id } });
      onResolved(fresh);
      toast(`Carta definida: ${cand.name} · ${cand.set_code ?? cand.set_id} ${cand.local_id}`);
      onClose();
    } catch (e) {
      toast((e as Error).message, "error");
    } finally {
      setSaving(null);
    }
  };

  const candidateIds = new Set((data?.candidates ?? []).map((c) => c.card_id));
  const others = (data?.arts ?? []).filter((a) => !candidateIds.has(a.card_id));

  return (
    <div className="fixed inset-0 z-[80] flex items-center justify-center bg-zinc-950/50 p-6 backdrop-blur-sm animate-fade-in" onMouseDown={onClose}>
      <div className="panel flex max-h-[88vh] w-full max-w-5xl flex-col overflow-hidden shadow-pop animate-pop-in" onMouseDown={(e) => e.stopPropagation()}>
        <div className="flex items-center gap-3 border-b border-zinc-200 px-5 py-3 dark:border-zinc-800">
          <div className="min-w-0">
            <div className="text-[15px] font-semibold">Escolher carta / arte</div>
            <div className="truncate text-[12px] text-zinc-500">{card.raw_name}</div>
          </div>
          <div className="relative ml-auto w-72">
            <Search className="pointer-events-none absolute left-2.5 top-2 h-4 w-4 text-zinc-400" />
            <input autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder={`Buscar outro nome (${data?.term ?? ""})`} className="input pl-8" />
          </div>
          <button className="btn btn-ghost btn-icon" onClick={onClose}>
            <X className="h-4 w-4" />
          </button>
        </div>
        <div className="flex-1 overflow-y-auto p-5">
          {isLoading && !data && (
            <div className="flex items-center justify-center py-16 text-zinc-400">
              <Loader2 className="h-5 w-5 animate-spin" />
            </div>
          )}
          {!term && !!data?.candidates.length && (
            <Section title="Sugestões do sistema" items={data.candidates} card={card} saving={saving} onChoose={choose} />
          )}
          {!!others.length && (
            <Section title={term ? `Resultados para “${term}”` : "Outras artes deste Pokémon"} items={others} card={card} saving={saving} onChoose={choose} />
          )}
          {data && !data.candidates.length && !others.length && (
            <p className="py-12 text-center text-[13px] text-zinc-400">
              Nada encontrado no catálogo. Tente outro nome — ou envie uma imagem própria pelo painel da carta.
            </p>
          )}
        </div>
      </div>
    </div>
  );
}

function Section({
  title,
  items,
  card,
  saving,
  onChoose,
}: {
  title: string;
  items: Candidate[];
  card: Card;
  saving: string | null;
  onChoose: (c: Candidate) => void;
}) {
  return (
    <section className="mb-6">
      <h3 className="label mb-3">{title}</h3>
      <div className="grid grid-cols-3 gap-4 sm:grid-cols-4 md:grid-cols-5 lg:grid-cols-6">
        {items.map((a) => {
          const current = a.card_id === card.catalog?.id;
          return (
            <button
              key={a.card_id}
              onClick={() => onChoose(a)}
              disabled={!!saving}
              className={clsx(
                "group rounded-xl p-1.5 text-left transition hover:bg-zinc-100 dark:hover:bg-zinc-800",
                current && "ring-2 ring-accent-500",
              )}
            >
              <div className="card-frame shadow-card">
                {a.image ? (
                  // eslint-disable-next-line @next/next/no-img-element
                  <img src={a.image} alt="" loading="lazy" className="h-full w-full object-cover" onError={(e) => (e.currentTarget.style.visibility = "hidden")} />
                ) : (
                  <div className="flex h-full items-center justify-center p-2 text-center text-[11px] text-zinc-400">sem imagem</div>
                )}
                {saving === a.card_id && (
                  <div className="absolute inset-0 flex items-center justify-center bg-white/60 dark:bg-black/50">
                    <Loader2 className="h-5 w-5 animate-spin" />
                  </div>
                )}
                {current && (
                  <span className="absolute right-1.5 top-1.5 rounded-full bg-accent-500 p-0.5 text-white">
                    <Check className="h-3 w-3" />
                  </span>
                )}
              </div>
              <div className="mt-1.5 truncate text-[12px] font-medium" title={a.name_local ?? undefined}>
                {a.name}
              </div>
              <div className="truncate text-[11px] text-zinc-500">
                {a.lang === "ja" && <span className="mr-1 rounded bg-rose-100 px-1 text-[9.5px] font-semibold text-rose-700 dark:bg-rose-950 dark:text-rose-300">JP</span>}
                {a.set_code ?? a.set_id} · {a.local_id}
                {a.printed_total ? `/${a.printed_total}` : ""}
              </div>
              <div className="truncate text-[10.5px] text-zinc-400">{a.set_name}</div>
              {a.score != null && (
                <div className="text-[10.5px] text-zinc-400">confiança {Math.round(a.score * 100)}%</div>
              )}
            </button>
          );
        })}
      </div>
    </section>
  );
}
