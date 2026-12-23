"use client";

import { Play, type LucideIcon } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import type { Analysis, AnalysisKind } from "@/lib/api";
import { ago } from "@/lib/format";
import { useAnalyses, useAnalysis, useCanEdit, useUrlState } from "@/lib/hooks";
import { EmptyState, ErrorState, GlassPanel, LoadingState, PageHeader } from "../ui";
import { AnalysisDialog, RunningPanel } from "./analysis";

/** Shared frame of the drift and anomaly pages: choose a past run or start one. */
export function AnalysisPage({ title, description, kind, kinds, empty, icon, needsReference, children, toolbar }: {
  title: string;
  description: string;
  kind: AnalysisKind;
  kinds: AnalysisKind[];
  empty: ReactNode;
  icon: LucideIcon;
  needsReference?: boolean;
  toolbar?: (select: (id: string) => void) => ReactNode;
  children: (analysis: Analysis) => ReactNode;
}) {
  const [params, setParams] = useUrlState();
  const canEdit = useCanEdit();
  const [open, setOpen] = useState(false);
  const id = params.get("analysis");
  const runs = useAnalyses({ kind: kinds, limit: 100 });
  const usable = runs.data?.items.filter((a) => !needsReference || a.reference) ?? [];
  const newest = usable.find((a) => a.status === "completed")?.id;
  const run = useAnalysis(id);
  useEffect(() => {
    if (!id && newest) setParams({ analysis: newest });
  }, [id, newest, setParams]);
  const select = (next: string) => setParams({ analysis: next, feature: null });
  return (
    <>
      <PageHeader title={title} description={description} actions={
        <>
          {usable.length > 0 && (
            <select aria-label="Analysis shown" className="field !w-auto max-w-[min(400px,80vw)]" value={id ?? ""} onChange={(e) => select(e.target.value)}>
              {id && !usable.some((a) => a.id === id) && <option value={id}>Selected analysis</option>}
              {usable.map((a) => <option key={a.id} value={a.id}>{a.dataset.dataset_name} v{a.dataset.number}{a.reference ? ` against v${a.reference.number}` : ""}, {ago(a.created_at)}</option>)}
            </select>
          )}
          {canEdit && !toolbar && <button className="btn btn-primary" onClick={() => setOpen(true)}><Play size={16} /> New run</button>}
        </>
      } />
      <AnalysisDialog open={open} onOpenChange={setOpen} kind={kind} onStarted={(a) => select(a.id)} />
      {toolbar && <div className="mb-5">{toolbar(select)}</div>}
      {run.error ? <GlassPanel><ErrorState error={run.error} retry={run.refetch} /></GlassPanel>
        : run.analysis ? children(run.analysis)
        : run.summary && run.summary.status !== "completed" ? <RunningPanel analysis={run.summary} />
        : id || runs.isLoading ? <LoadingState rows={8} />
        : <GlassPanel><EmptyState icon={icon} title="No results yet" action={canEdit && !toolbar && <button className="btn btn-primary" onClick={() => setOpen(true)}><Play size={16} /> Start a run</button>}>{empty}</EmptyState></GlassPanel>}
    </>
  );
}
