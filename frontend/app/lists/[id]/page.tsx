"use client";

import { arrayMove } from "@dnd-kit/sortable";
import clsx from "clsx";
import { Check, Circle, Pencil, Plus, Printer, Trash2, X } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useMemo, useState } from "react";
import useSWR, { useSWRConfig } from "swr";
import { JobProgress } from "@/components/JobProgress";
import { ListIcon, LIST_ICON_NAMES } from "@/components/ListIcon";
import { BinderView } from "@/components/list/BinderView";
import { CardDrawer } from "@/components/list/CardDrawer";
import { EMPTY_FILTERS, FilterBar, applyFilters, isFiltered, type Filters } from "@/components/list/FilterBar";
import { SORT_LABELS, TableView, sortCards, type SortKey } from "@/components/list/TableView";
import { useCardActions } from "@/components/list/useCardActions";
import { useToast } from "@/components/Toast";
import { api } from "@/lib/api";
import { GENERATIONS, MAX_DEX, mergeSlots, missingSlots, parseSlots } from "@/lib/dex";
import { COLOR_DOT, KIND_LABEL, fmtBRL } from "@/lib/format";
import type { Card, DexSlot, Job, ListDetail, ListKind, ListSummary, SpeciesData } from "@/lib/types";

export default function ListPage() {
  return (
    <Suspense>
      <ListPageInner />
    </Suspense>
  );
}

function usePersisted<T>(key: string, initial: T): [T, (v: T) => void] {
  const [v, setV] = useState<T>(initial);
  useEffect(() => {
    try {
      const raw = localStorage.getItem(key);
      setV(raw ? JSON.parse(raw) : initial);
    } catch {
      /* ignora */
    }
  }, [key]);
  const set = useCallback(
    (nv: T) => {
      setV(nv);
      localStorage.setItem(key, JSON.stringify(nv));
    },
    [key],
  );
  return [v, set];
}

