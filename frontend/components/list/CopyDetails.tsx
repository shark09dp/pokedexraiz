"use client";

import { Copy, ShoppingBag } from "lucide-react";
import { useState } from "react";
import useSWR, { useSWRConfig } from "swr";
import { api } from "@/lib/api";
import { CONDITION_LABEL, FINISH_LABEL, LANGUAGE_LABEL, parseBRNumber } from "@/lib/format";
import type { Card, Condition, ListSummary } from "@/lib/types";
import { Modal } from "../Modal";
import { useToast } from "../Toast";

type Patch = Record<string, unknown>;

/** Estado, idioma, acabamento, graduação e compra de uma cópia física (cartas de uma coleção). */
export function CopyDetails({ card, onUpdate }: { card: Card; onUpdate: (c: Card, patch: Patch) => Promise<Card> }) {
  const { mutate } = useSWRConfig();
  const toast = useToast();
  const save = (patch: Patch) => onUpdate(card, patch);

  const another = async () => {
    await api(`/api/cards/${card.id}/copy`, { method: "POST", json: { list_id: card.list_id } });
    await mutate(`/api/lists/${card.list_id}`);
    mutate("/api/lists");
    toast("Mais uma cópia adicionada à coleção");
  };

  return (
    <div className="space-y-2">
      <div className="grid grid-cols-3 gap-2">
        <Select label="Estado" value={card.condition} options={CONDITION_LABEL} short onChange={(v) => save({ condition: v })} />
        <Select label="Idioma" value={card.language} options={LANGUAGE_LABEL} onChange={(v) => save({ language: v })} />
        <Select label="Acabamento" value={card.finish} options={FINISH_LABEL} onChange={(v) => save({ finish: v })} />
      </div>
      <div className="grid grid-cols-3 gap-2">
        <Text label="Graduação" placeholder="PSA, CGC…" value={card.grade_company} onSave={(v) => save({ grade_company: v })} />
        <Text label="Nota" placeholder="10" value={card.grade} onSave={(v) => save({ grade: v })} />
        <label className="block">
          <span className="label">Comprada em</span>
          <input
            type="date"
            className="input mt-1"
            defaultValue={card.acquired_at ?? ""}
            key={`${card.id}-${card.acquired_at}`}
            onBlur={(e) => e.target.value !== (card.acquired_at ?? "") && save({ acquired_at: e.target.value || null })}
          />
        </label>
      </div>
      <Text label="Onde comprei" placeholder="Loja, evento, troca…" value={card.acquired_from} onSave={(v) => save({ acquired_from: v })} />
      <div className="flex items-center justify-between pt-1">
        <span className="text-[12px] text-zinc-500">
          {card.copies > 1 ? `${card.copies} cópias desta carta nesta coleção` : "Cada linha da coleção é uma cópia física."}
        </span>
        <button className="btn" onClick={another}>
          <Copy className="h-3.5 w-3.5" /> Mais uma cópia
        </button>
      </div>
    </div>
  );
}

/** Botão e diálogo "Comprei": a cópia nova entra na coleção com os detalhes da compra. */
export function BoughtButton({ card, onReplace }: { card: Card; onReplace: (c: Card) => void }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button className="btn btn-primary h-6 rounded-full px-2 text-[11.5px]" onClick={() => setOpen(true)}>
        <ShoppingBag className="h-3 w-3" /> Comprei
      </button>
      {open && <BoughtDialog card={card} onClose={() => setOpen(false)} onReplace={onReplace} />}
    </>
  );
}

