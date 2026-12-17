"use client";

import clsx from "clsx";
import { BarChart3, KeyRound, LogOut, Plus, Sparkles, Trash2, UserCog, Users } from "lucide-react";
import { useState } from "react";
import useSWR from "swr";
import { AiTab, UsageTab } from "@/components/admin/AiTabs";
import { useSession } from "@/components/AuthGate";
import { Modal } from "@/components/Modal";
import { useToast } from "@/components/Toast";
import { api } from "@/lib/api";
import type { AdminUser } from "@/lib/types";

const TABS = [
  { id: "users", label: "Usuários", icon: Users },
  { id: "ai", label: "IA", icon: Sparkles },
  { id: "usage", label: "Uso", icon: BarChart3 },
] as const;
type Tab = (typeof TABS)[number]["id"];

export default function AdminPage() {
  const { me } = useSession();
  const [tab, setTab] = useState<Tab>("users");

  if (me.role !== "admin") return <div className="p-10 text-[13px] text-zinc-500">Esta área é só para administradores.</div>;

  return (
    <div className="mx-auto max-w-5xl px-8 py-8">
      <header className="mb-6 flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Admin</h1>
          <p className="mt-1 text-[13px] text-zinc-500">Contas de acesso e configurações gerais.</p>
        </div>
        <div className="seg">
          {TABS.map(({ id, label, icon: Icon }) => (
            <button key={id} data-active={tab === id} onClick={() => setTab(id)}>
              <Icon className="h-3.5 w-3.5" /> {label}
            </button>
          ))}
        </div>
      </header>
      {tab === "users" && <UsersTab />}
      {tab === "ai" && <AiTab />}
      {tab === "usage" && <UsageTab />}
    </div>
  );
}

