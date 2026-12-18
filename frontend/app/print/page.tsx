"use client";

import clsx from "clsx";
import { AlertTriangle, Download, Loader2, Minus, Plus, Printer, Save, Trash2 } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useMemo, useState } from "react";
import useSWR from "swr";
import { CardThumb } from "@/components/CardImage";
import { StudioTabs } from "@/components/photos/StudioTabs";
import { useToast } from "@/components/Toast";
import { api, downloadBlob } from "@/lib/api";
import { GENERATIONS, isSlot, mergeSlots, missingSlots, parseSlots } from "@/lib/dex";
import { COLOR_DOT, dex, fmtBRL } from "@/lib/format";
import type { Card, DexSlot, ListDetail, ListSummary, PrintConfig, PrintLayout, SpeciesData } from "@/lib/types";

const DEFAULT: PrintConfig = {
  grid: "3x3",
  size_mode: "real",
  gap_mm: 3,
  margin_mm: 5,
  crop_marks: true,
  cut_lines: false,
  footer: false,
  footer_price: true,
  footer_set: true,
};

/** mesmos tons de backend/app/labels.py (GEN_TINT) */
const GEN_TINT: Record<number, string> = {
  1: "#fde2e2", 2: "#fdf0d5", 3: "#dcf5e3", 4: "#dce8fb", 5: "#ececec",
  6: "#e3f0fb", 7: "#fde9d6", 8: "#ece1f8", 9: "#f9dcef",
};

type Item = Card | DexSlot;

const GRIDS: { id: PrintConfig["grid"]; label: string; hint: string }[] = [
  { id: "2x2", label: "4", hint: "2×2" },
  { id: "2x3", label: "6", hint: "2×3" },
  { id: "2x4", label: "8", hint: "2×4" },
  { id: "3x3", label: "9", hint: "3×3 · oficial" },
  { id: "3x4", label: "12", hint: "3×4 · mini" },
  { id: "4x4", label: "16", hint: "4×4 · checklist" },
];

type Source = "to_print" | "all" | "missing" | "owned";

export default function PrintPage() {
  return (
    <Suspense>
      <PrintStudio />
    </Suspense>
  );
}

