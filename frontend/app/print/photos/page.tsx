"use client";

import { DndContext, type DragEndEvent, PointerSensor, closestCenter, useSensor, useSensors } from "@dnd-kit/core";
import { SortableContext, arrayMove, rectSortingStrategy, useSortable } from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";
import clsx from "clsx";
import { AlertTriangle, ChevronDown, ChevronRight, Download, FolderOpen, ImagePlus, Loader2, Minus, Pencil, Plus, Printer, Save, X } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import useSWR from "swr";
import { PhotoEditor } from "@/components/photos/PhotoEditor";
import { PieceImage, stripStyle } from "@/components/photos/PieceImage";
import { StudioTabs } from "@/components/photos/StudioTabs";
import { useToast } from "@/components/Toast";
import { api, downloadBlob } from "@/lib/api";
import type { PhotoItem, PhotoLayout, PhotoMeta, PhotoOrnament, PhotoStyle } from "@/lib/types";

const STORAGE = "photo-studio";
const SHAPES: Record<PhotoStyle["shape"], string> = {
  rect: "Retângulo",
  rounded: "Cantos arredondados",
  circle: "Círculo / oval",
  heart: "Coração",
  hexagon: "Hexágono",
  star: "Estrela",
  stamp: "Selo picotado",
};
/** Enfeites dos álbuns temáticos e a paleta usada quando o estilo ainda não tem cores próprias. */
const ORNAMENTS: Record<PhotoOrnament, { label: string; colors: string[] }> = {
  none: { label: "Sem enfeites", colors: [] },
  confetti: { label: "Confete", colors: ["#f43f5e", "#f59e0b", "#10b981", "#3b82f6", "#a855f7"] },
  balloons: { label: "Balões nos cantos", colors: ["#ef4444", "#3b82f6", "#22c55e", "#f97316"] },
  bunting: { label: "Bandeirinhas", colors: ["#ef4444", "#facc15", "#22c55e", "#3b82f6"] },
  hearts: { label: "Corações", colors: ["#e11d48", "#fb7185"] },
  stars: { label: "Estrelinhas", colors: ["#d4af37", "#fde68a"] },
  flowers: { label: "Florzinhas", colors: ["#fb7185", "#f472b6", "#f9a8d4"] },
  snow: { label: "Flocos de neve", colors: ["#ffffff", "#dbeafe"] },
  eggs: { label: "Ovinhos de Páscoa", colors: ["#f9a8d4", "#93c5fd", "#fcd34d", "#a78bfa"] },
  paws: { label: "Patinhas", colors: ["#fdba74", "#d6d3d1"] },
  cap: { label: "Capelos (ao lado do título)", colors: ["#d4af37", "#f5e7b2"] },
  rings: { label: "Alianças (ao lado do título)", colors: ["#c8a45c"] },
};
const CLIP = {
  heart: "path('M24 44 C4 30 0 18 6 9 C12 0 22 2 24 10 C26 2 36 0 42 9 C48 18 44 30 24 44 Z')",
  hexagon: "polygon(0 50%, 25% 0, 75% 0, 100% 50%, 75% 100%, 25% 100%)",
  star: "polygon(50% 0, 61% 35%, 98% 35%, 68% 57%, 79% 91%, 50% 70%, 21% 91%, 32% 57%, 2% 35%, 39% 35%)",
};
const IMAGE_EXT = /\.(jpe?g|png|webp|heic|heif|bmp|gif|tiff?)$/i;
const THUMB: Partial<PhotoStyle> = {
  width_mm: 30,
  height_mm: 30,
  shape: "rect",
  fit: "contain",
  filter: "none",
  grain: 0,
  vignette: 0,
  caption: "none",
  photos_per_piece: 1,
  frame_top: 0,
  frame_right: 0,
  frame_bottom: 0,
  frame_left: 0,
  frame_color: "#f4f4f5",
};

interface Saved {
  sessionId: string;
  order: string[];
  settings: Record<string, PhotoItem & { included: boolean }>;
  style: PhotoStyle | null;
  /** grade de miniaturas aberta; sem valor, abre só com poucas fotos */
  showThumbs?: boolean | null;
}

/** acima disso a grade começa recolhida e, recolhida, mostra só as primeiras miniaturas */
const THUMBS_OPEN_MAX = 12;
const THUMBS_COLLAPSED = 7;

const newItem = (id: string): PhotoItem & { included: boolean } => ({
  photo_id: id,
  copies: 1,
  rotate: 0,
  zoom: 1,
  offset_x: 0,
  offset_y: 0,
  caption: "",
  included: true,
});

/** Lê os arquivos de uma pasta arrastada (inclusive subpastas). */
async function filesFromDrop(items: DataTransferItemList): Promise<File[]> {
  const out: File[] = [];
  const walk = async (entry: FileSystemEntry): Promise<void> => {
    if (entry.isFile) {
      out.push(await new Promise<File>((res, rej) => (entry as FileSystemFileEntry).file(res, rej)));
    } else if (entry.isDirectory) {
      const reader = (entry as FileSystemDirectoryEntry).createReader();
      let batch: FileSystemEntry[];
      do {
        batch = await new Promise<FileSystemEntry[]>((res, rej) => reader.readEntries(res, rej));
        for (const e of batch) await walk(e);
      } while (batch.length);
    }
  };
  const entries = Array.from(items)
    .map((i) => i.webkitGetAsEntry?.())
    .filter((e): e is FileSystemEntry => !!e);
  for (const e of entries) await walk(e);
  return out;
}

