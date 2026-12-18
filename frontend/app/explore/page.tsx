"use client";

import clsx from "clsx";
import { ArrowLeft, Check, Loader2, Plus, Search } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useMemo, useState } from "react";
import useSWR, { useSWRConfig } from "swr";
import { useToast } from "@/components/Toast";
import { api } from "@/lib/api";
import type { CatalogResult, ListSummary, SetInfo } from "@/lib/types";

export default function ExplorePage() {
  return (
    <Suspense>
      <ExploreInner />
    </Suspense>
  );
}

function ExploreInner() {
  const search = useSearchParams();
  const fromList = Number(search.get("list")) || null;
  const toast = useToast();
  const { mutate } = useSWRConfig();
  const [q, setQ] = useState(() => search.get("q") ?? ""); // ?q= vem do espaço vazio de uma coleção
  const [setId, setSetId] = useState("");
  const [debounced, setDebounced] = useState({ q: "", set: "" });
  const [target, setTarget] = useState<number | "">("");
  const [added, setAdded] = useState<Record<string, boolean>>({});
  const [adding, setAdding] = useState<string | null>(null);
  const { data: lists } = useSWR<ListSummary[]>("/api/lists");
  const { data: sets } = useSWR<SetInfo[]>("/api/sets");

  useEffect(() => {
    const t = setTimeout(() => setDebounced({ q: q.trim(), set: setId }), 250);
    return () => clearTimeout(t);
  }, [q, setId]);
  // destino: a lista de onde você veio (?list=) > a última escolhida > a primeira; sempre uma lista que existe
  useEffect(() => {
    if (!lists?.length) return;
    if (target !== "" && lists.some((l) => l.id === target)) return;
    const saved = Number(localStorage.getItem("explore-target"));
    const pick = [fromList, saved].find((id) => id && lists.some((l) => l.id === id));
    setTarget(pick ?? lists[0].id);
  }, [lists, target, fromList]);
  const targetName = lists?.find((l) => l.id === target)?.name;

  const params = new URLSearchParams();
  if (debounced.q) params.set("q", debounced.q);
  if (debounced.set) params.set("set", debounced.set);
  params.set("limit", "120");
  const searchKey = debounced.q || debounced.set ? `/api/catalog/search?${params}` : null;
  const { data, isLoading } = useSWR<{ results: CatalogResult[] }>(searchKey);

  const setsBySeries = useMemo(() => {
    const m = new Map<string, SetInfo[]>();
    (sets ?? []).forEach((s) => {
      const k = s.series ?? "Outras";
      m.set(k, [...(m.get(k) ?? []), s]);
    });
    return [...m.entries()];
  }, [sets]);

  const add = async (r: CatalogResult) => {
    if (!target) return toast("Escolha uma lista de destino", "error");
    setAdding(r.id);
    try {
      await api(`/api/lists/${target}/cards`, { method: "POST", json: { card_cache_id: r.id } });
      setAdded((a) => ({ ...a, [`${target}:${r.id}`]: true }));
      mutate("/api/lists");
      mutate(`/api/lists/${target}`);
      toast(`${r.name} adicionada a ${targetName}`);
    } catch (e) {
      toast((e as Error).message, "error");
    } finally {
      setAdding(null);
    }
  };

  return (
    <div className="mx-auto max-w-[1400px] px-8 py-8">
      <header className="mb-6">
        {fromList && lists?.some((l) => l.id === fromList) && (
          <Link href={`/lists/${fromList}`} className="mb-2 inline-flex items-center gap-1 text-[12.5px] text-zinc-500 hover:text-zinc-900 dark:hover:text-zinc-100">
            <ArrowLeft className="h-3.5 w-3.5" /> Voltar para {lists.find((l) => l.id === fromList)?.name}
          </Link>
        )}
        <h1 className="text-2xl font-semibold tracking-tight">
          {fromList && targetName ? `Adicionar cartas a ${targetName}` : "Explorador de Cartas"}
        </h1>
        <p className="mt-1 text-[13px] text-zinc-500">
          Busca no catálogo local (TCGdex, PokemonTCG Data e coleções japonesas). Tente “Charizard”, “#006”, “094/202” ou escolha uma coleção.
        </p>
      </header>

      <div className="sticky top-0 z-10 -mx-8 mb-6 flex flex-wrap items-center gap-2 bg-zinc-50/85 px-8 py-3 backdrop-blur dark:bg-zinc-950/85">
        <div className="relative w-80">
          <Search className="pointer-events-none absolute left-2.5 top-2 h-4 w-4 text-zinc-400" />
          <input autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder="Nome, #dex ou número…" className="input pl-8" />
        </div>
        <select className="input w-80" value={setId} onChange={(e) => setSetId(e.target.value)}>
          <option value="">Todas as coleções</option>
          {setsBySeries.map(([series, ss]) => (
            <optgroup key={series} label={series}>
              {ss.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name} · {s.code ?? s.id} ({s.printed_total ?? "?"})
                </option>
              ))}
            </optgroup>
          ))}
        </select>
        <div className="ml-auto flex items-center gap-2 text-[12.5px] text-zinc-500">
          Adicionar em
          <select
            className="input w-56"
            value={target}
            onChange={(e) => {
              setTarget(Number(e.target.value));
              localStorage.setItem("explore-target", e.target.value);
            }}
          >
            {lists?.map((l) => (
              <option key={l.id} value={l.id}>
                {l.name}
              </option>
            ))}
          </select>
        </div>
      </div>

      {!searchKey && (
        <div className="py-20 text-center text-[13px] text-zinc-400">Digite algo para buscar entre {sets ? "as " + sets.length + " coleções" : "as coleções"} do catálogo.</div>
      )}
      {isLoading && (
        <div className="flex justify-center py-20 text-zinc-400">
          <Loader2 className="h-5 w-5 animate-spin" />
        </div>
      )}
      {data && data.results.length === 0 && <div className="py-20 text-center text-[13px] text-zinc-400">Nenhuma carta encontrada.</div>}

      <div className="grid grid-cols-2 gap-5 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-6 xl:grid-cols-7">
        {data?.results.map((r) => (
          <div key={r.id} className="group">
            <div className="card-frame shadow-card">
              {r.image ? (
                // eslint-disable-next-line @next/next/no-img-element
                <img src={r.image} alt="" loading="lazy" className="h-full w-full object-cover" onError={(e) => (e.currentTarget.style.visibility = "hidden")} />
              ) : (
                <div className="flex h-full items-center justify-center p-2 text-center text-[11px] text-zinc-400">sem imagem</div>
              )}
              <button
                onClick={() => add(r)}
                disabled={adding === r.id}
                className={clsx(
                  "absolute bottom-2 right-2 inline-flex h-8 items-center gap-1 rounded-full px-3 text-[12px] font-medium shadow-pop transition",
                  added[`${target}:${r.id}`]
                    ? "bg-emerald-500 text-white"
                    : "bg-white text-zinc-900 opacity-0 hover:bg-zinc-100 group-hover:opacity-100 dark:bg-zinc-900 dark:text-white",
                )}
              >
                {adding === r.id ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : added[`${target}:${r.id}`] ? <Check className="h-3.5 w-3.5" /> : <Plus className="h-3.5 w-3.5" />}
                {added[`${target}:${r.id}`] ? "Adicionada" : "Adicionar"}
              </button>
            </div>
            <div className="mt-1.5 truncate text-[12.5px] font-medium">{r.name}</div>
            <div className="truncate text-[11.5px] text-zinc-500">
              {r.lang === "ja" && <span className="mr-1 rounded bg-rose-100 px-1 text-[9.5px] font-semibold text-rose-700 dark:bg-rose-950 dark:text-rose-300">JP</span>}
              {r.set_code ?? r.set_id} · {r.local_id}
              {r.printed_total ? `/${r.printed_total}` : ""}
            </div>
            <div className="truncate text-[11px] text-zinc-400">
              {r.set_name}
              {r.rarity ? ` · ${r.rarity}` : ""}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
