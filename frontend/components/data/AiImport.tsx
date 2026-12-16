"use client";

import clsx from "clsx";
import { Loader2, Paperclip, Sparkles, X } from "lucide-react";
import { useRef, useState } from "react";
import useSWR from "swr";
import { useToast } from "@/components/Toast";
import { api } from "@/lib/api";
import type { AiStatus } from "@/lib/types";

const ACCEPT = ".txt,.csv,.tsv,.xlsx,.pdf,.png,.jpg,.jpeg,.webp";

/** Aviso do plano gratuito do Gemini, mostrado em toda tela que envia conteúdo à IA. */
export function DataNotice({ status, feature }: { status?: AiStatus; feature: string }) {
  const f = status?.features[feature];
  if (!f?.data_notice) return null;
  return (
    <p className="rounded-lg bg-amber-500/10 px-2.5 py-1.5 text-[12px] text-amber-700 dark:text-amber-400">
      Este recurso usa o Gemini do Google. No plano gratuito, o Google pode usar o conteúdo enviado para melhorar os produtos dele. Não envie dados
      pessoais.
    </p>
  );
}

/** Situação da IA para o recurso: pausa, falta de chave e quanto resta do limite diário. */
export function AiAvailability({ status, feature }: { status?: AiStatus; feature: string }) {
  if (!status) return null;
  const f = status.features[feature];
  if (status.paused) return <p className="text-[12px] text-rose-600 dark:text-rose-400">A IA está pausada pelo administrador.</p>;
  if (f && !f.ready) return <p className="text-[12px] text-rose-600 dark:text-rose-400">{f.problem}</p>;
  return (
    <p className="text-[12px] text-zinc-500">
      {f?.provider_name} · restam {status.remaining} de {status.daily_limit} usos hoje
    </p>
  );
}

export function AiImport<T>({ onPreview }: { onPreview: (p: T) => void }) {
  const toast = useToast();
  const { data: status, mutate } = useSWR<AiStatus>("/api/ai/status");
  const [text, setText] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [loading, setLoading] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);
  const ready = !!status && !status.paused && !!status.features.import?.ready && status.remaining > 0;

  const run = async () => {
    setLoading(true);
    try {
      const fd = new FormData();
      fd.append("text", text);
      if (file) fd.append("file", file);
      onPreview(await api<T>("/api/ai/import/extract", { method: "POST", body: fd }));
      setText("");
      setFile(null);
    } catch (e) {
      toast((e as Error).message, "error");
    } finally {
      setLoading(false);
      mutate();
    }
  };

  return (
    <section className="panel mt-4 p-4">
      <div className="flex items-center justify-between gap-3">
        <div className="flex items-center gap-2 text-[14px] font-semibold">
          <Sparkles className="h-4 w-4 text-accent-500" /> Importar com IA
        </div>
        <AiAvailability status={status} feature="import" />
      </div>
      <p className="mt-1 text-[12.5px] text-zinc-500">
        Cole uma lista em qualquer formato ou envie planilha (CSV, XLSX), print, foto das cartas ou PDF. A IA extrai as cartas e você confere tudo antes de
        importar.
      </p>
      <textarea
        className="input mt-3 min-h-[110px] font-mono text-[12.5px]"
        placeholder={"Ex.:\nCharizard ex 199/165 151 - R$ 1.200\n2x Pikachu SVP 027\nMew ex (MEW 151)"}
        value={text}
        onChange={(e) => setText(e.target.value)}
      />
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <button className="btn" onClick={() => fileRef.current?.click()}>
          <Paperclip className="h-3.5 w-3.5" /> {file ? "Trocar arquivo" : "Anexar arquivo"}
        </button>
        {file && (
          <span className="chip">
            {file.name}
            <button title="Remover" onClick={() => setFile(null)}>
              <X className="h-3 w-3" />
            </button>
          </span>
        )}
        <input ref={fileRef} type="file" accept={ACCEPT} hidden onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
        <button className={clsx("btn btn-primary ml-auto")} disabled={loading || !ready || (!text.trim() && !file)} onClick={run}>
          {loading ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Sparkles className="h-3.5 w-3.5" />}
          {loading ? "Lendo…" : "Extrair cartas"}
        </button>
      </div>
      <div className="mt-2">
        <DataNotice status={status} feature="import" />
      </div>
    </section>
  );
}