function ListPageInner() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const search = useSearchParams();
  const toast = useToast();
  const { mutate: globalMutate } = useSWRConfig();
  const key = `/api/lists/${id}`;
  const { data: jobs } = useSWR<Job[]>("/api/jobs");
  const listBusy = !!jobs?.some(
    (j) => (j.status === "running" || j.status === "queued") && (!j.meta?.list_ids || j.meta.list_ids.includes(Number(id))),
  );
  // enquanto uma tarefa mexe nesta lista, atualiza as cartas para as imagens irem aparecendo
  const { data, error, mutate } = useSWR<ListDetail>(key, { refreshInterval: listBusy ? 2500 : 0 });
  const { data: summaries } = useSWR<ListSummary[]>("/api/lists");
  const slotNumbers = useMemo(() => parseSlots(data?.list.dex_slots), [data?.list.dex_slots]);
  // enquanto os sprites baixam, os espaços vão ganhando nome e imagem
  const spritesBusy = !!jobs?.some((j) => j.kind.startsWith("sprites") && (j.status === "running" || j.status === "queued"));
  const { data: species, mutate: mutateSpecies } = useSWR<SpeciesData>(slotNumbers.length ? "/api/species" : null, {
    refreshInterval: spritesBusy ? 3000 : 0,
  });
  useEffect(() => {
    if (!spritesBusy) mutateSpecies();
  }, [spritesBusy, mutateSpecies]);
  const { update, replace, toggleOwned } = useCardActions(key);

  const [filters, setFilters] = useState<Filters>(EMPTY_FILTERS);
  const [view, setView] = usePersisted<"binder" | "table">("view", "binder");
  const [binderSize, setBinderSize] = usePersisted<9 | 12>("binderSize", 9);
  const [sort, setSort] = usePersisted<{ key: SortKey; dir: 1 | -1 }>(`sort:${id}`, { key: "position", dir: 1 });
  const [showSlots, setShowSlots] = usePersisted<boolean>(`slots:${id}`, true);
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [editing, setEditing] = useState(false);

  const openId = search.get("card") ? Number(search.get("card")) : null;
  const cards = useMemo(() => data?.cards ?? [], [data]);
  const filtered = useMemo(() => sortCards(applyFilters(cards, filters), sort), [cards, filters, sort]);
  const canReorder = !isFiltered(filters) && sort.key === "position" && sort.dir === 1;
  const missing = useMemo(() => missingSlots(cards, slotNumbers, species?.species), [cards, slotNumbers, species]);
  const slotsActive = slotNumbers.length > 0 && showSlots && sort.key === "dex" && !isFiltered(filters);
  const items = useMemo(() => (slotsActive ? mergeSlots(filtered, missing, sort.dir) : filtered), [slotsActive, filtered, missing, sort.dir]);
  const slotHref = (s: DexSlot) => `/explore?list=${id}&q=${encodeURIComponent(s.name ?? String(s.dex))}`;
  const toggleSlots = () => {
    if (slotsActive) return setShowSlots(false);
    setShowSlots(true);
    if (sort.key !== "dex") setSort({ key: "dex", dir: 1 });
    if (isFiltered(filters)) setFilters(EMPTY_FILTERS);
  };
  const summary = summaries?.find((l) => String(l.id) === id);
  const openCard = openId != null ? cards.find((c) => c.id === openId) : undefined;
  const openIdx = openCard ? filtered.findIndex((c) => c.id === openCard.id) : -1;

  useEffect(() => setSelected(new Set()), [id]);

  const setOpen = useCallback(
    (cid: number | null) => {
      const p = new URLSearchParams(search.toString());
      if (cid == null) p.delete("card");
      else p.set("card", String(cid));
      router.replace(`/lists/${id}${p.size ? `?${p}` : ""}`, { scroll: false });
    },
    [router, search, id],
  );

  const reorder = async (activeId: number, overId: number) => {
    const oldIndex = cards.findIndex((c) => c.id === activeId);
    const newIndex = cards.findIndex((c) => c.id === overId);
    if (oldIndex < 0 || newIndex < 0) return;
    const moved = arrayMove(cards, oldIndex, newIndex).map((c, i) => ({ ...c, position: i }));
    mutate({ ...data!, cards: moved }, { revalidate: false });
    try {
      await api(`/api/lists/${id}/reorder`, { method: "POST", json: { ids: moved.map((c) => c.id) } });
    } catch (e) {
      toast(`Falha ao reordenar: ${(e as Error).message}`, "error");
      mutate();
    }
  };

  // grava a ordenação atual (da lista inteira, sem filtros) como a ordem manual
  const applySort = async () => {
    if (!confirm(`Gravar "${SORT_LABELS[sort.key]}" como a ordem desta lista? A ordem manual atual será substituída.`)) return;
    const sorted = sortCards(cards, sort).map((c, i) => ({ ...c, position: i }));
    mutate({ ...data!, cards: sorted }, { revalidate: false });
    setSort({ key: "position", dir: 1 });
    try {
      await api(`/api/lists/${id}/reorder`, { method: "POST", json: { ids: sorted.map((c) => c.id) } });
      toast("Ordem da lista atualizada");
    } catch (e) {
      toast(`Falha ao reordenar: ${(e as Error).message}`, "error");
      mutate();
    }
  };

  const bulk = async (patch: { to_print?: boolean; status?: "owned" | "wanted" }) => {
    const ids = [...selected];
    await api("/api/cards/bulk", { method: "POST", json: { ids, ...patch } });
    await mutate();
    globalMutate("/api/lists");
    toast(`${ids.length} cartas atualizadas`);
  };

  if (error) return <div className="p-10 text-[13px] text-rose-500">Lista não encontrada.</div>;

  return (
    <div className="mx-auto max-w-[1500px] px-8 py-6">
      <JobProgress listId={Number(id)} compact />
      <header className="mb-5 flex flex-wrap items-start justify-between gap-4">
        <div className="flex items-center gap-3">
          <span className={clsx("flex h-10 w-10 items-center justify-center rounded-xl text-white", COLOR_DOT[data?.list.color ?? "zinc"] ?? "bg-zinc-400")}>
            <ListIcon name={data?.list.icon} className="h-5 w-5" />
          </span>
          <div>
            <div className="flex items-center gap-2">
              <h1 className="text-xl font-semibold tracking-tight">{data?.list.name ?? "…"}</h1>
              {data && <span className="chip">{KIND_LABEL[data.list.kind]}</span>}
              <button className="btn btn-ghost h-7 w-7 px-0" onClick={() => setEditing(true)} title="Editar lista">
                <Pencil className="h-3.5 w-3.5" />
              </button>
            </div>
            {summary && (
              <p className="mt-0.5 text-[12.5px] text-zinc-500">
                Tenho {summary.have_count} de {summary.count}
                {!!summary.value_total && ` · referência total ${fmtBRL(summary.value_total)}`}
                {summary.kind !== "collection" && !!summary.value_missing && ` · falta ${fmtBRL(summary.value_missing)}`}
                {slotNumbers.length > 0 && ` · Pokédex ${slotNumbers.length - missing.length} de ${slotNumbers.length}`}
                {!!summary.paid_total && ` · pago ${fmtBRL(summary.paid_total)}`}
              </p>
            )}
          </div>
        </div>
        <div className="flex gap-2">
          <Link href={`/explore?list=${id}`} className="btn">
            <Plus className="h-3.5 w-3.5" /> Adicionar cartas
          </Link>
          <Link href={`/print?lists=${id}${sort.key === "dex" ? "&order=dex" : ""}${slotsActive ? "&slots=1" : ""}`} className="btn">
            <Printer className="h-3.5 w-3.5" /> Imprimir lista
          </Link>
        </div>
      </header>

      <div className="sticky top-0 z-20 -mx-8 mb-5 bg-zinc-50/85 px-8 py-3 backdrop-blur dark:bg-zinc-950/85">
        <FilterBar
          cards={cards}
          filters={filters}
          onChange={setFilters}
          view={view}
          onView={setView}
          binderSize={binderSize}
          onBinderSize={setBinderSize}
          shown={filtered.length}
          sort={sort}
          onSort={setSort}
          onApplySort={sort.key !== "position" || sort.dir !== 1 ? applySort : undefined}
          slots={slotNumbers.length ? { active: slotsActive, count: missing.length, onToggle: toggleSlots } : undefined}
        />
      </div>

      {!data && (
        <div className="grid grid-cols-6 gap-4">
          {Array.from({ length: 12 }).map((_, i) => (
            <div key={i} className="aspect-card animate-pulse rounded-lg bg-zinc-200 dark:bg-zinc-800" />
          ))}
        </div>
      )}

      {data && view === "binder" && (
        <BinderView
          cards={items}
          slotHref={slotHref}
          perPage={binderSize}
          canReorder={canReorder}
          onOpen={(c) => setOpen(c.id)}
          onToggleOwned={toggleOwned}
          onTogglePrint={(c) => update(c, { to_print: !c.to_print })}
          onReorder={reorder}
        />
      )}
      {data && view === "table" && (
        <TableView
          items={items}
          slotHref={slotHref}
          canReorder={canReorder}
          selected={selected}
          onSelect={setSelected}
          onOpen={(c) => setOpen(c.id)}
          onToggleOwned={toggleOwned}
          onUpdate={update}
          onReorder={reorder}
          sort={sort}
          onSort={setSort}
        />
      )}

      {selected.size > 0 && view === "table" && (
        <div className="no-print fixed bottom-6 left-1/2 z-30 flex -translate-x-1/2 items-center gap-2 rounded-xl border border-zinc-200 bg-white p-1.5 pl-4 shadow-pop animate-pop-in dark:border-zinc-700 dark:bg-zinc-900">
          <span className="text-[13px] font-medium">{selected.size} selecionadas</span>
          <button className="btn" onClick={() => bulk({ to_print: true })}>
            <Printer className="h-3.5 w-3.5" /> Para imprimir
          </button>
          <button className="btn" onClick={() => bulk({ to_print: false })}>
            Desmarcar impressão
          </button>
          <button className="btn" onClick={() => bulk({ status: "owned" })}>
            <Check className="h-3.5 w-3.5" /> Tenho
          </button>
          {data?.list.kind === "collection" && (
            <button className="btn" onClick={() => bulk({ status: "wanted" })}>
              <Circle className="h-3.5 w-3.5" /> Falta
            </button>
          )}
          <button className="btn btn-ghost btn-icon" onClick={() => setSelected(new Set())}>
            <X className="h-4 w-4" />
          </button>
        </div>
      )}

      {openCard && (
        <CardDrawer
          card={openCard}
          onClose={() => setOpen(null)}
          onPrev={openIdx > 0 ? () => setOpen(filtered[openIdx - 1].id) : undefined}
          onNext={openIdx >= 0 && openIdx < filtered.length - 1 ? () => setOpen(filtered[openIdx + 1].id) : undefined}
          onUpdate={update}
          onToggleOwned={toggleOwned}
          onReplace={(c: Card) => {
            replace(c);
            globalMutate("/api/lists");
          }}
          onRemoved={(cid) => {
            setOpen(null);
            mutate({ ...data!, cards: data!.cards.filter((c) => c.id !== cid) }, { revalidate: true });
            globalMutate("/api/lists");
          }}
        />
      )}

      {editing && data && (
        <EditListDialog
          list={data.list}
          onClose={() => setEditing(false)}
          onSaved={() => {
            mutate();
            globalMutate("/api/lists");
          }}
          onDeleted={() => {
            globalMutate("/api/lists");
            router.push("/lists");
          }}
        />
      )}
    </div>
  );
}

