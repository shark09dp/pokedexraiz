"use client";

import clsx from "clsx";
import { Download, Loader2, Minus, Plus } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import useSWR from "swr";
import { StudioTabs } from "@/components/photos/StudioTabs";
import { useToast } from "@/components/Toast";
import { api, downloadBlob } from "@/lib/api";
import { GENERATIONS } from "@/lib/dex";
import { dex } from "@/lib/format";
import type { ListDetail, ListSummary, PrintLayout, SpeciesData, SpeciesInfo } from "@/lib/types";

/** mesmo tom de fundo por geração do PDF (backend/app/labels.py) */
const GEN_TINT: Record<number, string> = {
  1: "#fde2e2", 2: "#fdf0d5", 3: "#dcf5e3", 4: "#dce8fb", 5: "#ececec",
  6: "#e3f0fb", 7: "#fde9d6", 8: "#ece1f8", 9: "#f9dcef",
};
const PREVIEW_PAGES = 3;
const STORAGE = "labels-studio";

export default function LabelsPage() {
  const toast = useToast();
  const [gens, setGens] = useState<number[]>([1]);
  const [missingIn, setMissingIn] = useState<number | null>(null);
  const [cropMarks, setCropMarks] = useState(true);
  const [cutLines, setCutLines] = useState(false);
  const [zoom, setZoom] = useState(0.6);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    try {
      const saved = JSON.parse(localStorage.getItem(STORAGE) ?? "null");
      if (saved) {
        setGens(saved.gens ?? [1]);
        setMissingIn(saved.missingIn ?? null);
        setCropMarks(saved.cropMarks ?? true);
        setCutLines(saved.cutLines ?? false);
      }
    } catch {
      /* ignora */
    }
  }, []);
  useEffect(() => {
    localStorage.setItem(STORAGE, JSON.stringify({ gens, missingIn, cropMarks, cutLines }));
  }, [gens, missingIn, cropMarks, cutLines]);

  const { data: lists } = useSWR<ListSummary[]>("/api/lists");
  const collections = lists?.filter((l) => l.kind === "collection") ?? [];
  const { data: species } = useSWR<SpeciesData>("/api/species");
  const { data: target } = useSWR<ListDetail>(missingIn ? `/api/lists/${missingIn}` : null);
  const { data: layout } = useSWR<PrintLayout>(["labels-layout", cropMarks, cutLines], () =>
    api<PrintLayout>("/api/print/layout", { method: "POST", json: { grid: "3x3", size_mode: "real", crop_marks: cropMarks, cut_lines: cutLines } }),
  );

  const chosen = useMemo(() => {
    if (!species) return [];
    const have = new Set(target?.cards.map((c) => c.pokedex_number) ?? []);
    return species.species.filter((s) => gens.includes(s.generation) && !(missingIn && have.has(s.dex)));
  }, [species, gens, missingIn, target]);
  const perPage = layout?.per_page ?? 9;
  const pageCount = Math.ceil(chosen.length / perPage);
  const pages = useMemo(() => {
    const out: SpeciesInfo[][] = [];
    for (let i = 0; i < Math.min(chosen.length, perPage * PREVIEW_PAGES); i += perPage) out.push(chosen.slice(i, i + perPage));
    return out;
  }, [chosen, perPage]);
  const noSprite = chosen.filter((s) => !s.sprite).length;

  const toggleGen = (g: number) => setGens((cur) => (cur.includes(g) ? cur.filter((x) => x !== g) : [...cur, g].sort((a, b) => a - b)));

  const pdf = async () => {
    if (!chosen.length) return;
    setBusy(true);
    try {
      await downloadBlob(
        "/api/print/labels",
        { generations: gens, missing_in: missingIn, crop_marks: cropMarks, cut_lines: cutLines },
        "pokedex-etiquetas.pdf",
      );
      toast(`PDF gerado: ${pageCount} folha(s), ${chosen.length} etiquetas`);
    } catch (e) {
      toast((e as Error).message, "error");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex h-full">
      <aside className="flex w-[360px] shrink-0 flex-col border-r border-zinc-200 bg-white dark:border-zinc-800 dark:bg-zinc-900">
        <div className="border-b border-zinc-200 px-5 py-4 dark:border-zinc-800">
          <h1 className="text-[17px] font-semibold tracking-tight">Estúdio de Impressão</h1>
          <p className="text-[12px] text-zinc-500">Etiquetas da Pokédex · tamanho de carta para o fichário</p>
          <div className="mt-2">
            <StudioTabs active="labels" />
          </div>
        </div>
        <div className="flex-1 space-y-6 overflow-y-auto px-5 py-4">
          <section>
            <div className="mb-2 flex items-center justify-between">
              <h3 className="label">Gerações</h3>
              <span className="flex gap-2 text-[11.5px]">
                <button className="text-accent-600 hover:underline" onClick={() => setGens(GENERATIONS.map((g) => g.gen))}>
                  todas
                </button>
                <button className="text-accent-600 hover:underline" onClick={() => setGens([])}>
                  nenhuma
                </button>
              </span>
            </div>
            <div className="grid grid-cols-3 gap-1.5">
              {GENERATIONS.map((g) => (
                <button
                  key={g.gen}
                  onClick={() => toggleGen(g.gen)}
                  className={clsx(
                    "rounded-lg border px-2 py-1.5 text-left text-[12px] transition",
                    gens.includes(g.gen)
                      ? "border-accent-500 bg-accent-50 text-accent-700 dark:bg-accent-500/10 dark:text-accent-300"
                      : "border-zinc-200 text-zinc-600 hover:border-zinc-300 dark:border-zinc-700 dark:text-zinc-400",
                  )}
                >
                  <span className="block font-medium">{g.gen}ª · {g.region}</span>
                  <span className="text-[10.5px] tabular-nums opacity-70">
                    {dex(g.first)}–{dex(g.last)}
                  </span>
                </button>
              ))}
            </div>
          </section>

          <section>
            <h3 className="label mb-2">Quais números</h3>
            <select className="input" value={missingIn ?? ""} onChange={(e) => setMissingIn(e.target.value ? Number(e.target.value) : null)}>
              <option value="">Todos das gerações escolhidas</option>
              {collections.map((l) => (
                <option key={l.id} value={l.id}>
                  Só os que faltam em {l.name}
                </option>
              ))}
            </select>
            <p className="mt-1 text-[11.5px] text-zinc-500">“Só os que faltam” imprime os números sem nenhuma carta na coleção, para marcar o lugar delas no fichário.</p>
          </section>

          <section className="space-y-1.5">
            <h3 className="label mb-2">Corte</h3>
            <label className="flex items-center gap-2 text-[13px]">
              <input type="checkbox" className="accent-accent-600" checked={cropMarks} onChange={(e) => setCropMarks(e.target.checked)} />
              Marcas de corte
            </label>
            <label className="flex items-center gap-2 text-[13px]">
              <input type="checkbox" className="accent-accent-600" checked={cutLines} onChange={(e) => setCutLines(e.target.checked)} />
              Linhas tracejadas em volta
            </label>
          </section>
        </div>
        <div className="space-y-2 border-t border-zinc-200 p-4 dark:border-zinc-800">
          <p className="text-[12px] text-zinc-500">
            {chosen.length} etiquetas · {pageCount} folha(s) A4, 9 por folha, 63 × 88 mm
            {noSprite > 0 && ` · ${noSprite} sprites serão baixados ao gerar o PDF`}
          </p>
          <p className="text-[11.5px] text-zinc-500">
            Na impressora, escolha <b>tamanho real / 100%</b> (não “ajustar à página”).
          </p>
          <button className="btn btn-primary w-full" disabled={!chosen.length || busy} onClick={pdf}>
            {busy ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Download className="h-3.5 w-3.5" />} Baixar PDF
          </button>
        </div>
      </aside>

      <section className="relative min-w-0 flex-1 overflow-auto bg-zinc-200/70 dark:bg-zinc-950">
        <div className="sticky top-0 z-10 flex items-center justify-between gap-1 bg-zinc-200/70 px-4 py-2 backdrop-blur dark:bg-zinc-950/80">
          <span className="text-[12px] text-zinc-500">
            {pageCount > PREVIEW_PAGES ? `Prévia das ${PREVIEW_PAGES} primeiras de ${pageCount} folhas` : ""}
          </span>
          <span className="flex items-center gap-1">
            <button className="btn btn-icon h-7 w-7" onClick={() => setZoom((z) => Math.max(0.25, +(z - 0.1).toFixed(2)))}>
              <Minus className="h-3.5 w-3.5" />
            </button>
            <span className="w-12 text-center text-[12px] tabular-nums text-zinc-500">{Math.round(zoom * 100)}%</span>
            <button className="btn btn-icon h-7 w-7" onClick={() => setZoom((z) => Math.min(1.5, +(z + 0.1).toFixed(2)))}>
              <Plus className="h-3.5 w-3.5" />
            </button>
          </span>
        </div>
        {(!species || !layout) && (
          <div className="flex justify-center py-24 text-zinc-400">
            <Loader2 className="h-5 w-5 animate-spin" />
          </div>
        )}
        {species && layout && !chosen.length && (
          <div className="py-24 text-center text-[13px] text-zinc-500">
            {gens.length ? "Nenhum número para imprimir: a coleção já tem todos dessas gerações." : "Escolha ao menos uma geração."}
          </div>
        )}
        {layout && (
          <div className="flex flex-col items-center gap-6 px-6 pb-10 pt-2">
            {pages.map((page, pi) => (
              <div key={pi} className="sheet-zoom" style={{ ["--sheet-zoom" as string]: zoom }}>
                <div className="sheet shadow-pop">
                  {page.map((s, i) => (
                    <LabelPreview key={s.dex} s={s} slot={layout.slots[i]} w={layout.card.width} h={layout.card.height} cutLines={cutLines} />
                  ))}
                  {layout.marks.length > 0 && (
                    <svg className="pointer-events-none absolute inset-0" width="210mm" height="297mm" viewBox="0 0 210 297">
                      {layout.marks.map((m, i) => (
                        <line key={i} x1={m.x1} y1={m.y1} x2={m.x2} y2={m.y2} stroke="#000" strokeWidth={0.106} />
                      ))}
                    </svg>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}

/** Reprodução em HTML da etiqueta do PDF: número, geração, sprite em pixel art e nome. */
function LabelPreview({ s, slot, w, h, cutLines }: { s: SpeciesInfo; slot: { x: number; y: number }; w: number; h: number; cutLines: boolean }) {
  const region = GENERATIONS.find((g) => g.gen === s.generation)?.region ?? "";
  return (
    <div
      className="sheet-slot flex flex-col"
      style={{
        left: `${slot.x}mm`,
        top: `${slot.y}mm`,
        width: `${w}mm`,
        height: `${h}mm`,
        padding: "4mm",
        background: GEN_TINT[s.generation] ?? "#f4f4f5",
        border: "0.5pt solid #d4d4d8",
        borderRadius: "3mm",
        outline: cutLines ? "0.25pt dashed #a1a1aa" : undefined,
        color: "#18181b",
      }}
    >
      <div className="flex items-start justify-between" style={{ height: "8.5mm" }}>
        <span style={{ fontSize: "20pt", fontWeight: 700, lineHeight: 1 }}>{dex(s.dex)}</span>
        <span className="text-right" style={{ fontSize: "7pt", color: "#52525b", lineHeight: 1.15 }}>
          Geração {s.generation}
          <br />
          {region}
        </span>
      </div>
      <div className="flex items-center justify-center bg-white" style={{ height: `${w - 8}mm`, border: "0.5pt solid #e4e4e7", borderRadius: "2.5mm" }}>
        {s.sprite ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={s.sprite} alt="" style={{ width: "100%", height: "100%", objectFit: "contain", imageRendering: "pixelated" }} />
        ) : (
          <span style={{ fontSize: "48pt", fontWeight: 700, color: "#d4d4d8" }}>?</span>
        )}
      </div>
      <div className="flex flex-1 items-center justify-center truncate" style={{ fontSize: "15pt", fontWeight: 700 }}>
        {s.name ?? "—"}
      </div>
    </div>
  );
}
