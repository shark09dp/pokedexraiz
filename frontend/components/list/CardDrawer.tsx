"use client";

import clsx from "clsx";
import {
  AlertTriangle,
  ArrowLeftRight,
  ChevronLeft,
  ChevronRight,

  ExternalLink,
  ImagePlus,
  Link2,
  Printer,
  RotateCcw,
  Trash2,
  X,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import useSWR from "swr";
import { api } from "@/lib/api";
import { RESOLUTION_LABEL, dex, fmtBRL, fmtEUR, fmtUSD } from "@/lib/format";
import type { Card, ListSummary } from "@/lib/types";
import { ArtPicker } from "../ArtPicker";
import { CardImage, CardThumb } from "../CardImage";
import { useToast } from "../Toast";
import { BoughtButton, CopyDetails } from "./CopyDetails";
import { StatusPill } from "./StatusPill";
import { InlineMoney } from "./TableView";

interface Props {
  card: Card;
  onClose: () => void;
  onPrev?: () => void;
  onNext?: () => void;
  onUpdate: (c: Card, patch: Record<string, unknown>) => Promise<Card>;
  onToggleOwned: (c: Card) => void;
  onReplace: (c: Card) => void;
  onRemoved: (id: number) => void;
}

export function CardDrawer({ card, onClose, onPrev, onNext, onUpdate, onToggleOwned, onReplace, onRemoved }: Props) {
  const toast = useToast();
  const { data: lists } = useSWR<ListSummary[]>("/api/lists");
  const [picking, setPicking] = useState(false);
  const [zoom, setZoom] = useState(false);
  const [notes, setNotes] = useState(card.notes ?? "");
  const [urlInput, setUrlInput] = useState("");
  const [showUrl, setShowUrl] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);

  useEffect(() => setNotes(card.notes ?? ""), [card.id, card.notes]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (picking) return;
      const t = e.target as HTMLElement;
      if (t && ["INPUT", "TEXTAREA", "SELECT"].includes(t.tagName)) return;
      if (e.key === "Escape") onClose();
      if ((e.key === "ArrowDown" || e.key === "j") && onNext) onNext();
      if ((e.key === "ArrowUp" || e.key === "k") && onPrev) onPrev();
      if (e.key === "t") onToggleOwned(card);
      if (e.key === "p") onUpdate(card, { to_print: !card.to_print });
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [card, picking, onClose, onNext, onPrev, onToggleOwned, onUpdate]);

  const upload = async (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    try {
      onReplace(await api<Card>(`/api/cards/${card.id}/image`, { method: "POST", body: fd }));
      toast("Imagem personalizada salva");
    } catch (e) {
      toast((e as Error).message, "error");
    }
  };
  const fromUrl = async () => {
    if (!urlInput.trim()) return;
    const fd = new FormData();
    fd.append("url", urlInput.trim());
    try {
      onReplace(await api<Card>(`/api/cards/${card.id}/image`, { method: "POST", body: fd }));
      setUrlInput("");
      setShowUrl(false);
      toast("Imagem baixada e salva no cache");
    } catch (e) {
      toast((e as Error).message, "error");
    }
  };
  const clearCustom = async () => {
    onReplace(await api<Card>(`/api/cards/${card.id}/image`, { method: "DELETE" }));
    toast("Voltou para a imagem do catálogo");
  };
  const copyTo = async (listId: number, move: boolean) => {
    await api(`/api/cards/${card.id}/copy`, { method: "POST", json: { list_id: listId, move } });
    const target = lists?.find((l) => l.id === listId)?.name;
    toast(move ? `Movida para ${target}` : `Copiada para ${target}`);
    if (move) onRemoved(card.id);
  };
  const remove = async () => {
    if (!window.confirm(`Remover “${card.display_name}” desta lista?`)) return;
    await api(`/api/cards/${card.id}`, { method: "DELETE" });
    onRemoved(card.id);
    toast("Carta removida");
  };

  const online = card.catalog?.online_price;
  const review = ["ambiguous", "not_found", "pending"].includes(card.resolution_status);

  return (
    <>
      <div className="no-print fixed inset-0 z-40 bg-zinc-950/20 animate-fade-in" onClick={onClose} />
      <aside data-drawer-open className="no-print fixed inset-y-0 right-0 z-50 flex w-full max-w-[460px] flex-col border-l border-zinc-200 bg-white shadow-pop animate-slide-in dark:border-zinc-800 dark:bg-zinc-900">
        <div className="flex h-12 items-center gap-1 border-b border-zinc-200 px-3 dark:border-zinc-800">
          <button className="btn btn-ghost btn-icon" onClick={onPrev} disabled={!onPrev} title="Anterior (↑ / K)">
            <ChevronLeft className="h-4 w-4" />
          </button>
          <button className="btn btn-ghost btn-icon" onClick={onNext} disabled={!onNext} title="Próxima (↓ / J)">
            <ChevronRight className="h-4 w-4" />
          </button>
          <span className="ml-1 truncate text-[12px] text-zinc-500">{card.list_name}</span>
          <button className="btn btn-ghost btn-icon ml-auto" onClick={onClose} title="Fechar (Esc)">
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto">
          <div className="flex gap-4 p-5">
            <button className="w-40 shrink-0" onClick={() => card.image_url && setZoom(true)} title="Ampliar">
              <CardImage card={card} priority />
            </button>
            <div className="min-w-0 flex-1">
              <div className="text-[12px] tabular-nums text-zinc-400">{dex(card.pokedex_number)}</div>
              <h2 className="text-[18px] font-semibold leading-tight tracking-tight">{card.display_name}</h2>
              <div className="mt-1 text-[12.5px] text-zinc-500">
                {card.set_name} {card.set_code && <span className="chip ml-1">{card.set_code}</span>}
              </div>
              <div className="mt-0.5 text-[12.5px] tabular-nums text-zinc-500">Nº {card.number_full ?? "?"}</div>
              {card.catalog?.rarity && <div className="mt-0.5 text-[12px] text-zinc-400">{card.catalog.rarity}</div>}
              <div className="mt-2 flex flex-wrap gap-1">
                {card.variant_tags.map((t) => (
                  <span key={t} className="chip">
                    {t}
                  </span>
                ))}
              </div>
              <div className="mt-3 flex flex-wrap items-center gap-2">
                <StatusPill card={card} onClick={() => onToggleOwned(card)} />
                {card.list_kind !== "collection" && <BoughtButton card={card} onReplace={onReplace} />}
                {card.list_kind !== "collection" && card.copies > 0 && (
                  <span className="chip" title="Cópias na coleção">
                    {card.copies} {card.copies === 1 ? "cópia" : "cópias"}
                  </span>
                )}
                <button
                  className={clsx("btn h-6 rounded-full px-2 text-[11.5px]", card.to_print && "btn-primary")}
                  onClick={() => onUpdate(card, { to_print: !card.to_print })}
                >
                  <Printer className="h-3 w-3" /> {card.to_print ? "Para imprimir" : "Imprimir"}
                </button>
              </div>
            </div>
          </div>

          {review && (
            <div className="mx-5 mb-4 flex items-start gap-2 rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-[12.5px] text-amber-800 dark:text-amber-300">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
              <div>
                <div className="font-medium">{RESOLUTION_LABEL[card.resolution_status]}</div>
                <div className="opacity-80">
                  {card.candidates_count ? `${card.candidates_count} sugestões encontradas. ` : ""}Escolha a carta certa para baixar a imagem e os preços.
                </div>
                <button className="btn mt-2 h-7" onClick={() => setPicking(true)}>
                  <ArrowLeftRight className="h-3.5 w-3.5" /> Escolher carta
                </button>
              </div>
            </div>
          )}

          <div className="space-y-5 px-5 pb-6">
            <Section title="Imagem">
              <div className="flex flex-wrap gap-2">
                <button className="btn" onClick={() => setPicking(true)}>
                  <ArrowLeftRight className="h-3.5 w-3.5" /> Trocar arte
                </button>
                <button className="btn" onClick={() => fileRef.current?.click()}>
                  <ImagePlus className="h-3.5 w-3.5" /> Enviar imagem
                </button>
                <button className="btn" onClick={() => setShowUrl((s) => !s)}>
                  <Link2 className="h-3.5 w-3.5" /> URL
                </button>
                {card.has_custom_image && (
                  <button className="btn btn-ghost" onClick={clearCustom}>
                    <RotateCcw className="h-3.5 w-3.5" /> Usar a do catálogo
                  </button>
                )}
                <input ref={fileRef} type="file" accept="image/*" hidden onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])} />
              </div>
              {showUrl && (
                <div className="mt-2 flex gap-2">
                  <input className="input" placeholder="https://…/carta.png" value={urlInput} onChange={(e) => setUrlInput(e.target.value)} onKeyDown={(e) => e.key === "Enter" && fromUrl()} />
                  <button className="btn btn-primary" onClick={fromUrl}>
                    Baixar
                  </button>
                </div>
              )}
              <p className="mt-1.5 text-[11.5px] text-zinc-400">
                Fonte: {sourceLabel(card.image_source)}
                {card.confidence != null && card.resolution_status !== "manual" && ` · identificação ${Math.round(card.confidence * 100)}%`}
              </p>
            </Section>

            <Section title="Preços">
              <div className="grid grid-cols-3 gap-2">
                <MoneyField label="Mín." value={card.price_min} onSave={(v) => onUpdate(card, { price_min: v })} />
                <MoneyField label="Médio" value={card.price_avg} onSave={(v) => onUpdate(card, { price_avg: v })} />
                <MoneyField label="Máx." value={card.price_max} onSave={(v) => onUpdate(card, { price_max: v })} />
              </div>
              <div className="mt-2 grid grid-cols-3 gap-2">
                <MoneyField label="Paguei" value={card.paid_price} onSave={(v) => onUpdate(card, { paid_price: v })} />
                <div className="col-span-2 rounded-lg bg-zinc-50 px-2.5 py-1.5 text-[12px] dark:bg-zinc-800/60">
                  <div className="label">Online (referência)</div>
                  {online ? (
                    <div className="mt-0.5 flex flex-wrap gap-x-3 tabular-nums">
                      {online.cardmarket_avg != null && <span title="Cardmarket médio">CM {fmtEUR(online.cardmarket_avg)}</span>}
                      {online.cardmarket_trend != null && <span className="text-zinc-500" title="Cardmarket tendência">tend. {fmtEUR(online.cardmarket_trend)}</span>}
                      {online.tcgplayer_market != null && <span title="TCGplayer market">TCGP {fmtUSD(online.tcgplayer_market)}</span>}
                    </div>
                  ) : (
                    <div className="mt-0.5 text-zinc-400">sem dados</div>
                  )}
                </div>
              </div>
              {card.price_raw_note && (
                <p className="mt-2 rounded-lg border border-dashed border-zinc-200 px-2.5 py-1.5 text-[12px] text-zinc-500 dark:border-zinc-700">
                  {card.price_raw_note}
                </p>
              )}
              {card.paid_price != null && card.price_ref != null && (
                <p className="mt-1.5 text-[11.5px] text-zinc-400">
                  Pago {fmtBRL(card.paid_price)} vs. referência {fmtBRL(card.price_ref)} ({card.paid_price <= card.price_ref ? "abaixo" : "acima"} da referência)
                </p>
              )}
            </Section>

            {card.list_kind === "collection" && (
              <Section title="Detalhes da cópia">
                <CopyDetails card={card} onUpdate={onUpdate} />
              </Section>
            )}

            {(card.owned_ref || card.owned_hint) && (
              <Section title="Tenho hoje">
                {card.owned_ref ? (
                  <a href={`/lists/${card.owned_ref.list_id}?card=${card.owned_ref.id}`} className="flex items-center gap-3 rounded-lg border border-zinc-200 p-2 hover:bg-zinc-50 dark:border-zinc-800 dark:hover:bg-zinc-800/50">
                    <CardThumb card={{ ...card, image_url: card.owned_ref.image_url }} className="w-10" />
                    <div className="text-[13px]">
                      <div className="font-medium">{card.owned_ref.display_name}</div>
                      <div className="text-[12px] text-zinc-500">{card.owned_ref.number_full}</div>
                    </div>
                    <ExternalLink className="ml-auto h-3.5 w-3.5 text-zinc-400" />
                  </a>
                ) : (
                  <p className="text-[13px] text-zinc-500">{card.owned_hint}</p>
                )}
              </Section>
            )}

            <Section title="Notas">
              <textarea
                className="input min-h-[72px] py-2"
                value={notes}
                placeholder='Ex.: "Liga lista como 38/97", "arte alternativa"…'
                onChange={(e) => setNotes(e.target.value)}
                onBlur={() => notes !== (card.notes ?? "") && onUpdate(card, { notes: notes.trim() || null })}
              />
            </Section>

            <Section title="Organizar">
              <div className="flex flex-wrap gap-2">
                <select className="input w-auto" value="" onChange={(e) => e.target.value && copyTo(Number(e.target.value), false)}>
                  <option value="">Copiar para…</option>
                  {lists?.filter((l) => l.id !== card.list_id).map((l) => (
                    <option key={l.id} value={l.id}>
                      {l.name}
                    </option>
                  ))}
                </select>
                <select className="input w-auto" value="" onChange={(e) => e.target.value && copyTo(Number(e.target.value), true)}>
                  <option value="">Mover para…</option>
                  {lists?.filter((l) => l.id !== card.list_id).map((l) => (
                    <option key={l.id} value={l.id}>
                      {l.name}
                    </option>
                  ))}
                </select>
                <button className="btn btn-ghost btn-danger ml-auto" onClick={remove}>
                  <Trash2 className="h-3.5 w-3.5" /> Remover
                </button>
              </div>
            </Section>

            <details className="text-[12px] text-zinc-500">
              <summary className="cursor-pointer select-none">Dados originais</summary>
              <div className="mt-2 space-y-1 rounded-lg bg-zinc-50 p-2.5 font-mono text-[11px] dark:bg-zinc-800/60">
                <div>{card.raw_name}</div>
                <div>
                  setId: {card.set_alias} · {card.set_name_raw}
                </div>
                {card.catalog && <div>catálogo: {card.catalog.id}</div>}
                {card.parse_warnings.map((w) => (
                  <div key={w} className="text-amber-600">
                    ⚠ {w}
                  </div>
                ))}
              </div>
            </details>
          </div>
        </div>
        <div className="flex items-center gap-3 border-t border-zinc-200 px-4 py-2 text-[11px] text-zinc-400 dark:border-zinc-800">
          <span><span className="kbd">T</span> tenho/falta</span>
          <span><span className="kbd">P</span> imprimir</span>
          <span><span className="kbd">J</span>/<span className="kbd">K</span> navegar</span>
        </div>
      </aside>

      {picking && <ArtPicker card={card} onClose={() => setPicking(false)} onResolved={onReplace} />}
      {zoom && card.image_url && (
        <div className="no-print fixed inset-0 z-[85] flex items-center justify-center bg-zinc-950/80 p-8 animate-fade-in" onClick={() => setZoom(false)}>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src={card.image_url} alt={card.display_name} className="max-h-full rounded-2xl shadow-pop" />
        </div>
      )}
    </>
  );
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section>
      <h3 className="label mb-2">{title}</h3>
      {children}
    </section>
  );
}

function MoneyField({ label, value, onSave }: { label: string; value: number | null; onSave: (v: number | null) => void }) {
  return (
    <label className="rounded-lg border border-zinc-200 px-1 py-1 dark:border-zinc-700">
      <span className="label block px-1.5">{label}</span>
      <InlineMoney value={value} onSave={onSave} />
    </label>
  );
}

function sourceLabel(s: string | null): string {
  switch (s) {
    case "tcgdex-pt":
      return "TCGdex (português)";
    case "tcgdex-en":
      return "TCGdex (inglês)";
    case "pokemontcg":
      return "PokemonTCG Data";
    case "custom":
      return "imagem personalizada";
    default:
      return s ?? "sem imagem";
  }
}
