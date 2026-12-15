"use client";

import { AlertTriangle, CheckCircle2, Loader2 } from "lucide-react";
import { useEffect, useRef } from "react";
import useSWR, { useSWRConfig } from "swr";
import { timeAgo } from "@/lib/format";
import type { Job } from "@/lib/types";
import { useToast } from "./Toast";

/** Mostra a tarefa em andamento e, quando ela termina, revalida todos os dados da tela. */
export function JobsIndicator() {
  const { mutate } = useSWRConfig();
  const toast = useToast();
  const { data: jobs } = useSWR<Job[]>("/api/jobs", {
    refreshInterval: (latest) => (latest?.some((j) => j.status === "running" || j.status === "queued") ? 1200 : 8000),
  });
  const running = jobs?.find((j) => j.status === "running" || j.status === "queued");
  const seen = useRef<Record<string, string>>({});

  useEffect(() => {
    if (!jobs) return;
    for (const j of jobs) {
      const prev = seen.current[j.id];
      if (prev && prev !== j.status && (j.status === "done" || j.status === "error")) {
        mutate((key) => typeof key === "string" && key !== "/api/jobs");
        if (j.status === "done") toast(`${j.label}: concluído${j.message ? ` — ${j.message}` : ""}`);
        else toast(`${j.label}: falhou — ${j.error}`, "error");
      }
      seen.current[j.id] = j.status;
    }
  }, [jobs, mutate, toast]);

  if (!running) {
    const last = jobs?.[0];
    if (!last) return null;
    return (
      <div className="flex items-center gap-1.5 text-[11.5px] text-zinc-400" title={last.message || last.error || ""}>
        {last.status === "error" ? (
          <AlertTriangle className="h-3.5 w-3.5 text-amber-500" />
        ) : (
          <CheckCircle2 className="h-3.5 w-3.5 text-emerald-500" />
        )}
        <span className="truncate">{last.status === "error" ? `${last.label}: falhou` : `Tudo pronto · ${timeAgo(last.finished_at)}`}</span>
      </div>
    );
  }
  const pct = running.total ? Math.round((running.done / running.total) * 100) : null;
  return (
    <div className="rounded-lg bg-zinc-100 p-2 dark:bg-zinc-800/70">
      <div className="flex items-center gap-1.5 text-[12px] font-medium">
        <Loader2 className="h-3.5 w-3.5 animate-spin text-accent-500" />
        <span className="truncate">{running.label}</span>
      </div>
      <div className="mt-1 truncate text-[11px] text-zinc-500">
        {running.step || "Na fila…"}
        {pct != null && ` · ${running.done}/${running.total}`}
      </div>
      <div className="mt-1.5 h-1 overflow-hidden rounded-full bg-zinc-200 dark:bg-zinc-700">
        <div
          className="h-full rounded-full bg-accent-500 transition-all"
          style={{ width: pct != null ? `${pct}%` : "30%" }}
        />
      </div>
    </div>
  );
}
