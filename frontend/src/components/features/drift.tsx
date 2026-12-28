"use client";

import { useState } from "react";
import type { AnalysisSummary, DriftResult, Explanation, FeatureDrift } from "@/lib/api";
import { fixed, integer, number, percent, pValue } from "@/lib/format";
import { DriftChart, SeriesLegend } from "../charts";
import { ChangedRelations } from "./relations";
import { DataTable, EmptyState, Facts, GlassPanel, SeverityBadge, StatusIndicator } from "../ui";

const title = (v: { dataset_name: string; number: number }) => `${v.dataset_name} v${v.number}`;

export function FeatureDetail({ feature: f, reference, current, explanation }: { feature: FeatureDrift; reference: string; current: string; explanation?: Explanation }) {
  const s = f.summary ?? {};
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <SeriesLegend reference={`${reference} (${integer(f.reference_size)} values)`} current={`${current} (${integer(f.current_size)} values)`} />
        <StatusIndicator status={f.classification} />
      </div>
      <DriftChart feature={f} />
      <Facts columns="grid-cols-2 sm:grid-cols-4" items={[
        ["PSI", fixed(f.psi)],
        ["PSI from noise alone", f.psi_noise_floor != null ? `up to ${fixed(f.psi_noise_floor)}` : "–"],
        ["Jensen–Shannon divergence", f.js_divergence != null ? `${fixed(f.js_divergence, 4)} bits` : "–"],
        ["Wasserstein distance", f.wasserstein != null ? `${number(f.wasserstein)}${f.wasserstein_normalized != null ? ` (${fixed(f.wasserstein_normalized, 2)} σ)` : ""}` : "–"],
        ...(f.share_moved != null ? [["Rows that moved to another category", percent(f.share_moved)] as [string, string]] : []),
        ...(f.class_ratio != null ? [["Largest change of a class", `× ${fixed(f.class_ratio, 2)}`] as [string, string]] : []),
        ...(f.infinite_values ? [["Infinite values left out", integer(f.infinite_values)] as [string, string]] : []),
        ["Missing before", percent(f.missingness.reference_fraction)],
        ["Missing now", percent(f.missingness.current_fraction)],
        ...(f.missingness.current_placeholders || f.missingness.reference_placeholders ? [["Of these, placeholders", `${integer(f.missingness.reference_placeholders)} → ${integer(f.missingness.current_placeholders)}`] as [string, string]] : []),
        ...(s.mean_difference != null ? ([
          ["Mean", `${number(s.reference_mean)} → ${number(s.current_mean)}`],
          ["95% interval of the change", `${number(s.mean_difference_low)} to ${number(s.mean_difference_high)}`],
        ] as [string, string][]) : []),
      ]} />
      {f.tests?.map((t) => (
        <div key={t.name} className="rounded-2xl border border-holo/18 bg-midnight/40 p-4">
          <h4 className="font-semibold">{t.name} test</h4>
          <p className="tabular mt-1 text-soft">
            Statistic {number(t.statistic)}{t.degrees_of_freedom ? `, ${t.degrees_of_freedom} degrees of freedom` : ""}. p {pValue(t.p_value)}{t.q_value != null && <>, adjusted for all features {pValue(t.q_value)}</>}. Method: {t.method}.
          </p>
          <p className="mt-1.5 text-[13.5px] text-muted">{t.limitation}</p>
        </div>
      ))}
      <div>
        <h4 className="mb-1.5 font-semibold">Why it is classified this way</h4>
        <ul className="space-y-1 text-soft">{f.reasons?.map((r) => <li key={r}>{r}</li>)}</ul>
        {!!f.unseen_categories?.length && <p className="mt-2 text-soft">New categories: {f.unseen_categories.map((c) => `“${c}”`).join(", ")} ({percent(f.unseen_fraction)} of rows).</p>}
        {!!f.vanished_categories?.length && <p className="mt-2 text-soft">No longer present: {f.vanished_categories.map((c) => `“${c}”`).join(", ")}.</p>}
      </div>
      {explanation && explanation.next_steps.length > 0 && (
        <div className="grid grid-cols-1 gap-5 sm:grid-cols-2">
          <div><h4 className="mb-1.5 font-semibold text-gold">Possible causes, not verified</h4><ul className="space-y-1.5 text-soft">{explanation.possible_causes.map((x) => <li key={x}>{x}</li>)}</ul></div>
          <div><h4 className="mb-1.5 font-semibold text-gold">Investigate next</h4><ul className="space-y-1.5 text-soft">{explanation.next_steps.map((x) => <li key={x}>{x}</li>)}</ul></div>
        </div>
      )}
    </div>
  );
}

