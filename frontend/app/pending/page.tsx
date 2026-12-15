"use client";

import clsx from "clsx";
import { ArrowLeftRight, CheckCheck, Inbox, Loader2, RefreshCw, Wand2 } from "lucide-react";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import useSWR, { useSWRConfig } from "swr";
import { ArtPicker } from "@/components/ArtPicker";
import { CardImage } from "@/components/CardImage";
import { useToast } from "@/components/Toast";
import { api, patchCard, startJob } from "@/lib/api";
import { RESOLUTION_LABEL, dex } from "@/lib/format";
import type { Candidate, Card, SetInfo } from "@/lib/types";

interface Unmapped {
  alias: string;
  set_name_raw: string | null;
  count: number;
}

export default function PendingPage() {
  const toast = useToast();
  const { mutate: globalMutate } = useSWRConfig();
  const { data: items, mutate } = useSWR<Card[]>("/api/pending");
  const { data: unmapped, mutate: mutateUnmapped } = useSWR<Unmapped[]>("/api/sets/unmapped");
  const { data: sets } = useSWR<SetInfo[]>("/api/sets");
  const [focus, setFocus] = useState(0);
  const [picking, setPicking] = useState<Card | null>(null);
  const [busy, setBusy] = useState<number | null>(null);

  const list = useMemo(() => items ?? [], [items]);
  const current = list[Math.min(focus, Math.max(list.length - 1, 0))];

  const done = (id: number) => {
    mutate(list.filter((c) => c.id !== id), { revalidate: false });
    globalMutate("/api/stats");
    globalMutate("/api/lists");
  };

  const choose = async (card: Card, cand: Candidate) => {
    setBusy(card.id);
    try {
      await api<Card>(`/api/cards/${card.id}/resolve`, { method: "POST", json: { card_cache_id: cand.card_id } });
      done(card.id);
      toast(`${card.display_name} → ${cand.set_code ?? cand.set_id} ${cand.local_id}`);
    } catch (e) {
      toast((e as Error).message, "error");
    } finally {
      setBusy(null);
    }
  };

  const markReviewed = async (card: Card) => {
    await patchCard(card.id, { resolution_status: "manual" });
    done(card.id);
    toast("Marcada como conferida (sem carta do catálogo)");
  };

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (picking) return;
      const t = e.target as HTMLElement;
      if (t && ["INPUT", "TEXTAREA", "SELECT"].includes(t.tagName)) return;
      if (!current) return;
      if (e.key === "j" || e.key === "ArrowDown") {
        e.preventDefault();
        setFocus((f) => Math.min(f + 1, list.length - 1));
      } else if (e.key === "k" || e.key === "ArrowUp") {
        e.preventDefault();
        setFocus((f) => Math.max(f - 1, 0));
      } else if (e.key === "Enter" && current.candidates?.[0]) choose(current, current.candidates[0]);
      else if (/^[1-6]$/.test(e.key) && current.candidates?.[Number(e.key) - 1]) choose(current, current.candidates[Number(e.key) - 1]);
      else if (e.key === "o") setPicking(current);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  useEffect(() => {
    document.getElementById(`pending-${current?.id}`)?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }, [current?.id]);

  return (
    <div className="mx-auto max-w-6xl px-8 py-8">
      <header className="mb-6 flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-semibold tracking-tight">
            <Inbox className="h-6 w-6" /> Pendências
          </h1>
          <p className="mt-1 text-[13px] text-zinc-500">
            Cartas que o sistema não identificou sozinho. Escolha a sugestão certa e a imagem e os preços são baixados na hora.
          </p>
        </div>
        <button
          className="btn"
          onClick={async () => {
            await startJob("retry");
            toast("Tentando resolver de novo em segundo plano…", "info");
          }}
        >
          <RefreshCw className="h-3.5 w-3.5" /> Tentar de novo
        </button>
      </header>

      {!!unmapped?.length && (
        <section className="panel mb-6 p-4">
          <h2 className="flex items-center gap-2 text-[14px] font-semibold">
            <Wand2 className="h-4 w-4 text-accent-500" /> Coleções sem mapeamento
          </h2>
          <p className="mt-0.5 text-[12.5px] text-zinc-500">
            Associe o setId usado nas suas listas a uma coleção oficial — todas as cartas com esse setId serão refeitas.
          </p>
          <div className="mt-3 divide-y divide-zinc-100 dark:divide-zinc-800">
            {unmapped.map((u) => (
              <AliasRow
                key={u.alias}
                u={u}
                sets={sets ?? []}
                onSaved={() => {
                  mutateUnmapped();
                  toast(`“${u.alias}” mapeado. Refazendo ${u.count} cartas…`, "info");
                }}
              />
            ))}
          </div>
        </section>
      )}

      {!items && (
        <div className="flex justify-center py-20 text-zinc-400">
          <Loader2 className="h-5 w-5 animate-spin" />
        </div>
      )}
      {items && list.length === 0 && (
        <div className="panel flex flex-col items-center gap-2 py-16 text-center">
          <CheckCheck className="h-8 w-8 text-emerald-500" />
          <div className="text-[15px] font-semibold">Tudo conferido!</div>
          <p className="text-[13px] text-zinc-500">Nenhuma carta aguardando identificação.</p>
        </div>
      )}

      {list.length > 0 && (
        <p className="mb-3 text-[12px] text-zinc-400">
          {list.length} cartas · <span className="kbd">J</span>/<span className="kbd">K</span> navegar · <span className="kbd">1</span>–<span className="kbd">6</span> escolher ·{" "}
          <span className="kbd">Enter</span> 1ª sugestão · <span className="kbd">O</span> outras opções
        </p>
      )}
      <div className="space-y-3">
        {list.map((c, i) => (
          <div
            id={`pending-${c.id}`}
            key={c.id}
            onClick={() => setFocus(i)}
            className={clsx("panel flex gap-4 p-4 transition", current?.id === c.id && "ring-2 ring-accent-500/60")}
          >
            <div className="w-24 shrink-0">
              <CardImage card={c} />
            </div>
            <div className="w-64 shrink-0">
              <div className="text-[12px] tabular-nums text-zinc-400">{dex(c.pokedex_number)}</div>
              <div className="text-[14px] font-semibold leading-tight">{c.display_name}</div>
              <div className="mt-1 text-[12px] text-zinc-500">
                Nº {c.number_full ?? "?"} · <span className="chip">{c.set_alias}</span>
              </div>
              <div className="mt-0.5 text-[12px] text-zinc-400">{c.set_name_raw}</div>
              <div className="mt-2 flex flex-wrap gap-1">
                <span className="chip border-amber-500/30 bg-amber-500/10 text-amber-700 dark:text-amber-300">{RESOLUTION_LABEL[c.resolution_status]}</span>
                <Link href={`/lists/${c.list_id}?card=${c.id}`} className="chip hover:underline">
                  {c.list_name}
                </Link>
              </div>
              <div className="mt-3 flex flex-wrap gap-1.5">
                <button className="btn h-7" onClick={() => setPicking(c)}>
                  <ArrowLeftRight className="h-3.5 w-3.5" /> Outras opções
                </button>
                <button className="btn btn-ghost h-7" onClick={() => markReviewed(c)} title="Sem equivalente no catálogo (ex.: carta chinesa). Você pode enviar uma imagem própria no painel da carta.">
                  Marcar conferida
                </button>
              </div>
            </div>
            <div className="min-w-0 flex-1">
              {c.candidates?.length ? (
                <div className="flex gap-3 overflow-x-auto pb-1">
                  {c.candidates.slice(0, 6).map((cand, k) => (
                    <button
                      key={cand.card_id}
                      disabled={busy === c.id}
                      onClick={() => choose(c, cand)}
                      className="group w-[104px] shrink-0 rounded-lg p-1 text-left hover:bg-zinc-100 dark:hover:bg-zinc-800"
                    >
                      <div className="card-frame">
                        {cand.image ? (
                          // eslint-disable-next-line @next/next/no-img-element
                          <img src={cand.image} alt="" loading="lazy" className="h-full w-full object-cover" onError={(e) => (e.currentTarget.style.visibility = "hidden")} />
                        ) : (
                          <div className="flex h-full items-center justify-center text-[10px] text-zinc-400">sem imagem</div>
                        )}
                        <span className="absolute left-1 top-1 rounded bg-zinc-900/80 px-1 text-[10px] font-semibold text-white">{k + 1}</span>
                      </div>
                      <div className="mt-1 truncate text-[11.5px] font-medium">{cand.name}</div>
                      <div className="truncate text-[10.5px] text-zinc-500">
                        {cand.set_code ?? cand.set_id} {cand.local_id}
                        {cand.printed_total ? `/${cand.printed_total}` : ""}
                      </div>
                      <div className="truncate text-[10px] text-zinc-400">{cand.set_name}</div>
                    </button>
                  ))}
                </div>
              ) : (
                <div className="flex h-full items-center text-[12.5px] text-zinc-400">
                  Sem sugestões automáticas — use “Outras opções” para buscar pelo nome, ou envie uma imagem própria.
                </div>
              )}
            </div>
          </div>
        ))}
      </div>

      {picking && (
        <ArtPicker
          card={picking}
          onClose={() => setPicking(null)}
          onResolved={(c) => {
            done(c.id);
          }}
        />
      )}
    </div>
  );
}

