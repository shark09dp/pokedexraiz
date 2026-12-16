"use client";

import clsx from "clsx";
import { Check, Loader2, MessageCircle, Send, Trash2 } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import useSWR, { useSWRConfig } from "swr";
import { AiAvailability, DataNotice } from "@/components/data/AiImport";
import { useToast } from "@/components/Toast";
import { api } from "@/lib/api";
import { KIND_LABEL } from "@/lib/format";
import type { AiStatus, ListKind } from "@/lib/types";

interface Proposal {
  type: "add_cards" | "create_list";
  card_ids: string[];
  reason: string;
  list_id?: number;
  list_name?: string;
  name?: string;
  kind?: ListKind;
  done?: number; // id da lista depois de confirmada
}

interface Message {
  role: "user" | "assistant";
  text: string;
  proposals?: Proposal[];
}

const STORAGE = "assistant-chat";
const EXAMPLES = ["Quantas cartas faltam na minha lista de desejos?", "Quais cartas do Charizard eu já tenho?", "Crie uma lista com os Pikachu da coleção 151"];

export default function AssistantPage() {
  const toast = useToast();
  const { mutate } = useSWRConfig();
  const { data: status, mutate: mutateStatus } = useSWR<AiStatus>("/api/ai/status");
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [confirming, setConfirming] = useState<string | null>(null);
  const endRef = useRef<HTMLDivElement>(null);
  const ready = !!status && !status.paused && !!status.features.assistant?.ready && status.remaining > 0;

  useEffect(() => {
    const saved = sessionStorage.getItem(STORAGE);
    if (saved) setMessages(JSON.parse(saved));
  }, []);
  useEffect(() => {
    sessionStorage.setItem(STORAGE, JSON.stringify(messages));
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages]);

  const send = async (text: string) => {
    const question = text.trim();
    if (!question) return;
    const next: Message[] = [...messages, { role: "user", text: question }];
    setMessages(next);
    setInput("");
    setLoading(true);
    try {
      const r = await api<{ reply: string; proposals: Proposal[] }>("/api/ai/assistant", {
        method: "POST",
        json: { messages: next.map((m) => ({ role: m.role, text: m.text })) },
      });
      setMessages([...next, { role: "assistant", text: r.reply, proposals: r.proposals }]);
    } catch (e) {
      toast((e as Error).message, "error");
      setMessages(messages);
      setInput(question);
    } finally {
      setLoading(false);
      mutateStatus();
    }
  };

  const confirm = async (mi: number, pi: number) => {
    const p = messages[mi].proposals![pi];
    setConfirming(`${mi}:${pi}`);
    try {
      let listId: number;
      if (p.type === "create_list") {
        listId = (await api<{ list_id: number }>("/api/ai/build/commit", { method: "POST", json: { name: p.name, kind: p.kind, card_ids: p.card_ids } }))
          .list_id;
      } else {
        listId = p.list_id!;
        for (const id of p.card_ids) await api(`/api/lists/${listId}/cards`, { method: "POST", json: { card_cache_id: id } });
      }
      setMessages((ms) => ms.map((m, i) => (i !== mi ? m : { ...m, proposals: m.proposals!.map((x, j) => (j === pi ? { ...x, done: listId } : x)) })));
      mutate("/api/lists");
      toast(p.type === "create_list" ? `Lista "${p.name}" criada` : `${p.card_ids.length} cartas adicionadas a ${p.list_name}`);
    } catch (e) {
      toast((e as Error).message, "error");
    } finally {
      setConfirming(null);
    }
  };

  return (
    <div className="mx-auto flex h-full max-w-3xl flex-col px-8 py-8">
      <header className="mb-4 flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-semibold tracking-tight">
            <MessageCircle className="h-6 w-6 text-accent-500" /> Assistente
          </h1>
          <p className="mt-1 text-[13px] text-zinc-500">Pergunte sobre suas listas e o catálogo. Para mudar algo, ele propõe e você confirma.</p>
        </div>
        <div className="flex items-center gap-3">
          <AiAvailability status={status} feature="assistant" />
          {messages.length > 0 && (
            <button className="btn btn-ghost" onClick={() => setMessages([])} title="Limpar conversa">
              <Trash2 className="h-3.5 w-3.5" /> Limpar
            </button>
          )}
        </div>
      </header>

      <div className="flex-1 space-y-3">
        {messages.length === 0 && (
          <div className="flex flex-wrap gap-2">
            {EXAMPLES.map((ex) => (
              <button key={ex} className="chip hover:bg-zinc-100 dark:hover:bg-zinc-800" disabled={!ready} onClick={() => send(ex)}>
                {ex}
              </button>
            ))}
          </div>
        )}
        {messages.map((m, mi) => (
          <div key={mi} className={clsx("flex", m.role === "user" && "justify-end")}>
            <div
              className={clsx(
                "max-w-[85%] whitespace-pre-wrap rounded-2xl px-3.5 py-2 text-[13.5px]",
                m.role === "user" ? "bg-accent-600 text-white" : "panel",
              )}
            >
              {m.text}
              {m.proposals?.map((p, pi) => (
                <div key={pi} className="mt-2 rounded-lg border border-zinc-200 p-2.5 text-[12.5px] dark:border-zinc-700">
                  <div className="font-medium">
                    {p.type === "create_list"
                      ? `Criar a lista "${p.name}" (${KIND_LABEL[p.kind ?? "wishlist"]}) com ${p.card_ids.length} cartas`
                      : `Adicionar ${p.card_ids.length} cartas a ${p.list_name}`}
                  </div>
                  {p.reason && <div className="text-zinc-500">{p.reason}</div>}
                  <div className="mt-1 truncate font-mono text-[11px] text-zinc-400">{p.card_ids.join(", ")}</div>
                  <div className="mt-2">
                    {p.done ? (
                      <Link href={`/lists/${p.done}`} className="btn h-7">
                        <Check className="h-3.5 w-3.5 text-emerald-500" /> Feito: abrir lista
                      </Link>
                    ) : (
                      <button className="btn btn-primary h-7" disabled={confirming === `${mi}:${pi}`} onClick={() => confirm(mi, pi)}>
                        {confirming === `${mi}:${pi}` ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Check className="h-3.5 w-3.5" />} Confirmar
                      </button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </div>
        ))}
        {loading && (
          <div className="flex items-center gap-2 text-[12.5px] text-zinc-400">
            <Loader2 className="h-3.5 w-3.5 animate-spin" /> Consultando suas listas…
          </div>
        )}
        <div ref={endRef} />
      </div>

      <form
        className="sticky bottom-0 mt-4 bg-zinc-50 pb-2 pt-2 dark:bg-zinc-950"
        onSubmit={(e) => {
          e.preventDefault();
          send(input);
        }}
      >
        <div className="flex gap-2">
          <input className="input" placeholder="Pergunte algo…" value={input} onChange={(e) => setInput(e.target.value)} maxLength={4000} disabled={loading} />
          <button className="btn btn-primary" disabled={loading || !ready || !input.trim()}>
            <Send className="h-3.5 w-3.5" />
          </button>
        </div>
        <div className="mt-2">
          <DataNotice status={status} feature="assistant" />
        </div>
      </form>
    </div>
  );
}
