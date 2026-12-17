"use client";

import clsx from "clsx";
import { Check, Loader2, Sparkles } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useMemo, useState } from "react";
import useSWR, { useSWRConfig } from "swr";
import { AiAvailability, DataNotice } from "@/components/data/AiImport";
import { useToast } from "@/components/Toast";
import { api } from "@/lib/api";
import { KIND_LABEL } from "@/lib/format";
import type { AiStatus, CatalogResult, ListKind, ListSummary } from "@/lib/types";

interface BuildPreview {
  explanation: string;
  list_name: string;
  kind: ListKind;
  collection: { id: number; name: string; owned: number } | null;
  cards: CatalogResult[];
  truncated: boolean;
}

const EXAMPLES = [
  "Todas as cartas Illustration Rare e Special Illustration Rare da coleção 151",
  "Os iniciais de Kanto em todas as coleções Escarlate e Violeta",
  "Eevee e todas as evoluções, só cartas japonesas",
];

export default function BuildPage() {
  return (
    <Suspense>
      <Build />
    </Suspense>
  );
}

function Build() {
  const toast = useToast();
  const router = useRouter();
  const params = useSearchParams();
  const { mutate } = useSWRConfig();
  const { data: status, mutate: mutateStatus } = useSWR<AiStatus>("/api/ai/status");
  const { data: lists } = useSWR<ListSummary[]>("/api/lists");
  const collections = useMemo(() => (lists ?? []).filter((l) => l.kind === "collection"), [lists]);
  const [mode, setMode] = useState<"new" | "complete">(params.get("collection") ? "complete" : "new");
  const [collectionId, setCollectionId] = useState<number | "">(Number(params.get("collection")) || "");
  const [prompt, setPrompt] = useState("");
  const [loading, setLoading] = useState(false);
  const [preview, setPreview] = useState<BuildPreview | null>(null);
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [name, setName] = useState("");
  const [kind, setKind] = useState<ListKind>("wishlist");
  const [saving, setSaving] = useState(false);
  const ready = !!status && !status.paused && !!status.features.build_list?.ready && status.remaining > 0;

  const run = async () => {
    setLoading(true);
    try {
      const p = await api<BuildPreview>("/api/ai/build/preview", {
        method: "POST",
        json: { prompt, collection_id: mode === "complete" && collectionId ? collectionId : null },
      });
      setPreview(p);
      setPicked(new Set(p.cards.map((c) => c.id)));
      setName(p.list_name);
      setKind(p.kind);
    } catch (e) {
      toast((e as Error).message, "error");
    } finally {
      setLoading(false);
      mutateStatus();
    }
  };

  const save = async () => {
    if (!preview) return;
    setSaving(true);
    try {
      const r = await api<{ list_id: number; added: number }>("/api/ai/build/commit", {
        method: "POST",
        json: {
          name,
          kind,
          collection_id: preview.collection && kind !== "collection" ? preview.collection.id : null,
          card_ids: preview.cards.filter((c) => picked.has(c.id)).map((c) => c.id),
        },
      });
      toast(`Lista criada com ${r.added} cartas`);
      mutate("/api/lists");
      router.push(`/lists/${r.list_id}`);
    } catch (e) {
      toast((e as Error).message, "error");
    } finally {
      setSaving(false);
    }
  };

  const toggle = (id: string) =>
    setPicked((s) => {
      const n = new Set(s);
      if (n.has(id)) n.delete(id);
      else n.add(id);
      return n;
    });

  return (
    <div className="mx-auto max-w-6xl px-8 py-8">
      <header className="mb-6 flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-semibold tracking-tight">
            <Sparkles className="h-6 w-6 text-accent-500" /> Montar com IA
          </h1>
          <p className="mt-1 text-[13px] text-zinc-500">
            Descreva a lista e a IA busca as cartas no catálogo. Para completar uma coleção, ela mostra só o que ainda falta.
          </p>
        </div>
        <AiAvailability status={status} feature="build_list" />
      </header>

      <section className="panel p-4">
        <div className="flex flex-wrap items-center gap-2">
          <div className="seg">
            <button data-active={mode === "new"} onClick={() => setMode("new")}>
              Nova lista
            </button>
            <button data-active={mode === "complete"} onClick={() => setMode("complete")}>
              Completar coleção
            </button>
          </div>
          {mode === "complete" && (
            <select className="input w-64" value={collectionId} onChange={(e) => setCollectionId(e.target.value ? Number(e.target.value) : "")}>
              <option value="">Escolha a coleção…</option>
              {collections.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
          )}
        </div>
        <textarea
          className="input mt-3 min-h-[90px]"
          placeholder={mode === "complete" ? "Ex.: todas as cartas da coleção 151" : EXAMPLES[0]}
          value={prompt}
          onChange={(e) => setPrompt(e.target.value)}
        />
        <div className="mt-2 flex flex-wrap items-center gap-2">
          {mode === "new" &&
            EXAMPLES.map((ex) => (
              <button key={ex} className="chip hover:bg-zinc-100 dark:hover:bg-zinc-800" onClick={() => setPrompt(ex)}>
                {ex}
              </button>
            ))}
          <button
            className="btn btn-primary ml-auto"
            disabled={loading || !ready || prompt.trim().length < 3 || (mode === "complete" && !collectionId)}
            onClick={run}
          >
            {loading ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Sparkles className="h-3.5 w-3.5" />}
            {loading ? "Buscando…" : "Buscar cartas"}
          </button>
        </div>
        <div className="mt-2">
          <DataNotice status={status} feature="build_list" />
        </div>
      </section>

      {preview && (
        <section className="mt-6">
          <div className="panel mb-4 flex flex-wrap items-end gap-3 p-4">
            <div className="min-w-0 flex-1">
              <p className="text-[13px]">{preview.explanation}</p>
              <p className="mt-1 text-[12px] text-zinc-500">
                {preview.cards.length} cartas encontradas{preview.truncated ? " (mostrando as 500 primeiras: refine o pedido)" : ""}
                {preview.collection ? ` · sem as ${preview.collection.owned} que ${preview.collection.name} já tem` : ""} · {picked.size} marcadas
              </p>
            </div>
            <input className="input w-56" value={name} onChange={(e) => setName(e.target.value)} />
            <select className="input w-36" value={kind} onChange={(e) => setKind(e.target.value as ListKind)} disabled={!!preview.collection}>
              {(["wishlist", "custom", "priority", "collection"] as ListKind[]).map((k) => (
                <option key={k} value={k}>
                  {KIND_LABEL[k]}
                </option>
              ))}
            </select>
            <button className="btn" onClick={() => setPicked(picked.size ? new Set() : new Set(preview.cards.map((c) => c.id)))}>
              {picked.size ? "Desmarcar todas" : "Marcar todas"}
            </button>
            <button className="btn btn-primary" disabled={saving || !picked.size || !name.trim()} onClick={save}>
              {saving ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Check className="h-3.5 w-3.5" />} Criar lista com {picked.size} cartas
            </button>
          </div>
          {preview.cards.length === 0 && (
            <p className="py-10 text-center text-[13px] text-zinc-400">Nenhuma carta encontrada. Tente descrever de outro jeito.</p>
          )}
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 md:grid-cols-5 lg:grid-cols-7">
            {preview.cards.map((r) => (
              <button key={r.id} onClick={() => toggle(r.id)} className={clsx("text-left transition", !picked.has(r.id) && "opacity-40")}>
                <div className="card-frame shadow-card">
                  {r.image ? (
                    // eslint-disable-next-line @next/next/no-img-element
                    <img
                      src={r.image}
                      alt=""
                      loading="lazy"
                      className="h-full w-full object-cover"
                      onError={(e) => (e.currentTarget.style.visibility = "hidden")}
                    />
                  ) : (
                    <div className="flex h-full items-center justify-center p-2 text-center text-[11px] text-zinc-400">sem imagem</div>
                  )}
                  {picked.has(r.id) && (
                    <span className="absolute right-1.5 top-1.5 rounded-full bg-accent-600 p-0.5 text-white">
                      <Check className="h-3 w-3" />
                    </span>
                  )}
                </div>
                <div className="mt-1 truncate text-[12px] font-medium">{r.name}</div>
                <div className="truncate text-[11px] text-zinc-500">
                  {r.set_code ?? r.set_id} · {r.local_id}
                  {r.printed_total ? `/${r.printed_total}` : ""}
                  {r.rarity ? ` · ${r.rarity}` : ""}
                </div>
              </button>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