function BoughtDialog({ card, onClose, onReplace }: { card: Card; onClose: () => void; onReplace: (c: Card) => void }) {
  const { data: lists } = useSWR<ListSummary[]>("/api/lists");
  const { mutate } = useSWRConfig();
  const toast = useToast();
  const collections = lists?.filter((l) => l.kind === "collection") ?? [];
  const linked = lists?.find((l) => l.id === card.list_id)?.collection_id ?? null;
  const [collection, setCollection] = useState<number | null>(null);
  const [price, setPrice] = useState("");
  const [date, setDate] = useState(new Date().toISOString().slice(0, 10));
  const [from, setFrom] = useState("");
  const [condition, setCondition] = useState<Condition | "">("NM");
  const [language, setLanguage] = useState("");
  const [busy, setBusy] = useState(false);
  const chosen = collection ?? linked ?? collections[0]?.id ?? null;

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      const r = await api<{ card: Card; collection: { id: number; name: string } }>(`/api/cards/${card.id}/bought`, {
        method: "POST",
        json: {
          collection_id: chosen,
          paid_price: parseBRNumber(price),
          acquired_at: date || null,
          acquired_from: from.trim() || null,
          condition: condition || null,
          language: language || null,
        },
      });
      onReplace(r.card);
      mutate("/api/lists");
      mutate(`/api/lists/${r.collection.id}`);
      toast(`Cópia adicionada a ${r.collection.name} ✓`);
      onClose();
    } catch (err) {
      toast((err as Error).message, "error");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal onClose={onClose}>
      <form onSubmit={submit}>
        <h2 className="text-[15px] font-semibold">Comprei “{card.display_name}”</h2>
        <p className="mt-1 text-[12.5px] text-zinc-500">Uma cópia nova entra na coleção com estes detalhes; esta carta fica como conquistada.</p>
        {lists && collections.length === 0 ? (
          <p className="mt-4 rounded-lg bg-amber-500/10 p-3 text-[13px] text-amber-800 dark:text-amber-300">
            Você ainda não tem uma coleção. Crie uma lista e escolha o tipo Coleção.
          </p>
        ) : (
          <div className="mt-4 space-y-3">
            <label className="block">
              <span className="label">Coleção</span>
              <select className="input mt-1" value={chosen ?? ""} onChange={(e) => setCollection(Number(e.target.value))}>
                {collections.map((l) => (
                  <option key={l.id} value={l.id}>
                    {l.name}
                    {l.id === linked ? " (ligada a esta lista)" : ""}
                  </option>
                ))}
              </select>
            </label>
            <div className="grid grid-cols-2 gap-2">
              <label className="block">
                <span className="label">Paguei (R$)</span>
                <input className="input mt-1" inputMode="decimal" placeholder="0,00" value={price} onChange={(e) => setPrice(e.target.value)} />
              </label>
              <label className="block">
                <span className="label">Data</span>
                <input className="input mt-1" type="date" value={date} onChange={(e) => setDate(e.target.value)} />
              </label>
              <label className="block">
                <span className="label">Estado</span>
                <select className="input mt-1" value={condition} onChange={(e) => setCondition(e.target.value as Condition | "")}>
                  <option value="">—</option>
                  {Object.entries(CONDITION_LABEL).map(([k, v]) => (
                    <option key={k} value={k}>
                      {v}
                    </option>
                  ))}
                </select>
              </label>
              <label className="block">
                <span className="label">Idioma</span>
                <select className="input mt-1" value={language} onChange={(e) => setLanguage(e.target.value)}>
                  <option value="">—</option>
                  {Object.entries(LANGUAGE_LABEL).map(([k, v]) => (
                    <option key={k} value={k}>
                      {v}
                    </option>
                  ))}
                </select>
              </label>
            </div>
            <label className="block">
              <span className="label">Onde comprei</span>
              <input className="input mt-1" placeholder="Loja, evento, troca…" value={from} onChange={(e) => setFrom(e.target.value)} />
            </label>
          </div>
        )}
        <div className="mt-5 flex justify-end gap-2">
          <button type="button" className="btn" onClick={onClose}>
            Cancelar
          </button>
          <button className="btn btn-primary" disabled={busy || !chosen}>
            {busy ? "Salvando…" : "Registrar compra"}
          </button>
        </div>
      </form>
    </Modal>
  );
}

function Select({
  label,
  value,
  options,
  onChange,
  short,
}: {
  label: string;
  value: string | null;
  options: Record<string, string>;
  onChange: (v: string | null) => void;
  short?: boolean;
}) {
  return (
    <label className="block">
      <span className="label">{label}</span>
      <select className="input mt-1" value={value ?? ""} onChange={(e) => onChange(e.target.value || null)}>
        <option value="">—</option>
        {Object.entries(options).map(([k, v]) => (
          <option key={k} value={k}>
            {short ? k : v}
          </option>
        ))}
      </select>
    </label>
  );
}

function Text({ label, value, placeholder, onSave }: { label: string; value: string | null; placeholder?: string; onSave: (v: string | null) => void }) {
  return (
    <label className="block">
      <span className="label">{label}</span>
      <input
        className="input mt-1"
        placeholder={placeholder}
        defaultValue={value ?? ""}
        key={value ?? ""}
        onBlur={(e) => e.target.value.trim() !== (value ?? "") && onSave(e.target.value.trim() || null)}
      />
    </label>
  );
}