export default function PhotoStudio() {
  const toast = useToast();
  const { data: catalog } = useSWR<{ styles: PhotoStyle[]; groups: string[]; filters: Record<string, string> }>("/api/photos/styles");
  const { data: presets, mutate: mutatePresets } = useSWR<{ id: number; name: string; style: PhotoStyle }[]>("/api/photos/presets");
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [photos, setPhotos] = useState<PhotoMeta[]>([]);
  const [order, setOrder] = useState<string[]>([]);
  const [settings, setSettings] = useState<Saved["settings"]>({});
  const [showThumbs, setShowThumbs] = useState<boolean | null>(null);
  const [style, setStyle] = useState<PhotoStyle | null>(null);
  const [layout, setLayout] = useState<PhotoLayout | null>(null);
  const [upload, setUpload] = useState<{ done: number; total: number; failed: number } | null>(null);
  const [editing, setEditing] = useState<string | null>(null);
  const [zoom, setZoom] = useState(0.55);
  const [busy, setBusy] = useState<"pdf" | "print" | null>(null);
  const [drag, setDrag] = useState(false);
  const restored = useRef(false);
  const [previewStyle, setPreviewStyle] = useState<PhotoStyle | null>(null);
  const [group, setGroup] = useState<string | null>(null);
  const folderRef = useRef<HTMLInputElement>(null);
  const filesRef = useRef<HTMLInputElement>(null);

  // retoma a sessão desta aba (as fotos ficam no servidor por 24 horas)
  useEffect(() => {
    const raw = sessionStorage.getItem(STORAGE);
    if (!raw) {
      restored.current = true;
      return;
    }
    const saved = JSON.parse(raw) as Saved;
    api<{ photos: PhotoMeta[] }>(`/api/photos/sessions/${saved.sessionId}`)
      .then((r) => {
        setSessionId(saved.sessionId);
        setPhotos(r.photos);
        const ids = new Set(r.photos.map((p) => p.id));
        setOrder(saved.order.filter((id) => ids.has(id)));
        setSettings(saved.settings);
        if (saved.style) setStyle(saved.style);
        setShowThumbs(saved.showThumbs ?? null);
      })
      .catch(() => sessionStorage.removeItem(STORAGE))
      .finally(() => (restored.current = true));
  }, []);

  useEffect(() => {
    if (!style && catalog) setStyle(catalog.styles[0]);
  }, [catalog, style]);

  useEffect(() => {
    if (restored.current && sessionId) sessionStorage.setItem(STORAGE, JSON.stringify({ sessionId, order, settings, style, showThumbs } satisfies Saved));
  }, [sessionId, order, settings, style, showThumbs]);

  // as prévias acompanham o estilo com uma pequena espera (sliders geram muitas mudanças seguidas)
  useEffect(() => {
    const t = setTimeout(() => setPreviewStyle(style), 400);
    return () => clearTimeout(t);
  }, [style]);

  // cálculo da folha no servidor (o mesmo do PDF), com uma pequena espera enquanto ajusta
  useEffect(() => {
    if (!style) return;
    const t = setTimeout(() => {
      api<PhotoLayout>("/api/photos/layout", { method: "POST", json: stripStyle(style) })
        .then(setLayout)
        .catch(() => setLayout(null));
    }, 250);
    return () => clearTimeout(t);
  }, [style]);

  const addFiles = useCallback(
    async (files: File[]) => {
      const images = files.filter((f) => IMAGE_EXT.test(f.name)).sort((a, b) => a.name.localeCompare(b.name, "pt-BR", { numeric: true }));
      if (!images.length) return toast("Nenhuma imagem encontrada (JPG, PNG, WEBP ou HEIC).", "error");
      let sid = sessionId;
      if (!sid) {
        sid = (await api<{ id: string }>("/api/photos/sessions", { method: "POST" })).id;
        setSessionId(sid);
      }
      const progress = { done: 0, total: images.length, failed: 0 };
      setUpload({ ...progress });
      const queue = [...images];
      const errors: string[] = [];
      const worker = async () => {
        for (let f = queue.shift(); f; f = queue.shift()) {
          const fd = new FormData();
          fd.append("file", f);
          try {
            const meta = await api<PhotoMeta>(`/api/photos/sessions/${sid}/photos`, { method: "POST", body: fd });
            setPhotos((ps) => [...ps, meta]);
            setOrder((o) => [...o, meta.id]);
            setSettings((s) => ({ ...s, [meta.id]: newItem(meta.id) }));
          } catch (e) {
            progress.failed++;
            errors.push((e as Error).message);
          }
          progress.done++;
          setUpload({ ...progress });
        }
      };
      await Promise.all([worker(), worker(), worker()]);
      setUpload(null);
      if (errors.length) toast(`${errors.length} arquivo(s) não entraram: ${errors[0]}`, "error");
      else toast(`${images.length} foto(s) adicionadas`);
    },
    [sessionId, toast],
  );

  const clearAll = async () => {
    if (!window.confirm("Fechar a sessão e apagar as fotos enviadas do servidor?")) return;
    if (sessionId) await api(`/api/photos/sessions/${sessionId}`, { method: "DELETE" }).catch(() => undefined);
    sessionStorage.removeItem(STORAGE);
    setSessionId(null);
    setPhotos([]);
    setOrder([]);
    setSettings({});
    setShowThumbs(null);
  };

  const byId = useMemo(() => Object.fromEntries(photos.map((p) => [p.id, p])), [photos]);
  const chosen = useMemo(
    () =>
      order
        .filter((id) => settings[id]?.included && byId[id])
        .map((id) => {
          // eslint-disable-next-line @typescript-eslint/no-unused-vars
          const { included, ...item } = settings[id];
          return item;
        }),
    [order, settings, byId],
  );
  const pieces = useMemo(() => {
    if (!style) return [];
    const flat = chosen.flatMap((it) => Array.from({ length: it.copies }, () => it));
    const n = style.photos_per_piece;
    const out: PhotoItem[][] = [];
    for (let i = 0; i < flat.length; i += n) out.push(flat.slice(i, i + n));
    return out;
  }, [chosen, style]);
  const pages = useMemo(() => {
    const per = layout?.per_page ?? 0;
    if (!per) return [];
    const out: PhotoItem[][][] = [];
    for (let i = 0; i < pieces.length; i += per) out.push(pieces.slice(i, i + per));
    return out;
  }, [pieces, layout]);

  const patch = (id: string, p: Partial<PhotoItem & { included: boolean }>) => setSettings((s) => ({ ...s, [id]: { ...s[id], ...p } }));
  const sensors = useSensors(useSensor(PointerSensor, { activationConstraint: { distance: 6 } }));
  const thumbsOpen = showThumbs ?? order.length <= THUMBS_OPEN_MAX;
  const visibleThumbs = thumbsOpen ? order : order.slice(0, THUMBS_COLLAPSED);

  const onDragEnd = (e: DragEndEvent) => {
    if (e.over && e.active.id !== e.over.id) setOrder((o) => arrayMove(o, o.indexOf(String(e.active.id)), o.indexOf(String(e.over!.id))));
  };

  const pdfBody = () => ({ session_id: sessionId, style: style && stripStyle(style), items: chosen });
  const downloadPdf = async () => {
    setBusy("pdf");
    try {
      await downloadBlob("/api/photos/pdf", pdfBody(), "fotos.pdf");
    } catch (e) {
      toast((e as Error).message, "error");
    } finally {
      setBusy(null);
    }
  };
  const printPdf = async () => {
    setBusy("print");
    const win = window.open("", "_blank");
    try {
      const r = await fetch("/api/photos/pdf", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(pdfBody()) });
      if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail ?? `${r.status}`);
      const url = URL.createObjectURL(await r.blob());
      if (win) win.location.href = url;
      else window.location.href = url;
      toast("Na janela da impressora, use tamanho real / 100%.", "info");
    } catch (e) {
      win?.close();
      toast((e as Error).message, "error");
    } finally {
      setBusy(null);
    }
  };

  const savePreset = async () => {
    if (!style) return;
    const name = window.prompt("Nome do estilo:", `${style.name} (meu)`);
    if (!name) return;
    await api("/api/photos/presets", { method: "POST", json: { name, style: stripStyle(style) } });
    mutatePresets();
    toast("Estilo salvo");
  };
  const deletePreset = async (id: number) => {
    await api(`/api/photos/presets/${id}`, { method: "DELETE" });
    mutatePresets();
  };

  const activeGroup = group ?? (catalog?.groups.includes(style?.group ?? "") ? style?.group : catalog?.groups[0]);
  const montage = !!style && style.photos_per_piece > 1;
  const set = <K extends keyof PhotoStyle>(k: K, v: PhotoStyle[K]) => style && setStyle({ ...style, [k]: v });
  const editingItem = editing ? settings[editing] : null;

  return (
    <div
      className="flex h-full"
      onDragOver={(e) => {
        e.preventDefault();
        setDrag(true);
      }}
      onDragLeave={(e) => e.currentTarget === e.target && setDrag(false)}
      onDrop={async (e) => {
        e.preventDefault();
        setDrag(false);
        addFiles(await filesFromDrop(e.dataTransfer.items));
      }}
    >
      <aside className="flex w-[380px] shrink-0 flex-col border-r border-zinc-200 bg-white dark:border-zinc-800 dark:bg-zinc-900">
        <div className="border-b border-zinc-200 px-5 py-4 dark:border-zinc-800">
          <h1 className="text-[17px] font-semibold tracking-tight">Estúdio de Impressão</h1>
          <p className="text-[12px] text-zinc-500">Fotos do seu computador em A4: ímãs, Polaroid, adesivos e mais</p>
          <div className="mt-2">
            <StudioTabs active="photos" />
          </div>
        </div>
        <div className="flex-1 space-y-6 overflow-y-auto px-5 py-4">
          <section>
            <div className="mb-2 flex items-center justify-between">
              <h3 className="label">Fotos</h3>
              {sessionId && (
                <button className="text-[11.5px] text-zinc-500 hover:text-rose-600" onClick={clearAll}>
                  Fechar sessão
                </button>
              )}
            </div>
            <div className="flex gap-2">
              <button className="btn flex-1" onClick={() => folderRef.current?.click()} disabled={!!upload}>
                <FolderOpen className="h-3.5 w-3.5" /> Abrir pasta
              </button>
              <button className="btn flex-1" onClick={() => filesRef.current?.click()} disabled={!!upload}>
                <ImagePlus className="h-3.5 w-3.5" /> Escolher fotos
              </button>
            </div>
            <input
              ref={folderRef}
              type="file"
              hidden
              multiple
              {...{ webkitdirectory: "", directory: "" }}
              onChange={(e) => {
                addFiles(Array.from(e.target.files ?? []));
                e.target.value = "";
              }}
            />
            <input
              ref={filesRef}
              type="file"
              hidden
              multiple
              accept="image/*,.heic,.heif"
              onChange={(e) => {
                addFiles(Array.from(e.target.files ?? []));
                e.target.value = "";
              }}
            />
            <p className="mt-1.5 text-[11.5px] text-zinc-500">Ou arraste uma pasta para esta tela. As fotos ficam no servidor por até 24 horas.</p>
            {upload && (
              <div className="mt-2">
                <div className="h-1.5 overflow-hidden rounded-full bg-zinc-200 dark:bg-zinc-800">
                  <div className="h-full bg-accent-600 transition-all" style={{ width: `${(upload.done / upload.total) * 100}%` }} />
                </div>
                <div className="mt-1 text-[11.5px] text-zinc-500">
                  Enviando {upload.done} de {upload.total}
                  {upload.failed ? ` · ${upload.failed} com erro` : ""}
                </div>
              </div>
            )}
            {sessionId && order.length > 0 && (
              <>
                <div className="mt-3 flex items-center justify-between text-[11.5px] text-zinc-500">
                  <button
                    className="flex items-center gap-1 hover:text-zinc-900 dark:hover:text-zinc-100"
                    onClick={() => setShowThumbs(!thumbsOpen)}
                    title={thumbsOpen ? "Ocultar as miniaturas" : "Mostrar todas as miniaturas"}
                  >
                    {thumbsOpen ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
                    {chosen.length} de {order.length} fotos · {pieces.length} peça(s)
                  </button>
                  <span className="flex gap-2">
                    <button className="text-accent-600 hover:underline" onClick={() => order.forEach((id) => patch(id, { included: true }))}>
                      todas
                    </button>
                    <button className="text-accent-600 hover:underline" onClick={() => order.forEach((id) => patch(id, { included: false }))}>
                      nenhuma
                    </button>
                  </span>
                </div>
                <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={onDragEnd}>
                  <SortableContext items={visibleThumbs} strategy={rectSortingStrategy}>
                    <div className={clsx("mt-2 grid grid-cols-4 gap-1.5", thumbsOpen && order.length > THUMBS_OPEN_MAX && "max-h-80 overflow-y-auto pr-1")}>
                      {visibleThumbs.map((id) =>
                        settings[id] ? (
                          <Thumb
                            key={id}
                            id={id}
                            sessionId={sessionId}
                            item={settings[id]}
                            name={byId[id]?.name ?? ""}
                            onToggle={() => patch(id, { included: !settings[id].included })}
                            onEdit={() => setEditing(id)}
                          />
                        ) : null,
                      )}
                      {!thumbsOpen && order.length > THUMBS_COLLAPSED && (
                        <button
                          className="flex aspect-square items-center justify-center rounded-md bg-zinc-100 text-[13px] font-medium text-zinc-500 hover:bg-zinc-200 dark:bg-zinc-800 dark:hover:bg-zinc-700"
                          onClick={() => setShowThumbs(true)}
                          title="Mostrar todas as miniaturas"
                        >
                          +{order.length - THUMBS_COLLAPSED}
                        </button>
                      )}
                    </div>
                  </SortableContext>
                </DndContext>
                <p className="mt-1 text-[11px] text-zinc-400">Arraste para reordenar · clique para incluir ou tirar · lápis para ajustar.</p>
              </>
            )}
          </section>

          <section>
            <h3 className="label mb-2">Estilo</h3>
            <div className="mb-2 flex flex-wrap gap-1">
              {catalog?.groups.map((g) => (
                <button
                  key={g}
                  className={clsx("chip text-[11.5px]", activeGroup === g && "bg-accent-600 text-white ring-0 hover:bg-accent-600")}
                  onClick={() => setGroup(g)}
                >
                  {g} <span className="opacity-60">{catalog.styles.filter((s) => s.group === g).length}</span>
                </button>
              ))}
            </div>
            <div className="grid grid-cols-3 gap-2">
              {catalog?.styles
                .filter((s) => s.group === activeGroup)
                .map((s) => (
                  <StyleCard
                    key={s.id}
                    s={s}
                    active={style?.id === s.id && style.name === s.name}
                    sessionId={sessionId}
                    samples={chosen}
                    onPick={() => setStyle(s)}
                  />
                ))}
            </div>
            {!!presets?.length && (
              <>
                <h4 className="mb-1 mt-3 text-[11.5px] font-medium text-zinc-500">Meus estilos</h4>
                <div className="space-y-1">
                  {presets.map((p) => (
                    <div key={p.id} className="flex items-center gap-2 text-[12.5px]">
                      <button
                        className={clsx("chip flex-1 justify-start", style?.name === p.name && "ring-2 ring-accent-500")}
                        onClick={() => setStyle({ ...p.style, name: p.name })}
                      >
                        {p.name}
                      </button>
                      <button className="btn btn-ghost btn-icon h-6 w-6" title="Excluir estilo" onClick={() => deletePreset(p.id)}>
                        <X className="h-3 w-3" />
                      </button>
                    </div>
                  ))}
                </div>
              </>
            )}
          </section>

          {style && catalog && (
            <section className="space-y-3">
              <div className="flex items-center justify-between">
                <h3 className="label">Ajustes do estilo</h3>
                <button className="btn btn-ghost h-7 text-[12px]" onClick={savePreset}>
                  <Save className="h-3.5 w-3.5" /> Salvar como meu estilo
                </button>
              </div>
              <p className="text-[12px] text-zinc-500">
                {style.description} · {style.width_mm}×{style.height_mm} mm
              </p>
              {montage && (
                <p className="rounded-md bg-accent-50 px-2.5 py-1.5 text-[12px] text-accent-800 dark:bg-accent-500/10 dark:text-accent-200">
                  Cada peça leva {style.photos_per_piece} fotos, na ordem da lista: arraste as miniaturas para escolher a posição de cada uma.
                </p>
              )}
              {!style.cells?.length && style.photos_per_piece === 1 && (
                <label className="block">
                  <span className="text-[12.5px]">Forma</span>
                  <select className="input mt-1" value={style.shape} onChange={(e) => set("shape", e.target.value as PhotoStyle["shape"])}>
                    {Object.entries(SHAPES).map(([k, v]) => (
                      <option key={k} value={k}>
                        {v}
                      </option>
                    ))}
                  </select>
                </label>
              )}
              <label className="block">
                <span className="text-[12.5px]">Efeito</span>
                <select className="input mt-1" value={style.filter} onChange={(e) => set("filter", e.target.value as PhotoStyle["filter"])}>
                  {Object.entries(catalog.filters).map(([k, v]) => (
                    <option key={k} value={k}>
                      {v}
                    </option>
                  ))}
                </select>
              </label>
              <Slider label="Granulado" value={style.grain} min={0} max={1} step={0.05} unit="" onChange={(v) => set("grain", v)} />
              <Slider label="Vinheta" value={style.vignette} min={0} max={1} step={0.05} unit="" onChange={(v) => set("vignette", v)} />
              <div className="grid grid-cols-2 gap-2">
                <label className="block">
                  <span className="text-[12.5px]">Legenda</span>
                  <select className="input mt-1" value={style.caption} onChange={(e) => set("caption", e.target.value as PhotoStyle["caption"])}>
                    <option value="none">Sem legenda</option>
                    <option value="text">Texto por foto</option>
                    <option value="filename">Nome do arquivo</option>
                    <option value="title">Título fixo</option>
                  </select>
                </label>
                <label className="block">
                  <span className="text-[12.5px]">Letra</span>
                  <select className="input mt-1" value={style.caption_font} onChange={(e) => set("caption_font", e.target.value as PhotoStyle["caption_font"])}>
                    <option value="hand">Manuscrita</option>
                    <option value="sans">Simples</option>
                    <option value="serif">Com serifa (elegante)</option>
                  </select>
                </label>
              </div>
              {style.caption === "title" && (
                <label className="block">
                  <span className="text-[12.5px]">Título da página</span>
                  <input
                    className="input mt-1"
                    maxLength={80}
                    value={style.title_text ?? ""}
                    placeholder="Ex.: Férias 2026"
                    onChange={(e) => set("title_text", e.target.value)}
                  />
                </label>
              )}
              {!!style.cells?.length && (
                <div className="grid grid-cols-2 gap-2">
                  <label className="block">
                    <span className="text-[12.5px]">Enfeites</span>
                    <select
                      className="input mt-1"
                      value={style.ornament ?? "none"}
                      onChange={(e) => {
                        const ornament = e.target.value as PhotoOrnament;
                        const keep = style.ornament === ornament && style.ornament_colors?.length;
                        setStyle({ ...style, ornament, ornament_colors: keep ? style.ornament_colors : ORNAMENTS[ornament].colors });
                      }}
                    >
                      {Object.entries(ORNAMENTS).map(([k, v]) => (
                        <option key={k} value={k}>
                          {v.label}
                        </option>
                      ))}
                    </select>
                  </label>
                  {style.ornament && style.ornament !== "none" && (
                    <Slider
                      label="Quantidade"
                      value={style.ornament_density ?? 1}
                      min={0.2}
                      max={3}
                      step={0.1}
                      unit="×"
                      onChange={(v) => set("ornament_density", v)}
                    />
                  )}
                </div>
              )}
              {!!style.cells?.length && style.ornament && style.ornament !== "none" && !!style.ornament_colors?.length && (
                <div className="flex flex-wrap items-center gap-1.5 text-[12.5px]">
                  Cores dos enfeites
                  {style.ornament_colors.map((c, i) => (
                    <input
                      key={i}
                      className="h-6 w-8 cursor-pointer rounded border border-zinc-300"
                      type="color"
                      value={c}
                      onChange={(e) => set("ornament_colors", style.ornament_colors!.map((old, j) => (j === i ? e.target.value : old)))}
                    />
                  ))}
                </div>
              )}
              {!!style.cells?.length && (
                <div className="grid grid-cols-2 gap-2">
                  <label className="block">
                    <span className="text-[12.5px]">Estampa do fundo</span>
                    <select className="input mt-1" value={style.pattern ?? "none"} onChange={(e) => set("pattern", e.target.value as PhotoStyle["pattern"])}>
                      <option value="none">Lisa</option>
                      <option value="dots">Bolinhas</option>
                      <option value="grid">Quadriculado</option>
                      <option value="stripes">Listras</option>
                    </select>
                  </label>
                  {style.pattern && style.pattern !== "none" && (
                    <label className="block">
                      <span className="text-[12.5px]">Cor da estampa</span>
                      <input
                        className="input mt-1 h-8 p-1"
                        type="color"
                        value={style.pattern_color ?? "#e4e4e7"}
                        onChange={(e) => set("pattern_color", e.target.value)}
                      />
                    </label>
                  )}
                </div>
              )}
              {!!style.cells?.length && (
                <div className="flex flex-wrap gap-x-4 gap-y-1.5 text-[12.5px]">
                  <label className="flex items-center gap-1.5">
                    <input type="checkbox" checked={!!style.cell_corners} onChange={(e) => set("cell_corners", e.target.checked)} /> Cantoneiras
                  </label>
                  <label className="flex items-center gap-1.5">
                    <input type="checkbox" checked={!!style.cell_tape} onChange={(e) => set("cell_tape", e.target.checked)} /> Fita adesiva
                  </label>
                  <label className="flex items-center gap-1.5">
                    <input type="checkbox" checked={!!style.cell_shadow} onChange={(e) => set("cell_shadow", e.target.checked)} /> Sombra
                  </label>
                  {!!style.cell_border_bottom_mm && (
                    <label className="flex items-center gap-1.5">
                      <input type="checkbox" checked={!!style.cell_captions} onChange={(e) => set("cell_captions", e.target.checked)} /> Legenda em cada
                      foto
                    </label>
                  )}
                  {style.cell_corners && (
                    <label className="flex items-center gap-1.5">
                      Cor
                      <input
                        className="h-6 w-8 cursor-pointer rounded border border-zinc-300"
                        type="color"
                        value={style.cell_corner_color ?? "#27272a"}
                        onChange={(e) => set("cell_corner_color", e.target.value)}
                      />
                    </label>
                  )}
                </div>
              )}
              <div className="grid grid-cols-2 gap-2">
                <label className="block">
                  <span className="text-[12.5px]">{style.cells?.length ? "Cor do fundo" : "Cor da moldura"}</span>
                  <input className="input mt-1 h-8 p-1" type="color" value={style.frame_color} onChange={(e) => set("frame_color", e.target.value)} />
                </label>
                <label className="block">
                  <span className="text-[12.5px]">Corte</span>
                  <select className="input mt-1" value={style.cut} onChange={(e) => set("cut", e.target.value as PhotoStyle["cut"])}>
                    <option value="marks">Marcas de corte</option>
                    <option value="lines">Linha tracejada</option>
                    <option value="none">Sem marcas</option>
                  </select>
                </label>
              </div>
              {(!!style.outline_mm || !!style.inner_line_mm || !!style.cell_border_mm) && (
                <div className="grid grid-cols-2 gap-2">
                  {!!style.outline_mm && (
                    <label className="block">
                      <span className="text-[12.5px]">Cor do contorno</span>
                      <input
                        className="input mt-1 h-8 p-1"
                        type="color"
                        value={style.outline_color ?? "#18181b"}
                        onChange={(e) => set("outline_color", e.target.value)}
                      />
                    </label>
                  )}
                  {!!style.inner_line_mm && (
                    <label className="block">
                      <span className="text-[12.5px]">Cor do filete</span>
                      <input
                        className="input mt-1 h-8 p-1"
                        type="color"
                        value={style.inner_line_color ?? "#a16207"}
                        onChange={(e) => set("inner_line_color", e.target.value)}
                      />
                    </label>
                  )}
                  {!!style.cell_border_mm && (
                    <label className="block">
                      <span className="text-[12.5px]">Borda das fotos</span>
                      <input
                        className="input mt-1 h-8 p-1"
                        type="color"
                        value={style.cell_border_color ?? "#ffffff"}
                        onChange={(e) => set("cell_border_color", e.target.value)}
                      />
                    </label>
                  )}
                </div>
              )}
              <Slider label="Espaçamento" value={style.gap_mm} min={0} max={10} step={0.5} unit="mm" onChange={(v) => set("gap_mm", v)} />
              <Slider label="Margem" value={style.margin_mm} min={0} max={20} step={0.5} unit="mm" onChange={(v) => set("margin_mm", v)} />
              {catalog.styles.find((s) => s.id === style.id) && (
                <button className="text-[11.5px] text-accent-600 hover:underline" onClick={() => setStyle(catalog.styles.find((s) => s.id === style.id)!)}>
                  Voltar ao estilo original
                </button>
              )}
            </section>
          )}
        </div>
        <div className="space-y-2 border-t border-zinc-200 p-4 dark:border-zinc-800">
          {layout?.warnings.map((w) => (
            <p key={w} className="flex items-start gap-1.5 text-[12px] text-amber-600">
              <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" /> {w}
            </p>
          ))}
          <div className="flex gap-2">
            <button className="btn flex-1" disabled={!pieces.length || !layout?.per_page || !!busy} onClick={printPdf}>
              {busy === "print" ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Printer className="h-3.5 w-3.5" />} Imprimir
            </button>
            <button className="btn btn-primary flex-1" disabled={!pieces.length || !layout?.per_page || !!busy} onClick={downloadPdf}>
              {busy === "pdf" ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Download className="h-3.5 w-3.5" />} Baixar PDF
            </button>
          </div>
          <p className="text-[11px] text-zinc-500">O PDF sai em 300 dpi. Na impressora, use tamanho real / 100%, não &quot;ajustar à página&quot;.</p>
        </div>
      </aside>

      <section className="relative flex-1 overflow-auto bg-zinc-100 dark:bg-zinc-950">
        {drag && (
          <div className="pointer-events-none absolute inset-4 z-10 flex items-center justify-center rounded-2xl border-2 border-dashed border-accent-500 bg-accent-50/70 text-[15px] font-medium text-accent-700 dark:bg-accent-500/10">
            Solte a pasta ou as fotos aqui
          </div>
        )}
        <div className="sticky top-0 z-[5] flex items-center justify-end gap-2 bg-zinc-100/90 px-6 py-3 text-[12px] text-zinc-500 backdrop-blur dark:bg-zinc-950/90">
          {layout && pages.length > 0 && (
            <span className="mr-auto">
              {layout.per_page} por folha{layout.rotated ? " (girado para caber mais)" : ""} · {pages.length} folha(s)
            </span>
          )}
          <button className="btn btn-icon" onClick={() => setZoom((z) => Math.max(0.3, z - 0.1))}>
            <Minus className="h-3.5 w-3.5" />
          </button>
          <span className="w-10 text-center tabular-nums">{Math.round(zoom * 100)}%</span>
          <button className="btn btn-icon" onClick={() => setZoom((z) => Math.min(1.2, z + 0.1))}>
            <Plus className="h-3.5 w-3.5" />
          </button>
        </div>
        {!sessionId && !upload && (
          <div className="flex flex-col items-center justify-center gap-3 py-32 text-center">
            <FolderOpen className="h-10 w-10 text-zinc-300" />
            <div className="text-[15px] font-medium">Abra uma pasta de fotos para começar</div>
            <p className="max-w-md text-[13px] text-zinc-500">
              Funciona com fotos de cartas Pokémon ou qualquer foto. Escolha um estilo e veja a folha A4 exatamente como vai sair.
            </p>
          </div>
        )}
        {sessionId && previewStyle && layout && (
          <div className="flex flex-col items-center gap-6 px-6 pb-10 pt-2">
            {pages.map((page, pi) => (
              <div key={pi} className="sheet-zoom" style={{ ["--sheet-zoom" as string]: zoom }}>
                <PhotoSheet page={page} layout={layout} style={previewStyle} sessionId={sessionId} />
              </div>
            ))}
          </div>
        )}
      </section>

      {editing && editingItem && sessionId && previewStyle && (
        <PhotoEditor
          sessionId={sessionId}
          style={previewStyle}
          item={editingItem}
          name={byId[editing]?.name ?? ""}
          perPage={(layout?.per_page ?? 1) * previewStyle.photos_per_piece}
          onChange={(p) => patch(editing, p)}
          onClose={() => setEditing(null)}
        />
      )}
    </div>
  );
}