function AliasRow({ u, sets, onSaved }: { u: Unmapped; sets: SetInfo[]; onSaved: () => void }) {
  const toast = useToast();
  const [value, setValue] = useState("");
  const options = useMemo(
    () => sets.map((s) => ({ id: s.id, label: `${s.name}${s.name !== s.name_en ? ` / ${s.name_en}` : ""} · ${s.code ?? s.id} (${s.printed_total ?? "?"})` })),
    [sets],
  );
  const save = async () => {
    const match = options.find((o) => o.label === value || o.id === value);
    if (!match) {
      toast("Escolha uma coleção da lista", "error");
      return;
    }
    await api("/api/sets/aliases", { method: "POST", json: { alias: u.alias, set_id: match.id } });
    onSaved();
  };
  return (
    <div className="flex flex-wrap items-center gap-3 py-2.5">
      <span className="chip font-mono">{u.alias}</span>
      <span className="min-w-0 flex-1 truncate text-[13px] text-zinc-600 dark:text-zinc-400">
        {u.set_name_raw} · {u.count} {u.count === 1 ? "carta" : "cartas"}
      </span>
      <input list={`sets-${u.alias}`} className="input w-96" placeholder="Buscar coleção oficial…" value={value} onChange={(e) => setValue(e.target.value)} />
      <datalist id={`sets-${u.alias}`}>
        {options.map((o) => (
          <option key={o.id} value={o.label} />
        ))}
      </datalist>
      <button className="btn btn-primary" onClick={save}>
        Mapear
      </button>
    </div>
  );
}
