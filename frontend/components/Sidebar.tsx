"use client";

import clsx from "clsx";
import { Database, Heart, Inbox, LayoutGrid, LogOut, MessageCircle, Moon, Plus, Printer, Search, Shield, Sparkles, Sun, UserRound } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import useSWR, { useSWRConfig } from "swr";
import { api, logout } from "@/lib/api";
import { COLOR_DOT } from "@/lib/format";
import type { ListSummary, Stats } from "@/lib/types";
import { useSession } from "./AuthGate";
import { JobsIndicator } from "./JobsIndicator";
import { Sprite } from "./Sprite";
import { useToast } from "./Toast";

const NAV = [
  { href: "/lists", label: "Minhas Listas", icon: LayoutGrid },
  { href: "/discover", label: "Para você", icon: Heart },
  { href: "/explore", label: "Explorador", icon: Search },
  { href: "/build", label: "Montar com IA", icon: Sparkles },
  { href: "/assistant", label: "Assistente", icon: MessageCircle },
  { href: "/pending", label: "Pendências", icon: Inbox },
  { href: "/print", label: "Estúdio de Impressão", icon: Printer },
  { href: "/data", label: "Importar & Dados", icon: Database },
];
const ADMIN_NAV = [{ href: "/admin", label: "Admin", icon: Shield }];

