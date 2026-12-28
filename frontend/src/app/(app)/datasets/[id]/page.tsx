"use client";

import { FilePlus2, GitCompareArrows, Play, Star, UploadCloud } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { DimensionBars, QualityGauge } from "@/components/charts";
import { AnalysesTable, AnalysisDialog, Findings, RuleResults } from "@/components/features/analysis";
import { DriftWorkspace } from "@/components/features/drift";
import { HistoryWorkspace } from "@/components/features/history";
import { LineageGraph } from "@/components/features/lineage";
import { RemovalActions } from "@/components/features/removal";
import { DatasetFacts, ProfileWorkspace } from "@/components/features/profile";
import { DataTable, EmptyState, ErrorState, Facts, Field, GlassPanel, InlineError, Loaded, LoadingState, PageHeader, SeverityBadge, StatusIndicator, TabPanel, Tabs, useToast } from "@/components/ui";
import { api, type AnalysisKind, type Contract, type Dataset, type Lineage, type Preview, type VersionSummary } from "@/lib/api";
import { bytes, dateTime, integer, plural, sentence, shortHash } from "@/lib/format";
import { useAction, useAnalyses, useAnalysis, useCanEdit, useContracts, useDataset, usePolicies, useProfile, useUrlState, useVersion, useVersions } from "@/lib/hooks";

const TABS = ["overview", "schema", "profiling", "quality", "drift", "history", "versions", "lineage"].map((value) => ({ value, label: sentence(value) }));

