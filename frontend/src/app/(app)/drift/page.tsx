"use client";

import { Gauge, GitCompareArrows, SlidersHorizontal } from "lucide-react";
import { useState } from "react";
import { VersionPicker } from "@/components/features/analysis";
import { DriftWorkspace } from "@/components/features/drift";
import { AnalysisPage } from "@/components/features/pick-analysis";
import { SettingsFields, type Setting, type SettingValues } from "@/components/features/settings-fields";
import { EmptyState, Field, GlassPanel, InlineError } from "@/components/ui";
import type { DriftConfig } from "@/lib/api";
import { useCanEdit, useStartAnalysis, useUrlState, useVersion } from "@/lib/hooks";

const SETTINGS: Setting<keyof DriftConfig>[] = [
  { key: "psi_potential", label: "PSI, potential", value: 0.1, min: 0.01, max: 5, step: 0.01, help: "Custom from credit-risk practice." },
  { key: "psi_significant", label: "PSI, significant", value: 0.25, min: 0.01, max: 5, step: 0.01, help: "Must not be below the potential value." },
  { key: "wasserstein_potential", label: "Shift in σ, potential", value: 0.1, min: 0.01, max: 10, step: 0.01, help: "Average move, in reference standard deviations." },
  { key: "wasserstein_significant", label: "Shift in σ, significant", value: 0.25, min: 0.01, max: 10, step: 0.01, help: "Must not be below the potential value." },
  { key: "moved_potential", label: "Rows moved, potential", value: 0.05, min: 0.01, max: 0.99, step: 0.01, help: "Categories: share of rows that changed category." },
  { key: "moved_significant", label: "Rows moved, significant", value: 0.15, min: 0.01, max: 0.99, step: 0.01, help: "Must not be below the potential value." },
  { key: "relationship_potential", label: "Relation, potential", value: 0.1, min: 0.01, max: 2, step: 0.01, help: "Change of a correlation between two columns." },
  { key: "relationship_significant", label: "Relation, significant", value: 0.25, min: 0.01, max: 2, step: 0.01, help: "Must not be below the potential value." },
  { key: "alpha", label: "False discovery rate", value: 0.01, min: 0.001, max: 0.49, step: 0.001, help: "Benjamini–Hochberg, over all features and all pairs." },
  { key: "min_samples", label: "Minimum values", value: 50, min: 10, max: 100000, step: 1, help: "Below this the evidence is insufficient." },
];

function Compare({ onStarted }: { onStarted: (id: string) => void }) {
  const canEdit = useCanEdit();
  const [reference, setReference] = useState<[string | null, string | null]>([null, null]);
  const [current, setCurrent] = useState<[string | null, string | null]>([null, null]);
  const [target, setTarget] = useState("");
  const [advanced, setAdvanced] = useState(false);
  const [config, setConfig] = useState<SettingValues<keyof DriftConfig>>({});
  const version = useVersion(current[1]);
  const start = useStartAnalysis((a) => onStarted(a.id));
  if (!canEdit) return null;
  const same = !!current[1] && current[1] === reference[1];
  return (
    <GlassPanel>
      <form onSubmit={(e) => {
        e.preventDefault();
        start.mutate({ kind: "drift", dataset_version_id: current[1], reference_version_id: reference[1], config: { target_column: target || null, run_anomalies: false, drift: config as unknown as DriftConfig } as never });
      }}>
        <div className="flex flex-wrap items-end gap-4">
          <VersionPicker label="Reference" datasetId={reference[0]} versionId={reference[1]} onChange={(d, v) => setReference([d, v])} />
          <VersionPicker label="Current" datasetId={current[0]} versionId={current[1]} onChange={(d, v) => { setCurrent([d, v]); setTarget(""); }} />
          <Field label="Label column" className="min-w-[170px]">{(p) => <select {...p} className="field" value={target} disabled={!version.data} onChange={(e) => setTarget(e.target.value)}><option value="">Dataset default</option>{version.data?.ingest.columns.map((c) => <option key={c.name}>{c.name}</option>)}</select>}</Field>
          <div className="flex gap-2.5">
            <button type="button" className="btn btn-ghost" aria-expanded={advanced} onClick={() => setAdvanced(!advanced)}><SlidersHorizontal size={16} /> Thresholds</button>
            <button className="btn btn-primary" disabled={!current[1] || !reference[1] || same || start.isPending}><GitCompareArrows size={17} /> {start.isPending ? "Starting" : "Compare"}</button>
          </div>
        </div>
        {same && <p className="mt-3 text-warn">Reference and current are the same version. Choose two different ones.</p>}
        {advanced && (
          <div className="mt-5 grid grid-cols-1 gap-4 border-t border-holo/15 pt-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-5">
            <SettingsFields settings={SETTINGS} onChange={setConfig} />
          </div>
        )}
        {start.error && <InlineError message={start.error.message} />}
      </form>
    </GlassPanel>
  );
}

export default function DriftPage() {
  const [params, setParams] = useUrlState();
  return (
    <AnalysisPage title="Drift analysis" kinds={["drift", "full"]} needsReference icon={Gauge}
      description="Compare a dataset with a reference, feature by feature. Each result separates what is detectable from what is large enough to matter."
      empty="Choose a reference and a current version above to compare their distributions."
      toolbar={(select) => <Compare onStarted={select} />}>
      {(a) => a.result?.drift
        ? <DriftWorkspace drift={a.result.drift} analysis={a} explanations={a.result.explanations} selected={params.get("feature")} onSelect={(feature) => setParams({ feature })} />
        : <GlassPanel><EmptyState title="This analysis had no reference">Pick another run, or compare two versions above.</EmptyState></GlassPanel>}
    </AnalysisPage>
  );
}
