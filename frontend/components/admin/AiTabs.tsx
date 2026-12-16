"use client";

import clsx from "clsx";
import { CheckCircle2, Pause, Play, Plus, RefreshCw, Trash2, XCircle } from "lucide-react";
import { useEffect, useState } from "react";
import useSWR from "swr";
import { Modal } from "@/components/Modal";
import { useToast } from "@/components/Toast";
import { api } from "@/lib/api";
import type { AiAdmin, AiConfig, AiCredential, AiProvider, AiUsage, AiUsageRow } from "@/lib/types";

const fmt = (n: number) => n.toLocaleString("pt-BR");

export function AiTab() {
  const toast = useToast();
  const { data, mutate } = useSWR<AiAdmin>("/api/admin/ai");
  const [config, setConfig] = useState<AiConfig | null>(null);
  const [adding, setAdding] = useState(false);
  const [busy, setBusy] = useState<number | null>(null);

  useEffect(() => {
    if (data) setConfig(data.config);
  }, [data]);

  if (!data || !config) return <p className="text-[13px] text-zinc-500">Carregando…</p>;

  const save = async (next: AiConfig, ok = "Configuração salva") => {
    try {
      setConfig(await api<AiConfig>("/api/admin/ai", { method: "PUT", json: next }));
      await mutate();
      toast(ok);
    } catch (e) {
      toast((e as Error).message, "error");
    }
  };
  const feature = (name: string) => config.features[name] ?? { provider: "google" as AiProvider, model: "", credential_id: null };
  const setFeature = (name: string, patch: Partial<AiConfig["features"][string]>) =>
    setConfig({ ...config, features: { ...config.features, [name]: { ...feature(name), ...patch } } });

  const test = async (c: AiCredential) => {
    setBusy(c.id);
    try {
      const r = await api<AiCredential>(`/api/admin/ai/credentials/${c.id}/test`, { method: "POST" });
      await mutate();
      toast(r.status === "ok" ? `Chave "${c.label}" funcionando` : (r.status_message ?? "Falhou"), r.status === "ok" ? "success" : "error");
    } catch (e) {
      toast((e as Error).message, "error");
    } finally {
      setBusy(null);
    }
  };
  const remove = async (c: AiCredential) => {
    if (!window.confirm(`Excluir a chave "${c.label}"? Os recursos que a usavam passam para a primeira chave do mesmo provedor.`)) return;
    await api(`/api/admin/ai/credentials/${c.id}`, { method: "DELETE" });
    await mutate();
    toast("Chave excluída");
  };

  return (
    <div className="space-y-6">
      <section className="panel flex flex-wrap items-center justify-between gap-3 p-4">
        <div>
          <div className="text-[14px] font-medium">{config.paused ? "IA pausada para todos" : "IA ativa"}</div>
          <p className="text-[12.5px] text-zinc-500">A pausa bloqueia toda chamada na hora, sem apagar nada.</p>
        </div>
        <button
          className={clsx("btn", config.paused ? "btn-primary" : "btn-danger")}
          onClick={() => save({ ...config, paused: !config.paused }, config.paused ? "IA retomada" : "IA pausada")}
        >
          {config.paused ? <Play className="h-3.5 w-3.5" /> : <Pause className="h-3.5 w-3.5" />} {config.paused ? "Retomar" : "Pausar"}
        </button>
      </section>

      <section>
        <div className="mb-2 flex items-center justify-between">
          <h2 className="text-[15px] font-semibold">Chaves de API</h2>
          <button className="btn btn-primary" onClick={() => setAdding(true)}>
            <Plus className="h-3.5 w-3.5" /> Nova chave
          </button>
        </div>
        <p className="mb-3 text-[12.5px] text-zinc-500">
          Guardadas criptografadas; depois de salvas só aparecem os 4 últimos caracteres. Trocar de chave é manual.
          {(["google", "anthropic"] as AiProvider[])
            .filter((p) => data.providers[p].env_key)
            .map((p) => (
              <span key={p}> Há reserva do {data.providers[p].name} no arquivo .env.</span>
            ))}
        </p>
        <div className="panel divide-y divide-zinc-100 dark:divide-zinc-800">
          {data.credentials.length === 0 && <p className="p-4 text-[13px] text-zinc-500">Nenhuma chave cadastrada.</p>}
          {data.credentials.map((c) => (
            <div key={c.id} className="flex items-center gap-3 p-3 text-[13px]">
              {c.status === "ok" ? (
                <CheckCircle2 className="h-4 w-4 text-emerald-500" />
              ) : c.status === "error" ? (
                <XCircle className="h-4 w-4 text-rose-500" />
              ) : (
                <span className="h-4 w-4 rounded-full border border-zinc-300 dark:border-zinc-600" />
              )}
              <div className="min-w-0 flex-1">
                <div className="font-medium">
                  {c.label} <span className="chip ml-1">{data.providers[c.provider].name}</span>
                  <span className="ml-2 font-mono text-[12px] text-zinc-500">…{c.key_hint}</span>
                </div>
                <div className="text-[12px] text-zinc-500">
                  {c.status_message ?? (c.last_tested_at ? `Testada em ${new Date(c.last_tested_at).toLocaleString("pt-BR")}` : "Ainda não testada")}
                </div>
              </div>
              <button className="btn btn-ghost" disabled={busy === c.id} onClick={() => test(c)}>
                <RefreshCw className={clsx("h-3.5 w-3.5", busy === c.id && "animate-spin")} /> Testar
              </button>
              <button className="btn btn-ghost btn-icon btn-danger" title="Excluir chave" onClick={() => remove(c)}>
                <Trash2 className="h-4 w-4" />
              </button>
            </div>
          ))}
        </div>
      </section>

      <section>
        <h2 className="mb-2 text-[15px] font-semibold">Provedor por recurso</h2>
        <div className="panel divide-y divide-zinc-100 dark:divide-zinc-800">
          {Object.entries(data.features).map(([name, label]) => {
            const f = feature(name);
            const creds = data.credentials.filter((c) => c.provider === f.provider);
            return (
              <div key={name} className="grid grid-cols-1 gap-2 p-3 text-[13px] md:grid-cols-[1fr_140px_200px_200px]">
                <div className="self-center font-medium">{label}</div>
                <select
                  className="input"
                  value={f.provider}
                  onChange={(e) => setFeature(name, { provider: e.target.value as AiProvider, model: "", credential_id: null })}
                >
                  {(Object.keys(data.providers) as AiProvider[]).map((p) => (
                    <option key={p} value={p}>
                      {data.providers[p].name}
                    </option>
                  ))}
                </select>
                <input
                  className="input"
                  list={`models-${f.provider}`}
                  placeholder={data.providers[f.provider].default_model}
                  value={f.model}
                  onChange={(e) => setFeature(name, { model: e.target.value })}
                />
                <select
                  className="input"
                  value={f.credential_id ?? ""}
                  onChange={(e) => setFeature(name, { credential_id: e.target.value ? Number(e.target.value) : null })}
                >
                  <option value="">Primeira chave do provedor</option>
                  {creds.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.label} (…{c.key_hint})
                    </option>
                  ))}
                </select>
              </div>
            );
          })}
        </div>
        {(Object.keys(data.providers) as AiProvider[]).map((p) => (
          <datalist key={p} id={`models-${p}`}>
            {data.providers[p].suggestions.map((m) => (
              <option key={m} value={m} />
            ))}
          </datalist>
        ))}
        <div className="mt-3 flex flex-wrap items-end justify-between gap-3">
          <label className="block">
            <span className="label">Limite diário por usuário (chamadas em 24 horas)</span>
            <input
              className="input mt-1 w-40"
              type="number"
              min={0}
              max={10000}
              value={config.daily_limit}
              onChange={(e) => setConfig({ ...config, daily_limit: Number(e.target.value) })}
            />
          </label>
          <button className="btn btn-primary" onClick={() => save(config)}>
            Salvar configuração
          </button>
        </div>
        <p className="mt-3 text-[12px] text-zinc-500">
          Plano gratuito do Gemini: o Google pode usar o conteúdo enviado para melhorar os produtos dele. As telas de envio avisam quem usa.
        </p>
      </section>

      {adding && <CredentialDialog providers={data.providers} onClose={() => setAdding(false)} onSaved={() => mutate().then(() => toast("Chave guardada"))} />}
    </div>
  );
}

