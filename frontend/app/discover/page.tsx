"use client";

import clsx from "clsx";
import { Check, Eye, Loader2, Pencil, Sparkles } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import useSWR, { useSWRConfig } from "swr";
import { Modal } from "@/components/Modal";
import { Sprite } from "@/components/Sprite";
import { TasteForm } from "@/components/taste/TasteForm";
import { useToast } from "@/components/Toast";
import { api } from "@/lib/api";
import type { CatalogResult, Job, ListSummary, Suggestion, Taste } from "@/lib/types";

interface Picked {
  exclude: string[];
  create_collection: boolean;
}

export default function DiscoverPage() {
  const router = useRouter();
  const toast = useToast();
  const { mutate: globalMutate } = useSWRConfig();
  const { data: jobs } = useSWR<Job[]>("/api/jobs");
  const preparing = !!jobs?.some((j) => j.kind === "taste" && (j.status === "running" || j.status === "queued"));
  const { data, mutate, isLoading } = useSWR<{ taste: Taste | null; suggestions: Suggestion[] }>("/api/suggestions", {
    refreshInterval: preparing ? 4000 : 0,
  });
  const { data: lists } = useSWR<ListSummary[]>("/api/lists");
  const collections = lists?.filter((l) => l.kind === "collection") ?? [];
  const [editing, setEditing] = useState(false);
  const [picked, setPicked] = useState<Record<string, Picked>>({});
  const [preview, setPreview] = useState<Suggestion | null>(null);
  const [collectionId, setCollectionId] = useState<number | "">("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!preparing) mutate(); // a preparação terminou: sugestões com os dados novos
  }, [preparing, mutate]);
  useEffect(() => {
    if (collectionId === "" && collections.length) setCollectionId(collections[0].id);
  }, [collections, collectionId]);

  const suggestions = useMemo(() => data?.suggestions ?? [], [data]);
  const chosen = suggestions.filter((s) => picked[s.key]);
  const total = chosen.reduce((n, s) => n + s.count - picked[s.key].exclude.length, 0);

  const toggle = (s: Suggestion) =>
    setPicked((p) => {
      const next = { ...p };
      if (next[s.key]) delete next[s.key];
      else next[s.key] = { exclude: [], create_collection: false };
      return next;
    });

  const apply = async () => {
    setBusy(true);
    try {
      const r = await api<{ lists: { id: number; name: string }[] }>("/api/suggestions/apply", {
        method: "POST",
        json: {
          collection_id: collectionId || null,
          items: chosen.map((s) => ({ key: s.key, exclude: picked[s.key].exclude, create_collection: picked[s.key].create_collection })),
        },
      });
      globalMutate("/api/lists");
      globalMutate("/api/jobs");
      toast(`${r.lists.length} lista(s) de desejos criada(s). As imagens chegam em seguida.`);
      setPicked({});
      if (r.lists.length === 1) router.push(`/lists/${r.lists[0].id}`);
      else mutate();
    } catch (e) {
      toast((e as Error).message, "error");
    } finally {
      setBusy(false);
    }
  };

  if (isLoading || !data)
    return (
      <div className="flex justify-center py-24 text-zinc-400">
        <Loader2 className="h-5 w-5 animate-spin" />
      </div>
    );

  if (!data.taste || editing)
    return (
      <div className="mx-auto max-w-3xl px-8 py-8">
        <h1 className="flex items-center gap-2 text-2xl font-semibold tracking-tight">
          <Sparkles className="h-5 w-5 text-accent-500" /> {data.taste ? "Meu gosto" : "Para você"}
        </h1>
        <p className="mb-6 mt-1 text-[13px] text-zinc-500">
          Conte quais Pokémon você mais gosta e o seu estilo: o app sugere coleções com cartas do catálogo, e você transforma as que quiser em
          listas de desejos.
        </p>
        <div className="panel p-6">
          <TasteForm
            initial={data.taste}
            onCancel={data.taste ? () => setEditing(false) : undefined}
            onSaved={() => {
              setEditing(false);
              setPicked({});
              mutate();
              globalMutate("/api/jobs");
            }}
          />
        </div>
      </div>
    );

  return (
    <div className="mx-auto max-w-[1500px] px-8 py-6 pb-28">
      <header className="mb-6 flex flex-wrap items-end justify-between gap-4">
        <div className="flex items-end gap-4">
          <div className="flex items-end">
            {data.taste.favorites.map((d, i) => (
              <Sprite key={d} dex={d} className={clsx(i === 0 ? "h-24 w-24 text-4xl" : "-ml-4 h-16 w-16 text-2xl")} />
            ))}
          </div>
          <div className="pb-2">
            <h1 className="text-2xl font-semibold tracking-tight">Para você</h1>
            <p className="text-[13px] text-zinc-500">
              {suggestions.length} sugestões de coleção pelo seu gosto
              {preparing && " · preparando dados das cartas dos seus favoritos…"}
            </p>
          </div>
        </div>
        <button className="btn" onClick={() => setEditing(true)}>
          <Pencil className="h-3.5 w-3.5" /> Editar meu gosto
        </button>
      </header>

      {suggestions.length === 0 && (
        <div className="panel p-10 text-center text-[13px] text-zinc-500">
          Nenhuma sugestão com esses filtros. Tente afrouxar o estilo, a era ou o orçamento
          {preparing ? ", ou espere a preparação dos dados terminar" : ""}.
        </div>
      )}

      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        {suggestions.map((s) => {
          const p = picked[s.key];
          return (
            <div key={s.key} className={clsx("panel flex flex-col p-4 transition", p && "ring-2 ring-accent-500")}>
              <div className="flex items-start gap-3">
                <div className="flex shrink-0 items-end">
                  {s.sprites.map((sp, i) => (
                    <Sprite key={sp.dex} dex={sp.dex} src={sp.sprite} className={clsx("h-12 w-12 text-xl", i > 0 && "-ml-3")} />
                  ))}
                </div>
                <div className="min-w-0 flex-1">
                  <h2 className="text-[14.5px] font-semibold leading-snug">{s.title}</h2>
                  <p className="mt-0.5 text-[12.5px] text-zinc-500">{s.reason}</p>
                </div>
              </div>
              <div className="mt-3 grid grid-cols-4 gap-2">
                {s.cards.slice(0, 4).map((c) => (
                  <CardThumbnail key={c.id} c={c} />
                ))}
              </div>
              <div className="mt-3 flex flex-wrap gap-x-3 gap-y-1 text-[12px] text-zinc-500">
                <span>
                  <b className="text-zinc-800 dark:text-zinc-200">{s.count}</b> cartas
                </span>
                {s.owned > 0 && <span>{s.owned} você já tem</span>}
                {s.price_eur != null && (
                  <span title={`Soma do preço médio no Cardmarket das ${s.priced} cartas com preço`}>
                    ~€ {s.price_eur.toLocaleString("pt-BR", { minimumFractionDigits: 2 })}
                    {s.priced < s.count && ` (${s.priced} com preço)`}
                  </span>
                )}
              </div>
              {p && s.dex_slots && (
                <label className="mt-2 flex items-center gap-2 text-[12.5px]">
                  <input
                    type="checkbox"
                    className="accent-accent-600"
                    checked={p.create_collection}
                    onChange={(e) => setPicked((cur) => ({ ...cur, [s.key]: { ...p, create_collection: e.target.checked } }))}
                  />
                  Criar também a coleção com os espaços vazios da Pokédex
                </label>
              )}
              <div className="mt-auto flex gap-2 pt-3">
                <button className="btn flex-1" onClick={() => setPreview(s)}>
                  <Eye className="h-3.5 w-3.5" /> Ver cartas{p?.exclude.length ? ` (−${p.exclude.length})` : ""}
                </button>
                <button className={clsx("btn flex-1", p && "btn-primary")} onClick={() => toggle(s)}>
                  {p ? <Check className="h-3.5 w-3.5" /> : null} {p ? "Escolhida" : "Escolher"}
                </button>
              </div>
            </div>
          );
        })}
      </div>

      {chosen.length > 0 && (
        <div className="fixed bottom-6 left-1/2 z-30 flex -translate-x-1/2 flex-wrap items-center gap-2 rounded-xl border border-zinc-200 bg-white p-1.5 pl-4 shadow-pop animate-pop-in dark:border-zinc-700 dark:bg-zinc-900">
          <span className="text-[13px] font-medium">
            {chosen.length} sugest{chosen.length > 1 ? "ões" : "ão"} · {total} cartas
          </span>
          <select className="input h-8 w-auto" value={collectionId} onChange={(e) => setCollectionId(e.target.value ? Number(e.target.value) : "")}>
            <option value="">Sem coleção ligada</option>
            {collections.map((l) => (
              <option key={l.id} value={l.id}>
                Ligar à {l.name}
              </option>
            ))}
          </select>
          <button className="btn btn-primary" disabled={busy || total === 0} onClick={apply}>
            {busy && <Loader2 className="h-3.5 w-3.5 animate-spin" />} Criar {chosen.length} lista{chosen.length > 1 ? "s" : ""} de desejos
          </button>
        </div>
      )}

      {preview && (
        <Modal wide onClose={() => setPreview(null)}>
          <h2 className="text-[15px] font-semibold">{preview.title}</h2>
          <p className="text-[12.5px] text-zinc-500">Clique numa carta para tirá-la ou devolvê-la; a sugestão fica escolhida e leva só as que sobrarem.</p>
          <div className="mt-3 grid max-h-[60vh] grid-cols-4 gap-2 overflow-y-auto pr-1 sm:grid-cols-5">
            {preview.cards.map((c) => {
              const out = picked[preview.key]?.exclude.includes(c.id);
              return (
                <button
                  key={c.id}
                  className={clsx("text-left transition", out && "opacity-30 grayscale")}
                  onClick={() =>
                    setPicked((cur) => {
                      const p = cur[preview.key] ?? { exclude: [], create_collection: false };
                      const exclude = out ? p.exclude.filter((x) => x !== c.id) : [...p.exclude, c.id];
                      return { ...cur, [preview.key]: { ...p, exclude } };
                    })
                  }
                >
                  <CardThumbnail c={c} />
                  <span className="mt-1 block truncate text-[11px]">{c.name}</span>
                  <span className="block truncate text-[10.5px] text-zinc-400">
                    {c.set_code ?? c.set_id} {c.local_id} {c.rarity ? `· ${c.rarity}` : ""}
                  </span>
                </button>
              );
            })}
          </div>
          <div className="mt-4 flex justify-end">
            <button className="btn btn-primary" onClick={() => setPreview(null)}>
              Pronto
            </button>
          </div>
        </Modal>
      )}
    </div>
  );
}

function CardThumbnail({ c }: { c: CatalogResult }) {
  return (
    <div className="card-frame aspect-card overflow-hidden bg-zinc-100 shadow-card dark:bg-zinc-800">
      {c.image ? (
        // eslint-disable-next-line @next/next/no-img-element
        <img src={c.image} alt={c.name} loading="lazy" className="h-full w-full object-cover" />
      ) : (
        <div className="flex h-full items-center justify-center p-1 text-center text-[10px] text-zinc-400">{c.name}</div>
      )}
    </div>
  );
}
