"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { DimensionBars, QualityGauge } from "@/components/charts";
import { Explanations, Findings, KIND_LABEL, ReportDownloads, RuleResults, RunningPanel, Workflow } from "@/components/features/analysis";
import { AnomalyWorkspace } from "@/components/features/anomalies";
import { LabelWorkspace } from "@/components/features/labels";
import { DriftWorkspace } from "@/components/features/drift";
import { CopyButton } from "@/components/ui/code";
import { ErrorState, Facts, GlassPanel, LoadingState, PageHeader, StatusIndicator, TabPanel, Tabs } from "@/components/ui";
import { dateTime, integer, plural } from "@/lib/format";
import { useAnalysis, useUrlState } from "@/lib/hooks";

export default function ReportPage() {
  const { id } = useParams<{ id: string }>();
  const [params, setParams] = useUrlState();
  const { analysis: a, summary, error, isLoading, refetch } = useAnalysis(id);
  const back = { href: "/reports", label: "All reports" };
  if (error) return <><PageHeader title="Quality report" back={back} /><GlassPanel><ErrorState error={error} retry={refetch} /></GlassPanel></>;
  if (!summary || isLoading) return <div className="pt-14"><LoadingState rows={8} /></div>;
  const heading = <><Link href={`/datasets/${summary.dataset.dataset_id}`} className="decoration-holo/60 hover:underline">{summary.dataset.dataset_name}</Link> <span className="text-gold">v{summary.dataset.number}</span></>;
  if (!a) return <><PageHeader title={heading} description={KIND_LABEL[summary.kind]} back={back} /><RunningPanel analysis={summary} /></>;
  const r = a.result;
  if (!r) return <><PageHeader title={heading} description="Profiling run" back={back} /><GlassPanel><p>This run only computed the profile. <Link className="text-gold underline" href={`/profiling?dataset=${a.dataset.dataset_id}&version=${a.dataset.version_id}`}>Open the profile</Link></p></GlassPanel></>;
  const { decision, scores, validation, drift, anomalies, labels } = r;
  const tabs = [
    { value: "summary", label: "Summary" },
    ...(validation ? [{ value: "contract", label: `Contract (${validation.failed} failed)` }] : []),
    ...(drift ? [{ value: "drift", label: `Drift (${drift.significant_features.length + drift.potential_features.length})` }] : []),
    ...(anomalies ? [{ value: "anomalies", label: `Anomalies (${integer(anomalies.anomalous_rows)})` }] : []),
    ...(labels ? [{ value: "labels", label: labels.reliability === "none" ? "Labels" : `Labels (${integer(labels.suspects)})` }] : []),
    { value: "provenance", label: "Provenance" },
  ];
  return (
    <>
      <PageHeader title={heading} back={back} description={`${KIND_LABEL[a.kind]}, finished ${dateTime(a.completed_at)}`} actions={<ReportDownloads id={a.id} />} />
      <GlassPanel className="mb-5">
        <div className="flex flex-col items-center gap-7 lg:flex-row">
          <QualityGauge value={decision.quality_score} coverage={decision.score_coverage} size={206} />
          <div className="w-full min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-3"><StatusIndicator status={decision.status} className="!px-4 !py-1 !text-[17px]" /><p className="text-[17px]">{decision.summary}</p></div>
            {scores.warning && <p className="mt-3 rounded-xl border border-bad/45 bg-[#4d1124]/60 px-3.5 py-2 text-[#ffd0d4]">{scores.warning}</p>}
            <div className="mt-5"><Workflow analysis={a} narrow /></div>
          </div>
        </div>
      </GlassPanel>
      <Tabs label="Report sections" value={params.get("tab") ?? "summary"} onChange={(t) => setParams({ tab: t === "summary" ? null : t })} tabs={tabs}>
        <TabPanel value="summary">
          <div className="grid grid-cols-1 gap-5 xl:grid-cols-2">
            {!!r.summary?.length && (
              <GlassPanel title="In plain words" className="xl:col-span-2">
                <p className="text-[17px] font-medium">{r.summary[0]}</p>
                <ul className="mt-3 list-disc space-y-1.5 pl-5 text-soft marker:text-gold">{r.summary.slice(1).map((line) => <li key={line}>{line}</li>)}</ul>
              </GlassPanel>
            )}
            <GlassPanel title={`Blocking violations (${decision.blocking.length})`} className={decision.blocking.length ? undefined : "self-start"}><Findings items={decision.blocking} empty="Nothing blocks this dataset." /></GlassPanel>
            <GlassPanel title={`Warnings (${decision.warnings.length})`} className={decision.warnings.length ? undefined : "self-start"}><Findings items={decision.warnings} empty="No warnings." /></GlassPanel>
            <GlassPanel title="Score breakdown" hint="The overall score is the sum of the points. Weights of dimensions without evidence are spread over the others." className="xl:col-span-2"><DimensionBars detailed scores={scores} /></GlassPanel>
            <GlassPanel title="Explanations and next steps" className="xl:col-span-2" hint="Written by fixed templates from the measured results. No language model is involved."><Explanations items={r.explanations} /></GlassPanel>
            <GlassPanel title={`Passing checks (${decision.passed.length})`} className="self-start"><details><summary className="text-gold underline">Show {plural(decision.passed.length, "check")}</summary><ul className="mt-3 space-y-1.5 text-soft">{decision.passed.map((f) => <li key={f.check}>{f.message}</li>)}</ul></details></GlassPanel>
            <GlassPanel title={`Ignored by policy (${decision.ignored.length})`} className="self-start"><Findings items={decision.ignored} empty="The policy ignored nothing." /></GlassPanel>
          </div>
        </TabPanel>
        {validation && <TabPanel value="contract"><GlassPanel title={`${a.contract?.name} v${a.contract?.number}`}><RuleResults results={validation.results} /></GlassPanel></TabPanel>}
        {drift && <TabPanel value="drift"><DriftWorkspace drift={drift} analysis={a} explanations={r.explanations} /></TabPanel>}
        {anomalies && <TabPanel value="anomalies"><AnomalyWorkspace anomalies={anomalies} datasetId={a.dataset.dataset_id} /></TabPanel>}
        {labels && <TabPanel value="labels"><LabelWorkspace labels={labels} /></TabPanel>}
        <TabPanel value="provenance">
          <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
            <GlassPanel title="What this decision rests on">
              <Facts columns="grid-cols-1" items={[
                ["Dataset", `${a.dataset.dataset_name} v${a.dataset.number}`],
                ["Content hash", <code key="h" className="break-all font-mono text-[13.5px]">{a.dataset.sha256}</code>],
                ["Reference", a.reference ? <>{a.reference.dataset_name} v{a.reference.number}<code key="r" className="block break-all font-mono text-[13.5px] text-soft">{a.reference.sha256}</code></> : "None"],
                ["Contract", a.contract ? `${a.contract.name} v${a.contract.number}` : "None"],
                ["Policy", a.policy ? `${a.policy.name} v${a.policy.number}` : "None"],
                ["Engine version", a.engine_version],
                ["Clock for freshness rules", dateTime(a.as_of)],
                ["Decision hash", <code key="d" className="break-all font-mono text-[13.5px]">{decision.decision_hash}</code>],
              ]} />
              <p className="mt-4 text-[13.5px] text-muted">The same data, contract, policy and configuration give the same decision hash.</p>
            </GlassPanel>
            <GlassPanel title="Configuration" actions={<CopyButton text={JSON.stringify(a.config, null, 2)} />}><pre tabIndex={0} aria-label="Configuration" className="max-h-[480px] overflow-auto font-mono text-[13px] text-soft">{JSON.stringify(a.config, null, 2)}</pre></GlassPanel>
          </div>
        </TabPanel>
      </Tabs>
    </>
  );
}