function Thumb({
  id,
  sessionId,
  item,
  name,
  onToggle,
  onEdit,
}: {
  id: string;
  sessionId: string;
  item: PhotoItem & { included: boolean };
  name: string;
  onToggle: () => void;
  onEdit: () => void;
}) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({ id });
  return (
    <div
      ref={setNodeRef}
      style={{ transform: CSS.Transform.toString(transform), transition }}
      className={clsx("group relative aspect-square overflow-hidden rounded-md", isDragging && "z-10 shadow-pop", !item.included && "opacity-35")}
      title={name}
      {...attributes}
      {...listeners}
      onClick={onToggle}
    >
      <PieceImage
        sessionId={sessionId}
        style={THUMB as PhotoStyle}
        items={[{ ...item, zoom: 1, offset_x: 0, offset_y: 0 }]}
        dpi={40}
        className="object-cover"
      />
      {item.copies > 1 && <span className="absolute left-0.5 top-0.5 rounded bg-zinc-900/80 px-1 text-[9.5px] font-semibold text-white">×{item.copies}</span>}
      <button
        className="absolute bottom-0.5 right-0.5 rounded bg-white/90 p-0.5 opacity-0 shadow group-hover:opacity-100 dark:bg-zinc-900/90"
        title="Ajustar"
        onPointerDown={(e) => e.stopPropagation()}
        onClick={(e) => {
          e.stopPropagation();
          onEdit();
        }}
      >
        <Pencil className="h-3 w-3" />
      </button>
    </div>
  );
}

