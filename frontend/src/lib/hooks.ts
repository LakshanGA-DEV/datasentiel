"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import type * as A from "./api";
import { api, query } from "./api";

export const useMe = () => useQuery({ queryKey: ["me"], queryFn: () => api<A.Me>("/me"), staleTime: 60_000 });

export function useCanEdit(): boolean {
  const role = useMe().data?.effective_role;
  return role === "owner" || role === "editor";
}

export const useDatasets = (params: Record<string, string | number | undefined> = {}) =>
  useQuery({
    queryKey: ["datasets", params],
    queryFn: () => api<A.Page<A.Dataset>>(`/datasets${query({ limit: 100, ...params })}`),
    placeholderData: keepPreviousData,
  });

export const useDataset = (id: string | null | undefined) =>
  useQuery({ queryKey: ["dataset", id], queryFn: () => api<A.Dataset>(`/datasets/${id}`), enabled: !!id });

export const useVersions = (datasetId: string | null | undefined) =>
  useQuery({
    queryKey: ["versions", datasetId],
    queryFn: () => api<A.Page<A.VersionSummary>>(`/datasets/${datasetId}/versions${query({ limit: 200 })}`),
    enabled: !!datasetId,
  });

export const useVersion = (id: string | null | undefined) =>
  useQuery({ queryKey: ["version", id], queryFn: () => api<A.Version>(`/dataset-versions/${id}`), enabled: !!id });

/** Waits for the automatic profile run after an upload. */
export const useProfile = (versionId: string | null | undefined) =>
  useQuery({
    queryKey: ["profile", versionId],
    queryFn: async () => (await api<{ profile: A.Profile }>(`/dataset-versions/${versionId}/profile`)).profile,
    enabled: !!versionId,
    retry: (count, error) => (error as A.ApiError).code === "not_ready" && count < 60,
    retryDelay: (attempt) => Math.min(700 * 1.3 ** attempt, 5000),
    staleTime: Infinity,
  });

export const useContracts = (archived = false) => useQuery({ queryKey: ["contracts", archived], queryFn: () => api<A.Page<A.Contract>>(`/contracts?limit=200${archived ? "&archived=true" : ""}`) });
export const usePolicies = (archived = false) => useQuery({ queryKey: ["policies", archived], queryFn: () => api<A.Page<A.Policy>>(`/policies?limit=200${archived ? "&archived=true" : ""}`) });

const active = (status: string | undefined) => status === "queued" || status === "running";

/** Finished results never change. Everything else may look different after a run or a write. */
const changeable = { predicate: (q: { queryKey: readonly unknown[] }) => q.queryKey[0] !== "analysis" && q.queryKey[0] !== "profile" };

/** Refreshes lists, counts and notifications at the moment a run ends. */
function useRefreshWhenDone(running: boolean) {
  const client = useQueryClient();
  const before = useRef(running);
  useEffect(() => {
    if (before.current && !running) void client.invalidateQueries(changeable);
    before.current = running;
  }, [running, client]);
}

export const useAnalyses = (params: { dataset_id?: string; decision?: string; kind?: A.AnalysisKind[]; limit?: number; offset?: number } = {}) =>
  useQuery({
    queryKey: ["analyses", params],
    queryFn: () => {
      const { kind, ...rest } = params;
      const kinds = (kind ?? []).map((k) => `kind=${k}`).join("&");
      const base = query({ limit: 50, ...rest });
      return api<A.Page<A.AnalysisSummary>>(`/analyses${base}${kinds ? `&${kinds}` : ""}`);
    },
    placeholderData: keepPreviousData,
    refetchInterval: (q) => (q.state.data?.items.some((a) => active(a.status)) ? 1500 : false),
  });

/** One analysis. Polls the light status route while it runs, then loads the result. */
export function useAnalysis(id: string | null | undefined) {
  const status = useQuery({
    queryKey: ["analysis-status", id],
    queryFn: () => api<A.AnalysisSummary>(`/analyses/${id}/status`),
    enabled: !!id,
    refetchInterval: (q) => (active(q.state.data?.status) ? 900 : false),
  });
  useRefreshWhenDone(active(status.data?.status));
  const done = status.data?.status === "completed";
  const full = useQuery({
    queryKey: ["analysis", id],
    queryFn: () => api<A.Analysis>(`/analyses/${id}`),
    enabled: !!id && done,
    staleTime: Infinity, // Completed analyses never change.
  });
  return {
    summary: status.data,
    analysis: full.data,
    error: status.error ?? full.error,
    isLoading: status.isLoading || (done && full.isLoading),
    isRunning: active(status.data?.status),
    refetch: () => void status.refetch(),
  };
}

export function useOverview(days: number) {
  const overview = useQuery({
    queryKey: ["overview", days],
    queryFn: () => api<A.Overview>(`/overview?days=${days}`),
    placeholderData: keepPreviousData,
    refetchInterval: (q) => {
      const queue = q.state.data?.queue;
      return queue && queue.queued + queue.running > 0 ? 2000 : 30_000;
    },
  });
  const queue = overview.data?.queue;
  useRefreshWhenDone(!!queue && queue.queued + queue.running > 0);
  return overview;
}

/** A write that refreshes everything on screen when it succeeds. */
export function useAction<Input, Output>(run: (input: Input) => Promise<Output>, onSuccess?: (output: Output, input: Input) => void) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: run,
    onSuccess: (output, input) => {
      void client.invalidateQueries(changeable);
      onSuccess?.(output, input);
    },
  });
}

export function useStartAnalysis(onStarted?: (analysis: A.AnalysisSummary) => void) {
  return useAction((body: Partial<A.AnalysisRequest>) => api<A.AnalysisSummary>("/analyses", { method: "POST", body }), onStarted);
}

/** Page state kept in the address bar, so that views can be shared and reloaded. */
export function useUrlState() {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const set = useCallback(
    (changes: Record<string, string | null | undefined>) => {
      const next = new URLSearchParams(params.toString());
      for (const [key, value] of Object.entries(changes)) {
        if (value) next.set(key, value);
        else next.delete(key);
      }
      const text = next.toString();
      router.replace(text ? `${pathname}?${text}` : pathname, { scroll: false });
    },
    [router, pathname, params],
  );
  return [params, set] as const;
}

export function useDebounced<T>(value: T, ms = 250): T {
  const [settled, setSettled] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setSettled(value), ms);
    return () => clearTimeout(timer);
  }, [value, ms]);
  return settled;
}

const REDUCED = "(prefers-reduced-motion: reduce)";
export const useReducedMotion = () =>
  useSyncExternalStore(
    (notify) => {
      const media = window.matchMedia(REDUCED);
      media.addEventListener("change", notify);
      return () => media.removeEventListener("change", notify);
    },
    () => window.matchMedia(REDUCED).matches,
    () => true,
  );
