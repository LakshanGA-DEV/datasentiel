"use client";

import { KeyRound } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { ConfirmButton, DataTable, EmptyState, Field, GlassPanel, InlineError, Loaded, Modal, useToast } from "@/components/ui";
import { CopyButton } from "@/components/ui/code";
import { api, type ApiKey, type ApiKeyCreated } from "@/lib/api";
import { ago, dateTime, sentence } from "@/lib/format";
import { useAction, useCanEdit, useMe } from "@/lib/hooks";

export const useKeys = () => useQuery({ queryKey: ["keys"], queryFn: () => api<ApiKey[]>("/api-keys") });

export function KeyManager() {
  const toast = useToast();
  const canEdit = useCanEdit();
  const owner = useMe().data?.effective_role === "owner";
  const keys = useKeys();
  const [open, setOpen] = useState(false);
  const [created, setCreated] = useState<ApiKeyCreated | null>(null);
  const create = useAction((body: object) => api<ApiKeyCreated>("/api-keys", { method: "POST", body }), setCreated);
  const revoke = useAction((id: string) => api(`/api-keys/${id}`, { method: "DELETE" }), () => toast("The key no longer works."));
  const button = canEdit && <button className="btn btn-primary btn-sm" onClick={() => { create.reset(); setCreated(null); setOpen(true); }}><KeyRound size={15} /> New key</button>;
  return (
    <GlassPanel title="API keys" actions={button}>
      <Loaded query={keys}>{(items) => (
        <DataTable caption="API keys" rows={items} rowKey={(k) => k.id} empty={<EmptyState icon={KeyRound} title="No keys yet">The SDK, the CLI and CI sign in with a key.</EmptyState>} columns={[
          { key: "n", header: "Name", cell: (k) => <><span className="font-medium">{k.name}</span><code className="block font-mono text-[13px] text-muted">{k.prefix}…</code></> },
          { key: "r", header: "Role", cell: (k) => sentence(k.role) },
          { key: "u", header: "Last used", cell: (k) => <span className="text-soft">{ago(k.last_used_at)}</span> },
          { key: "e", header: "Expires", cell: (k) => <span className="text-soft">{k.revoked_at ? "Revoked" : k.expires_at ? dateTime(k.expires_at, false) : "Never"}</span> },
          { key: "a", header: <span className="sr-only">Actions</span>, align: "right", cell: (k) => !k.revoked_at && <ConfirmButton title={`Revoke ${k.name}?`} message="Everything that uses this key stops working at once. This cannot be undone." confirm="Revoke key" onConfirm={() => revoke.mutateAsync(k.id)}>Revoke</ConfirmButton> },
        ]} />
      )}</Loaded>
      <Modal open={open} onOpenChange={setOpen} title={created ? "Copy your key now" : "New API key"} description={created ? "It is shown only this once. The server keeps a hash of it." : undefined}>
        {created ? (
          <div className="space-y-4"><code className="block break-all rounded-xl border border-gold/40 bg-midnight p-3.5 font-mono text-[14px] text-gold">{created.key}</code><div className="flex justify-end gap-2.5"><CopyButton text={created.key} label="Copy key" className="!min-h-10 !px-4" /><button className="btn btn-primary" onClick={() => setOpen(false)}>I stored it</button></div></div>
        ) : (
          <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); const f = new FormData(e.currentTarget); create.mutate({ name: f.get("name"), role: f.get("role"), expires_in_days: f.get("days") ? Number(f.get("days")) : null }); }}>
            <Field label="Name">{(p) => <input {...p} name="name" className="field" required maxLength={80} placeholder="github-actions" />}</Field>
            <div className="grid grid-cols-2 gap-3">
              <Field label="Role" help="Editor can upload and analyze.">{(p) => <select {...p} name="role" className="field" defaultValue="editor"><option value="viewer">Viewer</option><option value="editor">Editor</option>{owner && <option value="owner">Owner</option>}</select>}</Field>
              <Field label="Expires after">{(p) => <select {...p} name="days" className="field" defaultValue="90"><option value="30">30 days</option><option value="90">90 days</option><option value="365">1 year</option><option value="">Never</option></select>}</Field>
            </div>
            {create.error && <InlineError message={create.error.message} />}
            <div className="flex justify-end"><button className="btn btn-primary" disabled={create.isPending}>Create key</button></div>
          </form>
        )}
      </Modal>
    </GlassPanel>
  );
}
