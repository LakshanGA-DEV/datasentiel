"use client";

import { Activity, AlertTriangle, ArrowRight, Ban, Boxes, CheckCircle2, Layers, Plus, ShieldCheck, Sparkles, UploadCloud } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { DimensionBars, DriftChart, QualityGauge, QualityTrend, SeriesLegend } from "@/components/charts";
import { AnalysesTable, AnalysisDialog, Workflow } from "@/components/features/analysis";
import { EmptyState, ErrorState, Facts, GlassPanel, InlineError, LoadingState, MetricCard, StatusIndicator, useToast } from "@/components/ui";
import { api, type Dataset, type Overview, type QualityScore } from "@/lib/api";
import { ago, fixed, integer, percent } from "@/lib/format";
import { useAction, useCanEdit, useMe, useOverview } from "@/lib/hooks";

const added = (count: number, days: number) => (count ? `+${integer(count)} / ${days} d` : undefined);
const part = (count: number, total: number) => (total ? percent(count / total, 0) : undefined);

function FirstSteps() {
  const router = useRouter();
  const toast = useToast();
  const canEdit = useCanEdit();
  const samples = useAction(() => api<Dataset[]>("/samples", { method: "POST" }), (created) => {
    toast("Sample datasets loaded. Profiling has started.");
    router.push(`/datasets/${created[0]!.id}`);
  });
  return (
    <GlassPanel>
      <EmptyState icon={Sparkles} title="Bring in your first dataset" action={canEdit && (
        <>
          <Link href="/datasets/new" className="btn btn-primary"><UploadCloud size={17} /> Upload a dataset</Link>
          <button className="btn btn-ghost" disabled={samples.isPending} onClick={() => samples.mutate(undefined)}>{samples.isPending ? "Loading samples" : "Load sample datasets"}</button>
        </>
      )}>
        Upload a CSV or Parquet file, or load the synthetic samples to see a healthy, a drifted and a broken version of the same data. The samples are analysed like any other upload.
      </EmptyState>
      {samples.error && <InlineError message={samples.error.message} />}
    </GlassPanel>
  );
}

const DISMISSED = "ds:first-steps";

/** What is left to do before the gate can judge fully. Disappears when done or dismissed. */
function NextSteps({ data }: { data: Overview }) {
  const canEdit = useCanEdit();
  const [hidden, setHidden] = useState(() => { try { return localStorage.getItem(DISMISSED) === "yes"; } catch { return false; } });
  const s = data.setup;
  const steps: { done: boolean; title: string; text: string; href: string; action: string }[] = [
    { done: s.dataset, title: "Upload a dataset", text: "Its profile appears by itself.", href: "/datasets/new", action: "Upload" },
    { done: s.contract, title: "Give it a contract", text: "Draft the rules from data you trust, then review them.", href: "/contracts", action: "Contracts" },
    { done: s.baseline, title: "Set a baseline version", text: "New versions are compared with it to find drift.", href: "/datasets", action: "Datasets" },
    { done: s.analysis, title: "Run a full analysis", text: "The quality gate answers pass, warning or block.", href: "/reports", action: "Reports" },
    { done: s.api_key, title: "Connect your pipeline", text: "An API key lets CI stop bad data on its own.", href: "/developer?tab=keys", action: "Create a key" },
  ];
  const left = steps.filter((x) => !x.done).length;
  if (!canEdit || hidden || !left) return null;
  const next = steps.find((x) => !x.done);
  return (
    <GlassPanel title={`First steps: ${steps.length - left} of ${steps.length} done`} actions={
      <button className="btn btn-ghost btn-sm" onClick={() => { setHidden(true); try { localStorage.setItem(DISMISSED, "yes"); } catch { /* It comes back next time. */ } }}>Hide</button>}>
      <ol className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-5">
        {steps.map((x, i) => (
          <li key={x.title} className={`flex flex-col rounded-2xl border px-4 py-3.5 ${x === next ? "border-gold/60 bg-midnight/60" : "border-holo/20 bg-midnight/35"}`}>
            <span className="flex items-center gap-2 font-medium">{x.done ? <CheckCircle2 aria-label="Done" size={18} className="shrink-0 text-good" /> : <span className="tabular grid size-[18px] shrink-0 place-items-center rounded-full border border-holo/50 text-[12px] text-soft">{i + 1}</span>}{x.title}</span>
            <span className="mt-1.5 flex-1 text-[14px] text-soft">{x.text}</span>
            {!x.done && <Link href={x.href} className="mt-2.5 text-[14.5px] text-gold underline decoration-gold/40 hover:decoration-gold">{x.action}</Link>}
          </li>
        ))}
      </ol>
    </GlassPanel>
  );
}

