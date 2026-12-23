"use client";

import { Archive, Database, Play, UploadCloud } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { AnalysisDialog } from "@/components/features/analysis";
import { ConfirmButton, DataTable, EmptyState, FilterBar, GlassPanel, Loaded, PageHeader, Pager, SearchInput, StatusIndicator, useToast } from "@/components/ui";
import { api, type Dataset } from "@/lib/api";
import { ago, integer, score } from "@/lib/format";
import { useAction, useCanEdit, useDatasets, useDebounced, useUrlState } from "@/lib/hooks";

const LIMIT = 25;

export default function DatasetsPage() {
  const router = useRouter();
  const toast = useToast();
  const canEdit = useCanEdit();
  const [params, setParams] = useUrlState();
  const [search, setSearch] = useState(params.get("search") ?? "");
  const [offset, setOffset] = useState(0);
  const [analyse, setAnalyse] = useState<Dataset | null>(null);
  const status = params.get("status") ?? "";
  const project = params.get("project") ?? "";
  const term = useDebounced(search);
  const datasets = useDatasets({ search: term, status, project, limit: LIMIT, offset });
  const projects = useQuery({ queryKey: ["projects"], queryFn: () => api<string[]>("/projects") });
  const archive = useAction((d: Dataset) => api(`/datasets/${d.id}`, { method: "DELETE" }), (_, d) => toast(`${d.name} is archived.`));
  const filtered = !!(term || status || project);
  return (
    <>
      <PageHeader title="Datasets" description="Every dataset, its newest version and the latest release decision for that version."
        actions={canEdit && <Link href="/datasets/new" className="btn btn-primary"><UploadCloud size={17} /> Upload dataset</Link>} />
      <GlassPanel>
        <FilterBar>
          <SearchInput className="min-w-[220px] flex-1" label="Search datasets" value={search} onChange={(v) => { setSearch(v); setOffset(0); }} />
          <select className="field !w-auto" aria-label="Status" value={status} onChange={(e) => { setOffset(0); setParams({ status: e.target.value }); }}>
            <option value="">All statuses</option><option value="healthy">Healthy</option><option value="attention">Needs attention</option><option value="blocked">Blocked</option><option value="not_evaluated">Not evaluated</option>
          </select>
          <select className="field !w-auto" aria-label="Project" value={project} onChange={(e) => { setOffset(0); setParams({ project: e.target.value }); }}>
            <option value="">All projects</option>{projects.data?.map((p) => <option key={p}>{p}</option>)}
          </select>
        </FilterBar>
        <Loaded query={datasets} rows={6}>
          {(page) => (
            <>
              <DataTable caption="Datasets" rows={page.items} rowKey={(d) => d.id} onRowClick={(d) => router.push(`/datasets/${d.id}`)}
                empty={filtered
                  ? <EmptyState title="No dataset matches" action={<button className="btn btn-ghost" onClick={() => { setSearch(""); setParams({ status: null, project: null }); }}>Clear filters</button>} />
                  : <EmptyState icon={Database} title="No datasets yet" action={canEdit && <Link href="/datasets/new" className="btn btn-primary"><UploadCloud size={17} /> Upload dataset</Link>}>Upload a CSV or Parquet file to get its profile.</EmptyState>}
                columns={[
                  { key: "name", header: "Name", className: "min-w-[190px]", sort: (d) => d.name, cell: (d) => <><Link href={`/datasets/${d.id}`} className="font-semibold hover:underline" onClick={(e) => e.stopPropagation()}>{d.name}</Link><span className="block max-w-[210px] truncate sm:max-w-[360px] text-[13.5px] text-soft">{d.description || d.project}</span></> },
                  { key: "format", header: "Type", cell: (d) => <span className="uppercase text-soft">{d.latest_version?.file_format}</span> },
                  { key: "version", header: "Version", align: "right", sort: (d) => d.version_count, cell: (d) => `v${d.latest_version?.number ?? 0}` },
                  { key: "rows", header: "Rows", align: "right", sort: (d) => d.latest_version?.row_count ?? null, cell: (d) => integer(d.latest_version?.row_count) },
                  { key: "score", header: "Score", align: "right", sort: (d) => d.quality_score, cell: (d) => <span className="font-semibold">{score(d.quality_score)}</span> },
                  { key: "status", header: "Status", sort: (d) => d.status, cell: (d) => <StatusIndicator status={d.status} /> },
                  { key: "last", header: "Last analyzed", sort: (d) => d.last_analyzed_at, cell: (d) => <span className="whitespace-nowrap text-soft">{ago(d.last_analyzed_at)}</span> },
                  { key: "actions", header: <span className="sr-only">Actions</span>, align: "right", cell: (d) => canEdit && (
                    <span className="flex justify-end gap-1.5" onClick={(e) => e.stopPropagation()}>
                      <button className="btn btn-ghost btn-icon" aria-label={`Analyze ${d.name}`} title="Analyze" onClick={() => setAnalyse(d)}><Play size={16} /></button>
                      <ConfirmButton label={`Archive ${d.name}`} className="btn btn-ghost btn-icon" title={`Archive ${d.name}?`} message="It leaves the list, and its name can be used again. Its versions and reports stay readable." confirm="Archive dataset" onConfirm={() => archive.mutateAsync(d)}><Archive size={16} /></ConfirmButton>
                    </span>
                  ) },
                ]} />
              <Pager total={page.total} limit={LIMIT} offset={offset} onChange={setOffset} />
            </>
          )}
        </Loaded>
      </GlassPanel>
      <AnalysisDialog open={!!analyse} onOpenChange={(open) => !open && setAnalyse(null)} datasetId={analyse?.id} versionId={analyse?.latest_version?.id} onStarted={(a) => router.push(`/reports/${a.id}`)} />
    </>
  );
}
