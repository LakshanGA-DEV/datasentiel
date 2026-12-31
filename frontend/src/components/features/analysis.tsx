"use client";

import {
  AlertTriangle, BarChart3, Check, CheckCircle2, Download, FileCheck2, FileText, Gauge, Layers3, Loader2, Minus, Play, RotateCcw, Square, UploadCloud,
  type LucideIcon,
} from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMemo, useState, type ReactNode } from "react";
import { api, type AnalysisKind, type AnalysisSummary, type Explanation, type Finding, type RuleResult } from "@/lib/api";
import { ago, integer, score, sentence } from "@/lib/format";
import { useAction, useContracts, useDatasets, usePolicies, useStartAnalysis, useVersions } from "@/lib/hooks";
import { cx, DataTable, EmptyState, Field, InlineError, Modal, SeverityBadge, StatusIndicator, type Column } from "../ui";

/* ------------------------------------------------------------- pickers */

export function VersionPicker({ label, datasetId, versionId, onChange, allowNone }: {
  label: string;
  datasetId: string | null;
  versionId: string | null;
  /** Choosing a dataset picks its newest version unless `allowNone` is set. */
  onChange: (datasetId: string | null, versionId: string | null) => void;
  allowNone?: string;
}) {
  const datasets = useDatasets();
  const versions = useVersions(datasetId);
  return (
    <fieldset className="grid min-w-0 flex-[1_1_280px] grid-cols-[1.5fr_1fr] gap-2.5">
      <legend className="label">{label}</legend>
      <select className="field" aria-label={`${label}: dataset`} value={datasetId ?? ""} onChange={(e) => {
        const next = datasets.data?.items.find((d) => d.id === e.target.value);
        onChange(next?.id ?? null, next?.latest_version?.id ?? null);
      }}>
        <option value="">{allowNone ?? "Choose a dataset"}</option>
        {datasets.data?.items.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
      </select>
      <select className="field" aria-label={`${label}: version`} value={versionId ?? ""} disabled={!datasetId} onChange={(e) => onChange(datasetId, e.target.value || null)}>
        {!datasetId && <option value="">Version</option>}
        {versions.data?.items.map((v) => <option key={v.id} value={v.id}>v{v.number}, {integer(v.row_count)} rows</option>)}
      </select>
    </fieldset>
  );
}

/* ------------------------------------------------------- start analysis */

const KINDS: { value: AnalysisKind; label: string; help: string }[] = [
  { value: "full", label: "Full analysis", help: "Contract, drift, anomalies and the quality gate." },
  { value: "validation", label: "Contract validation", help: "Only the contract rules." },
  { value: "drift", label: "Drift analysis", help: "Only the comparison with a reference." },
  { value: "anomalies", label: "Anomaly detection", help: "Only the search for unusual rows." },
];

export function AnalysisDialog({ open, onOpenChange, datasetId: initial = null, versionId: initialVersion = null, kind: initialKind = "full", onStarted }: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  datasetId?: string | null;
  versionId?: string | null;
  kind?: AnalysisKind;
  onStarted: (analysis: AnalysisSummary) => void;
}) {
  return (
    <Modal open={open} onOpenChange={onOpenChange} title="New analysis" description="Settings you leave on their default come from the dataset's release settings.">
      {open && <AnalysisForm datasetId={initial} versionId={initialVersion} kind={initialKind} onStarted={(a) => { onOpenChange(false); onStarted(a); }} />}
    </Modal>
  );
}

