"use client";

import { Archive, ArchiveRestore, FileCheck2, FilePlus2, Plus } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { VersionPicker } from "@/components/features/analysis";
import { ConfirmButton, DataTable, EmptyState, Field, GlassPanel, InlineError, Loaded, Modal, PageHeader, Segmented, useToast } from "@/components/ui";
import { api, type Contract } from "@/lib/api";
import { ago } from "@/lib/format";
import { useAction, useCanEdit, useContracts } from "@/lib/hooks";

function DraftForm({ onDone }: { onDone: (c: Contract) => void }) {
  const [source, setSource] = useState<[string | null, string | null]>([null, null]);
  const [name, setName] = useState("");
  const draft = useAction(() => api<Contract>(`/dataset-versions/${source[1]}/contract-draft?name=${encodeURIComponent(name)}`, { method: "POST" }), onDone);
  return (
    <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); draft.mutate(undefined); }}>
      <VersionPicker label="Describe this version" datasetId={source[0]} versionId={source[1]} onChange={(d, v) => setSource([d, v])} />
      <Field label="Contract name">{(p) => <input {...p} className="field" value={name} onChange={(e) => setName(e.target.value)} required maxLength={120} placeholder="production_contract" />}</Field>
      {draft.error && <InlineError message={draft.error.message} />}
      <div className="flex justify-end"><button className="btn btn-primary" disabled={!source[1] || draft.isPending}>Draft contract</button></div>
    </form>
  );
}

export default function ContractsPage() {
  const router = useRouter();
  const toast = useToast();
  const canEdit = useCanEdit();
  const [shown, setShown] = useState<"active" | "archived">("active");
  const archived = shown === "archived";
  const contracts = useContracts(archived);
  const [open, setOpen] = useState(false);
  const archive = useAction((c: Contract) => api(`/contracts/${c.id}`, { method: "DELETE" }), (_, c) => toast(`${c.name} is archived.`));
  const restore = useAction((c: Contract) => api(`/contracts/${c.id}/restore`, { method: "POST" }), (_, c) => toast(`${c.name} is back.`));
  const actions = canEdit && (<><button className="btn btn-ghost" onClick={() => setOpen(true)}><FilePlus2 size={17} /> Draft from data</button><Link href="/contracts/new" className="btn btn-primary">New contract <Plus size={17} /></Link></>);
  return (
    <>
      <PageHeader title="Contracts" description="Rules that say what valid data looks like. Each edit is a new version, so past decisions keep the rules they were made with." actions={actions} />
      <Modal open={open} onOpenChange={setOpen} title="Draft a contract from data" description="The draft describes what the version looks like today. Review the limits: it does not know what is correct.">{open && <DraftForm onDone={(c) => router.push(`/contracts/${c.id}`)} />}</Modal>
      <GlassPanel>
        <div className="mb-4"><Segmented label="Contracts shown" value={shown} options={[{ value: "active", label: "Active" }, { value: "archived", label: "Archived" }]} onChange={setShown} /></div>
        {restore.error && <InlineError message={restore.error.message} />}
        <Loaded query={contracts}>
          {(page) => (
            <DataTable caption="Contracts" rows={page.items} rowKey={(c) => c.id} onRowClick={(c) => router.push(`/contracts/${c.id}`)}
              empty={archived ? <EmptyState icon={FileCheck2} title="Nothing is archived">Archived contracts can be restored here.</EmptyState> : <EmptyState icon={FileCheck2} title="No contracts yet" action={actions}>Start from the profile of a dataset you trust, or write rules yourself.</EmptyState>}
              columns={[
                { key: "n", header: "Name", sort: (c) => c.name, className: "min-w-[220px]", cell: (c) => <><Link href={`/contracts/${c.id}`} className="font-semibold hover:underline">{c.name}</Link>{c.description && <span className="block max-w-[480px] truncate text-[13.5px] text-soft">{c.description}</span>}</> },
                { key: "v", header: "Version", align: "right", cell: (c) => `v${c.latest.number}` },
                { key: "r", header: "Rules", align: "right", sort: (c) => c.latest.body.rules.length, cell: (c) => c.latest.body.rules.length },
                { key: "c", header: "Critical", align: "right", cell: (c) => c.latest.body.rules.filter((r) => r.severity === "critical").length },
                { key: "t", header: "Last change", sort: (c) => c.latest.created_at, cell: (c) => <span className="text-soft">{ago(c.latest.created_at)}</span> },
                { key: "a", header: <span className="sr-only">Actions</span>, align: "right", cell: (c) => canEdit && <span onClick={(e) => e.stopPropagation()}>{c.archived_at ? <button type="button" className="btn btn-ghost btn-icon" aria-label={`Restore ${c.name}`} title="Restore" onClick={() => restore.mutate(c)}><ArchiveRestore size={16} /></button> : <ConfirmButton label={`Archive ${c.name}`} className="btn btn-ghost btn-icon" title={`Archive ${c.name}?`} message="New analyses can no longer choose it by name. Past reports keep it." confirm="Archive contract" onConfirm={() => archive.mutateAsync(c)}><Archive size={16} /></ConfirmButton>}</span> },
              ]} />
          )}
        </Loaded>
      </GlassPanel>
    </>
  );
}