function CredentialDialog({ providers, onClose, onSaved }: { providers: AiAdmin["providers"]; onClose: () => void; onSaved: () => void }) {
  const [provider, setProvider] = useState<AiProvider>("google");
  const [label, setLabel] = useState("");
  const [key, setKey] = useState("");
  const [error, setError] = useState<string | null>(null);

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await api("/api/admin/ai/credentials", { method: "POST", json: { provider, label, key } });
      onSaved();
      onClose();
    } catch (err) {
      setError((err as Error).message);
    }
  };

  return (
    <Modal onClose={onClose}>
      <form onSubmit={save}>
        <h2 className="text-[15px] font-semibold">Nova chave de API</h2>
        <div className="mt-4 space-y-3">
          <label className="block">
            <span className="label">Provedor</span>
            <select className="input mt-1" value={provider} onChange={(e) => setProvider(e.target.value as AiProvider)}>
              {(Object.keys(providers) as AiProvider[]).map((p) => (
                <option key={p} value={p}>
                  {providers[p].name}
                </option>
              ))}
            </select>
          </label>
          <label className="block">
            <span className="label">Nome</span>
            <input className="input mt-1" value={label} onChange={(e) => setLabel(e.target.value)} required placeholder="Ex.: Gemini gratuito" autoFocus />
          </label>
          <label className="block">
            <span className="label">Chave</span>
            <input
              className="input mt-1 font-mono"
              type="password"
              autoComplete="off"
              value={key}
              onChange={(e) => setKey(e.target.value)}
              required
              minLength={10}
            />
          </label>
          <p className="text-[11.5px] text-zinc-500">
            {provider === "google" ? "Crie em aistudio.google.com → Get API key." : "Crie em console.anthropic.com → API keys."} Depois de salvar, use Testar.
          </p>
          {error && <p className="rounded-lg bg-rose-500/10 px-2.5 py-1.5 text-[12.5px] text-rose-600 dark:text-rose-400">{error}</p>}
        </div>
        <div className="mt-5 flex justify-end gap-2">
          <button type="button" className="btn" onClick={onClose}>
            Cancelar
          </button>
          <button className="btn btn-primary">Guardar</button>
        </div>
      </form>
    </Modal>
  );
}

