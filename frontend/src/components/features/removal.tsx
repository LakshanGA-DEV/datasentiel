"use client";

import { Archive, ArchiveRestore, Trash2 } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api, type Dataset, type ErasurePreview } from "@/lib/api";
import { bytes, integer, plural } from "@/lib/format";
import { useAction, useCanEdit, useMe } from "@/lib/hooks";
import { ConfirmButton, Field, InlineError, Loaded, Modal, useToast } from "../ui";

function EraseForm({ dataset, onDone }: { dataset: Dataset; onDone: () => void }) {
  const toast = useToast();
  const [confirm, setConfirm] = useState("");
  const preview = useQuery({ queryKey: ["erasure", dataset.id], queryFn: () => api<ErasurePreview>(`/datasets/${dataset.id}/erasure`), staleTime: 0 });
  const erase = useAction(() => api<ErasurePreview>(`/datasets/${dataset.id}/erasure`, { method: "POST", body: { confirm } }), (r) => { toast(`${r.name} is erased.`); onDone(); });
  return (
    <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); erase.mutate(undefined); }}>
      <Loaded query={preview} rows={2}>
        {(p) => (
          <ul className="list-disc space-y-1 pl-5 text-soft">
            <li>{plural(p.versions, "version")} with {bytes(p.size_bytes)} of uploaded files</li>
            <li>{plural(p.analyses, "analysis", "analyses")} and their reports</li>
            {p.analyses_of_other_datasets > 0 && <li className="text-warn">{integer(p.analyses_of_other_datasets)} more of other datasets, because they were compared with this one</li>}
          </ul>
        )}
      </Loaded>
      <Field label={`Type ${dataset.name} to confirm`} help="The audit log keeps the name, the time and who did it.">{(p) => <input {...p} className="field" autoComplete="off" value={confirm} onChange={(e) => setConfirm(e.target.value)} />}</Field>
      {erase.error && <InlineError message={erase.error.message} />}
      <div className="flex justify-end"><button className="btn btn-danger" disabled={confirm.trim() !== dataset.name || erase.isPending || !preview.data}><Trash2 size={15} /> {erase.isPending ? "Erasing" : "Erase for good"}</button></div>
    </form>
  );
}

/** Archive, restore and, for owners, permanent deletion. */
export function RemovalActions({ dataset, icons, onErased }: { dataset: Dataset; icons?: boolean; onErased?: () => void }) {
  const toast = useToast();
  const canEdit = useCanEdit();
  const owner = useMe().data?.effective_role === "owner";
  const [erasing, setErasing] = useState(false);
  const archive = useAction(() => api(`/datasets/${dataset.id}`, { method: "DELETE" }), () => toast(`${dataset.name} is archived.`));
  const restore = useAction(() => api(`/datasets/${dataset.id}/restore`, { method: "POST" }), () => toast(`${dataset.name} is back.`));
  if (!canEdit) return null;
  const look = icons ? "btn btn-ghost btn-icon" : "btn btn-ghost btn-sm";
  const text = (words: string) => (icons ? undefined : <> {words}</>);
  return (
    <>
      {dataset.archived_at
        ? <button type="button" className={look} aria-label={icons ? `Restore ${dataset.name}` : undefined} title="Restore" disabled={restore.isPending} onClick={() => restore.mutate(undefined)}><ArchiveRestore size={16} />{text("Restore")}</button>
        : <ConfirmButton label={icons ? `Archive ${dataset.name}` : undefined} className={look} title={`Archive ${dataset.name}?`} message="It leaves the list, and its name can be used again. Its versions and reports stay readable, and you can restore it." confirm="Archive dataset" onConfirm={() => archive.mutateAsync(undefined)}><Archive size={16} />{text("Archive")}</ConfirmButton>}
      {owner && (!icons || dataset.archived_at) && <button type="button" className={icons ? look : "btn btn-danger btn-sm"} aria-label={icons ? `Erase ${dataset.name}` : undefined} title="Erase for good" onClick={() => setErasing(true)}><Trash2 size={16} />{text("Erase for good")}</button>}
      {restore.error && <InlineError message={restore.error.message} />}
      <Modal open={erasing} onOpenChange={setErasing} title={`Erase ${dataset.name} for good?`} description="This cannot be undone. It removes:">
        {erasing && <EraseForm dataset={dataset} onDone={() => { setErasing(false); onErased?.(); }} />}
      </Modal>
    </>
  );
}
