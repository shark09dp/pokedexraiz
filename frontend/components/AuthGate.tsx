"use client";

import { usePathname, useRouter } from "next/navigation";
import { createContext, useContext, useEffect } from "react";
import useSWR, { type KeyedMutator } from "swr";
import type { Me } from "@/lib/types";

interface Session {
  me: Me;
  refresh: KeyedMutator<Me>;
}

const Ctx = createContext<Session | null>(null);

/** Usuário logado. Só pode ser usado dentro do portão (telas protegidas). */
export function useSession(): Session {
  const s = useContext(Ctx);
  if (!s) throw new Error("useSession fora do AuthGate");
  return s;
}

const PUBLIC = ["/login"];

/**
 * Decide o que mostrar conforme a sessão: login, troca obrigatória da senha provisória ou o app.
 * Esconder telas aqui é só conforto: quem autoriza é o servidor.
 */
export function AuthGate({ children, shell }: { children: React.ReactNode; shell: (c: React.ReactNode) => React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const { data: me, isLoading, mutate } = useSWR<Me>("/api/auth/me", { shouldRetryOnError: false, revalidateOnFocus: true });
  const isPublic = PUBLIC.includes(pathname);
  const mustChange = !!me?.must_change_password;

  useEffect(() => {
    const expired = () => mutate(undefined, { revalidate: false });
    window.addEventListener("auth-required", expired);
    return () => window.removeEventListener("auth-required", expired);
  }, [mutate]);

  // cor do app pelo tipo do 1º favorito (Minha conta → Meu gosto); sem ela, o índigo padrão
  useEffect(() => {
    if (me?.accent_type) document.documentElement.dataset.accent = me.accent_type;
    else delete document.documentElement.dataset.accent;
  }, [me?.accent_type]);

  useEffect(() => {
    if (isLoading) return;
    if (!me && !isPublic) router.replace(`/login?next=${encodeURIComponent(pathname)}`);
    else if (me && mustChange && pathname !== "/account") router.replace("/account");
    else if (me && isPublic) router.replace("/lists");
  }, [me, isLoading, isPublic, mustChange, pathname, router]);

  if (isPublic) return <>{!me && !isLoading ? children : <Splash />}</>;
  if (!me) return <Splash />;
  const value = { me, refresh: mutate };
  if (mustChange) return <Ctx.Provider value={value}>{pathname === "/account" ? children : <Splash />}</Ctx.Provider>;
  return <Ctx.Provider value={value}>{shell(children)}</Ctx.Provider>;
}

function Splash() {
  return <div className="flex h-full items-center justify-center text-[13px] text-zinc-400">Carregando…</div>;
}
