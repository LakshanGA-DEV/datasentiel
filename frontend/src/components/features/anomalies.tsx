"use client";

import { useMemo, useState } from "react";
import type { Anomalies, Rule } from "@/lib/api";
import { newRule } from "@/lib/rules";
import { fixed, integer, number, percent, plural, sentence } from "@/lib/format";
import { RuleButton } from "./rules";
import { DataTable, EmptyState, Facts, FilterBar, GlassPanel, SeverityBadge } from "../ui";

export const METHOD: Record<string, string> = { robust_z: "Robust z-score", iqr: "IQR fences", z_score: "Z-score", isolation_forest: "Isolation Forest", placeholder: "Placeholder value" };

/** A range rule from the limits outside which values count as unusual. */
function rangeRule(feature: string, bounds: Anomalies["by_feature"][number]): Rule {
  const tidy = (v: number | null) => (v === null ? null : Number(v.toPrecision(4)));
  return { ...newRule("value_range", [], feature), severity: "medium", min: tidy(bounds.lower_bound), max: tidy(bounds.upper_bound), tolerance: 0.001 } as Rule;
}

export function AnomalyWorkspace({ anomalies: a, datasetId }: { anomalies: Anomalies; datasetId?: string }) {
  const [method, setMethod] = useState("");
  const [feature, setFeature] = useState("");
  const [severity, setSeverity] = useState("");
  const [row, setRow] = useState<number | null>(null);
  const features = useMemo(() => [...new Set(a.by_feature.filter((f) => f.count).map((f) => f.feature))], [a]);
  const records = a.records.filter((r) => (!method || r.methods.includes(method as never)) && (!feature || r.features.includes(feature)) && (!severity || r.severity === severity));
  const record = records.find((r) => r.row === row) ?? records[0];
  const limits = a.by_feature.find((f) => f.feature === record?.features[0] && f.lower_bound !== null && f.method !== "placeholder");
  return (
    <div className="space-y-5">
      <GlassPanel>
        <Facts columns="grid-cols-2 sm:grid-cols-4 xl:grid-cols-7" items={[
          ["Unusual rows", integer(a.anomalous_rows)],
          ["Share of rows", percent(a.anomalous_fraction, 2)],
          ...a.by_method.map((m) => [METHOD[m.method] ?? m.method, integer(m.rows)] as [string, string]),
        ]} />
        <p className="mt-4 text-soft">Unusual does not mean wrong. Use this list to decide what to look at, then turn confirmed errors into contract rules.</p>
      </GlassPanel>
      {a.overlap && (
        <GlassPanel title="Unusual rows and contract violations" hint="Statistical detection and rules answer different questions. Rows in only one group show what the other approach misses.">
          <Facts columns="sm:grid-cols-3" items={[
            ["Unusual, but no rule is broken", integer(a.overlap.anomalous_only)],
            ["Unusual and breaks a rule", integer(a.overlap.both)],
            ["Breaks a rule, looks ordinary", integer(a.overlap.violating_only)],
          ]} />
        </GlassPanel>
      )}
      <div className="grid grid-cols-1 gap-5 xl:grid-cols-[minmax(0,1.25fr)_minmax(0,1fr)]">
        <GlassPanel title="Detected rows">
          <FilterBar>
            <select className="field !w-auto" aria-label="Method" value={method} onChange={(e) => setMethod(e.target.value)}><option value="">All methods</option>{a.by_method.map((m) => <option key={m.method} value={m.method}>{METHOD[m.method]}</option>)}</select>
            <select className="field !w-auto" aria-label="Feature" value={feature} onChange={(e) => setFeature(e.target.value)}><option value="">All features</option>{features.map((f) => <option key={f}>{f}</option>)}</select>
            <select className="field !w-auto" aria-label="Severity" value={severity} onChange={(e) => setSeverity(e.target.value)}><option value="">All severities</option>{["high", "medium", "low"].map((s) => <option key={s} value={s}>{sentence(s)}</option>)}</select>
          </FilterBar>
          <DataTable caption="Unusual rows" rows={records} rowKey={(r) => String(r.row)} selectedKey={record ? String(record.row) : null} onRowClick={(r) => setRow(r.row)} maxHeight={520}
            empty={<EmptyState title={a.anomalous_rows ? "No row matches the filters" : "No unusual rows"} />}
            columns={[
              { key: "row", header: "Row", align: "right", sort: (r) => r.row, cell: (r) => <button className="hover:underline" onClick={(e) => { e.stopPropagation(); setRow(r.row); }}>{integer(r.row)}</button> },
              { key: "severity", header: "Severity", sort: (r) => r.methods.length, cell: (r) => <SeverityBadge severity={r.severity} /> },
              { key: "features", header: "Features", cell: (r) => r.features.join(", ") || <span className="text-soft">Combination of values</span> },
              { key: "score", header: "Isolation score", align: "right", sort: (r) => r.isolation_score ?? null, cell: (r) => fixed(r.isolation_score) },
              { key: "methods", header: "Methods", cell: (r) => <span className="text-soft">{r.methods.map((m) => METHOD[m]).join(", ")}</span> },
            ]} />
          {a.records_shown < a.anomalous_rows && <p className="mt-3 text-[13.5px] text-muted">Showing the {integer(a.records_shown)} strongest of {plural(a.anomalous_rows, "unusual row")}. The counts above include all of them.</p>}
        </GlassPanel>
        <div className="space-y-5">
          {record && (
            <GlassPanel title={`Row ${integer(record.row)}`}>
              <div className="space-y-4">
                <p className="text-soft">Flagged by {plural(record.methods.length, "method")}. {record.methods.includes("placeholder") ? "A placeholder stands for a missing value and is recognised by its pattern." : "More methods in agreement mean a higher severity."}{record.breaks_contract === true && " This row also breaks a contract rule."}{record.breaks_contract === false && " No contract rule covers this."}</p>
                {record.details.length > 0 && (
                  <DataTable caption="Values that stand out" rows={record.details} rowKey={(d) => `${d.feature}${d.method}`} columns={[
                    { key: "f", header: "Feature", cell: (d) => <span className="font-medium">{d.feature}</span> },
                    { key: "v", header: "Value", align: "right", cell: (d) => number(d.value) },
                    { key: "m", header: "Method", cell: (d) => <span className="text-soft">{METHOD[d.method]}</span> },
                    { key: "s", header: "Score", align: "right", cell: (d) => (d.score === null ? <span className="text-muted">Pattern</span> : <span>{number(d.score)} <span className="text-muted">/ {number(d.threshold)}</span></span>) },
                  ]} />
                )}
                <div><h4 className="mb-1 font-semibold text-gold">Investigate next</h4><ul className="space-y-1 text-soft"><li>Look up row {integer(record.row)} in the source system.</li><li>Check units, sentinel values such as 99999, and manual entry.</li><li>If it is an error, add a range rule to the contract. If it is valid, leave it.</li></ul></div>
                {limits && <RuleButton datasetId={datasetId} rule={rangeRule(limits.feature, limits)}>Limit {limits.feature} with a rule</RuleButton>}
              </div>
            </GlassPanel>
          )}
          <GlassPanel title="By feature">
            <DataTable caption="Anomalies by feature" maxHeight={320} rows={a.by_feature.filter((f) => f.method !== "placeholder" || f.count)} rowKey={(f) => `${f.feature}${f.method}`} empty={<p className="text-soft">No method could be applied to a single feature.</p>} columns={[
              { key: "f", header: "Feature", sort: (f) => f.feature, cell: (f) => <span className="font-medium">{f.feature}</span> },
              { key: "m", header: "Method", cell: (f) => <span className="text-soft">{METHOD[f.method]}</span> },
              { key: "c", header: "Rows", align: "right", sort: (f) => f.count, cell: (f) => integer(f.count) },
              { key: "b", header: "Ordinary range", align: "right", cell: (f) => (f.lower_bound === null ? <span className="text-muted">By pattern</span> : <span className="whitespace-nowrap">{number(f.lower_bound)} to {number(f.upper_bound)}{f.scale && f.scale !== "linear" && <span className="block text-[12.5px] text-muted">judged on a {f.scale} scale</span>}</span>) },
            ]} />
          </GlassPanel>
          {a.skipped.length > 0 && <GlassPanel title="Checks that were not used"><ul className="space-y-2 text-[14.5px] text-soft">{a.skipped.map((s, i) => <li key={i}><span className="font-medium text-ink">{s.feature ?? "All features"}</span>, {METHOD[s.method]}. {s.reason}</li>)}</ul></GlassPanel>}
        </div>
      </div>
    </div>
  );
}
