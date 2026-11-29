"use client";
import { useCallback, useEffect, useRef, useState } from "react";

export function useApi<T>(fn: (() => Promise<T>) | null, deps: unknown[] = []) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState<boolean>(!!fn);
  const counter = useRef(0);
  const load = useCallback(async () => {
    if (!fn) { setLoading(false); return; }
    const id = ++counter.current;
    setLoading(true);
    setError(null);
    try {
      const d = await fn();
      if (id === counter.current) setData(d);
    } catch (e) {
      if (id === counter.current) { setError((e as Error).message); setData(null); }
    } finally {
      if (id === counter.current) setLoading(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  useEffect(() => { load(); }, [load]);
  return { data, error, loading, reload: load, setData };
}
