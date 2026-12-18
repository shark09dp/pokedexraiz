"use client";

import clsx from "clsx";
import { Loader2, Search, X } from "lucide-react";
import { useMemo, useState } from "react";
import useSWR from "swr";
import { useSession } from "@/components/AuthGate";
import { Sprite } from "@/components/Sprite";
import { useToast } from "@/components/Toast";
import { api } from "@/lib/api";
import { GENERATIONS } from "@/lib/dex";
import { dex as fmtDex } from "@/lib/format";
import { BUDGET_LABEL, DEFAULT_TASTE, ERA_LABEL, JAPANESE_LABEL, SIZE_LABEL, STYLE_LABEL, TYPE_LABEL } from "@/lib/taste";
import type { SpeciesData, Taste, TasteEra, TasteStyle } from "@/lib/types";

/** Perfil de gosto do "Para você": 1 a 3 favoritos e os filtros que guiam as sugestões. */
export function TasteForm({ initial, onSaved, onCancel }: { initial: Taste | null; onSaved: (t: Taste) => void; onCancel?: () => void }) {
  const toast = useToast();
  const { refresh } = useSession();
  const { data: species } = useSWR<SpeciesData>("/api/species");
  const [t, setT] = useState<Taste>(initial ?? DEFAULT_TASTE);
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (patch: Partial<Taste>) => setT((cur) => ({ ...cur, ...patch }));
  const toggle = <K extends "generations" | "types" | "styles" | "eras">(key: K, v: Taste[K][number]) =>
    setT((cur) => {
      const list = cur[key] as (typeof v)[];
      return { ...cur, [key]: list.includes(v) ? list.filter((x) => x !== v) : [...list, v] };
    });

  const matches = useMemo(() => {
    const term = q.trim().toLowerCase().replace(/^#/, "");
    if (!term || !species) return [];
    const n = Number(term);
    return species.species
      .filter((s) => (Number.isInteger(n) && n > 0 ? s.dex === n : (s.name ?? "").toLowerCase().includes(term)))
      .sort((a, b) => Number(!(a.name ?? "").toLowerCase().startsWith(term)) - Number(!(b.name ?? "").toLowerCase().startsWith(term)))
      .slice(0, 8);
  }, [q, species]);
  const nameOf = (d: number) => species?.species[d - 1]?.name ?? fmtDex(d);

  const save = async () => {
    setBusy(true);
    try {
      await api("/api/me/taste", { method: "PUT", json: t });
      await refresh();
      toast("Gosto salvo. As sugestões ficam mais completas quando a preparação terminar.");
      onSaved(t);
    } catch (e) {
      toast((e as Error).message, "error");
    } finally {
      setBusy(false);
    }
  };

  const Chip = ({ active, onClick, children }: { active: boolean; onClick: () => void; children: React.ReactNode }) => (
    <button
      type="button"
      onClick={onClick}
      className={clsx(
        "rounded-lg border px-2.5 py-1 text-[12.5px] transition",
        active
          ? "border-accent-500 bg-accent-50 text-accent-700 dark:bg-accent-500/10 dark:text-accent-400"
          : "border-zinc-200 text-zinc-600 hover:border-zinc-300 dark:border-zinc-700 dark:text-zinc-400",
      )}
    >
      {children}
    </button>
  );

  return (
    <div className="space-y-6">
      <section>
        <h3 className="text-[14px] font-semibold">Seus Pokémon favoritos</h3>
        <p className="text-[12.5px] text-zinc-500">Escolha de 1 a 3. O primeiro manda mais nas sugestões (e na cor do app, se você quiser).</p>
        <div className="mt-3 grid grid-cols-3 gap-3">
          {[0, 1, 2].map((i) => {
            const d = t.favorites[i];
            return d ? (
              <div key={i} className="panel relative flex flex-col items-center p-3">
                <button
                  className="btn btn-ghost absolute right-1 top-1 h-6 w-6 px-0"
                  onClick={() => set({ favorites: t.favorites.filter((x) => x !== d) })}
                  title="Tirar dos favoritos"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
                <Sprite dex={d} className="h-24 w-24 text-3xl" />
                <span className="text-[13px] font-semibold">{nameOf(d)}</span>
                <span className="text-[11px] tabular-nums text-zinc-400">
                  {fmtDex(d)} {i === 0 && "· principal"}
                </span>
              </div>
            ) : (
              <div key={i} className="flex flex-col items-center justify-center rounded-xl border border-dashed border-zinc-300 p-3 text-[12px] text-zinc-400 dark:border-zinc-700">
                <span className="text-3xl">?</span>
                {i === 0 ? "obrigatório" : "opcional"}
              </div>
            );
          })}
        </div>
        {t.favorites.length < 3 && (
          <div className="relative mt-3">
            <Search className="pointer-events-none absolute left-2.5 top-2 h-4 w-4 text-zinc-400" />
            <input className="input pl-8" placeholder="Buscar Pokémon (nome ou #149)" value={q} onChange={(e) => setQ(e.target.value)} />
            {matches.length > 0 && (
              <div className="panel absolute inset-x-0 top-9 z-20 max-h-72 overflow-y-auto p-1 shadow-pop">
                {matches.map((s) => (
                  <button
                    key={s.dex}
                    disabled={t.favorites.includes(s.dex)}
                    className="flex w-full items-center gap-2 rounded-md px-2 py-1 text-left text-[13px] hover:bg-zinc-100 disabled:opacity-40 dark:hover:bg-zinc-800"
                    onClick={() => {
                      set({ favorites: [...t.favorites, s.dex] });
                      setQ("");
                    }}
                  >
                    <Sprite dex={s.dex} src={s.sprite} className="h-8 w-8" />
                    <span className="tabular-nums text-zinc-400">{fmtDex(s.dex)}</span> {s.name}
                  </button>
                ))}
              </div>
            )}
          </div>
        )}
        <label className="mt-3 flex items-center gap-2 text-[13px]">
          <input type="checkbox" className="accent-accent-600" checked={t.accent_from_favorite} onChange={(e) => set({ accent_from_favorite: e.target.checked })} />
          Usar a cor do tipo do meu favorito principal no app
        </label>
      </section>

      <section className="grid gap-5 md:grid-cols-2">
        <div>
          <h3 className="label mb-2">Gerações favoritas</h3>
          <div className="flex flex-wrap gap-1.5">
            {GENERATIONS.map((g) => (
              <Chip key={g.gen} active={t.generations.includes(g.gen)} onClick={() => toggle("generations", g.gen)}>
                {g.gen}ª · {g.region}
              </Chip>
            ))}
          </div>
        </div>
        <div>
          <h3 className="label mb-2">Tipos favoritos</h3>
          <div className="flex flex-wrap gap-1.5">
            {Object.entries(TYPE_LABEL).map(([k, label]) => (
              <Chip key={k} active={t.types.includes(k)} onClick={() => toggle("types", k)}>
                {label}
              </Chip>
            ))}
          </div>
        </div>
        <div>
          <h3 className="label mb-2">Estilo de carta</h3>
          <div className="flex flex-wrap gap-1.5">
            {(Object.keys(STYLE_LABEL) as TasteStyle[]).map((k) => (
              <Chip key={k} active={t.styles.includes(k)} onClick={() => toggle("styles", k)}>
                {STYLE_LABEL[k]}
              </Chip>
            ))}
          </div>
          <p className="mt-1 text-[11.5px] text-zinc-500">Nenhum marcado: qualquer carta especial.</p>
        </div>
        <div>
          <h3 className="label mb-2">Era</h3>
          <div className="flex flex-wrap gap-1.5">
            {(Object.keys(ERA_LABEL) as TasteEra[]).map((k) => (
              <Chip key={k} active={t.eras.includes(k)} onClick={() => toggle("eras", k)}>
                {ERA_LABEL[k]}
              </Chip>
            ))}
          </div>
          <p className="mt-1 text-[11.5px] text-zinc-500">Nenhuma marcada: todas.</p>
        </div>
        <label className="block">
          <span className="label">Cartas japonesas</span>
          <select className="input mt-1" value={t.japanese} onChange={(e) => set({ japanese: e.target.value as Taste["japanese"] })}>
            {Object.entries(JAPANESE_LABEL).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
        </label>
        <label className="block">
          <span className="label">Orçamento por carta (preço médio no Cardmarket)</span>
          <select className="input mt-1" value={t.budget} onChange={(e) => set({ budget: e.target.value as Taste["budget"] })}>
            {Object.entries(BUDGET_LABEL).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
        </label>
        <label className="block">
          <span className="label">Tamanho das coleções</span>
          <select className="input mt-1" value={t.size} onChange={(e) => set({ size: e.target.value as Taste["size"] })}>
            {Object.entries(SIZE_LABEL).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
        </label>
        <label className="flex items-center gap-2 self-end pb-1.5 text-[13px]">
          <input type="checkbox" className="accent-accent-600" checked={t.legendary} onChange={(e) => set({ legendary: e.target.checked })} />
          Incluir lendários e míticos
        </label>
      </section>

      <div className="flex justify-end gap-2">
        {onCancel && (
          <button className="btn" onClick={onCancel}>
            Cancelar
          </button>
        )}
        <button className="btn btn-primary" disabled={!t.favorites.length || busy} onClick={save}>
          {busy && <Loader2 className="h-3.5 w-3.5 animate-spin" />} Salvar meu gosto
        </button>
      </div>
    </div>
  );
}
