"use client";

import clsx from "clsx";
import { AlertTriangle, CheckCircle2, CloudDownload, DatabaseBackup, Download, FileJson, FolderSync, ImageDown, Loader2, RefreshCw, Sparkles, SquareDashed, Upload, XCircle } from "lucide-react";
import { useRouter } from "next/navigation";
import { useRef, useState } from "react";
import useSWR, { useSWRConfig } from "swr";
import { useSession } from "@/components/AuthGate";
import { AiImport } from "@/components/data/AiImport";
import { JobProgress } from "@/components/JobProgress";
import { useToast } from "@/components/Toast";
import { api, startJob } from "@/lib/api";
import { KIND_LABEL, dex, priceRange, timeAgo } from "@/lib/format";
import type { Job, ListKind, ListSummary, Stats } from "@/lib/types";

interface PreviewRow {
  index: number;
  raw_name: string;
  pokedex_number: number | null;
  display_name: string;
  variant_tags: string[];
  card_number: string | null;
  printed_total: string | null;
  set_alias: string | null;
  set_name_raw: string | null;
  set_id: string | null;
  set_label: string | null;
  price_min: number | null;
  price_avg: number | null;
  price_max: number | null;
  price_raw_note: string | null;
  owned_hint: string | null;
  warnings: string[];
  state: "ok" | "warn" | "error";
}
interface Preview {
  file_name: string;
  file_hash: string;
  suggested: { name: string; kind: ListKind };
  existing_list: { id: number; name: string } | null;
  already_imported: boolean;
  raw_items: Record<string, unknown>[];
  summary: { total: number; ok: number; warn: number; error: number };
  items: PreviewRow[];
  ai_warnings?: string[];
}
interface Run {
  id: number;
  file_name: string;
  source: string;
  list_id: number | null;
  report: { added?: number; unchanged?: number; count?: number; list?: string } | null;
  created_at: string;
}

