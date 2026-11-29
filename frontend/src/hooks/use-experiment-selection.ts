"use client";
import { useCallback, useEffect, useMemo, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { api } from "@/services/api";
import type { Experiment } from "@/types/api";
import { useApi } from "./use-api";

const KEY = "insole.selectedExperiment";

/** Shared experiment selection for analysis pages: URL ?exp= first, then last used, then first analysed experiment. */
export function useExperimentSelection(filter: (e: Experiment) => boolean = () => true) {
  const { data: experiments, loading, error, reload } = useApi(() => api.experiments.list(), []);
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const [selected, setSelected] = useState<string | null>(null);
  const list = useMemo(() => (experiments || []).filter(filter), [experiments, filter]);

  useEffect(() => {
    if (!list.length) return;
    const fromUrl = params.get("exp");
    let stored: string | null = null;
    try { stored = localStorage.getItem(KEY); } catch { /* storage unavailable */ }
    const pick = [fromUrl, selected, stored].find((id) => id && list.some((e) => e.id === id))
      || list.find((e) => e.latest?.feature_set_id)?.id || list[0].id;
    if (pick !== selected) setSelected(pick);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [list, params]);

  const select = useCallback((id: string) => {
    setSelected(id);
    try { localStorage.setItem(KEY, id); } catch { /* ignore */ }
    const sp = new URLSearchParams(params.toString());
    sp.set("exp", id);
    router.replace(`${pathname}?${sp.toString()}`, { scroll: false });
  }, [params, pathname, router]);

  const experiment = list.find((e) => e.id === selected) || null;
  const dataset = experiment ? ([...experiment.datasets].reverse().find((d) => d.status === "ready") || experiment.datasets.at(-1) || null) : null;
  return { experiments: list, experiment, dataset, select, loading, error, reload };
}