export function Sidebar() {
  const pathname = usePathname();
  const router = useRouter();
  const toast = useToast();
  const { me } = useSession();
  const { mutate: globalMutate } = useSWRConfig();
  const { data: lists, mutate } = useSWR<ListSummary[]>("/api/lists");
  const { data: stats } = useSWR<Stats>("/api/stats", { refreshInterval: 15000 });
  const pending = stats ? (stats.resolution.ambiguous ?? 0) + (stats.resolution.not_found ?? 0) + (stats.resolution.pending ?? 0) : 0;
  const [dark, setDark] = useState(false);

  useEffect(() => setDark(document.documentElement.classList.contains("dark")), []);

  const toggleTheme = () => {
    const next = !dark;
    setDark(next);
    document.documentElement.classList.toggle("dark", next);
    localStorage.setItem("theme", next ? "dark" : "light");
  };

  const newList = async () => {
    const name = window.prompt("Nome da nova lista:");
    if (!name?.trim()) return;
    const lst = await api<ListSummary>("/api/lists", { method: "POST", json: { name, kind: "custom" } });
    await mutate();
    toast(`Lista “${lst.name}” criada`);
    router.push(`/lists/${lst.id}`);
  };

  return (
    <aside className="no-print flex w-60 shrink-0 flex-col border-r border-zinc-200 bg-white/70 backdrop-blur dark:border-zinc-800 dark:bg-zinc-900/60">
      <div className="flex h-14 items-center gap-2.5 px-4">
        <svg viewBox="0 0 32 32" className="h-6 w-6">
          <circle cx="16" cy="16" r="14" fill="#fff" stroke="currentColor" strokeWidth="2.5" />
          <path d="M2 16a14 14 0 0 1 28 0z" fill="#ef4444" stroke="currentColor" strokeWidth="2.5" />
          <path d="M2 16h28" stroke="currentColor" strokeWidth="2.5" />
          <circle cx="16" cy="16" r="4.5" fill="#fff" stroke="currentColor" strokeWidth="2.5" />
        </svg>
        <div className="leading-tight">
          <div className="text-[14px] font-semibold tracking-tight">Pokédex TCG</div>
          <div className="text-[11px] text-zinc-500">coleção local</div>
        </div>
      </div>

      <button
        onClick={() => window.dispatchEvent(new Event("open-command-palette"))}
        className="mx-3 mb-3 flex h-8 items-center gap-2 rounded-lg border border-zinc-200 bg-white px-2.5 text-[12.5px] text-zinc-400 shadow-sm hover:text-zinc-600 dark:border-zinc-800 dark:bg-zinc-900 dark:hover:text-zinc-300"
      >
        <Search className="h-3.5 w-3.5" />
        Buscar…
        <span className="ml-auto flex gap-0.5">
          <span className="kbd">Ctrl</span>
          <span className="kbd">K</span>
        </span>
      </button>

      <nav className="space-y-0.5 px-2">
        {[...NAV, ...(me.role === "admin" ? ADMIN_NAV : [])].map(({ href, label, icon: Icon }) => {
          const active = pathname === href || (href !== "/lists" && pathname.startsWith(href));
          return (
            <Link
              key={href}
              href={href}
              className={clsx(
                "flex h-8 items-center gap-2.5 rounded-lg px-2.5 text-[13px] font-medium transition",
                active
                  ? "bg-zinc-100 text-zinc-900 dark:bg-zinc-800 dark:text-white"
                  : "text-zinc-600 hover:bg-zinc-100/70 hover:text-zinc-900 dark:text-zinc-400 dark:hover:bg-zinc-800/60 dark:hover:text-zinc-100",
              )}
            >
              {href === "/discover" && me.favorites?.[0] ? (
                <Sprite dex={me.favorites[0]} className="-m-1 h-6 w-6 text-[11px]" />
              ) : (
                <Icon className="h-4 w-4" />
              )}
              {label}
              {href === "/pending" && pending > 0 && (
                <span className="ml-auto rounded-full bg-amber-500/15 px-1.5 text-[11px] font-semibold text-amber-600 dark:text-amber-400">{pending}</span>
              )}
            </Link>
          );
        })}
      </nav>

      <div className="mt-5 flex items-center justify-between px-4">
        <span className="label">Listas</span>
        <button onClick={newList} className="btn btn-ghost h-6 w-6 px-0" title="Nova lista">
          <Plus className="h-3.5 w-3.5" />
        </button>
      </div>
      <div className="mt-1 min-h-0 flex-1 space-y-0.5 overflow-y-auto px-2 pb-3">
        {lists?.map((l) => {
          const active = pathname === `/lists/${l.id}`;
          return (
            <Link
              key={l.id}
              href={`/lists/${l.id}`}
              className={clsx(
                "group flex h-8 items-center gap-2.5 rounded-lg px-2.5 text-[13px] transition",
                active
                  ? "bg-zinc-100 font-medium text-zinc-900 dark:bg-zinc-800 dark:text-white"
                  : "text-zinc-600 hover:bg-zinc-100/70 dark:text-zinc-400 dark:hover:bg-zinc-800/60",
              )}
            >
              <span className={clsx("h-2 w-2 shrink-0 rounded-full", COLOR_DOT[l.color ?? "zinc"] ?? "bg-zinc-400")} />
              <span className="truncate">{l.name}</span>
              <span className="ml-auto text-[11px] tabular-nums text-zinc-400">
                {l.have_count}/{l.count}
              </span>
            </Link>
          );
        })}
        {lists && lists.length === 0 && <p className="px-2.5 text-[12px] text-zinc-400">Nenhuma lista ainda.</p>}
      </div>

      <div className="border-t border-zinc-200 p-3 dark:border-zinc-800">
        <JobsIndicator />
        <div className="mt-2 flex items-center gap-1">
          <Link
            href="/account"
            className="flex min-w-0 flex-1 items-center gap-2 rounded-lg px-1.5 py-1 text-[12.5px] text-zinc-600 hover:bg-zinc-100/70 dark:text-zinc-300 dark:hover:bg-zinc-800/60"
            title={`${me.email} · ${stats ? `${stats.images} imagens em cache` : ""}`}
          >
            {me.favorites?.length ? (
              <span className="flex shrink-0">
                {me.favorites.map((d, i) => (
                  <Sprite key={d} dex={d} className={clsx("h-7 w-7 text-[11px]", i > 0 && "-ml-3")} />
                ))}
              </span>
            ) : (
              <UserRound className="h-4 w-4 shrink-0" />
            )}
            <span className="truncate">{me.name}</span>
          </Link>
          <button onClick={toggleTheme} className="btn btn-ghost btn-icon" title="Alternar tema">
            {dark ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
          </button>
          <button onClick={() => logout(globalMutate)} className="btn btn-ghost btn-icon" title="Sair">
            <LogOut className="h-4 w-4" />
          </button>
        </div>
      </div>
    </aside>
  );
}