function PrintStudio() {
  const toast = useToast();
  const search = useSearchParams();
  const { data: lists } = useSWR<ListSummary[]>("/api/lists");
  const [listIds, setListIds] = useState<number[]>([]);
  const [source, setSource] = useState<Source>("to_print");
  const [order, setOrder] = useState<"list" | "dex">("list");
  const [withSlots, setWithSlots] = useState(false);
  const [excluded, setExcluded] = useState<Set<number>>(new Set());
  const [cfg, setCfg] = useState<PrintConfig>(DEFAULT);
  const [layout, setLayout] = useState<PrintLayout | null>(null);
  const [zoom, setZoom] = useState(0.55);
  const [busy, setBusy] = useState(false);
  const { data: presets, mutate: mutatePresets } = useSWR<{ id: number; name: string; config: PrintConfig }[]>("/api/print/presets");

  useEffect(() => {
    const q = search.get("lists");
    if (q) {
      setListIds(q.split(",").map(Number).filter(Boolean));
      setSource("all");
      if (search.get("order") === "dex") setOrder("dex");
      setWithSlots(search.get("slots") === "1");
    }
  }, [search]);
  useEffect(() => {
    if (!search.get("lists") && lists && listIds.length === 0) setListIds(lists.map((l) => l.id));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [lists]);

  const key = listIds.length ? ["print-cards", ...listIds].join(":") : null;
  const { data: details, isLoading } = useSWR<ListDetail[]>(key, () => Promise.all(listIds.map((id) => api<ListDetail>(`/api/lists/${id}`))));

  const pool = useMemo(() => {
    const all = (details ?? []).flatMap((d) => d.cards);
    const filtered = all.filter((c) =>
      source === "all" ? true : source === "to_print" ? c.to_print : source === "missing" ? !c.in_collection : c.in_collection,
    );
    if (order === "dex") return [...filtered].sort((a, b) => (a.pokedex_number ?? 9999) - (b.pokedex_number ?? 9999));
    return filtered;
  }, [details, source, order]);
  // espaços vazios da Pokédex das coleções escolhidas (como no fichário): só na ordem da Pokédex
  const slotNumbers = useMemo(() => {
    const out = new Set<number>();
    for (const d of details ?? []) if (d.list.kind === "collection") parseSlots(d.list.dex_slots).forEach((n) => out.add(n));
    return [...out].sort((a, b) => a - b);
  }, [details]);
  const { data: species } = useSWR<SpeciesData>(slotNumbers.length ? "/api/species" : null);
  const slotsOn = withSlots && order === "dex" && slotNumbers.length > 0 && (source === "all" || source === "missing");
  const slots = useMemo(
    () => (slotsOn ? missingSlots((details ?? []).flatMap((d) => d.cards), slotNumbers, species?.species) : []),
    [slotsOn, details, slotNumbers, species],
  );
  const chosenCards = useMemo(() => pool.filter((c) => !excluded.has(c.id)), [pool, excluded]);
  const chosen = useMemo<Item[]>(() => (slots.length ? mergeSlots(chosenCards, slots, 1) : chosenCards), [chosenCards, slots]);

  useEffect(() => {
    let alive = true;
    const t = setTimeout(async () => {
      try {
        const l = await api<PrintLayout>("/api/print/layout", { method: "POST", json: cfg });
        if (alive) setLayout(l);
      } catch (e) {
        toast((e as Error).message, "error");
      }
    }, 120);
    return () => {
      alive = false;
      clearTimeout(t);
    };
  }, [cfg, toast]);

  const pages = useMemo(() => {
    if (!layout) return [];
    const out: Item[][] = [];
    for (let i = 0; i < chosen.length; i += layout.per_page) out.push(chosen.slice(i, i + layout.per_page));
    return out;
  }, [chosen, layout]);

  const set = (patch: Partial<PrintConfig>) => setCfg((c) => ({ ...c, ...patch }));
  const pickGrid = (g: PrintConfig["grid"]) => set({ grid: g, size_mode: g === "3x3" ? "real" : "fit" });

  const pdf = async () => {
    if (!chosen.length) return;
    setBusy(true);
    try {
      const items = chosen.map((c) => (isSlot(c) ? { dex: c.dex } : { card_id: c.id }));
      await downloadBlob("/api/print/pdf", { config: cfg, items }, "pokedex-impressao.pdf");
      toast(`PDF gerado: ${pages.length} página(s), ${chosenCards.length} cartas${slots.length ? ` e ${slots.length} espaços` : ""}`);
    } catch (e) {
      toast((e as Error).message, "error");
    } finally {
      setBusy(false);
    }
  };

  const savePreset = async () => {
    const name = window.prompt("Nome do preset:", `${cfg.grid}${cfg.footer ? " com rodapé" : ""}`);
    if (!name) return;
    await api("/api/print/presets", { method: "POST", json: { name, config: cfg } });
    mutatePresets();
    toast("Preset salvo");
  };

  return (
    <div className="flex h-full print:block print:h-auto">
      {/* Painel de configuração */}
      <aside className="no-print flex w-[360px] shrink-0 flex-col border-r border-zinc-200 bg-white dark:border-zinc-800 dark:bg-zinc-900">
        <div className="border-b border-zinc-200 px-5 py-4 dark:border-zinc-800">
          <h1 className="text-[17px] font-semibold tracking-tight">Estúdio de Impressão</h1>
          <p className="text-[12px] text-zinc-500">Folha A4 · proxies e fichas para fichário</p>
          <div className="mt-2">
            <StudioTabs active="cards" />
          </div>
        </div>
        <div className="flex-1 space-y-6 overflow-y-auto px-5 py-4">
          <section>
            <h3 className="label mb-2">Listas</h3>
            <div className="space-y-1">
              {lists?.map((l) => (
                <label key={l.id} className="flex items-center gap-2 text-[13px]">
                  <input
                    type="checkbox"
                    className="accent-accent-600"
                    checked={listIds.includes(l.id)}
                    onChange={(e) => setListIds((ids) => (e.target.checked ? [...ids, l.id] : ids.filter((x) => x !== l.id)))}
                  />
                  <span className={clsx("h-2 w-2 rounded-full", COLOR_DOT[l.color ?? "zinc"])} />
                  {l.name}
                  <span className="ml-auto text-[11px] text-zinc-400">{l.to_print_count ? `${l.to_print_count} p/ imprimir` : ""}</span>
                </label>
              ))}
            </div>
            <div className="seg mt-3 w-full">
              {(
                [
                  ["to_print", "Marcadas"],
                  ["missing", "Faltam"],
                  ["owned", "Tenho"],
                  ["all", "Todas"],
                ] as const
              ).map(([k, label]) => (
                <button key={k} className="flex-1 justify-center" data-active={source === k} onClick={() => setSource(k)}>
                  {label}
                </button>
              ))}
            </div>
            <div className="mt-2 flex items-center justify-between text-[12px] text-zinc-500">
              <span>
                {chosenCards.length} de {pool.length} cartas{slots.length ? ` + ${slots.length} espaços` : ""} · {pages.length} página(s)
              </span>
              <select className="input h-7 w-auto text-[12px]" value={order} onChange={(e) => setOrder(e.target.value as "list" | "dex")}>
                <option value="list">Ordem da lista</option>
                <option value="dex">Ordem da Pokédex</option>
              </select>
            </div>
            {slotNumbers.length > 0 && (
              <div className="mt-3">
                <Toggle
                  label="Espaços vazios da Pokédex"
                  checked={slotsOn}
                  onChange={(v) => {
                    setWithSlots(v);
                    if (v) {
                      setOrder("dex");
                      if (source !== "all" && source !== "missing") setSource("all");
                    }
                  }}
                />
                <p className="mt-1 text-[11.5px] text-zinc-500">
                  Etiqueta com sprite, número e nome no lugar de cada Pokémon que falta, como no fichário (ordem da Pokédex).
                </p>
              </div>
            )}
            {source === "to_print" && pool.length === 0 && !isLoading && (
              <p className="mt-2 rounded-lg bg-zinc-50 p-2.5 text-[12px] text-zinc-500 dark:bg-zinc-800/60">
                Nenhuma carta marcada para imprimir nessas listas. Marque com o ícone <Printer className="inline h-3 w-3" /> no fichário/tabela, ou escolha
                “Faltam” / “Todas”.
              </p>
            )}
            {pool.length > 0 && (
              <details className="mt-2">
                <summary className="cursor-pointer select-none text-[12px] text-zinc-500">Escolher cartas individualmente</summary>
                <div className="mt-2 flex gap-2 text-[11.5px]">
                  <button className="text-accent-600 hover:underline" onClick={() => setExcluded(new Set())}>
                    todas
                  </button>
                  <button className="text-accent-600 hover:underline" onClick={() => setExcluded(new Set(pool.map((c) => c.id)))}>
                    nenhuma
                  </button>
                </div>
                <div className="mt-1 max-h-72 space-y-0.5 overflow-y-auto pr-1">
                  {pool.map((c) => (
                    <label key={c.id} className="flex items-center gap-2 rounded px-1 py-0.5 text-[12px] hover:bg-zinc-50 dark:hover:bg-zinc-800">
                      <input
                        type="checkbox"
                        className="accent-accent-600"
                        checked={!excluded.has(c.id)}
                        onChange={() =>
                          setExcluded((s) => {
                            const n = new Set(s);
                            if (n.has(c.id)) n.delete(c.id);
                            else n.add(c.id);
                            return n;
                          })
                        }
                      />
                      <CardThumb card={c} className="w-5" />
                      <span className="truncate">
                        {dex(c.pokedex_number)} {c.display_name}
                      </span>
                      {!c.image_url && <AlertTriangle className="ml-auto h-3 w-3 shrink-0 text-amber-500" />}
                    </label>
                  ))}
                </div>
              </details>
            )}
          </section>

          <section>
            <h3 className="label mb-2">Cartas por folha</h3>
            <div className="grid grid-cols-3 gap-1.5">
              {GRIDS.map((g) => (
                <button
                  key={g.id}
                  onClick={() => pickGrid(g.id)}
                  className={clsx(
                    "rounded-lg border px-2 py-2 text-left transition",
                    cfg.grid === g.id
                      ? "border-accent-500 bg-accent-50 dark:bg-accent-500/10"
                      : "border-zinc-200 hover:border-zinc-300 dark:border-zinc-700 dark:hover:border-zinc-600",
                  )}
                >
                  <div className="text-[15px] font-semibold tabular-nums">{g.label}</div>
                  <div className="text-[10.5px] text-zinc-500">{g.hint}</div>
                </button>
              ))}
            </div>
            <div className="seg mt-2 w-full">
              <button className="flex-1 justify-center" data-active={cfg.size_mode === "real"} onClick={() => set({ size_mode: "real" })}>
                Tamanho real 63×88
              </button>
              <button className="flex-1 justify-center" data-active={cfg.size_mode === "fit"} onClick={() => set({ size_mode: "fit" })}>
                Ajustar à folha
              </button>
            </div>
          </section>

          <section className="space-y-3">
            <h3 className="label">Espaçamento</h3>
            <Slider label="Espaço entre cartas (corte)" value={cfg.gap_mm} min={0} max={12} step={0.5} unit="mm" onChange={(v) => set({ gap_mm: v })} />
            <Slider label="Margem da folha" value={cfg.margin_mm} min={0} max={20} step={0.5} unit="mm" onChange={(v) => set({ margin_mm: v })} />
          </section>

          <section className="space-y-2">
            <h3 className="label">Guias e rodapé</h3>
            <Toggle label="Marcas de corte (crop marks)" checked={cfg.crop_marks} onChange={(v) => set({ crop_marks: v })} />
            <Toggle label="Linha tracejada em volta da carta" checked={cfg.cut_lines} onChange={(v) => set({ cut_lines: v })} />
            <Toggle label="Rodapé com nome / coleção / preço" checked={cfg.footer} onChange={(v) => set({ footer: v })} />
            {cfg.footer && (
              <div className="ml-6 space-y-2">
                <Toggle label="Mostrar coleção e número" checked={cfg.footer_set} onChange={(v) => set({ footer_set: v })} />
                <Toggle label="Mostrar preço de referência" checked={cfg.footer_price} onChange={(v) => set({ footer_price: v })} />
              </div>
            )}
          </section>

          <section>
            <div className="mb-2 flex items-center justify-between">
              <h3 className="label">Presets</h3>
              <button className="btn btn-ghost h-6 px-1.5 text-[11.5px]" onClick={savePreset}>
                <Save className="h-3 w-3" /> Salvar atual
              </button>
            </div>
            <div className="flex flex-wrap gap-1.5">
              <button className="chip hover:border-accent-500" onClick={() => setCfg(DEFAULT)}>
                Padrão oficial 3×3
              </button>
              {presets?.map((p) => (
                <span key={p.id} className="chip gap-1.5 pr-0.5">
                  <button onClick={() => setCfg({ ...DEFAULT, ...p.config })}>{p.name}</button>
                  <button
                    className="text-zinc-400 hover:text-rose-500"
                    onClick={async () => {
                      await api(`/api/print/presets/${p.id}`, { method: "DELETE" });
                      mutatePresets();
                    }}
                  >
                    <Trash2 className="h-3 w-3" />
                  </button>
                </span>
              ))}
            </div>
          </section>
        </div>
        <div className="space-y-2 border-t border-zinc-200 p-4 dark:border-zinc-800">
          {layout?.warnings.map((w) => (
            <p key={w} className="flex items-start gap-1.5 text-[11.5px] text-amber-600">
              <AlertTriangle className="mt-0.5 h-3 w-3 shrink-0" /> {w}
            </p>
          ))}
          {layout && (
            <p className="text-[11.5px] text-zinc-500">
              Carta {layout.card.width.toFixed(1)} × {layout.card.height.toFixed(1)} mm · espaço {layout.gap} mm. Na impressora, escolha{" "}
              <b>tamanho real / 100%</b> (não “ajustar à página”).
            </p>
          )}
          <div className="flex gap-2">
            <button className="btn flex-1" disabled={!chosen.length} onClick={() => window.print()}>
              <Printer className="h-3.5 w-3.5" /> Imprimir <span className="kbd ml-1">Ctrl P</span>
            </button>
            <button className="btn btn-primary flex-1" disabled={!chosen.length || busy} onClick={pdf}>
              {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Download className="h-3.5 w-3.5" />} Baixar PDF
            </button>
          </div>
        </div>
      </aside>

      {/* Preview */}
      <section className="relative min-w-0 flex-1 overflow-auto bg-zinc-200/70 dark:bg-zinc-950 print:static print:overflow-visible print:bg-white">
        <div className="no-print sticky top-0 z-10 flex items-center justify-end gap-1 bg-zinc-200/70 px-4 py-2 backdrop-blur dark:bg-zinc-950/80">
          <button className="btn btn-icon h-7 w-7" onClick={() => setZoom((z) => Math.max(0.25, +(z - 0.1).toFixed(2)))}>
            <Minus className="h-3.5 w-3.5" />
          </button>
          <span className="w-12 text-center text-[12px] tabular-nums text-zinc-500">{Math.round(zoom * 100)}%</span>
          <button className="btn btn-icon h-7 w-7" onClick={() => setZoom((z) => Math.min(1.5, +(z + 0.1).toFixed(2)))}>
            <Plus className="h-3.5 w-3.5" />
          </button>
        </div>
        {(isLoading || !layout) && (
          <div className="flex justify-center py-24 text-zinc-400">
            <Loader2 className="h-5 w-5 animate-spin" />
          </div>
        )}
        {layout && !chosen.length && !isLoading && <div className="py-24 text-center text-[13px] text-zinc-500">Selecione cartas para ver a folha.</div>}
        {layout && (
          <div id="print-root" className="flex flex-col items-center gap-6 px-6 pb-10 pt-2">
            {pages.map((page, pi) => (
              <div key={pi} className="sheet-zoom" style={{ ["--sheet-zoom" as string]: zoom }}>
                <Sheet page={page} layout={layout} cfg={cfg} />
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}

function SlotLabel({ slot, cw }: { slot: DexSlot; cw: number }) {
  const g = GENERATIONS.find((x) => slot.dex >= x.first && slot.dex <= x.last);
  const k = cw / 63; // mesmas proporções do PDF (labels.draw_label)
  return (
    <div
      className="flex h-full w-full flex-col"
      style={{ background: GEN_TINT[g?.gen ?? 0] ?? "#f4f4f5", border: "0.5pt solid #d4d4d8", borderRadius: `${3 * k}mm`, padding: `${4 * k}mm`, color: "#18181b" }}
    >
      <div className="flex items-start justify-between" style={{ height: `${8.5 * k}mm` }}>
        <b style={{ fontSize: `${20 * k}pt`, lineHeight: 1 }}>{dex(slot.dex)}</b>
        {g && (
          <span className="text-right" style={{ fontSize: `${7 * k}pt`, lineHeight: 1.15, color: "#52525b" }}>
            Geração {g.gen}
            <br />
            {g.region}
          </span>
        )}
      </div>
      <div className="flex aspect-square w-full items-center justify-center bg-white" style={{ border: "0.5pt solid #e4e4e7", borderRadius: `${2.5 * k}mm` }}>
        {slot.sprite ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={slot.sprite} alt="" loading="eager" style={{ width: "90%", height: "90%", objectFit: "contain", imageRendering: "pixelated" }} />
        ) : (
          <span style={{ fontSize: `${48 * k}pt`, color: "#d4d4d8", fontWeight: 700 }}>?</span>
        )}
      </div>
      <div className="flex flex-1 items-center justify-center truncate text-center font-bold" style={{ fontSize: `${Math.max(8, 15 - Math.max(0, (slot.name?.length ?? 0) - 10)) * k}pt` }}>
        {slot.name ?? "—"}
      </div>
    </div>
  );
}

function Sheet({ page, layout, cfg }: { page: Item[]; layout: PrintLayout; cfg: PrintConfig }) {
  const { width: cw, height: ch } = layout.card;
  const band = Math.min(5, ch * 0.08);
  const fs = Math.max(4.5, Math.min(6.5, band * 1.15));
  return (
    <div className="sheet shadow-pop">
      {page.map((c, i) => {
        const slot = layout.slots[i];
        if (isSlot(c))
          return (
            <div
              key={`slot-${c.dex}`}
              className="sheet-slot"
              style={{ left: `${slot.x}mm`, top: `${slot.y}mm`, width: `${cw}mm`, height: `${ch}mm`, outline: cfg.cut_lines ? "0.25pt dashed #a1a1aa" : undefined }}
            >
              <SlotLabel slot={c} cw={cw} />
            </div>
          );
        const title = `${c.pokedex_number != null ? dex(c.pokedex_number) + " " : ""}${c.display_name}`;
        const subtitle = `${c.set_code ?? ""} ${c.number_full ?? "?"}`.trim();
        return (
          <div
            key={c.id}
            className="sheet-slot"
            style={{
              left: `${slot.x}mm`,
              top: `${slot.y}mm`,
              width: `${cw}mm`,
              height: `${ch}mm`,
              outline: cfg.cut_lines ? "0.25pt dashed #a1a1aa" : undefined,
            }}
          >
            {c.image_url ? (
              // eslint-disable-next-line @next/next/no-img-element
              <img src={c.image_url} alt="" loading="eager" />
            ) : (
              <div
                className="flex h-full w-full flex-col items-center justify-center text-center"
                style={{ background: "#f4f4f5", border: "0.6pt solid #a1a1aa", borderRadius: "3mm", padding: "3mm" }}
              >
                <div style={{ fontSize: `${Math.max(7, Math.min(13, cw / 5.2))}pt`, fontWeight: 700, color: "#18181b" }}>{title}</div>
                <div style={{ fontSize: `${Math.max(7, Math.min(13, cw / 5.2)) * 0.7}pt`, color: "#52525b", marginTop: "1mm" }}>{subtitle}</div>
              </div>
            )}
            {cfg.footer && (
              <div
                className="absolute inset-x-0 bottom-0 flex items-center justify-between gap-1"
                style={{ height: `${band}mm`, background: "rgba(255,255,255,.88)", padding: "0 1.2mm", fontSize: `${fs}pt`, color: "#18181b", lineHeight: 1 }}
              >
                <span className="truncate">
                  {title}
                  {cfg.footer_set && subtitle ? ` · ${subtitle}` : ""}
                </span>
                {cfg.footer_price && c.price_ref != null && <b className="shrink-0">{fmtBRL(c.price_ref)}</b>}
              </div>
            )}
          </div>
        );
      })}
      {layout.marks.length > 0 && (
        <svg className="pointer-events-none absolute inset-0" width="210mm" height="297mm" viewBox="0 0 210 297">
          {layout.marks.map((m, i) => (
            <line key={i} x1={m.x1} y1={m.y1} x2={m.x2} y2={m.y2} stroke="#000" strokeWidth={0.106} />
          ))}
        </svg>
      )}
    </div>
  );
}

function Slider({
  label,
  value,
  min,
  max,
  step,
  unit,
  onChange,
}: {
  label: string;
  value: number;
  min: number;
  max: number;
  step: number;
  unit: string;
  onChange: (v: number) => void;
}) {
  return (
    <label className="block">
      <div className="flex justify-between text-[12.5px]">
        <span>{label}</span>
        <span className="tabular-nums text-zinc-500">
          {value} {unit}
        </span>
      </div>
      <input
        type="range"
        min={min}
        max={max}
        step={step}
        value={value}
        onChange={(e) => onChange(Number(e.target.value))}
        className="mt-1 w-full accent-accent-600"
      />
    </label>
  );
}

function Toggle({ label, checked, onChange }: { label: string; checked: boolean; onChange: (v: boolean) => void }) {
  return (
    <label className="flex cursor-pointer items-center justify-between gap-3 text-[13px]">
      {label}
      <button
        type="button"
        role="switch"
        aria-checked={checked}
        onClick={() => onChange(!checked)}
        className={clsx("relative h-5 w-9 shrink-0 rounded-full transition", checked ? "bg-accent-600" : "bg-zinc-300 dark:bg-zinc-700")}
      >
        <span className={clsx("absolute top-0.5 h-4 w-4 rounded-full bg-white shadow transition", checked ? "left-[18px]" : "left-0.5")} />
      </button>
    </label>
  );
}
