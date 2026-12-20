"use client";

import { readSSE, type SSEEvent } from "./sse";
import { supabase } from "./supabase";

export const API_URL = (process.env.NEXT_PUBLIC_API_URL ?? "").replace(/\/$/, "");

export class ApiError extends Error {
  constructor(message: string, public status: number) {
    super(message);
  }
}

async function token(): Promise<string> {
  const { data } = await supabase().auth.getSession();
  const t = data.session?.access_token;
  if (!t) throw new ApiError("Please sign in again.", 401);
  return t;
}

function friendly(status: number, detail?: string): string {
  if (typeof detail === "string" && status < 500) return detail;
  if (status === 401) return "Your session has expired. Please sign in again.";
  if (status === 429) return "You've reached an hourly limit. Please try again later.";
  if (status >= 500) return "The research service is having trouble. Please try again in a moment.";
  return "That didn't work. Please try again.";
}

async function request(path: string, init: RequestInit = {}): Promise<Response> {
  if (!API_URL) throw new ApiError("The research service isn't configured (NEXT_PUBLIC_API_URL).", 503);
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, {
      ...init,
      signal: AbortSignal.any([AbortSignal.timeout(init.headers && new Headers(init.headers).has("Accept") ? 300000 : 45000), ...(init.signal ? [init.signal] : [])]),
      headers: { Authorization: `Bearer ${await token()}`, "Content-Type": "application/json", ...(init.headers ?? {}) },
    });
  } catch (e) {
    if (e instanceof ApiError) throw e;
    if (e instanceof DOMException && e.name === "AbortError") throw e;
    throw new ApiError("Can't reach the research service. Check your connection and try again.", 0);
  }
  if (!res.ok) {
    let detail: string | undefined;
    try {
      detail = (await res.json()).detail;
    } catch {
      /* not JSON */
    }
    throw new ApiError(friendly(res.status, typeof detail === "string" ? detail : undefined), res.status);
  }
  return res;
}

export async function apiGet<T>(path: string, signal?: AbortSignal): Promise<T> {
  return (await request(path, { signal })).json();
}

export async function apiPost<T>(path: string, body: unknown): Promise<T> {
  return (await request(path, { method: "POST", body: JSON.stringify(body) })).json();
}

export async function apiText(path: string, body: unknown): Promise<string> {
  return (await request(path, { method: "POST", body: JSON.stringify(body) })).text();
}

export async function apiDelete(path: string): Promise<void> {
  await request(path, { method: "DELETE" });
}

/**
 * POST a long-running job and stream its events. Resolves with the `result` (or `done`) payload; an `error`
 * event rejects with an ApiError carrying the server's message.
 */
export async function apiStream<T = unknown>(
  path: string,
  body: unknown,
  onEvent: (e: SSEEvent) => void = () => {},
  signal?: AbortSignal,
): Promise<T> {
  const res = await request(path, { method: "POST", body: JSON.stringify(body), signal, headers: { Accept: "text/event-stream" } });
  if (!res.body) throw new ApiError("The research service returned an empty response.", 502);
  let result: T | undefined;
  for await (const e of readSSE(res.body)) {
    if (e.event === "error") {
      const d = e.data as { message?: string; status?: number };
      throw new ApiError(d?.message || "Something went wrong.", d?.status ?? 500);
    }
    if (e.event === "result") result = e.data as T;
    onEvent(e);
  }
  return result as T;
}
