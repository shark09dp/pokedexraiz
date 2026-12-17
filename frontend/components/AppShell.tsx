"use client";

import { SWRConfig } from "swr";
import { fetcher } from "@/lib/api";
import { AuthGate } from "./AuthGate";
import { CommandPalette } from "./CommandPalette";
import { Sidebar } from "./Sidebar";
import { ToastProvider } from "./Toast";

export function AppShell({ children }: { children: React.ReactNode }) {
  return (
    <SWRConfig value={{ fetcher, revalidateOnFocus: false, keepPreviousData: true }}>
      <ToastProvider>
        <AuthGate
          shell={(content) => (
            <>
              <div className="flex h-full print:block print:h-auto">
                <Sidebar />
                <main className="min-w-0 flex-1 overflow-y-auto print:overflow-visible">{content}</main>
              </div>
              <CommandPalette />
            </>
          )}
        >
          {children}
        </AuthGate>
      </ToastProvider>
    </SWRConfig>
  );
}
