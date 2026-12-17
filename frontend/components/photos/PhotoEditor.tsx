"use client";

import { Minus, Plus, RotateCw, Undo2 } from "lucide-react";
import { useRef, useState } from "react";
import { Modal } from "@/components/Modal";
import type { PhotoItem, PhotoStyle } from "@/lib/types";
import { PieceImage } from "./PieceImage";

const clamp = (v: number) => Math.max(-1, Math.min(1, Math.round(v * 100) / 100));

/** Numa montagem, o enquadramento é ajustado na proporção da primeira posição, sem moldura. */
function editStyle(style: PhotoStyle): PhotoStyle {
  const first = style.cells?.[0];
  if (!first) return style;
  const innerW = style.width_mm - style.frame_left - style.frame_right;
  const innerH = style.height_mm - style.frame_top - style.frame_bottom;
  return {
    ...style,
    width_mm: Math.max(10, Math.round(first.w * innerW * 10) / 10),
    height_mm: Math.max(10, Math.round(first.h * innerH * 10) / 10),
    shape: "rect",
    frame_top: 0,
    frame_right: 0,
    frame_bottom: 0,
    frame_left: 0,
    outline_mm: 0,
    inner_line_mm: 0,
    decor: "none",
    caption: "none",
    cell_captions: false,
    cells: [],
    photos_per_piece: 1,
  };
}

/** Ajustes de uma foto: enquadramento (arrastar), zoom, giro, legenda e cópias. */
export function PhotoEditor({
  sessionId,
  style: pieceStyle,
  item,
  name,
  perPage,
  onChange,
  onClose,
}: {
  sessionId: string;
  style: PhotoStyle;
  item: PhotoItem;
  name: string;
  perPage: number;
  onChange: (p: Partial<PhotoItem>) => void;
  onClose: () => void;
}) {
  const box = useRef<HTMLDivElement>(null);
  const start = useRef<{ x: number; y: number; ox: number; oy: number } | null>(null);
  const [shift, setShift] = useState({ x: 0, y: 0 });
  const montage = !!pieceStyle.cells?.length;
  const style = editStyle(pieceStyle);
  const ratio = style.width_mm / style.height_mm;
  const height = ratio >= 1 ? 340 / ratio : 340;
  const width = ratio >= 1 ? 340 : 340 * ratio;
  // na cabine de fotos a prévia mostra a mesma foto em todas as posições da tira
  const items = Array.from({ length: style.photos_per_piece }, () => item);

  const onDown = (e: React.PointerEvent) => {
    e.currentTarget.setPointerCapture(e.pointerId);
    start.current = { x: e.clientX, y: e.clientY, ox: item.offset_x, oy: item.offset_y };
  };
  const onMove = (e: React.PointerEvent) => {
    if (start.current) setShift({ x: e.clientX - start.current.x, y: e.clientY - start.current.y });
  };
  const onUp = () => {
    const s = start.current;
    const rect = box.current?.getBoundingClientRect();
    start.current = null;
    if (!s || !rect) return;
    // arrastar para a direita mostra mais do lado esquerdo da foto
    const dx = shift.x / (rect.width / 2);
    const dy = shift.y / (rect.height / 2 / style.photos_per_piece);
    setShift({ x: 0, y: 0 });
    if (dx || dy) onChange({ offset_x: clamp(s.ox - dx), offset_y: clamp(s.oy - dy) });
  };

  return (
    <Modal onClose={onClose}>
      <h2 className="truncate text-[15px] font-semibold" title={name}>
        Ajustar {name}
      </h2>
      <p className="mt-0.5 text-[12px] text-zinc-500">
        Arraste a foto para escolher o enquadramento.
        {montage && " Na montagem, cada posição recorta a foto na própria proporção; a prévia usa a primeira."}
      </p>
      <div className="mt-3 flex justify-center rounded-lg bg-zinc-100 p-4 dark:bg-zinc-800">
        <div
          ref={box}
          className="relative cursor-grab touch-none select-none overflow-hidden shadow-pop active:cursor-grabbing"
          style={{ width, height, borderRadius: style.shape === "circle" ? "50%" : undefined }}
          onPointerDown={onDown}
          onPointerMove={onMove}
          onPointerUp={onUp}
          onPointerCancel={onUp}
        >
          <div style={{ transform: `translate(${shift.x}px, ${shift.y}px)` }} className="h-full w-full">
            <PieceImage sessionId={sessionId} style={style} items={items} dpi={110} />
          </div>
        </div>
      </div>

      <div className="mt-4 space-y-3">
        <label className="block">
          <div className="flex justify-between text-[12.5px]">
            <span>Zoom</span>
            <span className="tabular-nums text-zinc-500">{item.zoom.toFixed(1)}×</span>
          </div>
          <input
            type="range"
            min={1}
            max={4}
            step={0.1}
            value={item.zoom}
            onChange={(e) => onChange({ zoom: Number(e.target.value) })}
            className="mt-1 w-full accent-accent-600"
          />
        </label>
        <div className="flex flex-wrap items-center gap-2">
          <button className="btn" onClick={() => onChange({ rotate: ((item.rotate + 90) % 360) as PhotoItem["rotate"] })}>
            <RotateCw className="h-3.5 w-3.5" /> Girar
          </button>
          <button className="btn btn-ghost" onClick={() => onChange({ rotate: 0, zoom: 1, offset_x: 0, offset_y: 0 })}>
            <Undo2 className="h-3.5 w-3.5" /> Centralizar
          </button>
          <div className="ml-auto flex items-center gap-1.5 text-[12.5px]">
            Cópias
            <button className="btn btn-icon h-7 w-7" onClick={() => onChange({ copies: Math.max(1, item.copies - 1) })}>
              <Minus className="h-3 w-3" />
            </button>
            <input
              className="input h-7 w-14 text-center"
              type="number"
              min={1}
              max={100}
              value={item.copies}
              onChange={(e) => onChange({ copies: Math.max(1, Math.min(100, Number(e.target.value) || 1)) })}
            />
            <button className="btn btn-icon h-7 w-7" onClick={() => onChange({ copies: Math.min(100, item.copies + 1) })}>
              <Plus className="h-3 w-3" />
            </button>
          </div>
        </div>
        <button className="text-[12px] text-accent-600 hover:underline" onClick={() => onChange({ copies: Math.min(100, perPage) })}>
          Encher uma folha com esta foto ({perPage} cópias)
        </button>
        {(pieceStyle.caption === "text" || pieceStyle.cell_captions) && (
          <label className="block">
            <span className="text-[12.5px]">
              {pieceStyle.cell_captions
                ? "Legenda (aparece embaixo desta foto)"
                : pieceStyle.photos_per_piece > 1
                  ? "Legenda (na montagem, vale a da primeira foto)"
                  : "Legenda"}
            </span>
            <input
              className="input mt-1"
              maxLength={120}
              value={item.caption}
              placeholder="Ex.: Férias 2026"
              onChange={(e) => onChange({ caption: e.target.value })}
            />
          </label>
        )}
      </div>
      <div className="mt-5 flex justify-end">
        <button className="btn btn-primary" onClick={onClose}>
          Pronto
        </button>
      </div>
    </Modal>
  );
}