export default function DataPage() {
  const toast = useToast();
  const admin = useSession().me.role === "admin";
  const router = useRouter();
  const { mutate } = useSWRConfig();
  const { data: stats } = useSWR<Stats>("/api/stats");
  const { data: runs } = useSWR<Run[]>("/api/import/runs");
  const { data: lists } = useSWR<ListSummary[]>("/api/lists");
  const [preview, setPreview] = useState<Preview | null>(null);
  const [loading, setLoading] = useState(false);
  const [drag, setDrag] = useState(false);
  const [name, setName] = useState("");
  const [kind, setKind] = useState<ListKind>("custom");
  const [mode, setMode] = useState<"new" | "merge">("new");
  const [target, setTarget] = useState<number | "">("");
  const [onlyIssues, setOnlyIssues] = useState(false);
  const [committing, setCommitting] = useState(false);
  const [trackedJob, setTrackedJob] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const backupRef = useRef<HTMLInputElement>(null);

  const show = (p: Preview) => {
    setPreview(p);
    setName(p.suggested.name);
    setKind(p.suggested.kind);
    setMode(p.existing_list ? "merge" : "new");
    setTarget(p.existing_list?.id ?? "");
  };

  const load = async (file: File) => {
    setLoading(true);
    try {
      const fd = new FormData();
      fd.append("file", file);
      show(await api<Preview>("/api/import/preview", { method: "POST", body: fd }));
    } catch (e) {
      toast((e as Error).message, "error");
    } finally {
      setLoading(false);
    }
  };

  const commit = async () => {
    if (!preview) return;
    setCommitting(true);
    let r: { list_id: number; report: { added: number; unchanged: number }; job: Job };
    try {
      r = await api<typeof r>("/api/import/commit", {
      method: "POST",
      json: {
        file_name: preview.file_name,
        items: preview.raw_items,
        list_name: name,
        kind,
        target_list_id: mode === "merge" && target ? target : null,
        source: preview.ai_warnings ? "ai" : "upload",
      },
      });
    } catch (e) {
      toast((e as Error).message, "error");
      return;
    } finally {
      setCommitting(false);
    }
    toast(`${r.report.added} cartas importadas${r.report.unchanged ? ` (${r.report.unchanged} já existiam)` : ""}. O progresso da identificação aparece no topo da lista.`);
    mutate("/api/jobs");
    setPreview(null);
    mutate("/api/lists");
    mutate("/api/import/runs");
    router.push(`/lists/${r.list_id}`);
  };

  const job = async (kindName: string, label: string) => {
    const j = await startJob(kindName);
    setTrackedJob(j.id);
    toast(`${label} iniciado`, "info");
    mutate("/api/jobs");
    window.scrollTo({ top: 0, behavior: "smooth" });
  };

  const restore = async (file: File) => {
    if (!window.confirm("Restaurar o backup substitui TODAS as suas listas pelas do arquivo. Continuar?")) return;
    const fd = new FormData();
    fd.append("file", file);
    try {
      const r = await api<{ lists: number; cards: number }>("/api/import/backup", { method: "POST", body: fd });
      toast(`Backup restaurado: ${r.lists} listas, ${r.cards} cartas`);
      mutate(() => true);
    } catch (e) {
      toast((e as Error).message, "error");
    }
  };

  const rows = preview?.items.filter((r) => !onlyIssues || r.state !== "ok") ?? [];

  return (
    <div className="mx-auto max-w-6xl px-8 py-8">
      <header className="mb-6">
        <h1 className="text-2xl font-semibold tracking-tight">Importar & Dados</h1>
        <p className="mt-1 text-[13px] text-zinc-500">Importe listas JSON, sincronize o catálogo e faça backup das suas listas.</p>
      </header>

      {trackedJob ? <JobProgress jobId={trackedJob} onClose={() => setTrackedJob(null)} /> : <JobProgress />}

      {/* Importador */}
      {!preview && (
        <div
          onDragOver={(e) => {
            e.preventDefault();
            setDrag(true);
          }}
          onDragLeave={() => setDrag(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDrag(false);
            const f = e.dataTransfer.files[0];
            if (f) load(f);
          }}
          onClick={() => fileRef.current?.click()}
          className={clsx(
            "panel flex cursor-pointer flex-col items-center justify-center gap-2 border-2 border-dashed py-14 text-center transition",
            drag ? "border-accent-500 bg-accent-50/50 dark:bg-accent-500/10" : "hover:border-zinc-300 dark:hover:border-zinc-700",
          )}
        >
          {loading ? <Loader2 className="h-7 w-7 animate-spin text-zinc-400" /> : <FileJson className="h-8 w-8 text-zinc-400" />}
          <div className="text-[14px] font-medium">Arraste um arquivo JSON aqui ou clique para escolher</div>
          <div className="max-w-lg text-[12.5px] text-zinc-500">
            Formato: lista de objetos com <code className="font-mono">name</code> (ex.: “#106 Hitmonlee – 094/202 [preço ref. R$ 0,20 / 1,01 / 2,00]”),{" "}
            <code className="font-mono">setId</code>, <code className="font-mono">set</code> e <code className="font-mono">images</code>. Você vê o resultado antes de confirmar.
          </div>
          <input ref={fileRef} type="file" accept=".json,application/json" hidden onChange={(e) => e.target.files?.[0] && load(e.target.files[0])} />
        </div>
      )}
      {!preview && <AiImport<Preview> onPreview={show} />}

      {preview && (
        <section className="panel overflow-hidden animate-pop-in">
          <div className="flex flex-wrap items-center gap-4 border-b border-zinc-200 p-4 dark:border-zinc-800">
            <div>
              <div className="text-[14px] font-semibold">{preview.file_name}</div>
              <div className="mt-0.5 flex gap-3 text-[12px]">
                <span className="text-emerald-600">{preview.summary.ok} ok</span>
                <span className="text-amber-600">{preview.summary.warn} com aviso</span>
                {!!preview.summary.error && <span className="text-rose-600">{preview.summary.error} com erro</span>}
                {preview.already_imported && <span className="text-zinc-500">· este arquivo já foi importado antes</span>}
              </div>
            </div>
            <div className="ml-auto flex flex-wrap items-end gap-2">
              <div className="seg">
                <button data-active={mode === "new"} onClick={() => setMode("new")}>Nova lista</button>
                <button data-active={mode === "merge"} onClick={() => setMode("merge")}>Juntar a lista existente</button>
              </div>
              {mode === "new" ? (
                <>
                  <input className="input w-56" value={name} onChange={(e) => setName(e.target.value)} />
                  <select className="input w-36" value={kind} onChange={(e) => setKind(e.target.value as ListKind)}>
                    {(Object.keys(KIND_LABEL) as ListKind[]).map((k) => (
                      <option key={k} value={k}>
                        {KIND_LABEL[k]}
                      </option>
                    ))}
                  </select>
                </>
              ) : (
                <select className="input w-56" value={target} onChange={(e) => setTarget(Number(e.target.value))}>
                  <option value="">Escolha a lista…</option>
                  {lists?.map((l) => (
                    <option key={l.id} value={l.id}>
                      {l.name}
                    </option>
                  ))}
                </select>
              )}
              <button className="btn" onClick={() => setPreview(null)}>
                Cancelar
              </button>
              <button className="btn btn-primary" onClick={commit} disabled={committing || (mode === "merge" && !target)}>
                {committing ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Upload className="h-3.5 w-3.5" />}
                {committing ? "Importando…" : `Importar ${preview.summary.total} cartas`}
              </button>
            </div>
          </div>
          <div className="flex items-center gap-2 border-b border-zinc-200 px-4 py-2 text-[12px] dark:border-zinc-800">
            <label className="flex items-center gap-1.5">
              <input type="checkbox" checked={onlyIssues} onChange={(e) => setOnlyIssues(e.target.checked)} className="accent-accent-600" />
              Mostrar só cartas com aviso
            </label>
            {preview.ai_warnings && <span className="text-zinc-500">· extraído pela IA: confira número e coleção antes de importar</span>}
            {preview.ai_warnings?.map((w) => (
              <span key={w} className="text-amber-600">
                · {w}
              </span>
            ))}
            {mode === "merge" && <span className="text-zinc-500">· ao juntar, só entram as cartas cujo nome ainda não existe na lista</span>}
          </div>
          <div className="max-h-[60vh] overflow-y-auto">
            <table className="w-full text-[12.5px]">
              <thead className="sticky top-0 bg-zinc-50 text-left text-[11px] uppercase tracking-wide text-zinc-500 dark:bg-zinc-900">
                <tr>
                  <th className="w-8 px-3 py-2" />
                  <th className="px-2">Dex</th>
                  <th className="px-2">Nome extraído</th>
                  <th className="px-2">Número</th>
                  <th className="px-2">Coleção</th>
                  <th className="px-2">Preço ref.</th>
                  <th className="px-2">Avisos / notas</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.index} className="border-t border-zinc-100 align-top dark:border-zinc-800/70" title={r.raw_name}>
                    <td className="px-3 py-1.5">
                      {r.state === "ok" && <CheckCircle2 className="h-4 w-4 text-emerald-500" />}
                      {r.state === "warn" && <AlertTriangle className="h-4 w-4 text-amber-500" />}
                      {r.state === "error" && <XCircle className="h-4 w-4 text-rose-500" />}
                    </td>
                    <td className="px-2 py-1.5 tabular-nums text-zinc-500">{dex(r.pokedex_number)}</td>
                    <td className="px-2 py-1.5">
                      <div className="font-medium">{r.display_name}</div>
                      <div className="flex flex-wrap gap-1">
                        {r.variant_tags.map((t) => (
                          <span key={t} className="chip py-0">
                            {t}
                          </span>
                        ))}
                      </div>
                    </td>
                    <td className="px-2 py-1.5 tabular-nums">
                      {r.card_number ?? "?"}
                      {r.printed_total ? `/${r.printed_total}` : ""}
                    </td>
                    <td className="px-2 py-1.5">
                      <span className="chip font-mono">{r.set_alias}</span>{" "}
                      {r.set_id ? <span className="text-zinc-500">→ {r.set_label} ({r.set_id})</span> : <span className="text-amber-600">sem mapeamento</span>}
                    </td>
                    <td className="px-2 py-1.5 tabular-nums">{priceRange(r)}</td>
                    <td className="px-2 py-1.5 text-zinc-500">
                      {r.warnings.map((w) => (
                        <div key={w} className="text-amber-600">
                          {w}
                        </div>
                      ))}
                      {r.owned_hint && <div>tenho hoje: {r.owned_hint}</div>}
                      {r.price_raw_note && !r.owned_hint && <div className="truncate">{r.price_raw_note}</div>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {/* Operações */}
      <div className="mt-8 grid gap-4 md:grid-cols-2">
        {admin && <OpCard
          icon={<FolderSync className="h-4 w-4" />}
          title="Pasta seed"
          text="Relê os JSON da pasta montada no Docker. Arquivos novos viram listas; arquivos alterados só acrescentam as cartas novas (suas edições ficam intactas)."
          action="Reimportar pasta"
          onClick={() => job("seed", "Reimportação")}
        />}
        {admin && <OpCard
          icon={<CloudDownload className="h-4 w-4" />}
          title="Catálogo"
          text={
            stats
              ? `${stats.sets} coleções e ${stats.catalog_cards.toLocaleString("pt-BR")} cartas em cache · sincronizado ${timeAgo(stats.last_sync)}. Atualize quando sair coleção nova.`
              : "…"
          }
          action="Sincronizar catálogo"
          onClick={() => job("sync", "Sincronização")}
        />}
        <OpCard
          icon={<ImageDown className="h-4 w-4" />}
          title="Imagens"
          text={stats ? `${stats.images} imagens em alta resolução no cache local (funciona offline). Baixa o que estiver faltando.` : "…"}
          action="Baixar imagens faltantes"
          onClick={() => job("images", "Download de imagens")}
        />
        <OpCard
          icon={<SquareDashed className="h-4 w-4" />}
          title="Sprites da Pokédex"
          text="Sprites em pixel art e nomes das 1025 espécies, usados nos espaços vazios das coleções e nas etiquetas. Ligar a faixa numa coleção já baixa os dela; aqui baixa todos de uma vez (cerca de 2 MB)."
          action="Baixar todos os sprites"
          onClick={() => job("sprites_all", "Download dos sprites")}
        />
        {admin && <OpCard
          icon={<Sparkles className="h-4 w-4" />}
          title="Dados do catálogo"
          text="Preenche o nº da Pokédex e a raridade de todas as cartas do catálogo (PokemonTCG Data e nome da carta). Usado pelo Para você e pelo Montar com IA; roda também ao sincronizar o catálogo."
          action="Completar dados do catálogo"
          onClick={() => job("catalog_details", "Dados do catálogo")}
        />}
        {admin && <OpCard
          icon={<RefreshCw className="h-4 w-4" />}
          title="Preços online"
          text="Atualiza os preços de referência do Cardmarket (EUR) e TCGplayer (USD) das cartas das suas listas, via TCGdex. Seus preços em R$ não são alterados."
          action="Atualizar preços"
          onClick={() => job("prices", "Atualização de preços")}
        />}
        <div className="panel p-4 md:col-span-2">
          <div className="flex items-center gap-2 text-[14px] font-semibold">
            <DatabaseBackup className="h-4 w-4" /> Backup
          </div>
          <p className="mt-1 text-[12.5px] text-zinc-500">
            Exporta todas as listas, cartas, notas, preços pagos, imagens escolhidas e mapeamentos de coleção para um arquivo JSON. Restaurar substitui as suas listas atuais (as de outros usuários não mudam).
          </p>
          <div className="mt-3 flex gap-2">
            <a href="/api/export" className="btn">
              <Download className="h-3.5 w-3.5" /> Exportar backup
            </a>
            <button className="btn" onClick={() => backupRef.current?.click()}>
              <Upload className="h-3.5 w-3.5" /> Restaurar backup…
            </button>
            <input ref={backupRef} type="file" accept=".json" hidden onChange={(e) => e.target.files?.[0] && restore(e.target.files[0])} />
          </div>
        </div>
      </div>

      <section className="mt-8">
        <h2 className="label mb-2">Histórico de importações</h2>
        <div className="panel divide-y divide-zinc-100 dark:divide-zinc-800">
          {runs?.map((r) => (
            <div key={r.id} className="flex items-center gap-3 px-4 py-2 text-[12.5px]">
              <span className="chip">{r.source}</span>
              <span className="font-medium">{r.file_name}</span>
              <span className="text-zinc-500">
                → {r.report?.list} · +{r.report?.added ?? 0}
                {r.report?.unchanged ? ` (${r.report.unchanged} já existiam)` : ""}
              </span>
              <span className="ml-auto text-zinc-400">{new Date(r.created_at).toLocaleString("pt-BR")}</span>
            </div>
          ))}
          {runs?.length === 0 && <div className="px-4 py-3 text-[12.5px] text-zinc-400">Nenhuma importação ainda.</div>}
        </div>
      </section>
    </div>
  );
}

function OpCard({ icon, title, text, action, onClick }: { icon: React.ReactNode; title: string; text: string; action: string; onClick: () => void }) {
  return (
    <div className="panel flex flex-col p-4">
      <div className="flex items-center gap-2 text-[14px] font-semibold">
        {icon} {title}
      </div>
      <p className="mt-1 flex-1 text-[12.5px] text-zinc-500">{text}</p>
      <button className="btn mt-3 self-start" onClick={onClick}>
        {action}
      </button>
    </div>
  );
}
