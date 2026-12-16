"use client";

import { Image as ImageIcon, Layers } from "lucide-react";
import Link from "next/link";

/** Alterna entre o estúdio de cartas e o de fotos. */
export function StudioTabs({ active }: { active: "cards" | "photos" }) {
  return (
    <div className="seg">
      <Link href="/print" data-active={active === "cards"} className="inline-flex items-center gap-1.5">
        <Layers className="h-3.5 w-3.5" /> Cartas
      </Link>
      <Link href="/print/photos" data-active={active === "photos"} className="inline-flex items-center gap-1.5">
        <ImageIcon className="h-3.5 w-3.5" /> Fotos
      </Link>
    </div>
  );
}
