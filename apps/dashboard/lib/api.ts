"use client";

import { useEffect, useState } from "react";

export const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL ?? "";

export async function apiBlob(path: string, body?: unknown): Promise<Blob> {
  const response = await fetch(`${API_BASE}${path}`, body === undefined ? undefined : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  if (!response.ok) {
    const payload = await response.json().catch(() => null);
    throw new Error(payload?.detail ?? `Download failed (${response.status})`);
  }
  return response.blob();
}

export async function apiRequest<T>(
  path: string,
  options: { method?: string; body?: unknown } = {},
): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    method: options.method ?? "GET",
    headers: options.body === undefined ? undefined : { "Content-Type": "application/json" },
    body: options.body === undefined ? undefined : JSON.stringify(options.body),
  });
  if (!response.ok) {
    const payload = (await response.json().catch(() => null)) as { detail?: string } | null;
    throw new Error(payload?.detail ?? `Request failed (${response.status})`);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

export type ApiState<T> = {
  data: T | null;
  error: string | null;
  loading: boolean;
};

export function useApi<T>(path: string): ApiState<T> {
  const [state, setState] = useState<ApiState<T> & { path: string }>({
    data: null,
    error: null,
    loading: true,
    path,
  });

  useEffect(() => {
    const controller = new AbortController();
    fetch(`${API_BASE}${path}`, { signal: controller.signal })
      .then(async (response) => {
        if (!response.ok) {
          const payload = (await response.json().catch(() => null)) as { detail?: string } | null;
          throw new Error(payload?.detail ?? `Request failed (${response.status})`);
        }
        return response.json() as Promise<T>;
      })
      .then((data) => setState({ data, error: null, loading: false, path }))
      .catch((error: unknown) => {
        if (error instanceof DOMException && error.name === "AbortError") return;
        setState({
          data: null,
          error: error instanceof Error ? error.message : "The dashboard could not load.",
          loading: false,
          path,
        });
      });
    return () => controller.abort();
  }, [path]);

  if (state.path !== path) return { data: null, error: null, loading: true };
  return state;
}
