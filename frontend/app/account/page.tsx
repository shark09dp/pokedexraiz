"use client";

import { Heart, LogOut } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useSWRConfig } from "swr";
import { useSession } from "@/components/AuthGate";
import { Sprite } from "@/components/Sprite";
import { useToast } from "@/components/Toast";
import { api, logout } from "@/lib/api";
import type { Me } from "@/lib/types";

export default function AccountPage() {
  const { me, refresh } = useSession();
  const { mutate } = useSWRConfig();
  const router = useRouter();
  const toast = useToast();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const change = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (next !== confirm) return setError("As senhas novas não conferem.");
    setBusy(true);
    try {
      const fresh = await api<Me>("/api/auth/password", { method: "POST", json: { current_password: current, new_password: next } });
      await refresh(fresh, { revalidate: false });
      setCurrent("");
      setNext("");
      setConfirm("");
      toast("Senha alterada. As outras sessões foram encerradas.");
      if (me.must_change_password) router.replace("/lists");
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mx-auto max-w-lg px-8 py-10">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Minha conta</h1>
          <p className="mt-1 text-[13px] text-zinc-500">
            {me.name} · {me.email} · {me.role === "admin" ? "administrador" : "usuário"}
          </p>
        </div>
        <button className="btn" onClick={() => logout(mutate)}>
          <LogOut className="h-3.5 w-3.5" /> Sair
        </button>
      </div>

      {me.must_change_password && (
        <p className="mt-6 rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-[13px] text-amber-800 dark:text-amber-300">
          Você entrou com uma senha provisória. Escolha uma senha nova para continuar.
        </p>
      )}

      {!me.must_change_password && (
        <div className="panel mt-6 flex items-center gap-4 p-5">
          <div className="flex shrink-0">
            {me.favorites.length ? (
              me.favorites.map((d, i) => <Sprite key={d} dex={d} className={i ? "-ml-4 h-14 w-14" : "h-14 w-14"} />)
            ) : (
              <Heart className="h-8 w-8 text-zinc-300" />
            )}
          </div>
          <div className="min-w-0 flex-1">
            <h2 className="text-[15px] font-semibold">Meu gosto</h2>
            <p className="text-[12.5px] text-zinc-500">
              {me.favorites.length ? "Favoritos, estilo e cor do app guiam as sugestões do Para você." : "Escolha seus Pokémon favoritos para receber sugestões de coleção."}
            </p>
          </div>
          <Link href="/discover" className="btn">
            {me.favorites.length ? "Editar" : "Escolher"}
          </Link>
        </div>
      )}

      <form onSubmit={change} className="panel mt-6 space-y-3 p-5">
        <h2 className="text-[15px] font-semibold">Trocar senha</h2>
        <label className="block">
          <span className="label">Senha atual</span>
          <input className="input mt-1" type="password" autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} required />
        </label>
        <label className="block">
          <span className="label">Nova senha (mínimo 8 caracteres)</span>
          <input className="input mt-1" type="password" autoComplete="new-password" minLength={8} value={next} onChange={(e) => setNext(e.target.value)} required />
        </label>
        <label className="block">
          <span className="label">Repita a nova senha</span>
          <input className="input mt-1" type="password" autoComplete="new-password" value={confirm} onChange={(e) => setConfirm(e.target.value)} required />
        </label>
        {error && <p className="rounded-lg bg-rose-500/10 px-2.5 py-1.5 text-[12.5px] text-rose-600 dark:text-rose-400">{error}</p>}
        <button className="btn btn-primary" disabled={busy}>
          {busy ? "Salvando…" : "Salvar nova senha"}
        </button>
      </form>
    </div>
  );
}
