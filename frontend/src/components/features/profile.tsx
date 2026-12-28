"use client";

import { useMemo, useState } from "react";
import type { ColumnProfile, Profile, Rule } from "@/lib/api";
import { bytes, dateTime, integer, number, percent, sentence } from "@/lib/format";
import { newRule } from "@/lib/rules";
import { DistributionChart } from "../charts";
import { CleaningPanel } from "./cleaning";
import { LeakagePanel, RelationsPanel } from "./relations";
import { RuleButton } from "./rules";
import { cx, DataTable, EmptyState, Facts, FilterBar, GlassPanel, SearchInput } from "../ui";

const summary = (c: ColumnProfile) => {
  if (c.numeric?.mean != null) return `Mean ${number(c.numeric.mean)}, range ${number(c.numeric.min)} to ${number(c.numeric.max)}`;
  if (c.categorical?.top_values.length) return c.categorical.top_values.slice(0, 3).map((v) => `${v.value} ${percent(v.fraction, 0)}`).join(", ");
  if (c.datetime) return `${dateTime(c.datetime.min, false)} to ${dateTime(c.datetime.max, false)}`;
  return "No values";
};

function flags(c: ColumnProfile): string[] {
  return [
    c.missing_count > 0 && `${percent(c.missing_fraction)} missing`,
    c.invalid_count > 0 && `${integer(c.invalid_count)} unreadable`,
    c.is_constant && "Constant",
    ...(c.placeholders ?? []).map((p) => (p.certain ? `Placeholder ${p.value}` : `Placeholder ${p.value}?`)),
    c.is_potential_identifier && (c.unique_count < c.count - c.missing_count ? "Identifier with repeats" : "Identifier"),
    c.personal_data && `Personal data`,
    c.formatted_as && "Formatted values",
    !!c.categorical?.possible_typos?.length && "Possible typos",
    !!c.categorical?.inconsistent_count && "Mixed spelling",
    !!c.numeric?.infinite && "Infinite values",
  ].filter(Boolean) as string[];
}

export function DatasetFacts({ profile }: { profile: Profile }) {
  return (
    <Facts columns="grid-cols-2 sm:grid-cols-3 xl:grid-cols-6" items={[
      ["Rows", integer(profile.row_count)],
      ["Columns", integer(profile.column_count)],
      ["Missing cells", percent(profile.missing_fraction, 2)],
      ["Rows with gaps", integer(profile.rows_with_missing)],
      ["Duplicate rows", integer(profile.duplicate_rows)],
      ["In memory", bytes(profile.memory_bytes)],
    ]} />
  );
}

/** The rule that describes this column as it is today. */
function ruleFor(c: ColumnProfile): Rule | null {
  if (c.is_potential_identifier) return { ...newRule("unique", [], c.name), severity: "critical" } as Rule;
  if (c.numeric && c.usual_min != null && c.usual_max != null) return { ...newRule("value_range", [], c.name), severity: "medium", min: c.usual_min, max: c.usual_max } as Rule;
  const hidden = new Set((c.placeholders ?? []).map((p) => p.value));
  if (c.categorical?.top_values.length && c.categorical.other_count === 0) return { ...newRule("allowed_values", [], c.name), severity: "medium", values: c.categorical.top_values.map((v) => v.value).filter((v) => !hidden.has(v)) } as Rule;
  return null;
}

export function ColumnDetail({ column, datasetId }: { column: ColumnProfile; datasetId?: string | null }) {
  const n = column.numeric;
  const rule = ruleFor(column);
  return (
    <div className="space-y-6">
      <DistributionChart column={column} />
      {n && n.histogram_below + n.histogram_above > 0 && (
        <p className="text-[13.5px] text-muted">The chart leaves out {integer(n.histogram_below + n.histogram_above)} values in the far tails. All statistics include them.</p>
      )}
      <Facts columns="grid-cols-2 sm:grid-cols-4" items={[
        ["Type", sentence(column.logical_type)],
        ["Missing", `${integer(column.missing_count)} (${percent(column.missing_fraction)})`],
        ["Unique values", integer(column.unique_count)],
        ["Unreadable", integer(column.invalid_count)],
        ...(n ? ([
          ["Mean", number(n.mean)], ["Median", number(n.median)], ["Standard deviation", number(n.std)], ["Interquartile range", number(n.iqr)],
          ["Minimum", number(n.min)], ["5th percentile", number(n.quantiles.p5)], ["95th percentile", number(n.quantiles.p95)], ["Maximum", number(n.max)],
          ["Skewness", number(n.skewness)], ["Excess kurtosis", number(n.excess_kurtosis)], ["Shape", sentence(n.shape)], ["Outside 1.5 × IQR", integer(n.outlier_count)],
        ] as [string, string][]) : []),
        ...(column.categorical ? ([
          ["Rare categories", integer(column.categorical.rare_categories)], ["Mixed spelling", integer(column.categorical.inconsistent_count)],
          ["Shortest value", `${integer(column.categorical.min_length)} characters`], ["Longest value", `${integer(column.categorical.max_length)} characters`],
        ] as [string, string][]) : []),
        ...(column.datetime ? ([["Earliest", dateTime(column.datetime.min)], ["Latest", dateTime(column.datetime.max)], ["Span", `${number(column.datetime.span_days)} days`]] as [string, string][]) : []),
      ]} />
      {(column.placeholders ?? []).map((p) => (
        <p key={p.value} className={p.certain ? "text-gold" : "text-soft"}>“{p.value}” appears {integer(p.count)} times ({percent(p.fraction)}) and {p.certain ? "stands for a missing value" : "may stand for a missing value"}. <span className="text-soft">{p.reason}</span></p>
      ))}
      {column.personal_data && <p className="text-gold">Seems to hold {column.personal_data}. <span className="text-soft">Remove or mask them unless the model needs them.</span></p>}
      {column.formatted_as && <p className="text-soft">Holds {column.formatted_as}, so it is treated as text.</p>}
      {column.categorical?.possible_typos?.map(([rare, common]) => <p key={rare} className="text-soft">“{rare}” may be a typing error of “{common}”.</p>)}
      {column.invalid_examples.length > 0 && <p className="text-soft">Unreadable values include {column.invalid_examples.map((v) => `“${v}”`).join(", ")}.</p>}
      {column.categorical?.inconsistent_examples.map((group) => <p key={group.join()} className="text-soft">Probably the same value: {group.map((v) => `“${v}”`).join(", ")}.</p>)}
      {n && n.outlier_count > 0 && <p className="text-[13.5px] text-muted">Values outside the fences ({number(n.outlier_lower_fence)} to {number(n.outlier_upper_fence)}) are observations. They may be legitimate.</p>}
      {rule && <RuleButton key={rule.id} rule={rule} datasetId={datasetId} />}
    </div>
  );
}

