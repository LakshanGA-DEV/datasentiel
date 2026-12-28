"use client";

import { UserPlus } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { DataTable, Field, GlassPanel, InlineError, Loaded, Modal, PageHeader, Pager, StatusIndicator, TabPanel, Tabs, useToast } from "@/components/ui";
import { api, type AuditEvent, type Me, type Page, type User } from "@/lib/api";
import { dateTime, integer, sentence } from "@/lib/format";
import { useAction, useMe, useUrlState } from "@/lib/hooks";

const values = (form: HTMLFormElement) => Object.fromEntries(new FormData(form)) as Record<string, string>;

function Account({ me }: { me: Me }) {
  const toast = useToast();
  const rename = useAction((name: string) => api("/me", { method: "PATCH", body: { name } }), () => toast("Name saved."));
  const password = useAction((body: object) => api("/me/password", { method: "POST", body }), () => toast("Password changed. Other sessions are signed out."));
  return (
    <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
      <GlassPanel title="Profile">
        <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); rename.mutate(values(e.currentTarget).name!); }}>
          <Field label="Name">{(p) => <input {...p} name="name" className="field" defaultValue={me.user.name} required maxLength={120} />}</Field>
          <Field label="E-mail address">{(p) => <input {...p} className="field" value={me.user.email} disabled readOnly />}</Field>
          {rename.error && <InlineError message={rename.error.message} />}
          <button className="btn btn-primary" disabled={rename.isPending}>Save name</button>
        </form>
      </GlassPanel>
      <GlassPanel title="Password">
        <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); const form = e.currentTarget; password.mutate(values(form), { onSuccess: () => form.reset() }); }}>
          <Field label="Current password">{(p) => <input {...p} name="current_password" type="password" className="field" autoComplete="current-password" required />}</Field>
          <Field label="New password" help="At least 10 characters.">{(p) => <input {...p} name="new_password" type="password" className="field" autoComplete="new-password" required minLength={10} maxLength={200} />}</Field>
          {password.error && <InlineError message={password.error.message} />}
          <button className="btn btn-primary" disabled={password.isPending}>Change password</button>
        </form>
      </GlassPanel>
    </div>
  );
}