function Health({ data }: { data: Overview }) {
  const latest = data.latest_quality;
  return (
    <GlassPanel title="Dataset health" hint="Scores of the most recent full analysis. Dimensions without evidence are left out and shown as such."
      actions={latest && <Link href={`/reports/${latest.analysis.id}`} className="btn btn-ghost btn-sm">{latest.analysis.dataset.dataset_name} v{latest.analysis.dataset.number} <ArrowRight size={14} /></Link>}>
      {latest ? (
        <div className="flex flex-col items-center gap-5 md:flex-row md:gap-7">
          <div className="flex flex-col items-center gap-2.5">
            <QualityGauge value={latest.analysis.quality_score} coverage={(latest.scores as QualityScore).coverage} />
            {latest.analysis.decision && <StatusIndicator status={latest.analysis.decision} />}
          </div>
          <div className="w-full min-w-0 flex-1">
            <DimensionBars scores={latest.scores as QualityScore} />
            {(latest.scores as QualityScore).warning && <p className="mt-3 text-[14px] text-[#ffc0c6]">{(latest.scores as QualityScore).warning}</p>}
          </div>
        </div>
      ) : <EmptyState title="No full analysis yet">Run a full analysis to see how a dataset scores on six dimensions.</EmptyState>}
    </GlassPanel>
  );
}

function Drift({ data }: { data: Overview }) {
  const d = data.latest_drift;
  const feature = d?.top_feature as Parameters<typeof DriftChart>[0]["feature"] | null | undefined;
  return (
    <GlassPanel title="Drift overview" hint="The numeric feature that changed most in the latest comparison."
      actions={d && <Link href={`/drift?analysis=${d.analysis.id}`} className="btn btn-ghost btn-sm">Investigate <ArrowRight size={14} /></Link>}>
      {d ? (
        <div className="grid grid-cols-1 gap-5 md:grid-cols-[minmax(0,1fr)_212px]">
          {feature ? (
            <div className="min-w-0">
              <div className="mb-2 flex flex-wrap items-center justify-between gap-2"><span className="font-medium">{feature.feature}</span><SeriesLegend reference={`Reference (v${d.analysis.reference?.number})`} current={`Current (v${d.analysis.dataset.number})`} /></div>
              <DriftChart feature={feature} height={196} />
            </div>
          ) : <p className="self-center text-soft">No feature had enough data to draw.</p>}
          <div className="self-center rounded-2xl border border-holo/20 bg-midnight/50 px-4 py-3.5">
            <Facts columns="grid-cols-2 md:grid-cols-1" items={[
              ["Drift status", <StatusIndicator key="s" status={d.classification} />],
              ["Drifted features", `${d.drifted} of ${d.compared}`],
              ["Broken relations", integer(d.relations_changed)],
              ["Highest PSI", fixed(d.max_psi)],
              ["Highest KS statistic", fixed(d.max_ks)],
            ]} />
          </div>
        </div>
      ) : <EmptyState title="Nothing compared yet">Choose a reference version when you start an analysis to see how the data moved.</EmptyState>}
    </GlassPanel>
  );
}