function StyleCard({
  s,
  active,
  sessionId,
  samples,
  onPick,
}: {
  s: PhotoStyle;
  active: boolean;
  sessionId: string | null;
  samples: PhotoItem[];
  onPick: () => void;
}) {
  const ratio = s.width_mm / s.height_mm;
  // montagens mostram as primeiras fotos da lista, cada uma na sua posição
  const items = samples.length ? Array.from({ length: s.photos_per_piece }, (_, i) => samples[i % samples.length]) : [];
  return (
    <button
      onClick={onPick}
      className={clsx(
        "rounded-lg border p-1.5 text-left transition",
        active ? "border-accent-500 ring-2 ring-accent-500/40" : "border-zinc-200 hover:border-zinc-300 dark:border-zinc-700",
      )}
    >
      <div className="flex h-16 items-center justify-center rounded bg-zinc-100 dark:bg-zinc-800">
        {sessionId && items.length ? (
          <div style={{ height: ratio >= 1 ? `${56 / ratio}px` : "56px", width: ratio >= 1 ? "56px" : `${56 * ratio}px` }} className="shadow-sm">
            <PieceImage sessionId={sessionId} style={s} items={items} dpi={s.width_mm > 120 ? 12 : 20} />
          </div>
        ) : (
          <div
            className="border border-zinc-300 bg-white dark:border-zinc-600"
            style={{
              height: ratio >= 1 ? `${48 / ratio}px` : "48px",
              width: ratio >= 1 ? "48px" : `${48 * ratio}px`,
              borderRadius: s.shape === "circle" ? "50%" : s.shape === "rounded" ? "4px" : 0,
              clipPath: s.shape === "heart" || s.shape === "hexagon" || s.shape === "star" ? CLIP[s.shape] : undefined,
              borderBottomWidth: s.frame_bottom > 8 ? 8 : 1,
            }}
          />
        )}
      </div>
      <div className="mt-1 line-clamp-2 text-[11px] font-medium leading-tight">{s.name}</div>
      <div className="text-[10px] text-zinc-500">{s.per_page} por folha</div>
    </button>
  );
}