const COLORS = ["rose", "violet", "emerald", "amber", "sky", "indigo", "orange", "zinc"];

function EditListDialog({
  list,
  onClose,
  onSaved,
  onDeleted,
}: {
  list: ListSummary;
  onClose: () => void;
  onSaved: () => void;
  onDeleted: () => void;
}) {
  const toast = useToast();
  const [name, setName] = useState(list.name);
  const [kind, setKind] = useState<ListKind>(list.kind);
  const [color, setColor] = useState(list.color ?? "zinc");
  const [icon, setIcon] = useState(list.icon ?? "list");
  const [description, setDescription] = useState(list.description ?? "");
  const [collectionId, setCollectionId] = useState<number | null>(list.collection_id);
  const [dexSlots, setDexSlots] = useState(list.dex_slots ?? "");
  const { data: lists } = useSWR<ListSummary[]>("/api/lists");
  const collections = lists?.filter((l) => l.kind === "collection" && l.id !== list.id) ?? [];

  const save = async () => {
    try {
      await api(`/api/lists/${list.id}`, {
        method: "PATCH",
        json: {
          name,
          kind,
          color,
          icon,
          description: description || null,
          collection_id: kind === "collection" ? null : collectionId,
          dex_slots: kind === "collection" ? dexSlots.trim() || null : null,
        },
      });
    } catch (e) {
      toast((e as Error).message, "error");
      return;
    }
    toast("Lista atualizada");
    onSaved();
    onClose();
  };
  const del = async () => {
    if (!window.confirm(`Excluir a lista “${list.name}” e todas as suas cartas? Essa ação não pode ser desfeita (faça um backup antes em Importar & Dados).`)) return;
    await api(`/api/lists/${list.id}`, { method: "DELETE" });
    toast("Lista excluída");
    onDeleted();
  };

  return (
    <div className="fixed inset-0 z-[80] flex items-center justify-center bg-zinc-950/40 p-6 backdrop-blur-sm animate-fade-in" onMouseDown={onClose}>
      <div className="panel w-full max-w-md p-5 shadow-pop animate-pop-in" onMouseDown={(e) => e.stopPropagation()}>
        <h2 className="text-[15px] font-semibold">Editar lista</h2>
        <div className="mt-4 space-y-3">
          <label className="block">
            <span className="label">Nome</span>
            <input className="input mt-1" value={name} onChange={(e) => setName(e.target.value)} />
          </label>
          <label className="block">
            <span className="label">Tipo</span>
            <select className="input mt-1" value={kind} onChange={(e) => setKind(e.target.value as ListKind)}>
              {(Object.keys(KIND_LABEL) as ListKind[]).map((k) => (
                <option key={k} value={k}>
                  {KIND_LABEL[k]}
                </option>
              ))}
            </select>
            {kind === "collection" && (
              <p className="mt-1 text-[11.5px] text-zinc-500">Cada carta de uma coleção é uma cópia física. As coleções definem o selo “Tenho” nas outras listas.</p>
            )}
          </label>
          {kind === "collection" && (
            <div>
              <span className="label">Espaços vazios da Pokédex</span>
              <div className="mt-1.5 flex flex-wrap gap-1">
                <button className={clsx("chip", !dexSlots.trim() && "border-accent-500 text-accent-600")} onClick={() => setDexSlots("")}>
                  Desligado
                </button>
                {GENERATIONS.map((g) => {
                  const v = `${g.first}-${g.last}`;
                  return (
                    <button key={g.gen} className={clsx("chip", dexSlots.trim() === v && "border-accent-500 text-accent-600")} onClick={() => setDexSlots(v)}>
                      {g.region}
                    </button>
                  );
                })}
                <button className={clsx("chip", dexSlots.trim() === `1-${MAX_DEX}` && "border-accent-500 text-accent-600")} onClick={() => setDexSlots(`1-${MAX_DEX}`)}>
                  Nacional
                </button>
              </div>
              <input className="input mt-1.5" placeholder="Ex.: 1-151 ou 1-9, 25, 133" value={dexSlots} onChange={(e) => setDexSlots(e.target.value)} />
              <p className="mt-1 text-[11.5px] text-zinc-500">
                Ordenando por Nº da Pokédex, cada número desta faixa sem carta aparece como um espaço com o sprite do Pokémon.
              </p>
            </div>
          )}
          {kind !== "collection" && (
            <label className="block">
              <span className="label">Coleção ligada</span>
              <select className="input mt-1" value={collectionId ?? ""} onChange={(e) => setCollectionId(e.target.value ? Number(e.target.value) : null)}>
                <option value="">Nenhuma: “Tenho” vale para qualquer coleção</option>
                {collections.map((l) => (
                  <option key={l.id} value={l.id}>
                    {l.name}
                  </option>
                ))}
              </select>
              <p className="mt-1 text-[11.5px] text-zinc-500">“Comprei” manda a cópia para esta coleção, e o “Tenho” desta lista conta só ela.</p>
            </label>
          )}
          <div>
            <span className="label">Cor e ícone</span>
            <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
              {COLORS.map((c) => (
                <button
                  key={c}
                  onClick={() => setColor(c)}
                  className={clsx("h-6 w-6 rounded-full", COLOR_DOT[c], color === c && "ring-2 ring-zinc-900 ring-offset-2 dark:ring-white dark:ring-offset-zinc-900")}
                />
              ))}
              <span className="mx-2 h-5 w-px bg-zinc-200 dark:bg-zinc-700" />
              {LIST_ICON_NAMES.map((n) => (
                <button key={n} onClick={() => setIcon(n)} className={clsx("btn btn-icon h-7 w-7", icon === n && "border-accent-500 text-accent-600")}>
                  <ListIcon name={n} className="h-3.5 w-3.5" />
                </button>
              ))}
            </div>
          </div>
          <label className="block">
            <span className="label">Descrição</span>
            <textarea className="input mt-1 min-h-[60px] py-2" value={description} onChange={(e) => setDescription(e.target.value)} />
          </label>
        </div>
        <div className="mt-5 flex items-center gap-2">
          <button className="btn btn-ghost btn-danger" onClick={del}>
            <Trash2 className="h-3.5 w-3.5" /> Excluir lista
          </button>
          <button className="btn ml-auto" onClick={onClose}>
            Cancelar
          </button>
          <button className="btn btn-primary" onClick={save}>
            Salvar
          </button>
        </div>
      </div>
    </div>
  );
}
