"use client";

import clsx from "clsx";
import { AlertCircle, Printer } from "lucide-react";
import Link from "next/link";
import useSWR from "swr";
import { ListIcon } from "@/components/ListIcon";
import { COLOR_DOT, COLOR_SOFT, KIND_LABEL, fmtBRL } from "@/lib/format";
import type { ListSummary, Stats } from "@/lib/types";

export default function ListsPage() {
  const { data: lists, isLoading } = useSWR<ListSummary[]>("/api/lists");
  const { data: stats } = useSWR<Stats>("/api/stats");
  const totalCards = lists?.reduce((a, l) => a + l.count, 0) ?? 0;
  const missingValue = lists?.filter((l) => l.kind !== "collection").reduce((a, l) => a + (l.value_missing ?? 0), 0) ?? 0;
  const collections = lists?.filter((l) => l.kind === "collection") ?? [];
  const others = lists?.filter((l) => l.kind !== "collection") ?? [];
  const names = Object.fromEntries((lists ?? []).map((l) => [l.id, l.name]));
  const owned = collections.reduce((a, l) => a + l.have_count, 0);

  return (
    <div className="mx-auto max-w-6xl px-8 py-8">
      <header className="mb-8 flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Minhas Listas</h1>
          <p className="mt-1 text-[13px] text-zinc-500">
            {lists ? `${lists.length} listas · ${totalCards} cartas` : "Carregando…"}
            {stats && ` · ${stats.images} imagens offline`}
          </p>
        </div>
        <div className="flex gap-3">
          <Stat label={collections.length > 1 ? "Nas coleções" : "Na coleção"} value={lists ? String(owned) : "—"} />
          <Stat label="Falta comprar (ref.)" value={fmtBRL(missingValue)} />
        </div>
      </header>

      {isLoading && (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {Array.from({ length: 5 }).map((_, i) => (
            <div key={i} className="panel h-56 animate-pulse" />
          ))}
        </div>
      )}

      {[
        { title: "Coleções", items: collections },
        { title: "Desejos e outras listas", items: others },
      ].map(({ title, items }) =>
        items.length ? (
          <section key={title} className="mb-8">
            <h2 className="label mb-3">{title}</h2>
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              {items.map((l) => {
                const pct = l.count ? Math.round((l.have_count / l.count) * 100) : 0;
                const color = l.color ?? "zinc";
                return (
                  <Link
                    key={l.id}
                    href={`/lists/${l.id}`}
                    className="panel group relative overflow-hidden p-0 transition hover:-translate-y-0.5 hover:shadow-card"
                  >
                    <div className={clsx("relative h-32 overflow-hidden bg-gradient-to-br to-transparent", COLOR_SOFT[color])}>
                      <div className="absolute inset-x-0 bottom-[-28px] flex justify-center">
                        {(l.covers ?? []).slice(0, 4).map((src, i, arr) => (
                          // eslint-disable-next-line @next/next/no-img-element
                          <img
                            key={src + i}
                            src={src}
                            alt=""
                            className="-mx-3 w-20 rounded-md shadow-card transition duration-300 group-hover:-translate-y-1"
                            style={{
                              transform: `rotate(${(i - (arr.length - 1) / 2) * 7}deg) translateY(${Math.abs(i - (arr.length - 1) / 2) * 6}px)`,
                              zIndex: 10 - Math.abs(i - 1),
                            }}
                          />
                        ))}
                      </div>
                      <div className="absolute left-4 top-4 flex items-center gap-2">
                        <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-white/80 shadow-sm dark:bg-zinc-900/80">
                          <ListIcon name={l.icon} className="h-4 w-4" />
                        </span>
                        <span className="chip bg-white/70 dark:bg-zinc-900/70">{KIND_LABEL[l.kind]}</span>
                      </div>
                    </div>
                    <div className="relative z-10 border-t border-zinc-200 bg-white p-4 dark:border-zinc-800 dark:bg-zinc-900">
                      <div className="flex items-baseline justify-between gap-2">
                        <h2 className="truncate text-[15px] font-semibold">{l.name}</h2>
                        <span className="text-[12px] tabular-nums text-zinc-500">
                          {l.have_count}/{l.count}
                        </span>
                      </div>
                      <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-zinc-100 dark:bg-zinc-800">
                        <div className={clsx("h-full rounded-full", COLOR_DOT[color])} style={{ width: `${pct}%` }} />
                      </div>
                      <div className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-1 text-[12px] text-zinc-500">
                        <span>
                          {pct}% {l.kind === "collection" ? "tenho" : "conquistado"}
                        </span>
                        {!!l.value_missing && l.kind !== "collection" && <span>falta {fmtBRL(l.value_missing)}</span>}
                        {!!l.to_print_count && (
                          <span className="inline-flex items-center gap-1">
                            <Printer className="h-3 w-3" /> {l.to_print_count}
                          </span>
                        )}
                        {!!l.pending_count && (
                          <span className="inline-flex items-center gap-1 text-amber-600 dark:text-amber-400">
                            <AlertCircle className="h-3 w-3" /> {l.pending_count} a conferir
                          </span>
                        )}
                        {l.collection_id != null && names[l.collection_id] && <span>→ {names[l.collection_id]}</span>}
                      </div>
                    </div>
                  </Link>
                );
              })}
            </div>
          </section>
        ) : null,
      )}
    </div>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="panel px-4 py-2.5">
      <div className="label">{label}</div>
      <div className="mt-0.5 text-[17px] font-semibold tabular-nums">{value}</div>
    </div>
  );
}
