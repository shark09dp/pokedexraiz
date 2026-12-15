"use client";

import { AlertTriangle, Check, CheckCircle2, Loader2, X } from "lucide-react";
import useSWR from "swr";
import type { Job } from "@/lib/types";

function eta(job: Job): string | null {
  if (!job.total || !job.done || !job.step_started_at || job.done >= job.total) return null;
  const elapsed = (Date.now() - new Date(job.step_started_at).getTime()) / 1000;
  const left = Math.round((elapsed / job.done) * (job.total - job.done));
  if (!isFinite(left) || left < 2) return null;
  return left < 60 ? `~${left}s restantes` : `~${Math.ceil(left / 60)} min restantes`;
}

/**
 * Painel de progresso de uma tarefa: etapa atual com barra e contagem, etapas já concluídas
 * e o resumo ao final. Sem `jobId`, acompanha a tarefa em andamento (filtrando por lista, se dado).
 */
export function JobProgress({
  jobId,
  listId,
  onClose,
  compact,
}: {
  jobId?: string;
  listId?: number;
  onClose?: () => void;
  compact?: boolean;
}) {
  const { data: jobs } = useSWR<Job[]>("/api/jobs", {
    refreshInterval: (latest) => (latest?.some((j) => j.status === "running" || j.status === "queued") ? 800 : 8000),
  });
  const job = jobId
    ? jobs?.find((j) => j.id === jobId)
    : jobs?.find(
        (j) =>
          (j.status === "running" || j.status === "queued") &&
          (listId == null || !j.meta?.list_ids || j.meta.list_ids.includes(listId)),
      );
  if (!job) return null;

  const active = job.status === "running" || job.status === "queued";
  const pct = job.total ? Math.min(100, Math.round((job.done / job.total) * 100)) : null;
  const left = active ? eta(job) : null;

  return (
    <div className="panel mb-5 overflow-hidden" role="status" aria-live="polite">
      <div className="flex items-start gap-3 px-4 py-3">
        <span className="mt-0.5">
          {active ? (
            <Loader2 className="h-4 w-4 animate-spin text-accent-500" />
          ) : job.status === "error" ? (
            <AlertTriangle className="h-4 w-4 text-amber-500" />
          ) : (
            <CheckCircle2 className="h-4 w-4 text-emerald-500" />
          )}
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex items-baseline justify-between gap-3">
            <div className="truncate text-[13px] font-medium">
              {job.label}
              {job.status === "queued" && <span className="ml-2 text-zinc-400">aguardando outra tarefa terminar…</span>}
              {job.status === "done" && <span className="ml-2 font-normal text-zinc-500">concluído</span>}
              {job.status === "error" && <span className="ml-2 font-normal text-rose-500">falhou</span>}
            </div>
            {active && pct != null && <span className="shrink-0 text-[12px] tabular-nums text-zinc-500">{pct}%</span>}
          </div>

          {active && (
            <>
              <div className="mt-0.5 flex justify-between gap-3 text-[12px] text-zinc-500">
                <span className="truncate">
                  {job.step || "Preparando…"}
                  {job.total > 0 && ` · ${job.done} de ${job.total}`}
                </span>
                {left && <span className="shrink-0">{left}</span>}
              </div>
              <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-zinc-200 dark:bg-zinc-800">
                <div
                  className={`h-full rounded-full bg-accent-500 transition-all duration-500 ${pct == null ? "w-1/3 animate-pulse" : ""}`}
                  style={pct != null ? { width: `${pct}%` } : undefined}
                />
              </div>
            </>
          )}

          {!active && (job.message || job.error) && (
            <div className={`mt-0.5 text-[12px] ${job.error ? "text-rose-500" : "text-zinc-500"}`}>{job.error || job.message}</div>
          )}

          {!compact && job.history.length > 0 && (
            <ul className="mt-2.5 space-y-1">
              {job.history.map((h, i) => (
                <li key={i} className="flex items-center gap-2 text-[12px] text-zinc-500">
                  <Check className="h-3 w-3 text-emerald-500" />
                  <span>{h.step}</span>
                  {h.total > 0 && <span className="tabular-nums text-zinc-400">{h.done}/{h.total}</span>}
                </li>
              ))}
            </ul>
          )}
        </div>
        {onClose && !active && (
          <button className="btn btn-ghost h-7 w-7 px-0" onClick={onClose} title="Fechar">
            <X className="h-3.5 w-3.5" />
          </button>
        )}
      </div>
    </div>
  );
}
