"use client";

import { useCallback, useEffect, useRef, useState } from "react";

export type AsyncState<T> = {
  data: T | undefined;
  error: Error | null;
  loading: boolean;
  reload: () => Promise<void>;
  setData: (fn: (prev: T | undefined) => T | undefined) => void;
};

type Slot<T> = { key: string | null; data: T | undefined; error: Error | null; pending: boolean };

/**
 * Load data for a key and reload on demand. Results are tagged with the key they belong to, so data for an old
 * key is never shown for a new one and late responses are ignored.
 */
export function useAsync<T>(key: string | null, load: () => Promise<T>): AsyncState<T> {
  const [slot, setSlot] = useState<Slot<T>>({ key: null, data: undefined, error: null, pending: false });
  const loadRef = useRef(load);
  const version = useRef(0);
  useEffect(() => {
    loadRef.current = load;
  });

  const fetchFor = useCallback(async (k: string) => {
    const v = ++version.current;
    try {
      const data = await loadRef.current();
      if (v === version.current) setSlot({ key: k, data, error: null, pending: false });
    } catch (e) {
      if (v === version.current) {
        setSlot((s) => ({ key: k, data: s.key === k ? s.data : undefined, error: e instanceof Error ? e : new Error(String(e)), pending: false }));
      }
    }
  }, []);

  useEffect(() => {
    if (key) void fetchFor(key);
  }, [key, fetchFor]);

  const reload = useCallback(async () => {
    if (!key) return;
    setSlot((s) => ({ ...s, pending: true }));
    await fetchFor(key);
  }, [key, fetchFor]);

  const setData = useCallback(
    (fn: (prev: T | undefined) => T | undefined) => setSlot((s) => ({ ...s, data: fn(s.key === key ? s.data : undefined) })),
    [key],
  );

  const current = slot.key === key;
  return {
    data: current ? slot.data : undefined,
    error: current ? slot.error : null,
    loading: Boolean(key) && (!current || slot.pending),
    reload,
    setData,
  };
}

/** Poll while a condition holds (e.g. papers still processing). */
export function useInterval(fn: () => void, ms: number | null) {
  const ref = useRef(fn);
  useEffect(() => {
    ref.current = fn;
  });
  useEffect(() => {
    if (ms === null) return;
    const id = setInterval(() => ref.current(), ms);
    return () => clearInterval(id);
  }, [ms]);
}