const FEATURE_LABEL: Record<string, string> = { import: "Importação", build_list: "Montar lista", pending: "Pendências", assistant: "Assistente" };
const REASON_LABEL: Record<string, string> = {
  quota: "Cota",
  invalid_key: "Chave recusada",
  billing: "Sem crédito",
  model_unavailable: "Modelo indisponível",
  too_large: "Grande demais",
  bad_request: "Conteúdo recusado",
  unavailable: "Indisponível",
  network: "Sem conexão",
  bad_response: "Resposta incompleta",
  refused: "Recusado",
};

function UsageTable({ title, rows, label }: { title: string; rows: AiUsageRow[]; label: (r: AiUsageRow) => string }) {
  return (
    <div className="panel overflow-hidden">
      <table className="w-full text-[13px]">
        <thead className="bg-zinc-50 text-left dark:bg-zinc-800/50">
          <tr>
            <th className="label px-3 py-2">{title}</th>
            <th className="label px-3 py-2 text-right">Chamadas</th>
            <th className="label px-3 py-2 text-right">Erros</th>
            <th className="label px-3 py-2 text-right">Tokens (entrada · saída)</th>
          </tr>
        </thead>
        <tbody>
          {rows.length === 0 && (
            <tr>
              <td colSpan={4} className="px-3 py-3 text-zinc-500">
                Nenhum uso no período.
              </td>
            </tr>
          )}
          {rows.map((r, i) => (
            <tr key={i} className="border-t border-zinc-100 dark:border-zinc-800">
              <td className="px-3 py-2">{label(r)}</td>
              <td className="px-3 py-2 text-right tabular-nums">{fmt(r.calls)}</td>
              <td className="px-3 py-2 text-right tabular-nums">{fmt(r.errors)}</td>
              <td className="px-3 py-2 text-right tabular-nums text-zinc-500">
                {fmt(r.input_tokens)} · {fmt(r.output_tokens)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function UsageTab() {
  const [days, setDays] = useState(30);
  const { data } = useSWR<AiUsage>(`/api/admin/ai/usage?days=${days}`);

  return (
    <div className="space-y-5">
      <div className="flex items-center justify-between">
        <p className="text-[13px] text-zinc-500">
          {data ? `${fmt(data.totals.calls)} chamadas, ${fmt(data.totals.errors)} com erro, nos últimos ${days} dias.` : "Carregando…"}
        </p>
        <div className="seg">
          {[1, 7, 30, 90].map((d) => (
            <button key={d} data-active={days === d} onClick={() => setDays(d)}>
              {d === 1 ? "24 h" : `${d} dias`}
            </button>
          ))}
        </div>
      </div>
      {data && (
        <>
          <UsageTable title="Usuário" rows={data.by_user} label={(r) => r.name ?? "—"} />
          <UsageTable title="Recurso" rows={data.by_feature} label={(r) => FEATURE_LABEL[r.feature ?? ""] ?? r.feature ?? "—"} />
          <UsageTable title="Modelo" rows={data.by_model} label={(r) => `${r.model} (${r.provider === "google" ? "Gemini" : "Claude"})`} />
          {data.recent_errors.length > 0 && (
            <section>
              <h2 className="mb-2 text-[15px] font-semibold">Erros recentes</h2>
              <div className="panel divide-y divide-zinc-100 text-[13px] dark:divide-zinc-800">
                {data.recent_errors.map((e, i) => (
                  <div key={i} className="flex flex-wrap gap-x-3 p-2.5">
                    <span className="text-zinc-500">{new Date(e.created_at).toLocaleString("pt-BR")}</span>
                    <span>{e.user}</span>
                    <span className="chip">{FEATURE_LABEL[e.feature] ?? e.feature}</span>
                    <span className="text-rose-600 dark:text-rose-400">
                      {REASON_LABEL[e.reason ?? ""] ?? e.reason}
                      {e.code ? ` (${e.code})` : ""}
                    </span>
                    <span className="text-zinc-500">{e.model}</span>
                  </div>
                ))}
              </div>
            </section>
          )}
        </>
      )}
    </div>
  );
}
