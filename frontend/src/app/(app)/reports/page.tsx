"use client";

import { FileText, Plus } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { AnalysesTable, AnalysisDialog } from "@/components/features/analysis";
import { EmptyState, FilterBar, GlassPanel, Loaded, PageHeader, Pager } from "@/components/ui";
import type { AnalysisKind } from "@/lib/api";
import { useAnalyses, useCanEdit, useDatasets, useUrlState } from "@/lib/hooks";

const LIMIT = 25;

export default function ReportsPage() {
  const router = useRouter();
  const canEdit = useCanEdit();
  const [params, setParams] = useUrlState();
  const [open, setOpen] = useState(false);
  const [offset, setOffset] = useState(0);
  const datasets = useDatasets();
  const [dataset, decision, kind] = ["dataset", "decision", "kind"].map((k) => params.get(k) ?? "") as [string, string, string];
  const analyses = useAnalyses({ dataset_id: dataset || undefined, decision: decision || undefined, kind: kind ? [kind as AnalysisKind] : undefined, limit: LIMIT, offset });
  const set = (changes: Record<string, string | null>) => { setOffset(0); setParams(changes); };
  return (
    <>
      <PageHeader title="Quality reports" description="Every analysis with its decision, evidence and exact configuration. Finished reports never change."
        actions={canEdit && <button className="btn btn-primary" onClick={() => setOpen(true)}>New analysis <Plus size={17} /></button>} />
      <AnalysisDialog open={open} onOpenChange={setOpen} onStarted={(a) => router.push(`/reports/${a.id}`)} />
      <GlassPanel>
        <FilterBar>
          <select className="field !w-auto" aria-label="Dataset" value={dataset} onChange={(e) => set({ dataset: e.target.value })}><option value="">All datasets</option>{datasets.data?.items.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}</select>
          <select className="field !w-auto" aria-label="Decision" value={decision} onChange={(e) => set({ decision: e.target.value })}><option value="">All decisions</option><option value="PASS">Pass</option><option value="WARNING">Warning</option><option value="BLOCK">Block</option></select>
          <select className="field !w-auto" aria-label="Type" value={kind} onChange={(e) => set({ kind: e.target.value })}><option value="">All types</option><option value="full">Full analysis</option><option value="validation">Contract validation</option><option value="drift">Drift analysis</option><option value="anomalies">Anomaly detection</option></select>
        </FilterBar>
        <Loaded query={analyses} rows={7}>
          {(page) => (
            <>
              <AnalysesTable rows={page.items} empty={dataset || decision || kind
                ? <EmptyState title="No report matches" action={<button className="btn btn-ghost" onClick={() => set({ dataset: null, decision: null, kind: null })}>Clear filters</button>} />
                : <EmptyState icon={FileText} title="No reports yet" action={canEdit && <button className="btn btn-primary" onClick={() => setOpen(true)}>New analysis</button>}>Analyze a dataset to get a decision with its evidence.</EmptyState>} />
              <Pager total={page.total} limit={LIMIT} offset={offset} onChange={setOffset} />
            </>
          )}
        </Loaded>
      </GlassPanel>
    </>
  );
}
