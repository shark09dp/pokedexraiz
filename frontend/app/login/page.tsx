"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import useSWR, { useSWRConfig } from "swr";
import { api } from "@/lib/api";
import type { Me } from "@/lib/types";

export default function LoginPage() {
  return (
    <Suspense>
      <LoginInner />
    </Suspense>
  );
}

function LoginInner() {
  const router = useRouter();
  const search = useSearchParams();
  const { mutate } = useSWRConfig();
  const { data: status } = useSWR<{ needs_setup: boolean; setup_code_required: boolean }>("/api/auth/status");
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [code, setCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const setup = !!status?.needs_setup;

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (setup && password !== confirm) return setError("As senhas não conferem.");
    setBusy(true);
    try {
      const me = setup
        ? await api<Me>("/api/auth/setup", { method: "POST", json: { name, email, password, setup_code: code } })
        : await api<Me>("/api/auth/login", { method: "POST", json: { email, password } });
      await mutate("/api/auth/me", me, { revalidate: false });
      const next = search.get("next");
      router.replace(me.must_change_password ? "/account" : next && next.startsWith("/") && next !== "/login" ? next : "/lists");
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex min-h-full items-center justify-center p-6">
      <form onSubmit={submit} className="panel w-full max-w-sm p-6 shadow-card">
        <div className="mb-5 flex items-center gap-2.5">
          <svg viewBox="0 0 32 32" className="h-7 w-7">
            <circle cx="16" cy="16" r="14" fill="#fff" stroke="currentColor" strokeWidth="2.5" />
            <path d="M2 16a14 14 0 0 1 28 0z" fill="#ef4444" stroke="currentColor" strokeWidth="2.5" />
            <path d="M2 16h28" stroke="currentColor" strokeWidth="2.5" />
            <circle cx="16" cy="16" r="4.5" fill="#fff" stroke="currentColor" strokeWidth="2.5" />
          </svg>
          <div>
            <h1 className="text-[16px] font-semibold tracking-tight">Pokédex TCG</h1>
            <p className="text-[12px] text-zinc-500">{setup ? "Primeiro acesso: crie a conta do administrador" : "Entre para ver suas listas"}</p>
          </div>
        </div>

        {!status ? (
          <p className="text-[13px] text-zinc-400">Carregando…</p>
        ) : (
          <div className="space-y-3">
            {setup && (
              <Field label="Seu nome">
                <input className="input" value={name} onChange={(e) => setName(e.target.value)} required minLength={2} autoFocus />
              </Field>
            )}
            <Field label="E-mail">
              <input className="input" type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} required autoFocus={!setup} />
            </Field>
            <Field label="Senha">
              <input
                className="input"
                type="password"
                autoComplete={setup ? "new-password" : "current-password"}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
                minLength={setup ? 8 : undefined}
              />
            </Field>
            {setup && (
              <Field label="Repita a senha">
                <input className="input" type="password" autoComplete="new-password" value={confirm} onChange={(e) => setConfirm(e.target.value)} required />
              </Field>
            )}
            {setup && status.setup_code_required && (
              <Field label="Código de instalação">
                <input className="input" value={code} onChange={(e) => setCode(e.target.value)} required />
              </Field>
            )}
            {setup && (
              <p className="text-[11.5px] text-zinc-500">
                Esta conta será a de administrador e ficará com as listas que já estão no sistema. Os demais usuários são criados por ela, no Admin.
              </p>
            )}
            {error && <p className="rounded-lg bg-rose-500/10 px-2.5 py-1.5 text-[12.5px] text-rose-600 dark:text-rose-400">{error}</p>}
            <button className="btn btn-primary w-full" disabled={busy}>
              {busy ? "Aguarde…" : setup ? "Criar conta e entrar" : "Entrar"}
            </button>
          </div>
        )}
      </form>
    </div>
  );
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label className="block">
      <span className="label">{label}</span>
      <div className="mt-1">{children}</div>
    </label>
  );
}