export default function CommandCenter() {
  const router = useRouter();
  const me = useMe();
  const canEdit = useCanEdit();
  const [days, setDays] = useState(30);
  const [open, setOpen] = useState(false);
  const overview = useOverview(days);
  const data = overview.data;
  const total = data?.datasets.total ?? 0;
  const latestRun = data?.recent.find((a) => a.kind === "full") ?? data?.recent[0];
  return (
    <>
      <div className="flex min-h-[268px] flex-wrap items-end justify-between gap-6 pb-7 pt-8">
        <div className="max-w-[660px]">
          <p className="text-[16px]">Welcome back, {me.data?.user.name}</p>
          <h1 className="mt-2 font-serif text-[36px] font-semibold leading-[1.08] tracking-[-0.015em] sm:text-[43px]">
            Trust Your Data <span className="block text-gold">Before It Trains Your Models</span>
          </h1>
          <p className="mt-3 max-w-[50ch] text-[16px] text-[#e2d5ea]">Validate, monitor, and ensure the reliability of your datasets with statistical intelligence, quality gates, and drift analysis.</p>
          <div className="mt-5 flex flex-wrap gap-3">
            {canEdit && <button className="btn btn-primary !min-h-[44px] !px-6" onClick={() => setOpen(true)}>New analysis <Plus size={18} /></button>}
            <Link href="/datasets" className="btn btn-ghost !min-h-[44px] !px-6 backdrop-blur-md">Explore datasets <ArrowRight size={17} /></Link>
          </div>
        </div>
        <select aria-label="Time range" className="field !w-auto !rounded-full !pl-4 backdrop-blur-md" value={days} onChange={(e) => setDays(Number(e.target.value))}>
          {[7, 30, 90, 365].map((d) => <option key={d} value={d}>Last {d} days</option>)}
        </select>
      </div>
      <AnalysisDialog open={open} onOpenChange={setOpen} onStarted={(a) => router.push(`/reports/${a.id}`)} />

      {overview.error && !data ? <GlassPanel><ErrorState error={overview.error} retry={() => void overview.refetch()} /></GlassPanel> : !data ? <GlassPanel><LoadingState rows={7} /></GlassPanel> : (
        <div className="space-y-5">
          <div className="grid grid-cols-2 gap-3.5 md:grid-cols-3 2xl:grid-cols-6">
            <MetricCard icon={Layers} label="Datasets" value={integer(total)} note={added(data.datasets.new_in_range, days)} href="/datasets" />
            <MetricCard icon={Boxes} label="Versions" value={integer(data.versions.total)} note={added(data.versions.new_in_range, days)} />
            <MetricCard icon={Activity} label="Analyses" value={integer(data.analyses.total)} note={added(data.analyses.new_in_range, days)} href="/reports" />
            <MetricCard icon={ShieldCheck} label="Healthy" value={integer(data.healthy)} note={part(data.healthy, total)} tone="good" href="/datasets?status=healthy" />
            <MetricCard icon={AlertTriangle} label="Needs attention" value={integer(data.attention)} note={part(data.attention, total)} tone="gold" href="/datasets?status=attention" />
            <MetricCard icon={Ban} label="Blocked" value={integer(data.blocked)} note={part(data.blocked, total)} tone="bad" href="/datasets?status=blocked" />
          </div>
          {total === 0 ? <FirstSteps /> : (
            <>
              <NextSteps data={data} />
              <div className="grid grid-cols-1 gap-5 xl:grid-cols-2"><Health data={data} /><Drift data={data} /></div>
              <section aria-label="Latest run">
                <Workflow analysis={latestRun} />
                <p className="mt-2 text-[13.5px] text-soft">{latestRun ? <>Latest run: <Link className="underline" href={`/reports/${latestRun.id}`}>{latestRun.dataset.dataset_name} v{latestRun.dataset.number}</Link>, {ago(latestRun.created_at)}.</> : "No analysis has run yet."}</p>
              </section>
              <div className="grid grid-cols-1 gap-5 xl:grid-cols-[minmax(0,1.12fr)_minmax(0,1fr)]">
                <GlassPanel title="Recent analyses" actions={<Link href="/reports" className="btn btn-ghost btn-sm">View all <ArrowRight size={14} /></Link>}>
                  <AnalysesTable compact rows={data.recent.slice(0, 6)} empty={<EmptyState title="No analyses yet" action={canEdit && <button className="btn btn-primary" onClick={() => setOpen(true)}>New analysis</button>}>Profiling runs by itself after each upload. Start an analysis to get a decision.</EmptyState>} />
                </GlassPanel>
                <GlassPanel title="Quality trend" hint="Each point is one completed analysis. Select a point to open its report.">
                  {data.trend.length ? <QualityTrend points={data.trend} onSelect={(id) => router.push(`/reports/${id}`)} height={258} /> : <EmptyState title="No scores in this period">Choose a longer time range or run an analysis.</EmptyState>}
                </GlassPanel>
              </div>
              <div className="grid grid-cols-1 gap-5 lg:grid-cols-3">
                <GlassPanel title="Score distribution" hint="Latest score of each evaluated dataset.">
                  <ul className="space-y-2.5">
                    {data.score_buckets.toReversed().map((b) => {
                      const { label, count } = b as { label: string; count: number };
                      const most = Math.max(1, ...data.score_buckets.map((x) => (x as { count: number }).count));
                      return <li key={label} className="grid grid-cols-[62px_1fr_28px] items-center gap-3"><span className="tabular text-soft">{label}</span><span aria-hidden className="h-2 rounded-full bg-[#3b2650]"><span className="block h-full rounded-full bg-[#b26bf8]" style={{ width: `${(count / most) * 100}%` }} /></span><span className="tabular text-right">{count}</span></li>;
                    })}
                  </ul>
                </GlassPanel>
                <GlassPanel title="Drift alerts">
                  {data.drift_alerts.length ? <ul className="space-y-3">{data.drift_alerts.map((a) => <li key={a.id}><Link href={`/drift?analysis=${a.id}`} className="font-medium hover:underline">{a.dataset.dataset_name} v{a.dataset.number}</Link><span className="block text-[13.5px] text-soft">Compared with v{a.reference?.number}, {ago(a.completed_at)}</span></li>)}</ul> : <p className="text-soft">No comparison in this period found drift.</p>}
                </GlassPanel>
                <GlassPanel title="System activity">
                  <p className="mb-3 text-[14px] text-soft">{data.queue.running} running, {data.queue.queued} waiting, {data.queue.failed_in_range} failed in {days} days.</p>
                  <ul className="space-y-2.5">{data.activity.slice(0, 5).map((e) => <li key={e.id} className="text-[14.5px]"><span className="block">{e.summary}</span><span className="text-[13px] text-muted">{e.actor}, {ago(e.created_at)}</span></li>)}</ul>
                </GlassPanel>
              </div>
            </>
          )}
        </div>
      )}
    </>
  );
}
