"use client";

import { GitBranch, Link2 } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { LineageGraph } from "@/components/features/lineage";
import { EmptyState, Field, GlassPanel, InlineError, Loaded, Modal, PageHeader, useToast } from "@/components/ui";
import { api, type Lineage } from "@/lib/api";
import { useAction, useCanEdit, useDatasets, useUrlState, useVersions } from "@/lib/hooks";

function LinkForm({ datasetId, onDone }: { datasetId: string; onDone: () => void }) {
  const toast = useToast();
  const versions = useVersions(datasetId);
  const add = useAction(({ version, ...body }: Record<string, string>) => api(`/dataset-versions/${version}/links`, { method: "POST", body }), () => { toast("Link added to the lineage."); onDone(); });
  return (
    <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); add.mutate(Object.fromEntries(new FormData(e.currentTarget)) as Record<string, string>); }}>
      <div className="grid grid-cols-2 gap-3">
        <Field label="Version">{(p) => <select {...p} name="version" className="field" required>{versions.data?.items.map((v) => <option key={v.id} value={v.id}>v{v.number}</option>)}</select>}</Field>
        <Field label="Kind">{(p) => <select {...p} name="kind" className="field" defaultValue="model"><option value="source">Source</option><option value="transformation">Transformation</option><option value="experiment">Experiment</option><option value="model">Model</option></select>}</Field>
      </div>
      <Field label="Name">{(p) => <input {...p} name="name" className="field" placeholder="churn-classifier v7" required maxLength={200} />}</Field>
      <Field label="Address or identifier" help="For example a run id, a repository path or a table name.">{(p) => <input {...p} name="uri" className="field" maxLength={500} />}</Field>
      <Field label="Note">{(p) => <textarea {...p} name="note" className="field" rows={2} maxLength={2000} />}</Field>
      {add.error && <InlineError message={add.error.message} />}
      <div className="flex justify-end"><button className="btn btn-primary" disabled={add.isPending}>Add link</button></div>
    </form>
  );
}

export default function LineagePage() {
  const [params, setParams] = useUrlState();
  const canEdit = useCanEdit();
  const datasets = useDatasets();
  const [open, setOpen] = useState(false);
  const id = params.get("dataset");
  const first = datasets.data?.items[0]?.id;
  useEffect(() => { if (!id && first) setParams({ dataset: first }); }, [id, first, setParams]);
  const graph = useQuery({ queryKey: ["lineage", id], queryFn: () => api<Lineage>(`/datasets/${id}/lineage`), enabled: !!id });
  return (
    <>
      <PageHeader title="Lineage" description="Where each version came from, which analyses used it, and which models depend on it." actions={
        <>
          <select aria-label="Dataset" className="field !w-auto" value={id ?? ""} onChange={(e) => setParams({ dataset: e.target.value })}>{!id && <option value="">Choose a dataset</option>}{datasets.data?.items.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}</select>
          {canEdit && id && <button className="btn btn-primary" onClick={() => setOpen(true)}><Link2 size={16} /> Add a link</button>}
        </>
      } />
      {id ? <Loaded query={graph} rows={9}>{(g) => <LineageGraph graph={g} height={620} />}</Loaded> : <GlassPanel><EmptyState icon={GitBranch} title="No lineage yet">Upload a dataset. Its versions and analyses are linked as you work.</EmptyState></GlassPanel>}
      <Modal open={open} onOpenChange={setOpen} title="Add a link" description="Connect a version with something outside DataSentinel.">{id && <LinkForm datasetId={id} onDone={() => setOpen(false)} />}</Modal>
    </>
  );
}
