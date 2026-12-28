"use client";

import { Radar, SlidersHorizontal } from "lucide-react";
import { useState } from "react";
import { VersionPicker } from "@/components/features/analysis";
import { AnomalyWorkspace, METHOD } from "@/components/features/anomalies";
import { AnalysisPage } from "@/components/features/pick-analysis";
import { SettingsFields, type Setting, type SettingValues } from "@/components/features/settings-fields";
import { EmptyState, Field, GlassPanel, InlineError } from "@/components/ui";
import type { components } from "@/lib/schema";
import { useCanEdit, useStartAnalysis } from "@/lib/hooks";

type AnomalyConfig = components["schemas"]["AnomalyConfig"];

const SETTINGS: Setting<keyof AnomalyConfig>[] = [
  { key: "robust_z_threshold", label: "Robust z-score above", value: 5, min: 0.5, max: 100, step: 0.1, help: "Distance from the median, scaled by the median deviation." },
  { key: "iqr_multiplier", label: "IQRs beyond quartiles", value: 3, min: 0.1, max: 100, step: 0.1, help: "1.5 is the classic box plot, 3 marks extreme values." },
  { key: "z_threshold", label: "Z-score above", value: 4, min: 0.5, max: 100, step: 0.1, help: "Used only for columns close to normal." },
  { key: "forest_threshold", label: "Isolation score above", value: 0.65, min: 0.51, max: 0.99, step: 0.01, help: "0.5 is ordinary, 1 is isolated." },
];

function Detect({ onStarted }: { onStarted: (id: string) => void }) {
  const canEdit = useCanEdit();
  const [[dataset, version], setChoice] = useState<[string | null, string | null]>([null, null]);
  const [advanced, setAdvanced] = useState(false);
  const [methods, setMethods] = useState(Object.keys(METHOD));
  const [config, setConfig] = useState<SettingValues<keyof AnomalyConfig>>({});
  const start = useStartAnalysis((a) => onStarted(a.id));
  if (!canEdit) return null;
  return (
    <GlassPanel>
      <form onSubmit={(e) => {
        e.preventDefault();
        start.mutate({ kind: "anomalies", dataset_version_id: version, config: { anomalies: { ...config, methods } } } as never);
      }}>
        <div className="flex flex-wrap items-end gap-4">
          <VersionPicker label="Dataset" datasetId={dataset} versionId={version} onChange={(d, v) => setChoice([d, v])} />
          <div className="flex gap-2.5">
            <button type="button" className="btn btn-ghost" aria-expanded={advanced} onClick={() => setAdvanced(!advanced)}><SlidersHorizontal size={16} /> Methods</button>
            <button className="btn btn-primary" disabled={!version || !methods.length || start.isPending}><Radar size={17} /> {start.isPending ? "Starting" : "Detect"}</button>
          </div>
        </div>
        {advanced && (
          <div className="mt-5 grid grid-cols-1 gap-4 border-t border-holo/15 pt-4 sm:grid-cols-2 xl:grid-cols-5">
            <Field label="Methods used">
              {(p) => (
                <div id={p.id} role="group" aria-label="Methods used" className="space-y-1.5">
                  {Object.entries(METHOD).map(([key, name]) => (
                    <label key={key} className="flex items-center gap-2.5 text-soft">
                      <input type="checkbox" className="size-4 accent-violet" checked={methods.includes(key)} onChange={(e) => setMethods((all) => (e.target.checked ? [...all, key] : all.filter((m) => m !== key)))} /> {name}
                    </label>
                  ))}
                </div>
              )}
            </Field>
            <SettingsFields settings={SETTINGS} onChange={setConfig} />
          </div>
        )}
        {!methods.length && <p className="mt-3 text-warn">Choose at least one method.</p>}
        {start.error && <InlineError message={start.error.message} />}
      </form>
    </GlassPanel>
  );
}

export default function AnomaliesPage() {
  return (
    <AnalysisPage title="Anomaly explorer" kinds={["anomalies", "full"]} icon={Radar}
      description="Rows whose values are unusual for this dataset, found by five methods with different assumptions."
      empty="Choose a dataset above to see which rows stand out and why."
      toolbar={(select) => <Detect onStarted={select} />}>
      {(a) => a.result?.anomalies ? <AnomalyWorkspace key={a.id} anomalies={a.result.anomalies} datasetId={a.dataset.dataset_id} /> : <GlassPanel><EmptyState title="This analysis did not look for anomalies" /></GlassPanel>}
    </AnalysisPage>
  );
}