function PhotoSheet({ page, layout, style, sessionId }: { page: PhotoItem[][]; layout: PhotoLayout; style: PhotoStyle; sessionId: string }) {
  const { width: pw, height: ph } = layout.piece;
  const big = style.width_mm > 120 || style.height_mm > 160; // montagens de folha inteira pedem mais resolução na prévia
  return (
    <div className="sheet shadow-pop">
      {page.map((items, i) => {
        const slot = layout.slots[i];
        return (
          <div key={i} className="absolute" style={{ left: `${slot.x}mm`, top: `${slot.y}mm`, width: `${pw}mm`, height: `${ph}mm` }}>
            <div
              className="absolute left-1/2 top-1/2"
              style={{
                width: `${style.width_mm}mm`,
                height: `${style.height_mm}mm`,
                transform: `translate(-50%, -50%)${layout.rotated ? " rotate(-90deg)" : ""}`,
              }}
            >
              <PieceImage sessionId={sessionId} style={style} items={items} dpi={big ? 75 : 40} />
              {style.cut === "lines" && <CutLine style={style} outline={layout.outline} />}
            </div>
          </div>
        );
      })}
      {layout.marks.length > 0 && (
        <svg className="pointer-events-none absolute inset-0" width="210mm" height="297mm" viewBox="0 0 210 297">
          {layout.marks.map((m, i) => (
            <line key={i} x1={m.x1} y1={m.y1} x2={m.x2} y2={m.y2} stroke="#000" strokeWidth={0.106} />
          ))}
        </svg>
      )}
    </div>
  );
}