function ReleaseSettings({ dataset, versions }: { dataset: Dataset; versions: VersionSummary[] }) {
  const toast = useToast();
  const canEdit = useCanEdit();
  const contracts = useContracts();
  const policies = usePolicies();
  const latest = useVersion(dataset.latest_version?.id);
  const save = useAction((body: Partial<Dataset>) => api<Dataset>(`/datasets/${dataset.id}`, { method: "PATCH", body }), () => toast("Release settings saved."));
  const draft = useAction(async () => {
    const contract = await api<Contract>(`/dataset-versions/${dataset.latest_version!.id}/contract-draft`, { method: "POST" });
    await api(`/datasets/${dataset.id}`, { method: "PATCH", body: { contract_id: contract.id } });
    return contract;
  }, (c) => toast(`${c.name} drafted with ${c.latest.body.rules.length} rules. Review it before relying on it.`));
  const pick = (key: "contract_id" | "policy_id" | "baseline_version_id" | "target_column") => (e: React.ChangeEvent<HTMLSelectElement>) => save.mutate({ [key]: e.target.value || null });
  return (
    <GlassPanel title="Release settings" hint="Used by every analysis of this dataset that does not say otherwise, including the SDK and CI.">
      <div className="space-y-4">
        <Field label="Contract">{(p) => <select {...p} disabled={!canEdit} className="field" value={dataset.contract_id ?? ""} onChange={pick("contract_id")}><option value="">No contract</option>{contracts.data?.items.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select>}</Field>
        {!dataset.contract_id && canEdit && <button className="btn btn-ghost btn-sm" disabled={draft.isPending} onClick={() => draft.mutate(undefined)}><FilePlus2 size={15} /> Draft a contract from v{dataset.latest_version?.number}</button>}
        <Field label="Baseline version">{(p) => <select {...p} disabled={!canEdit} className="field" value={dataset.baseline_version_id ?? ""} onChange={pick("baseline_version_id")}><option value="">No baseline</option>{versions.map((v) => <option key={v.id} value={v.id}>v{v.number}</option>)}</select>}</Field>
        <Field label="Label column">{(p) => <select {...p} disabled={!canEdit} className="field" value={dataset.target_column ?? ""} onChange={pick("target_column")}><option value="">No label</option>{latest.data?.ingest.columns.map((c) => <option key={c.name}>{c.name}</option>)}</select>}</Field>
        <Field label="Policy">{(p) => <select {...p} disabled={!canEdit} className="field" value={dataset.policy_id ?? ""} onChange={pick("policy_id")}><option value="">Workspace default</option>{policies.data?.items.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select>}</Field>
        {(save.error ?? draft.error) && <InlineError message={(save.error ?? draft.error)!.message} />}
      </div>
    </GlassPanel>
  );
}

function PreviewTable({ versionId }: { versionId: string }) {
  const [offset, setOffset] = useState(0);
  const preview = useQuery({ queryKey: ["preview", versionId, offset], queryFn: () => api<Preview>(`/dataset-versions/${versionId}/preview?limit=20&offset=${offset}`), placeholderData: (previous) => previous });
  return (
    <Loaded query={preview}>
      {(p) => (
        <>
          <div className="overflow-auto" tabIndex={0} role="region" aria-label="Rows">
            <table className="w-full text-left text-[14px]"><thead><tr><th scope="col" className="px-3 pb-2 text-right font-medium text-muted">Row</th>{p.columns.map((c) => <th key={c} scope="col" className="whitespace-nowrap px-3 pb-2 font-semibold text-soft">{c}</th>)}</tr></thead>
              <tbody>{p.rows.map((row, i) => <tr key={i} className="border-t border-holo/12"><td className="px-3 py-1.5 text-right text-muted">{integer(p.offset + i + 1)}</td>{p.columns.map((c) => <td key={c} className="max-w-[240px] truncate whitespace-nowrap px-3 py-1.5">{row[c] == null ? <span className="text-coral">missing</span> : String(row[c])}</td>)}</tr>)}</tbody></table>
          </div>
          <div className="mt-3 flex items-center justify-between text-soft">
            <span className="tabular text-sm">Rows {integer(offset + 1)}–{integer(offset + p.rows.length)} of {integer(p.total_rows)}</span>
            <span className="flex gap-2"><button className="btn btn-ghost btn-sm" disabled={!offset} onClick={() => setOffset(Math.max(0, offset - 20))}>Previous</button><button className="btn btn-ghost btn-sm" disabled={offset + 20 >= p.total_rows} onClick={() => setOffset(offset + 20)}>Next</button></span>
          </div>
        </>
      )}
    </Loaded>
  );
}

export default function DatasetPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const canEdit = useCanEdit();
  const [params, setParams] = useUrlState();
  const dataset = useDataset(id);
  const versions = useVersions(id);
  const analyses = useAnalyses({ dataset_id: id });
  const [dialog, setDialog] = useState<AnalysisKind | null>(null);
  const tab = params.get("tab") ?? "overview";
  const versionId = params.get("version") ?? dataset.data?.latest_version?.id;
  const version = useVersion(versionId);
  const profile = useProfile(versionId);
  const done = analyses.data?.items.filter((a) => a.status === "completed" && a.dataset.version_id === versionId) ?? [];
  const judged = done.find((a) => a.kind === "full" || a.kind === "validation");
  const drifted = done.find((a) => a.reference);
  const quality = useAnalysis(tab === "overview" || tab === "quality" ? judged?.id : null);
  const drift = useAnalysis(tab === "drift" ? drifted?.id : null);
  const lineage = useQuery({ queryKey: ["lineage", id], queryFn: () => api<Lineage>(`/datasets/${id}/lineage`), enabled: tab === "lineage" });

  if (dataset.error) return <><PageHeader title="Dataset" back={{ href: "/datasets", label: "All datasets" }} /><GlassPanel><ErrorState error={dataset.error} /></GlassPanel></>;
  if (!dataset.data) return <div className="pt-14"><LoadingState rows={8} /></div>;
  const d = dataset.data;
  const list = versions.data?.items ?? [];
  const run = (kind: AnalysisKind) => canEdit && <button className="btn btn-primary" onClick={() => setDialog(kind)}><Play size={16} /> Run it now</button>;
  return (
    <>
      <PageHeader back={{ href: "/datasets", label: "All datasets" }} title={<span className="flex flex-wrap items-center gap-x-4 gap-y-1">{d.name} <StatusIndicator status={d.status} className="font-sans" /></span>}
        description={d.archived_at ? "This dataset is archived. Restore it to add versions or run analyses." : d.description || `Project ${d.project}`}
        actions={
          <>
            <select aria-label="Version shown" className="field !w-auto" value={versionId ?? ""} onChange={(e) => setParams({ version: e.target.value })}>{list.map((v) => <option key={v.id} value={v.id}>v{v.number}{v.id === d.latest_version?.id ? " (latest)" : ""}</option>)}</select>
            {canEdit && !d.archived_at && <Link className="btn btn-ghost" href={`/datasets/new?dataset=${d.id}`}><UploadCloud size={17} /> New version</Link>}
            {canEdit && !d.archived_at && <button className="btn btn-primary" onClick={() => setDialog("full")}><Play size={16} /> Analyze</button>}
          </>
        } />
      <AnalysisDialog open={!!dialog} onOpenChange={(open) => !open && setDialog(null)} datasetId={d.id} versionId={versionId} kind={dialog ?? "full"} onStarted={(a) => router.push(`/reports/${a.id}`)} />
      <Tabs label="Dataset sections" value={tab} onChange={(t) => setParams({ tab: t === "overview" ? null : t })} tabs={TABS}>
        <TabPanel value="overview">
          <div className="grid grid-cols-1 gap-5 xl:grid-cols-[minmax(0,1.7fr)_minmax(320px,1fr)]">
            <div className="min-w-0 space-y-5">
              <GlassPanel title="Quality">
                {quality.analysis?.result ? (
                  <div className="flex flex-col items-center gap-6 md:flex-row"><QualityGauge value={quality.analysis.quality_score} coverage={quality.analysis.result.scores.coverage} /><DimensionBars scores={quality.analysis.result.scores} /></div>
                ) : quality.isLoading ? <LoadingState /> : <EmptyState title={`v${version.data?.number ?? ""} has not been evaluated`} action={run("full")}>A full analysis checks the contract, compares it with the baseline and applies the quality gate.</EmptyState>}
              </GlassPanel>
              <GlassPanel title={`Contents of v${version.data?.number ?? ""}`}>
                {version.data && <Facts columns="grid-cols-2 md:grid-cols-4" items={[
                  ["File", version.data.filename], ["Size", bytes(version.data.size_bytes)], ["Rows", integer(version.data.row_count)], ["Columns", integer(version.data.column_count)],
                  ["Uploaded", dateTime(version.data.created_at)], ["Source", version.data.source || "Not given"],
                  ["Content hash", <code key="h" className="font-mono text-[13.5px]" title={version.data.sha256}>{shortHash(version.data.sha256)}</code>], ["Schema fingerprint", <code key="s" className="font-mono text-[13.5px]" title={version.data.schema_fingerprint}>{shortHash(version.data.schema_fingerprint)}</code>],
                ]} />}
                {!!version.data?.ingest.issues.length && <ul className="mt-5 space-y-2 border-t border-holo/15 pt-4">{version.data.ingest.issues.map((i) => <li key={`${i.code}${i.column}`} className="flex items-start gap-3"><SeverityBadge severity={i.severity} /> {i.message}</li>)}</ul>}
              </GlassPanel>
              <GlassPanel title="Rows">{versionId && <PreviewTable key={versionId} versionId={versionId} />}</GlassPanel>
            </div>
            <div className="min-w-0 space-y-5">
              <ReleaseSettings dataset={d} versions={list} />
              <GlassPanel title="Profile"><Loaded query={profile}>{(p) => <div className="space-y-4"><DatasetFacts profile={p} /><button className="btn btn-ghost btn-sm" onClick={() => setParams({ tab: "profiling" })}>Explore columns</button></div>}</Loaded></GlassPanel>
              {canEdit && (
                <GlassPanel title="Remove this dataset" hint="Archiving hides it and can be undone. Erasing deletes the files and every analysis for good, and only an owner can do it.">
                  <div className="flex flex-wrap gap-2.5"><RemovalActions dataset={d} onErased={() => router.push("/datasets")} /></div>
                </GlassPanel>
              )}
            </div>
          </div>
        </TabPanel>
        <TabPanel value="schema">
          <GlassPanel title={`Schema of v${version.data?.number ?? ""}`}>
            <Loaded query={version}>{(v) => <DataTable caption="Schema" rows={v.ingest.columns} rowKey={(c) => c.name} columns={[
              { key: "name", header: "Column", sort: (c) => c.name, cell: (c) => <span className="font-medium">{c.name}{c.original_name != null && <span className="block text-[13px] font-normal text-gold">{c.original_name ? `Named “${c.original_name}” in the file` : "Had no name in the file"}</span>}</span> },
              { key: "type", header: "Type", sort: (c) => c.logical_type, cell: (c) => sentence(c.logical_type) },
              { key: "stored", header: "Stored as", cell: (c) => <code className="font-mono text-[13.5px] text-soft">{c.physical_type}</code> },
              { key: "null", header: "Missing values", cell: (c) => (c.all_missing ? "All" : c.nullable ? "Some" : "None") },
              { key: "bad", header: "Unreadable", align: "right", sort: (c) => c.invalid_count ?? 0, cell: (c) => integer(c.invalid_count) },
            ]} />}</Loaded>
          </GlassPanel>
        </TabPanel>
        <TabPanel value="profiling"><Loaded query={profile} rows={8}>{(p) => <ProfileWorkspace profile={p} selected={params.get("column")} onSelect={(column) => setParams({ column })} datasetId={d.id} versionId={versionId} name={`${d.name} v${version.data?.number ?? ""}`} />}</Loaded></TabPanel>
        <TabPanel value="quality">
          {quality.analysis?.result ? (
            <div className="space-y-5">
              <GlassPanel title="Score" actions={<Link href={`/reports/${quality.analysis.id}`} className="btn btn-ghost btn-sm">Full report</Link>}><DimensionBars detailed scores={quality.analysis.result.scores} /></GlassPanel>
              <GlassPanel title="Findings"><Findings items={[...quality.analysis.result.decision.blocking, ...quality.analysis.result.decision.warnings]} empty="No blocking violations and no warnings." /></GlassPanel>
              {quality.analysis.result.validation && <GlassPanel title="Contract results"><RuleResults results={quality.analysis.result.validation.results} /></GlassPanel>}
            </div>
          ) : quality.isLoading || analyses.isLoading ? <LoadingState /> : <GlassPanel><EmptyState title="This version has no quality results" action={run("full")} /></GlassPanel>}
        </TabPanel>
        <TabPanel value="drift">
          {drift.analysis?.result?.drift ? <DriftWorkspace drift={drift.analysis.result.drift} analysis={drift.analysis} explanations={drift.analysis.result.explanations} /> : drift.isLoading || analyses.isLoading ? <LoadingState /> : <GlassPanel><EmptyState icon={GitCompareArrows} title="This version has not been compared" action={run("drift")}>Pick a reference version to see how the distributions moved.</EmptyState></GlassPanel>}
        </TabPanel>
        <TabPanel value="history">{tab === "history" && <HistoryWorkspace datasetId={d.id} />}</TabPanel>
        <TabPanel value="versions">
          <div className="space-y-5">
            <GlassPanel title="Versions">
              <DataTable caption="Versions" rows={list} rowKey={(v) => v.id} columns={[
                { key: "n", header: "Version", sort: (v) => v.number, cell: (v) => <span className="flex items-center gap-2 font-semibold">v{v.number}{v.id === d.baseline_version_id && <span className="flex items-center gap-1 text-[13px] font-medium text-gold"><Star size={13} /> Baseline</span>}</span> },
                { key: "f", header: "File", cell: (v) => <>{v.filename}{v.note && <span className="block text-[13.5px] text-soft">{v.note}</span>}</> },
                { key: "r", header: "Rows", align: "right", sort: (v) => v.row_count, cell: (v) => integer(v.row_count) },
                { key: "s", header: "Schema", cell: (v) => { const parent = list.find((p) => p.id === v.parent_version_id); return parent ? (parent.schema_fingerprint === v.schema_fingerprint ? <span className="text-soft">Same as v{parent.number}</span> : <span className="text-warn">Changed since v{parent.number}</span>) : <span className="text-soft">First version</span>; } },
                { key: "h", header: "Content hash", cell: (v) => <code className="font-mono text-[13.5px] text-soft" title={v.sha256}>{shortHash(v.sha256)}</code> },
                { key: "t", header: "Uploaded", sort: (v) => v.created_at, cell: (v) => <span className="whitespace-nowrap text-soft">{dateTime(v.created_at)}</span> },
                { key: "o", header: <span className="sr-only">Open</span>, cell: (v) => <button className="btn btn-ghost btn-sm" onClick={() => setParams({ version: v.id, tab: null })}>Open<span className="sr-only"> v{v.number}</span></button> },
              ]} />
            </GlassPanel>
            <GlassPanel title="Analyses"><Loaded query={analyses}>{(a) => <><p className="mb-3 text-soft">{plural(a.total, "analysis", "analyses")}. Completed analyses are never changed or overwritten.</p><AnalysesTable rows={a.items} empty={<EmptyState title="No analyses yet" action={run("full")} />} /></>}</Loaded></GlassPanel>
          </div>
        </TabPanel>
        <TabPanel value="lineage"><Loaded query={lineage}>{(graph) => <LineageGraph graph={graph} />}</Loaded></TabPanel>
      </Tabs>
    </>
  );
}