export function DriftWorkspace({ drift, analysis, explanations, selected, onSelect }: {
  drift: DriftResult;
  analysis: AnalysisSummary;
  explanations: Explanation[];
  selected?: string | null;
  onSelect?: (feature: string) => void;
}) {
  const [own, setOwn] = useState<string | null>(null);
  const name = selected ?? own;
  const feature = drift.features.find((f) => f.feature === name) ?? drift.features[0];
  const select = (f: string) => (onSelect ? onSelect(f) : setOwn(f));
  const [reference, current] = [analysis.reference ? title(analysis.reference) : "Reference", title(analysis.dataset)];
  return (
    <div className="space-y-5">
      <GlassPanel>
        <div className="mb-5 flex flex-wrap items-center gap-3"><StatusIndicator status={drift.classification} className="!text-[15px]" /><span className="text-soft">{current} compared with {reference}</span></div>
        <Facts columns="grid-cols-2 sm:grid-cols-4 xl:grid-cols-7" items={[
          ["Features compared", integer(drift.compared_features)],
          ["Significant drift", integer(drift.significant_features.length)],
          ["Potential drift", integer(drift.potential_features.length)],
          ["Too little data", integer(drift.insufficient_features.length)],
          ["Missingness changed", integer(drift.missingness_drift.length)],
          ["Relations changed", drift.compared_relationships ? `${integer(drift.relationships?.length)} of ${integer(drift.compared_relationships)}` : "Not compared"],
          ["Label shift", drift.label_shift ? <StatusIndicator key="l" status={drift.label_shift} /> : "No label set"],
        ]} />
      </GlassPanel>
      <div className="grid grid-cols-1 gap-5 xl:grid-cols-[minmax(0,1.12fr)_minmax(0,1fr)]">
        <GlassPanel title="Features" className="self-start" hint="A feature counts as drifted when the change is statistically detectable after correction for multiple tests and also large enough to pass a configured threshold.">
          <DataTable caption="Feature comparison" rows={drift.features} rowKey={(f) => f.feature} selectedKey={feature?.feature} onRowClick={(f) => select(f.feature)}
            empty={<EmptyState title="No comparable features" />}
            columns={[
              { key: "feature", header: "Feature", sort: (f) => f.feature, cell: (f) => <button className="text-left font-medium hover:underline" onClick={(e) => { e.stopPropagation(); select(f.feature); }}>{f.feature}{f.role === "label" && <span className="ml-1.5 text-[13px] font-normal text-gold">label</span>}</button> },
              { key: "class", header: "Result", sort: (f) => ["insufficient_evidence", "no_significant_drift", "potential_drift", "significant_drift"].indexOf(f.classification), cell: (f) => <StatusIndicator status={f.classification} label={{ no_significant_drift: "None", potential_drift: "Potential", significant_drift: "Significant", insufficient_evidence: "Too little data" }[f.classification]} /> },
              { key: "psi", header: "PSI", align: "right", sort: (f) => f.psi ?? null, cell: (f) => fixed(f.psi) },
              { key: "ks", header: "KS", align: "right", sort: (f) => (f.tests?.[0]?.name.startsWith("Kolm") ? f.tests[0].statistic : null), cell: (f) => (f.tests?.[0]?.name.startsWith("Kolm") ? fixed(f.tests[0].statistic) : "–") },
              { key: "w", header: "Moved by", align: "right", sort: (f) => f.wasserstein_normalized ?? f.share_moved ?? null, cell: (f) => <span className="whitespace-nowrap">{f.wasserstein_normalized != null ? `${fixed(f.wasserstein_normalized, 2)} σ` : f.share_moved != null ? `${percent(f.share_moved)} of rows` : "–"}</span> },
              { key: "q", header: "Adjusted p", align: "right", sort: (f) => f.tests?.[0]?.q_value ?? null, cell: (f) => <span className="whitespace-nowrap">{pValue(f.tests?.[0]?.q_value)}</span> },
            ]} />
        </GlassPanel>
        {feature && <GlassPanel title={feature.feature}><FeatureDetail feature={feature} reference={reference} current={current} explanation={explanations.find((e) => e.source === `drift.features.${feature.feature}`)} /></GlassPanel>}
      </div>
      <ChangedRelations changes={drift.relationships ?? []} compared={drift.compared_relationships ?? 0} />
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        <GlassPanel title="Schema changes">
          {drift.schema_changes.length ? <ul className="space-y-2.5">{drift.schema_changes.map((c) => <li key={`${c.kind}${c.column}`} className="flex items-start gap-3"><SeverityBadge severity={c.severity} /> <span>{c.message}</span></li>)}</ul> : <p className="text-soft">The columns and their types are the same in both datasets.</p>}
        </GlassPanel>
        <GlassPanel title="Not compared">
          {drift.not_compared.length ? <ul className="space-y-2 text-soft">{drift.not_compared.map((n) => <li key={n.column}><span className="font-medium text-ink">{n.column}</span>. {n.reason}</li>)}</ul> : <p className="text-soft">Every shared column was compared.</p>}
        </GlassPanel>
      </div>
      <p className="max-w-[90ch] text-[13.5px] text-muted">Thresholds are conventions you can change, not scientific constants. Drift in inputs does not show that the relationship between inputs and the label changed.</p>
    </div>
  );
}
