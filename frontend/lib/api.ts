import type { Card, Job } from "./types";

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

async function parseError(r: Response): Promise<never> {
  let msg = `${r.status} ${r.statusText}`;
  try {
    const body = await r.json();
    if (body?.detail) msg = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
  } catch {
    /* corpo não-JSON */
  }
  throw new ApiError(r.status, msg);
}

export async function api<T = unknown>(path: string, init?: RequestInit & { json?: unknown }): Promise<T> {
  const { json, ...rest } = init ?? {};
  const r = await fetch(path, {
    ...rest,
    headers: json !== undefined ? { "Content-Type": "application/json", ...(rest.headers ?? {}) } : rest.headers,
    body: json !== undefined ? JSON.stringify(json) : rest.body,
    cache: "no-store",
  });
  if (!r.ok) await parseError(r);
  return (await r.json()) as T;
}

export const fetcher = <T,>(path: string) => api<T>(path);

export const patchCard = (id: number, patch: Partial<Card> & Record<string, unknown>) =>
  api<Card>(`/api/cards/${id}`, { method: "PATCH", json: patch });

export const startJob = (kind: string) => api<Job>(`/api/jobs/${kind}`, { method: "POST" });

export async function downloadBlob(path: string, body: unknown, fallbackName: string): Promise<void> {
  const r = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  if (!r.ok) await parseError(r);
  const blob = await r.blob();
  const cd = r.headers.get("content-disposition") ?? "";
  const name = /filename="([^"]+)"/.exec(cd)?.[1] ?? fallbackName;
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 5000);
}
