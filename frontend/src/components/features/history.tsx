"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { api, query, type History } from "@/lib/api";
import { dateTime, integer, number, percent, score } from "@/lib/format";
import { useUrlState } from "@/lib/hooks";
import { VersionChart } from "../charts";
import { DataTable, EmptyState, Field, GlassPanel, Loaded, StatusIndicator } from "../ui";

function ColumnHistory({ history }: { history: History }) {
  const { series, column } = history;
  const numeric = series.some((p) => p.median !== null);
  if (!column) return <p className="text-soft">Choose a column to see how its values moved from version to version.</p>;
  if (!series.length) return <p className="text-soft">No profiled version has this column.</p>;
  return (
    <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
      {numeric
        ? <VersionChart title="Median, with the middle 90% of values" points={series.map((p) => ({ number: p.number, value: p.median, low: p.low, high: p.high }))} format={number} />
        : <VersionChart title="Share of the most common value" points={series.map((p) => ({ number: p.number, value: p.top_fraction, note: p.top_value }))} format={(v) => percent(v)} floor={0} />}
      <VersionChart title="Missing values and placeholders" points={series.map((p) => ({ number: p.number, value: p.missing_fraction, note: p.placeholders ? `${integer(p.placeholders)} placeholders` : null }))} format={(v) => percent(v)} floor={0} />
    </div>
  );
}

export function HistoryWorkspace({ datasetId }: { datasetId: string }) {
  const [params, setParams] = useUrlState();
  const column = params.get("column");
  const history = useQuery({ queryKey: ["history", datasetId, column], queryFn: () => api<History>(`/datasets/${datasetId}/history${query({ column })}`), placeholderData: keepPreviousData });
  return (
    <Loaded query={history} rows={8}>
      {(h) => h.points.length < 2 ? <GlassPanel><EmptyState title="One version so far">Upload the next version to see how the dataset develops.</EmptyState></GlassPanel> : (
        <div className="space-y-5">
          <GlassPanel title="From version to version" hint="Scores come from the newest full analysis of each version. A gap means that the version was not analyzed.">
            <div className="grid grid-cols-1 gap-6 md:grid-cols-2 2xl:grid-cols-4">
              <VersionChart title="Quality score" points={h.points.map((p) => ({ number: p.number, value: p.quality_score, note: p.decision }))} format={(v) => score(v)} />
              <VersionChart title="Rows" points={h.points.map((p) => ({ number: p.number, value: p.row_count }))} format={(v) => integer(v)} floor={0} />
              <VersionChart title="Missing cells" points={h.points.map((p) => ({ number: p.number, value: p.missing_fraction }))} format={(v) => percent(v)} floor={0} />
              <VersionChart title="Duplicate rows" points={h.points.map((p) => ({ number: p.number, value: p.duplicate_fraction }))} format={(v) => percent(v)} floor={0} />
            </div>
          </GlassPanel>
          <GlassPanel title="One column over time">
            <Field label="Column" className="mb-5 max-w-[320px]">{(p) => <select {...p} className="field" value={column ?? ""} onChange={(e) => setParams({ column: e.target.value })}><option value="">Choose a column</option>{h.columns.map((c) => <option key={c}>{c}</option>)}</select>}</Field>
            <ColumnHistory history={h} />
          </GlassPanel>
          <GlassPanel title="All numbers">
            <DataTable caption="Versions in numbers" rows={h.points.toReversed()} rowKey={(p) => p.version_id} columns={[
              { key: "n", header: "Version", sort: (p) => p.number, cell: (p) => <span className="font-semibold">v{p.number}</span> },
              { key: "t", header: "Uploaded", sort: (p) => p.created_at, cell: (p) => <span className="whitespace-nowrap text-soft">{dateTime(p.created_at)}</span> },
              { key: "r", header: "Rows", align: "right", sort: (p) => p.row_count, cell: (p) => integer(p.row_count) },
              { key: "c", header: "Columns", align: "right", sort: (p) => p.column_count, cell: (p) => integer(p.column_count) },
              { key: "m", header: "Missing", align: "right", sort: (p) => p.missing_fraction, cell: (p) => percent(p.missing_fraction) },
              { key: "d", header: "Duplicates", align: "right", sort: (p) => p.duplicate_fraction, cell: (p) => percent(p.duplicate_fraction) },
              { key: "s", header: "Score", align: "right", sort: (p) => p.quality_score, cell: (p) => <span className="font-semibold">{score(p.quality_score)}</span> },
              { key: "g", header: "Decision", cell: (p) => (p.decision ? <StatusIndicator status={p.decision} /> : <span className="text-muted">Not analyzed</span>) },
              { key: "f", header: "Drift", cell: (p) => (p.drift ? <StatusIndicator status={p.drift} /> : <span className="text-muted">Not compared</span>) },
              { key: "o", header: <span className="sr-only">Report</span>, align: "right", cell: (p) => p.analysis_id && <Link href={`/reports/${p.analysis_id}`} className="whitespace-nowrap text-gold underline decoration-gold/40 hover:decoration-gold">Report<span className="sr-only"> of v{p.number}</span></Link> },
            ]} />
          </GlassPanel>
        </div>
      )}
    </Loaded>
  );
}
