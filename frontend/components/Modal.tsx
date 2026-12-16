"use client";

import clsx from "clsx";

/** Janela modal simples (fecha ao clicar fora). */
export function Modal({ children, onClose, wide }: { children: React.ReactNode; onClose: () => void; wide?: boolean }) {
  return (
    <div className="fixed inset-0 z-[80] flex items-center justify-center bg-zinc-950/40 p-6 backdrop-blur-sm animate-fade-in" onMouseDown={onClose}>
      <div className={clsx("panel w-full p-5 shadow-pop animate-pop-in", wide ? "max-w-2xl" : "max-w-md")} onMouseDown={(e) => e.stopPropagation()}>
        {children}
      </div>
    </div>
  );
}
