"use client";

import { Image as ImageIcon, Layers, Tags } from "lucide-react";
import Link from "next/link";

/** Alterna entre o estúdio de cartas, o de fotos e as etiquetas da Pokédex. */
export function StudioTabs({ active }: { active: "cards" | "photos" | "labels" }) {
  return (
    <div className="seg">
      <Link href="/print" data-active={active === "cards"} className="inline-flex items-center gap-1.5">
        <Layers className="h-3.5 w-3.5" /> Cartas
      </Link>
      <Link href="/print/photos" data-active={active === "photos"} className="inline-flex items-center gap-1.5">
        <ImageIcon className="h-3.5 w-3.5" /> Fotos
      </Link>
      <Link href="/print/labels" data-active={active === "labels"} className="inline-flex items-center gap-1.5">
        <Tags className="h-3.5 w-3.5" /> Etiquetas
      </Link>
    </div>
  );
}
