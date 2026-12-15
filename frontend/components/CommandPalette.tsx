"use client";

import clsx from "clsx";
import { CornerDownLeft, Database, Inbox, LayoutGrid, Printer, Search } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";
import useSWR from "swr";
import { dex } from "@/lib/format";
import type { Card, ListSummary } from "@/lib/types";
import { CardThumb } from "./CardImage";
import { ListIcon } from "./ListIcon";

interface Item {
  key: string;
  label: string;
  hint?: string;
  icon: React.ReactNode;
  go: string;
}

export function CommandPalette() {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const [debounced, setDebounced] = useState("");
  const [idx, setIdx] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);
  const { data: lists } = useSWR<ListSummary[]>(open ? "/api/lists" : null);
  const { data: cards } = useSWR<Card[]>(open && debounced.trim().length >= 2 ? `/api/search?q=${encodeURIComponent(debounced)}` : null);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setOpen((o) => !o);
      }
      if (e.key === "Escape") setOpen(false);
    };
    const onOpen = () => setOpen(true);
    window.addEventListener("keydown", onKey);
    window.addEventListener("open-command-palette", onOpen);
    return () => {
      window.removeEventListener("keydown", onKey);
      window.removeEventListener("open-command-palette", onOpen);
    };
  }, []);

  useEffect(() => {
    if (open) {
      setQ("");
      setIdx(0);
      setTimeout(() => inputRef.current?.focus(), 10);
    }
  }, [open]);

  useEffect(() => {
    const t = setTimeout(() => setDebounced(q), 180);
    return () => clearTimeout(t);
  }, [q]);

  const items = useMemo<Item[]>(() => {
    const term = q.trim().toLowerCase();
    const pages: Item[] = [
      { key: "p-lists", label: "Minhas Listas", icon: <LayoutGrid className="h-4 w-4" />, go: "/lists" },
      { key: "p-explore", label: "Explorador de cartas", icon: <Search className="h-4 w-4" />, go: "/explore" },
      { key: "p-pending", label: "Pendências", icon: <Inbox className="h-4 w-4" />, go: "/pending" },
      { key: "p-print", label: "Estúdio de Impressão", icon: <Printer className="h-4 w-4" />, go: "/print" },
      { key: "p-data", label: "Importar & Dados", icon: <Database className="h-4 w-4" />, go: "/data" },
    ];
    const listItems: Item[] = (lists ?? []).map((l) => ({
      key: `l-${l.id}`,
      label: l.name,
      hint: `${l.have_count}/${l.count}`,
      icon: <ListIcon name={l.icon} className="h-4 w-4" />,
      go: `/lists/${l.id}`,
    }));
    const nav = [...pages, ...listItems].filter((i) => !term || i.label.toLowerCase().includes(term));
    const cardItems: Item[] = (term.length >= 2 ? cards ?? [] : []).map((c) => ({
      key: `c-${c.id}`,
      label: `${dex(c.pokedex_number)} ${c.display_name}`,
      hint: `${c.number_full ?? ""} · ${c.list_name}`,
      icon: <CardThumb card={c} className="w-5" />,
      go: `/lists/${c.list_id}?card=${c.id}`,
    }));
    return [...nav, ...cardItems];
  }, [q, lists, cards]);

  useEffect(() => setIdx(0), [items.length]);

  if (!open) return null;

  const choose = (it: Item | undefined) => {
    if (!it) return;
    setOpen(false);
    router.push(it.go);
  };

  return (
    <div className="no-print fixed inset-0 z-[90] flex items-start justify-center bg-zinc-950/40 p-4 pt-[12vh] backdrop-blur-sm animate-fade-in" onMouseDown={() => setOpen(false)}>
      <div className="panel w-full max-w-xl overflow-hidden shadow-pop animate-pop-in" onMouseDown={(e) => e.stopPropagation()}>
        <div className="flex items-center gap-2 border-b border-zinc-200 px-3 dark:border-zinc-800">
          <Search className="h-4 w-4 text-zinc-400" />
          <input
            ref={inputRef}
            value={q}
            onChange={(e) => setQ(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "ArrowDown") {
                e.preventDefault();
                setIdx((i) => Math.min(i + 1, items.length - 1));
              } else if (e.key === "ArrowUp") {
                e.preventDefault();
                setIdx((i) => Math.max(i - 1, 0));
              } else if (e.key === "Enter") choose(items[idx]);
            }}
            placeholder="Ir para… ou buscar carta (nome, #106, 094/202)"
            className="h-12 flex-1 bg-transparent text-[14px] outline-none placeholder:text-zinc-400"
          />
          <span className="kbd">Esc</span>
        </div>
        <div className="max-h-[50vh] overflow-y-auto p-1.5">
          {items.length === 0 && <div className="p-6 text-center text-[13px] text-zinc-400">Nada encontrado.</div>}
          {items.map((it, i) => (
            <button
              key={it.key}
              onMouseEnter={() => setIdx(i)}
              onClick={() => choose(it)}
              className={clsx(
                "flex w-full items-center gap-3 rounded-lg px-2.5 py-2 text-left text-[13px]",
                i === idx ? "bg-zinc-100 dark:bg-zinc-800" : "",
              )}
            >
              <span className="flex w-5 shrink-0 justify-center text-zinc-500">{it.icon}</span>
              <span className="truncate">{it.label}</span>
              {it.hint && <span className="ml-auto shrink-0 truncate text-[11.5px] text-zinc-400">{it.hint}</span>}
              {i === idx && <CornerDownLeft className="h-3.5 w-3.5 shrink-0 text-zinc-400" />}
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}