function UsersTab() {
  const { me } = useSession();
  const toast = useToast();
  const { data: users, mutate } = useSWR<AdminUser[]>("/api/admin/users");
  const [creating, setCreating] = useState(false);
  const [editing, setEditing] = useState<AdminUser | null>(null);
  const [revealed, setRevealed] = useState<AdminUser | null>(null);

  const act = async (fn: () => Promise<unknown>, ok: string) => {
    try {
      await fn();
      await mutate();
      toast(ok);
    } catch (e) {
      toast((e as Error).message, "error");
    }
  };

  const reset = (u: AdminUser) => {
    if (!window.confirm(`Gerar uma senha provisória nova para ${u.name}? As sessões abertas dessa pessoa serão encerradas.`)) return;
    act(async () => setRevealed(await api<AdminUser>(`/api/admin/users/${u.id}/reset-password`, { method: "POST" })), "Senha provisória gerada");
  };
  const revoke = (u: AdminUser) => act(() => api(`/api/admin/users/${u.id}/revoke-sessions`, { method: "POST" }), `Sessões de ${u.name} encerradas`);
  const remove = (u: AdminUser) => {
    if (!window.confirm(`Excluir a conta de ${u.name} e TODAS as listas dela (${u.lists} listas, ${u.cards} cartas)? Não dá para desfazer.`)) return;
    act(() => api(`/api/admin/users/${u.id}`, { method: "DELETE" }), "Conta excluída");
  };

  return (
    <section>
      <div className="mb-3 flex items-center justify-between">
        <p className="text-[13px] text-zinc-500">Não há cadastro aberto: cada pessoa recebe uma senha provisória e troca no primeiro acesso.</p>
        <button className="btn btn-primary" onClick={() => setCreating(true)}>
          <Plus className="h-3.5 w-3.5" /> Novo usuário
        </button>
      </div>
      <div className="panel overflow-hidden">
        <table className="w-full text-[13px]">
          <thead className="bg-zinc-50 text-left dark:bg-zinc-800/50">
            <tr>
              <th className="label px-3 py-2">Nome</th>
              <th className="label px-3 py-2">Papel</th>
              <th className="label px-3 py-2">Situação</th>
              <th className="label px-3 py-2">Listas</th>
              <th className="label px-3 py-2">Último acesso</th>
              <th className="px-3 py-2" />
            </tr>
          </thead>
          <tbody>
            {users?.map((u) => (
              <tr key={u.id} className="border-t border-zinc-100 dark:border-zinc-800">
                <td className="px-3 py-2">
                  <div className="font-medium">
                    {u.name} {u.id === me.id && <span className="chip ml-1">você</span>}
                  </div>
                  <div className="text-[12px] text-zinc-500">{u.email}</div>
                </td>
                <td className="px-3 py-2">{u.role === "admin" ? "Administrador" : "Usuário"}</td>
                <td className="px-3 py-2">
                  <span className={clsx("chip", !u.is_active && "text-rose-600 dark:text-rose-400")}>
                    {!u.is_active ? "Desativado" : u.must_change_password ? "Senha provisória" : "Ativo"}
                  </span>
                </td>
                <td className="px-3 py-2 tabular-nums text-zinc-500">
                  {u.lists} · {u.cards} cartas
                </td>
                <td className="px-3 py-2 text-zinc-500">{u.last_login_at ? new Date(u.last_login_at).toLocaleString("pt-BR") : "nunca"}</td>
                <td className="px-3 py-2">
                  <div className="flex justify-end gap-1">
                    <button className="btn btn-ghost btn-icon" title="Editar" onClick={() => setEditing(u)}>
                      <UserCog className="h-4 w-4" />
                    </button>
                    {u.id !== me.id && (
                      <>
                        <button className="btn btn-ghost btn-icon" title="Nova senha provisória" onClick={() => reset(u)}>
                          <KeyRound className="h-4 w-4" />
                        </button>
                        <button className="btn btn-ghost btn-icon" title="Encerrar sessões" onClick={() => revoke(u)}>
                          <LogOut className="h-4 w-4" />
                        </button>
                        <button className="btn btn-ghost btn-icon btn-danger" title="Excluir conta" onClick={() => remove(u)}>
                          <Trash2 className="h-4 w-4" />
                        </button>
                      </>
                    )}
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {creating && (
        <UserDialog
          onClose={() => setCreating(false)}
          onSaved={async (u) => {
            await mutate();
            setRevealed(u);
          }}
        />
      )}
      {editing && <UserDialog user={editing} onClose={() => setEditing(null)} onSaved={() => mutate().then(() => toast("Usuário atualizado"))} />}
      {revealed?.temporary_password && <PasswordReveal user={revealed} onClose={() => setRevealed(null)} />}
    </section>
  );
}

function UserDialog({ user, onClose, onSaved }: { user?: AdminUser; onClose: () => void; onSaved: (u: AdminUser) => void }) {
  const [name, setName] = useState(user?.name ?? "");
  const [email, setEmail] = useState(user?.email ?? "");
  const [role, setRole] = useState<"admin" | "user">(user?.role ?? "user");
  const [active, setActive] = useState(user?.is_active ?? true);
  const [aiLimit, setAiLimit] = useState(user?.ai_daily_limit?.toString() ?? "");
  const [error, setError] = useState<string | null>(null);

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      const saved = user
        ? await api<AdminUser>(`/api/admin/users/${user.id}`, {
            method: "PUT",
            json: { name, role, is_active: active, ai_daily_limit: aiLimit === "" ? null : Number(aiLimit) },
          })
        : await api<AdminUser>("/api/admin/users", { method: "POST", json: { name, email, role } });
      onSaved(saved);
      onClose();
    } catch (err) {
      setError((err as Error).message);
    }
  };

  return (
    <Modal onClose={onClose}>
      <form onSubmit={save}>
        <h2 className="text-[15px] font-semibold">{user ? "Editar usuário" : "Novo usuário"}</h2>
        <div className="mt-4 space-y-3">
          <label className="block">
            <span className="label">Nome</span>
            <input className="input mt-1" value={name} onChange={(e) => setName(e.target.value)} required minLength={2} autoFocus />
          </label>
          <label className="block">
            <span className="label">E-mail</span>
            <input className="input mt-1" type="email" value={email} onChange={(e) => setEmail(e.target.value)} required disabled={!!user} />
          </label>
          <label className="block">
            <span className="label">Papel</span>
            <select className="input mt-1" value={role} onChange={(e) => setRole(e.target.value as "admin" | "user")}>
              <option value="user">Usuário: suas próprias listas</option>
              <option value="admin">Administrador: também gerencia usuários, catálogo e IA</option>
            </select>
          </label>
          {user && (
            <label className="flex items-center gap-2 text-[13px]">
              <input type="checkbox" checked={active} onChange={(e) => setActive(e.target.checked)} /> Conta ativa
            </label>
          )}
          {user && (
            <label className="block">
              <span className="label">Limite diário de IA</span>
              <input
                className="input mt-1"
                type="number"
                min={0}
                max={10000}
                placeholder="Vazio: o limite geral"
                value={aiLimit}
                onChange={(e) => setAiLimit(e.target.value)}
              />
            </label>
          )}
          {user && <p className="text-[11.5px] text-zinc-500">Mudar o papel ou desativar encerra as sessões abertas dessa pessoa.</p>}
          {error && <p className="rounded-lg bg-rose-500/10 px-2.5 py-1.5 text-[12.5px] text-rose-600 dark:text-rose-400">{error}</p>}
        </div>
        <div className="mt-5 flex justify-end gap-2">
          <button type="button" className="btn" onClick={onClose}>
            Cancelar
          </button>
          <button className="btn btn-primary">{user ? "Salvar" : "Criar e gerar senha"}</button>
        </div>
      </form>
    </Modal>
  );
}

function PasswordReveal({ user, onClose }: { user: AdminUser; onClose: () => void }) {
  return (
    <Modal onClose={onClose}>
      <h2 className="text-[15px] font-semibold">Senha provisória de {user.name}</h2>
      <p className="mt-2 text-[13px] text-zinc-500">
        Passe para a pessoa por um canal seguro. Ela aparece só agora; no primeiro acesso a pessoa escolhe a própria senha.
      </p>
      <div className="mt-3 rounded-lg border border-zinc-200 bg-zinc-50 p-3 font-mono text-[15px] tracking-wide dark:border-zinc-700 dark:bg-zinc-800">
        {user.temporary_password}
      </div>
      <p className="mt-2 text-[12px] text-zinc-500">Login: {user.email}</p>
      <div className="mt-5 flex justify-end gap-2">
        <button className="btn" onClick={() => navigator.clipboard?.writeText(user.temporary_password ?? "")}>
          Copiar
        </button>
        <button className="btn btn-primary" onClick={onClose}>
          Pronto
        </button>
      </div>
    </Modal>
  );
}