function AnalysisForm({ datasetId, versionId, kind: initialKind, onStarted }: { datasetId: string | null; versionId: string | null; kind: AnalysisKind; onStarted: (a: AnalysisSummary) => void }) {
  const [kind, setKind] = useState(initialKind);
  const [current, setCurrent] = useState<[string | null, string | null]>([datasetId, versionId]);
  const [reference, setReference] = useState<[string | null, string | null]>([null, null]);
  const [contract, setContract] = useState("");
  const [policy, setPolicy] = useState("");
  const [labels, setLabels] = useState(false);
  const datasets = useDatasets();
  const contracts = useContracts();
  const policies = usePolicies();
  const start = useStartAnalysis(onStarted);
  const dataset = datasets.data?.items.find((d) => d.id === current[0]);
  const usesReference = kind === "full" || kind === "drift";
  const usesContract = kind === "full" || kind === "validation";
  const ownContract = contracts.data?.items.find((c) => c.id === dataset?.contract_id)?.name;
  const ownPolicy = policies.data?.items.find((p) => (dataset?.policy_id ? p.id === dataset.policy_id : p.is_default))?.name;
  if (datasets.data && !datasets.data.items.length) {
    return <EmptyState title="Upload a dataset first" action={<Link className="btn btn-primary" href="/datasets/new"><UploadCloud size={17} /> Upload a dataset</Link>}>An analysis needs data to look at.</EmptyState>;
  }
  return (
    <form className="space-y-4" onSubmit={(e) => {
      e.preventDefault();
      start.mutate({ kind, dataset_version_id: current[1], reference_version_id: usesReference ? reference[1] : null, contract: usesContract ? contract || null : null, policy: policy || null, ...(kind === "full" && labels ? { config: { target_column: dataset?.target_column ?? null, check_labels: true } } : {}) } as never);
    }}>
      <Field label="Type" help={KINDS.find((k) => k.value === kind)?.help}>
        {(p) => <select {...p} className="field" value={kind} onChange={(e) => setKind(e.target.value as AnalysisKind)}>{KINDS.map((k) => <option key={k.value} value={k.value}>{k.label}</option>)}</select>}
      </Field>
      <VersionPicker label="Dataset to check" datasetId={current[0]} versionId={current[1]} onChange={(d, v) => setCurrent([d, v])} />
      {usesReference && <VersionPicker label="Reference" datasetId={reference[0]} versionId={reference[1]} onChange={(d, v) => setReference([d, v])} allowNone={dataset?.baseline_version_id ? "Dataset baseline" : "None set"} />}
      {usesContract && (
        <Field label="Contract">
          {(p) => <select {...p} className="field" value={contract} onChange={(e) => setContract(e.target.value)}><option value="">{ownContract ? `Dataset default: ${ownContract}` : "None set"}</option>{contracts.data?.items.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select>}
        </Field>
      )}
      <Field label="Policy">
        {(p) => <select {...p} className="field" value={policy} onChange={(e) => setPolicy(e.target.value)}><option value="">{ownPolicy ? `Default: ${ownPolicy}` : "Default"}</option>{policies.data?.items.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select>}
      </Field>
      {kind === "full" && (
        <label className="flex items-start gap-3">
          <input type="checkbox" className="mt-1.5" checked={labels && !!dataset?.target_column} disabled={!dataset?.target_column} onChange={(e) => setLabels(e.target.checked)} />
          <span><span className="font-medium">Look for wrong labels</span><span className="block text-[13.5px] text-soft">{dataset && !dataset.target_column ? "This dataset has no label column. You can name one in its release settings." : "Trains models on the other columns and lists rows whose label they contradict. Takes seconds to a few minutes."}</span></span>
        </label>
      )}
      {start.error && <InlineError message={start.error.message} />}
      <div className="flex justify-end pt-1">
        <button className="btn btn-primary" disabled={!current[1] || start.isPending}><Play size={16} /> {start.isPending ? "Starting" : "Start analysis"}</button>
      </div>
    </form>
  );
}

/* ------------------------------------------------------------- workflow */

export type StepState = "completed" | "running" | "pending" | "failed" | "skipped";
const STEPS: { key: string; title: string; detail: string; icon: LucideIcon }[] = [
  { key: "upload", title: "Upload dataset", detail: "CSV, Parquet", icon: UploadCloud },
  { key: "profile", title: "Profile data", detail: "Statistics", icon: BarChart3 },
  { key: "validate", title: "Validate contract", detail: "Rules", icon: FileCheck2 },
  { key: "drift", title: "Analyze drift", detail: "Distribution shift", icon: Gauge },
  { key: "gate", title: "Quality gate", detail: "Pass, warn, block", icon: Layers3 },
  { key: "report", title: "Generate report", detail: "Evidence", icon: FileText },
];
const ORDER = ["upload", "profile", "validate", "drift", "anomalies", "labels", "gate", "report"];
/** Stages without a step of their own. The gate is what follows them. */
const BEFORE_GATE = ["anomalies", "labels"];

/** Where an analysis stands, from its status and current stage only. */
export function stepStates(a: AnalysisSummary | null | undefined): Record<string, StepState> {
  const skipped = (key: string) => !!a && ((key === "validate" && !a.contract) || (key === "drift" && !a.reference));
  const at = a?.stage ? ORDER.indexOf(a.stage) : -1;
  return Object.fromEntries(
    STEPS.map(({ key }) => {
      if (!a) return [key, "pending"];
      if (key === "upload") return [key, "completed"];
      if (skipped(key)) return [key, "skipped"];
      if (a.status === "completed") return [key, "completed"];
      const mine = ORDER.indexOf(key);
      if (a.status === "failed" || a.status === "cancelled") {
        // It stopped at the stage it reached. Without a stage it never started.
        const stopped = BEFORE_GATE.includes(a.stage ?? "") ? ORDER.indexOf("gate") : Math.max(at, 1);
        return [key, mine < stopped ? "completed" : mine === stopped ? "failed" : "pending"];
      }
      if (BEFORE_GATE.includes(a.stage ?? "") && key === "gate") return [key, "running"];
      return [key, mine < at ? "completed" : mine === at ? "running" : "pending"];
    }),
  );
}

const STEP_TONE: Record<StepState, string> = {
  completed: "border-good/40 text-good",
  running: "border-gold text-gold shadow-[0_10px_30px_-12px_rgb(255_194_75/0.6)]",
  pending: "border-holo/25 text-holo",
  failed: "border-bad/60 text-bad",
  skipped: "border-dashed border-soft/30 text-muted",
};
const STEP_WORD: Record<StepState, string> = { completed: "Done", running: "Running", pending: "Pending", failed: "Stopped", skipped: "Not used" };

export function WorkflowStep({ title, detail, icon: Icon, state }: { title: string; detail: string; icon: LucideIcon; state: StepState }) {
  const Badge = { completed: Check, running: Loader2, failed: AlertTriangle, pending: null, skipped: Minus }[state];
  return (
    <li className={cx("relative flex min-w-0 items-center gap-3 rounded-2xl border bg-aubergine/75 px-3.5 py-3 backdrop-blur-md transition-colors duration-500", STEP_TONE[state])}>
      <Icon aria-hidden size={26} strokeWidth={1.5} className="shrink-0" />
      <span className="min-w-0">
        <span className="block text-[14.5px] font-semibold leading-tight text-ink">{title}</span>
        <span className="mt-0.5 flex items-center gap-1 text-[13px] text-soft">
          {Badge && <Badge aria-hidden size={13} strokeWidth={2.6} className={cx(state === "running" && "animate-spin")} />}
          {state === "pending" ? detail : STEP_WORD[state]}
          {state === "pending" && <span className="sr-only">, pending</span>}
        </span>
      </span>
    </li>
  );
}

export function Workflow({ analysis, narrow }: { analysis: AnalysisSummary | null | undefined; narrow?: boolean }) {
  const states = stepStates(analysis);
  return (
    <ol aria-label="Analysis workflow" className={cx("grid grid-cols-2 gap-2.5 md:grid-cols-3", !narrow && "xl:grid-cols-6")}>
      {STEPS.map(({ key, ...step }) => <WorkflowStep key={key} {...step} state={states[key]!} />)}
    </ol>
  );
}

export function RunningPanel({ analysis }: { analysis: AnalysisSummary }) {
  const router = useRouter();
  const cancel = useAction(() => api(`/analyses/${analysis.id}/cancel`, { method: "POST" }));
  const stopped = analysis.status === "failed" || analysis.status === "cancelled";
  const retry = useAction(() => api<AnalysisSummary>(`/analyses/${analysis.id}/retry`, { method: "POST" }), (a) => router.push(`/reports/${a.id}`));
  return (
    <div className="glass glass-blur p-6" role="status">
      <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="font-serif text-[21px] font-semibold">
            {stopped ? (analysis.status === "failed" ? "The analysis failed" : "The analysis was cancelled") : analysis.status === "queued" ? "Waiting for a worker" : `Working: ${sentence(analysis.stage ?? "starting").toLowerCase()}`}
          </h2>
          <p className="mt-1 max-w-[65ch] text-soft">
            {stopped ? analysis.error_message ?? "It ended before producing a result." : analysis.status === "queued" ? "It starts as soon as the worker is free. You can leave this page." : "You can leave this page. The result is stored when it is ready."}
          </p>
        </div>
        {stopped
          ? <button className="btn btn-primary" disabled={retry.isPending} onClick={() => retry.mutate(undefined)}><RotateCcw size={16} /> Run it again</button>
          : <button className="btn btn-ghost" disabled={cancel.isPending || cancel.isSuccess} onClick={() => cancel.mutate(undefined)}><Square size={14} /> {cancel.isSuccess ? "Cancelling" : "Cancel"}</button>}
      </div>
      {(cancel.error ?? retry.error) && <InlineError message={(cancel.error ?? retry.error)!.message} />}
      <Workflow analysis={analysis} />
    </div>
  );
}

/* -------------------------------------------------------------- tables */

export const KIND_LABEL: Record<AnalysisKind, string> = { full: "Full analysis", validation: "Contract validation", drift: "Drift analysis", anomalies: "Anomaly detection", profile: "Profiling" };

export function AnalysesTable({ rows, compact, empty }: { rows: AnalysisSummary[]; compact?: boolean; empty?: ReactNode }) {
  const columns: Column<AnalysisSummary>[] = [
    { key: "dataset", header: "Dataset", sort: (a) => a.dataset.dataset_name, className: "whitespace-nowrap", cell: (a) => <Link className="font-medium hover:underline" href={`/reports/${a.id}`}>{a.dataset.dataset_name} <span className="text-soft">v{a.dataset.number}</span></Link> },
    { key: "kind", header: "Analysis type", sort: (a) => a.kind, cell: (a) => KIND_LABEL[a.kind] },
    { key: "score", header: compact ? "Score" : "Quality score", align: "right", sort: (a) => a.quality_score, cell: (a) => <span className="font-semibold">{score(a.quality_score)}</span> },
    { key: "decision", header: "Decision", sort: (a) => a.decision ?? a.status, cell: (a) => <StatusIndicator status={a.decision ?? a.status} /> },
    ...(compact ? [] : [
      { key: "contract", header: "Contract", cell: (a: AnalysisSummary) => (a.contract ? `${a.contract.name} v${a.contract.number}` : <span className="text-muted">None</span>) },
      { key: "reference", header: "Reference", cell: (a: AnalysisSummary) => (a.reference ? `${a.reference.dataset_name} v${a.reference.number}` : <span className="text-muted">None</span>) },
    ]),
    { key: "time", header: "Time", sort: (a) => a.created_at, cell: (a) => <span className="whitespace-nowrap text-soft">{ago(a.completed_at ?? a.created_at)}</span> },
    { key: "open", header: <span className="sr-only">Open</span>, align: "right", cell: (a) => <Link href={`/reports/${a.id}`} className="whitespace-nowrap text-gold underline decoration-gold/40 hover:decoration-gold">{compact ? "Details" : "View details"}<span className="sr-only"> of {a.dataset.dataset_name} v{a.dataset.number}</span></Link> },
  ];
  return <DataTable caption="Analyses" columns={columns} rows={rows} rowKey={(a) => a.id} empty={empty} />;
}

export function RuleResults({ results, maxHeight }: { results: RuleResult[]; maxHeight?: number }) {
  const [show, setShow] = useState<"fail" | "all">(results.some((r) => r.status === "fail") ? "fail" : "all");
  const rows = useMemo(() => {
    const rank = ["critical", "high", "medium", "low", "informational"];
    return results.filter((r) => show === "all" || r.status === "fail").toSorted((a, b) => a.status.localeCompare(b.status) || rank.indexOf(a.severity) - rank.indexOf(b.severity));
  }, [results, show]);
  const failed = results.filter((r) => r.status === "fail").length;
  return (
    <>
      <div className="mb-3 flex flex-wrap gap-2" role="group" aria-label="Rules shown">
        <button className="btn btn-ghost btn-sm" aria-pressed={show === "fail"} style={show === "fail" ? { borderColor: "var(--color-gold)" } : undefined} onClick={() => setShow("fail")}>Failed ({failed})</button>
        <button className="btn btn-ghost btn-sm" aria-pressed={show === "all"} style={show === "all" ? { borderColor: "var(--color-gold)" } : undefined} onClick={() => setShow("all")}>All rules ({results.length})</button>
      </div>
      <DataTable caption="Contract rules" rows={rows} rowKey={(r) => r.rule_id} maxHeight={maxHeight}
        empty={<EmptyState icon={CheckCircle2} title="Every rule passes" />}
        columns={[
          { key: "status", header: "Result", cell: (r) => <StatusIndicator status={r.status === "pass" ? "PASS" : "BLOCK"} label={r.status === "pass" ? "Pass" : "Fail"} /> },
          { key: "severity", header: "Severity", cell: (r) => <SeverityBadge severity={r.severity} /> },
          { key: "rule", header: "Rule", className: "min-w-[220px]", cell: (r) => <><span className="block font-medium">{r.expected}</span><span className="block font-mono text-[12.5px] text-muted">{r.rule_id}</span></> },
          { key: "actual", header: "Found", className: "min-w-[240px]", cell: (r) => (
            <>
              <span className="block">{r.actual}</span>
              {r.status === "fail" && r.evidence.length > 0 && <span className="mt-1 block text-[13px] text-soft">Rows {r.evidence.map((e) => String(e.row)).join(", ")}{"value" in r.evidence[0]! && `: ${r.evidence.map((e) => (e.value === null ? "missing" : String(e.value))).join(", ")}`}</span>}
              {r.recommendation && <span className="mt-1 block text-[13px] text-gold">{r.recommendation}</span>}
            </>
          ) },
        ]} />
    </>
  );
}

/* ------------------------------------------------------------ findings */

export function Findings({ items, empty }: { items: Finding[]; empty: string }) {
  if (!items.length) return <p className="py-3 text-soft">{empty}</p>;
  return (
    <ul className="divide-y divide-holo/12">
      {items.map((f) => (
        <li key={f.check} className="flex flex-wrap items-start gap-x-3 gap-y-1 py-2.5">
          <SeverityBadge severity={f.severity} />
          <span className="min-w-[200px] flex-1">
            {f.message}
            <span className="block font-mono text-[12.5px] text-muted">{f.evidence}</span>
          </span>
        </li>
      ))}
    </ul>
  );
}

export function Explanations({ items }: { items: Explanation[] }) {
  if (!items.length) return <p className="text-soft">Nothing needs explaining: no rule failed and nothing changed materially.</p>;
  return (
    <div className="space-y-2.5">
      {items.map((e, i) => (
        <details key={`${e.source}${i}`} open={i < 2} className="group rounded-2xl border border-holo/18 bg-midnight/40 px-4 py-3">
          <summary className="flex list-none items-start gap-3">
            <SeverityBadge severity={e.severity} />
            <span className="flex-1 font-medium">{e.headline}</span>
            <span aria-hidden className="text-soft transition-transform group-open:rotate-90">›</span>
          </summary>
          <div className="grid grid-cols-1 gap-5 pb-1 pt-4 md:grid-cols-3">
            {([["Observed", e.observed], ["Possible causes, not verified", e.possible_causes], ["Next steps", e.next_steps]] as const).filter(([, list]) => list.length).map(([title, list]) => (
              <div key={title}>
                <h4 className="mb-1.5 text-[13.5px] font-semibold text-gold">{title}</h4>
                <ul className="space-y-1.5 text-[14.5px] text-soft">{list.map((x) => <li key={x}>{x}</li>)}</ul>
              </div>
            ))}
          </div>
          <p className="mt-3 font-mono text-[12.5px] text-muted">Source: {e.source}</p>
        </details>
      ))}
    </div>
  );
}

export function ReportDownloads({ id }: { id: string }) {
  return (
    <>
      {[["html", "HTML"], ["markdown", "Markdown"], ["json", "JSON"]].map(([format, label]) => (
        <a key={format} className="btn btn-ghost btn-sm" href={`/api/v1/analyses/${id}/report?format=${format}&download=true`} download><Download size={14} /> {label}</a>
      ))}
    </>
  );
}