export function ProfileWorkspace({ profile, selected, onSelect, datasetId, versionId, name = "dataset" }: { profile: Profile; selected: string | null; onSelect: (column: string) => void; datasetId?: string | null; versionId?: string | null; name?: string }) {
  const [search, setSearch] = useState("");
  const [type, setType] = useState("");
  const [issues, setIssues] = useState(false);
  const columns = useMemo(
    () => profile.columns.filter((c) => c.name.toLowerCase().includes(search.toLowerCase()) && (!type || c.logical_type === type) && (!issues || flags(c).length > 0)),
    [profile, search, type, issues],
  );
  const column = profile.columns.find((c) => c.name === selected) ?? columns[0] ?? profile.columns[0];
  return (
    <div className="space-y-5">
      <GlassPanel title="Dataset"><DatasetFacts profile={profile} /></GlassPanel>
      <div className="grid grid-cols-1 gap-5 xl:grid-cols-[minmax(0,1.15fr)_minmax(0,1fr)]">
        <GlassPanel title="Columns">
          <FilterBar>
            <SearchInput className="min-w-[170px] flex-1" label="Find a column" value={search} onChange={setSearch} />
            <select className="field !w-auto" aria-label="Type" value={type} onChange={(e) => setType(e.target.value)}>
              <option value="">All types</option>
              {Object.entries(profile.type_counts).map(([t, count]) => <option key={t} value={t}>{sentence(t)} ({count})</option>)}
            </select>
            <label className="flex min-h-10 items-center gap-2 text-soft"><input type="checkbox" className="h-4 w-4 accent-magenta" checked={issues} onChange={(e) => setIssues(e.target.checked)} /> With notes</label>
          </FilterBar>
          <DataTable caption="Columns" rows={columns} rowKey={(c) => c.name} selectedKey={column?.name} onRowClick={(c) => onSelect(c.name)} maxHeight={620}
            empty={<EmptyState title="No column matches">Change the filters above.</EmptyState>}
            columns={[
              { key: "name", header: "Name", sort: (c) => c.name, cell: (c) => <button className="text-left font-medium hover:underline" onClick={(e) => { e.stopPropagation(); onSelect(c.name); }}>{c.name}</button> },
              { key: "type", header: "Type", sort: (c) => c.logical_type, cell: (c) => <span className="text-soft">{sentence(c.logical_type)}</span> },
              { key: "missing", header: "Missing", align: "right", sort: (c) => c.missing_fraction, cell: (c) => <span className={cx(c.missing_fraction >= 0.05 && "text-warn")}>{percent(c.missing_fraction)}</span> },
              { key: "summary", header: "Summary", className: "min-w-[210px]", cell: (c) => <><span className="text-soft">{summary(c)}</span>{flags(c).length > 0 && <span className="mt-1 block text-[13px] text-gold">{flags(c).join(", ")}</span>}</> },
            ]} />
        </GlassPanel>
        {column && <GlassPanel title={column.name} className="self-start xl:sticky xl:top-20"><ColumnDetail column={column} datasetId={datasetId} /></GlassPanel>}
      </div>
      {profile.observations.length > 0 && (
        <GlassPanel title="Observations" hint="Things worth knowing. Observations never fail a dataset; only contracts and policies do.">
          <ul className="grid grid-cols-1 gap-x-8 gap-y-2 text-soft md:grid-cols-2">{profile.observations.map((o) => <li key={`${o.code}${o.column}`}>{o.message}</li>)}</ul>
        </GlassPanel>
      )}
      <LeakagePanel profile={profile} />
      <RelationsPanel data={profile.relationships} />
      {profile.class_distribution && (
        <GlassPanel title={`Class distribution of ${profile.target_column}`}>
          <ul className="space-y-2.5">
            {profile.class_distribution.slice(0, 20).map((c) => (
              <li key={c.value} className="grid grid-cols-[120px_1fr_130px] items-center gap-3">
                <span className="truncate">{c.value}</span>
                <span aria-hidden className="h-2 rounded-full bg-[#3b2650]"><span className="block h-full rounded-full bg-[#b26bf8]" style={{ width: percent(c.fraction) }} /></span>
                <span className="tabular text-right text-soft">{integer(c.count)} ({percent(c.fraction)})</span>
              </li>
            ))}
          </ul>
        </GlassPanel>
      )}
      {versionId && <CleaningPanel versionId={versionId} name={name} />}
    </div>
  );
}