/** Linha tracejada de corte com a forma da peça (a mesma do PDF). */
function CutLine({ style, outline }: { style: PhotoStyle; outline: [number, number][] }) {
  const w = style.width_mm;
  const h = style.height_mm;
  const common = { fill: "none", stroke: "#a1a1aa", strokeWidth: 0.09, strokeDasharray: "0.7 0.7" };
  return (
    <svg className="pointer-events-none absolute inset-0 h-full w-full overflow-visible" viewBox={`0 0 ${w} ${h}`} preserveAspectRatio="none">
      {outline.length ? (
        <polygon points={outline.map(([x, y]) => `${x * w},${y * h}`).join(" ")} {...common} />
      ) : style.shape === "circle" ? (
        <ellipse cx={w / 2} cy={h / 2} rx={w / 2} ry={h / 2} {...common} />
      ) : (
        <rect x={0} y={0} width={w} height={h} rx={style.shape === "rounded" ? style.corner_mm : 0} {...common} />
      )}
    </svg>
  );
}

function Slider({
  label,
  value,
  min,
  max,
  step,
  unit,
  onChange,
}: {
  label: string;
  value: number;
  min: number;
  max: number;
  step: number;
  unit: string;
  onChange: (v: number) => void;
}) {
  return (
    <label className="block">
      <div className="flex justify-between text-[12.5px]">
        <span>{label}</span>
        <span className="tabular-nums text-zinc-500">
          {value} {unit}
        </span>
      </div>
      <input
        type="range"
        min={min}
        max={max}
        step={step}
        value={value}
        onChange={(e) => onChange(Number(e.target.value))}
        className="mt-1 w-full accent-accent-600"
      />
    </label>
  );
}
