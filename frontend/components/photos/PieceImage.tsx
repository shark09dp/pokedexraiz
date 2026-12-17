"use client";

import clsx from "clsx";
import { Loader2 } from "lucide-react";
import { useEffect, useState } from "react";
import type { PhotoItem, PhotoStyle } from "@/lib/types";

/** Cache das prévias já desenhadas pelo servidor (a mesma função que gera o PDF). */
const cache = new Map<string, Promise<string>>();

function load(body: unknown): Promise<string> {
  const key = JSON.stringify(body);
  let hit = cache.get(key);
  if (!hit) {
    hit = fetch("/api/photos/piece", { method: "POST", headers: { "Content-Type": "application/json" }, body: key }).then(async (r) => {
      if (!r.ok) throw new Error(`${r.status}`);
      return URL.createObjectURL(await r.blob());
    });
    hit.catch(() => cache.delete(key));
    cache.set(key, hit);
  }
  return hit;
}

export function stripStyle(style: PhotoStyle) {
  // eslint-disable-next-line @typescript-eslint/no-unused-vars
  const { per_page, ...rest } = style;
  return rest;
}

export function PieceImage({
  sessionId,
  style,
  items,
  dpi = 40,
  className,
  draggable = false,
}: {
  sessionId: string;
  style: PhotoStyle;
  items: PhotoItem[];
  dpi?: number;
  className?: string;
  draggable?: boolean;
}) {
  const [url, setUrl] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  const body = { session_id: sessionId, style: stripStyle(style), items: items.map(({ copies: _c, ...it }) => ({ ...it, copies: 1 })), dpi };
  const key = JSON.stringify(body);

  useEffect(() => {
    let alive = true;
    setFailed(false);
    load(JSON.parse(key))
      .then((u) => alive && setUrl(u))
      .catch(() => alive && setFailed(true));
    return () => {
      alive = false;
    };
  }, [key]);

  if (failed) return <div className={clsx("flex items-center justify-center bg-zinc-100 text-[10px] text-zinc-400", className)}>erro</div>;
  if (!url)
    return (
      <div className={clsx("flex items-center justify-center bg-zinc-100 dark:bg-zinc-800", className)}>
        <Loader2 className="h-4 w-4 animate-spin text-zinc-400" />
      </div>
    );
  // eslint-disable-next-line @next/next/no-img-element
  return <img src={url} alt="" draggable={draggable} className={clsx("block h-full w-full", className)} />;
}