function Workspace({ me }: { me: Me }) {
  const toast = useToast();
  const owner = me.effective_role === "owner";
  const [open, setOpen] = useState(false);
  const members = useQuery({ queryKey: ["members"], queryFn: () => api<User[]>("/workspace/members") });
  const limits = useQuery({ queryKey: ["limits"], queryFn: () => api<{ max_upload_mb: number; max_rows: number; max_columns: number; engine_version: string }>("/limits") });
  const rename = useAction((name: string) => api("/workspace", { method: "PATCH", body: { name } }), () => toast("Workspace name saved."));
  const add = useAction((body: object) => api<User>("/workspace/members", { method: "POST", body }), (u) => { toast(`${u.name} can now sign in.`); setOpen(false); });
  const update = useAction(({ id, ...body }: { id: string; role?: string; active?: boolean }) => api(`/workspace/members/${id}`, { method: "PATCH", body }), () => toast("Member updated."));
  return (
    <div className="space-y-5">
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        <GlassPanel title="Workspace">
          <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); rename.mutate(values(e.currentTarget).name!); }}>
            <Field label="Name" help={owner ? undefined : "Only owners can change this."}>{(p) => <input {...p} name="name" className="field" defaultValue={me.workspace.name} disabled={!owner} required maxLength={120} />}</Field>
            {rename.error && <InlineError message={rename.error.message} />}
            {owner && <button className="btn btn-primary" disabled={rename.isPending}>Save workspace</button>}
          </form>
        </GlassPanel>
        <GlassPanel title="Server limits" hint="Set by whoever runs the server, through environment variables. Files above a limit are refused, never cut.">
          <Loaded query={limits} rows={2}>{(l) => <dl className="grid grid-cols-2 gap-4">{[["Upload size", `${integer(l.max_upload_mb)} MB`], ["Rows", integer(l.max_rows)], ["Columns", integer(l.max_columns)], ["Engine version", l.engine_version]].map(([k, v]) => <div key={k}><dt className="text-[13px] text-muted">{k}</dt><dd className="font-medium">{v}</dd></div>)}</dl>}</Loaded>
        </GlassPanel>
      </div>
      <GlassPanel title="Members" actions={owner && <button className="btn btn-primary btn-sm" onClick={() => { add.reset(); setOpen(true); }}><UserPlus size={15} /> Add member</button>}>
        {update.error && <InlineError message={update.error.message} />}
        <Loaded query={members}>{(items) => <DataTable caption="Members" rows={items} rowKey={(u) => u.id} columns={[
          { key: "n", header: "Name", cell: (u) => <><span className="font-medium">{u.name}</span><span className="block text-[13.5px] text-soft">{u.email}</span></> },
          { key: "r", header: "Role", cell: (u) => owner ? <select aria-label={`Role of ${u.name}`} className="field !w-auto" value={u.role} onChange={(e) => update.mutate({ id: u.id, role: e.target.value })}>{["owner", "editor", "viewer"].map((r) => <option key={r} value={r}>{sentence(r)}</option>)}</select> : sentence(u.role) },
          { key: "s", header: "Status", cell: (u) => <StatusIndicator status={u.active ? "healthy" : "cancelled"} label={u.active ? "Active" : "Deactivated"} /> },
          { key: "a", header: <span className="sr-only">Actions</span>, align: "right", cell: (u) => owner && u.id !== me.user.id && <button className="btn btn-ghost btn-sm" onClick={() => update.mutate({ id: u.id, active: !u.active })}>{u.active ? "Deactivate" : "Activate"}</button> },
        ]} />}</Loaded>
      </GlassPanel>
      <Modal open={open} onOpenChange={setOpen} title="Add a member" description="They sign in with this e-mail address and first password, and should then change the password.">
        <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); add.mutate(values(e.currentTarget)); }}>
          <Field label="Name">{(p) => <input {...p} name="name" className="field" required maxLength={120} />}</Field>
          <Field label="E-mail address">{(p) => <input {...p} name="email" type="email" className="field" required />}</Field>
          <Field label="Role" help="Viewers read. Editors upload, analyze and edit. Owners also manage people.">{(p) => <select {...p} name="role" className="field" defaultValue="editor"><option value="viewer">Viewer</option><option value="editor">Editor</option><option value="owner">Owner</option></select>}</Field>
          <Field label="First password" help="At least 10 characters.">{(p) => <input {...p} name="password" type="password" autoComplete="new-password" className="field" required minLength={10} />}</Field>
          {add.error && <InlineError message={add.error.message} />}
          <div className="flex justify-end"><button className="btn btn-primary" disabled={add.isPending}>Add member</button></div>
        </form>
      </Modal>
    </div>
  );
}

function Audit() {
  const [offset, setOffset] = useState(0);
  const events = useQuery({ queryKey: ["audit", offset], queryFn: () => api<Page<AuditEvent>>(`/audit-events?limit=30&offset=${offset}`), placeholderData: (p) => p });
  return (
    <GlassPanel title="Audit log" hint="Who did what. Entries cannot be edited, and never contain dataset contents.">
      <Loaded query={events}>{(p) => <><DataTable caption="Audit log" rows={p.items} rowKey={(e) => String(e.id)} columns={[
        { key: "t", header: "Time", cell: (e) => <span className="whitespace-nowrap text-soft">{dateTime(e.created_at)}</span> },
        { key: "w", header: "Who", cell: (e) => e.actor },
        { key: "s", header: "What", className: "min-w-[280px]", cell: (e) => <>{e.summary}<code className="block font-mono text-[12.5px] text-muted">{e.action}</code></> },
      ]} /><Pager total={p.total} limit={30} offset={offset} onChange={setOffset} /></>}</Loaded>
    </GlassPanel>
  );
}

export default function SettingsPage() {
  const me = useMe();
  const [params, setParams] = useUrlState();
  const tab = params.get("tab") ?? "account";
  if (!me.data) return null;
  const owner = me.data.effective_role === "owner";
  return (
    <>
      <PageHeader title="Settings" />
      <Tabs label="Settings" value={tab} onChange={(value) => setParams({ tab: value })} tabs={[{ value: "account", label: "Account" }, { value: "workspace", label: "Workspace" }, ...(owner ? [{ value: "audit", label: "Audit log" }] : [])]}>
        <TabPanel value="account"><Account me={me.data} /></TabPanel>
        <TabPanel value="workspace"><Workspace me={me.data} /></TabPanel>
        {owner && <TabPanel value="audit"><Audit /></TabPanel>}
      </Tabs>
    </>
  );
}
