"use client";

import { Archive, ArchiveRestore, Copy, Save, Star } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { ConfirmButton, cx, Field, GlassPanel, InlineError, Loaded, PageHeader, SeverityBadge, useToast } from "@/components/ui";
import { api, type GatePolicy, type Policy, type PolicyVersion } from "@/lib/api";
import { dateTime, sentence } from "@/lib/format";
import { useAction, useCanEdit, useMe, usePolicies, useUrlState } from "@/lib/hooks";
import { SEVERITIES } from "@/lib/rules";

type Action = "ignore" | "warn" | "block";
const DIMENSIONS = ["completeness", "validity", "uniqueness", "consistency", "schema_compliance", "statistical_stability"] as const;
const CONDITIONS: { key: keyof GatePolicy; label: string; help: string }[] = [
  { key: "significant_drift", label: "Significant drift", help: "Detectable and above the significant threshold." },
  { key: "potential_drift", label: "Potential drift", help: "Above the potential threshold only." },
  { key: "label_shift", label: "Label shift", help: "The distribution of the label changed." },
  { key: "missingness_drift", label: "Missingness change", help: "A column is missing more or less often than before." },
  { key: "relationship_drift", label: "Broken relations", help: "Two columns no longer go together as in the reference." },
  { key: "suspicious_values", label: "Placeholders and infinite values", help: "Fillers such as -999 or “?” stored as data." },
  { key: "possible_leakage", label: "Possible label leakage", help: "One column predicts the label almost perfectly." },
  { key: "suspect_labels", label: "Labels that are probably wrong", help: "Only when the label check ran and its test on this data was good." },
  { key: "schema_change", label: "Schema change", help: "Columns were added, removed or changed type." },
  { key: "insufficient_evidence", label: "Too little data to judge", help: "Not the same as “no drift”." },
  { key: "no_contract", label: "No contract applied", help: "Validity is then largely unverified." },
  { key: "no_reference", label: "No reference compared", help: "Drift is then unknown." },
  { key: "ingestion_issues", label: "Problems reading the file", help: "Malformed rows, unreadable values, duplicate names." },
  { key: "duplicate_rows", label: "Too many duplicate rows", help: "More than the share set above." },
  { key: "anomalies", label: "Too many unusual rows", help: "More than the share set above." },
];
const TONE: Record<Action, string> = { ignore: "bg-plum text-ink", warn: "bg-[#6b430c] text-[#ffe2a6]", block: "bg-[#74142f] text-[#ffd3d7]" };

function ActionPicker({ label, value, onChange, disabled }: { label: string; value: Action; onChange: (a: Action) => void; disabled: boolean }) {
  return (
    <div role="radiogroup" aria-label={label} className="flex shrink-0 rounded-full border border-holo/25 bg-midnight/60 p-0.5">
      {(["ignore", "warn", "block"] as const).map((a) => (
        <button key={a} type="button" role="radio" aria-checked={value === a} disabled={disabled} onClick={() => onChange(a)} className={cx("rounded-full px-3 py-1 text-[13.5px] font-medium capitalize transition-colors", value === a ? TONE[a] : "text-soft hover:text-ink")}>{a}</button>
      ))}
    </div>
  );
}

function PolicyEditor({ policy }: { policy: Policy }) {
  const toast = useToast();
  const canEdit = useCanEdit() && !policy.archived_at;
  const [body, setBody] = useState<GatePolicy>(policy.latest.body);
  const [note, setNote] = useState("");
  const dirty = JSON.stringify(body) !== JSON.stringify(policy.latest.body);
  const set = (changes: Partial<GatePolicy>) => setBody((b) => ({ ...b, ...changes }));
  const save = useAction(() => api<Policy>(`/policies/${policy.id}/versions`, { method: "POST", body: { body, note } }), (p) => { toast(`Saved ${p.name} v${p.latest.number}.`); setNote(""); });
  const versions = useQuery({ queryKey: ["policy-versions", policy.id], queryFn: () => api<PolicyVersion[]>(`/policies/${policy.id}/versions`) });
  const weights = body.weights!;
  const total = DIMENSIONS.reduce((sum, d) => sum + (weights[d] ?? 0), 0);
  const number = (label: string, value: number | null | undefined, change: (v: number | null) => void, props: object = {}, help?: string) => (
    <Field label={label} help={help}>{(p) => <input {...p} type="number" className="field" disabled={!canEdit} value={value ?? ""} onChange={(e) => change(e.target.value === "" ? null : Number(e.target.value))} {...props} />}</Field>
  );
  const share = (label: string, key: "max_duplicate_fraction" | "max_anomalous_fraction" | "max_suspect_label_fraction") => number(label, +((body[key] ?? 0) * 100).toFixed(6), (v) => set({ [key]: (v ?? 0) / 100 }), { min: 0, max: 100, step: "any" });
  return (
    <form className="space-y-5" onSubmit={(e) => { e.preventDefault(); save.mutate(undefined); }}>
      <div className="grid grid-cols-1 gap-5 2xl:grid-cols-2">
        <GlassPanel title="Failed contract rules" hint="What a failed rule does depends on its severity.">
          <ul className="divide-y divide-holo/12">{SEVERITIES.map((s) => <li key={s} className="flex items-center justify-between gap-4 py-2.5"><SeverityBadge severity={s} /><ActionPicker label={`${s} rule fails`} disabled={!canEdit} value={(body.severity_actions?.[s] ?? "ignore") as Action} onChange={(a) => set({ severity_actions: { ...body.severity_actions, [s]: a } })} /></li>)}</ul>
        </GlassPanel>
        <GlassPanel title="Quality thresholds">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
            {number("Block below score", body.min_score_block, (v) => set({ min_score_block: v ?? 0 }), { min: 0, max: 100, step: "any" })}
            {number("Warn below score", body.min_score_warn, (v) => set({ min_score_warn: v ?? 0 }), { min: 0, max: 100, step: "any" })}
            {number("Block above drifted share, %", body.max_significant_share == null ? null : +(body.max_significant_share * 100).toFixed(4), (v) => set({ max_significant_share: v === null ? null : v / 100 }), { min: 0, max: 100, step: "any", placeholder: "Off" }, "Empty: not used.")}
            {share("Duplicate rows allowed, %", "max_duplicate_fraction")}
            {share("Unusual rows allowed, %", "max_anomalous_fraction")}
            {share("Suspect labels allowed, %", "max_suspect_label_fraction")}
          </div>
        </GlassPanel>
        <GlassPanel title="Conditions" hint="Drift is not a failure by itself. You decide what it means for a release." className="2xl:col-span-2">
          <ul className="grid grid-cols-1 gap-x-10 lg:grid-cols-2">{CONDITIONS.map((c) => <li key={c.key} className="flex items-center justify-between gap-4 border-b border-holo/12 py-2.5"><span><span className="font-medium">{c.label}</span><span className="block text-[13.5px] text-soft">{c.help}</span></span><ActionPicker label={c.label} disabled={!canEdit} value={body[c.key] as Action} onChange={(a) => set({ [c.key]: a })} /></li>)}</ul>
        </GlassPanel>
        <GlassPanel title="Dimensions" hint="Weights are relative. A minimum blocks on its own, even when the overall score is high." className="2xl:col-span-2">
          <div className="grid grid-cols-1 gap-x-8 gap-y-3 lg:grid-cols-2">
            {DIMENSIONS.map((d) => (
              <div key={d} className="grid grid-cols-[1fr_40px_1fr] items-center gap-x-3 gap-y-1.5 sm:grid-cols-[1fr_96px_44px_96px]">
                <span className="max-sm:col-span-3">{sentence(d)}</span>
                <input aria-label={`Weight of ${sentence(d)}`} type="number" min={0} step="any" className="field" disabled={!canEdit} value={weights[d]} onChange={(e) => set({ weights: { ...weights, [d]: Number(e.target.value) } })} />
                <span className="tabular text-soft">{total ? Math.round(((weights[d] ?? 0) / total) * 100) : 0}%</span>
                <input aria-label={`Minimum of ${sentence(d)}`} type="number" min={0} max={100} step="any" placeholder="No min." className="field" disabled={!canEdit} value={body.dimension_minimums?.[d] ?? ""} onChange={(e) => { const next = { ...body.dimension_minimums }; if (e.target.value === "") delete next[d]; else next[d] = Number(e.target.value); set({ dimension_minimums: next }); }} />
              </div>
            ))}
          </div>
          <p className="mt-3 text-[13.5px] text-muted">First field: weight. Last field: blocking minimum score.</p>
        </GlassPanel>
      </div>
      {save.error && <InlineError message={save.error.message} />}
      {canEdit && dirty && (
        <div className="glass sticky bottom-4 z-10 flex flex-wrap items-center gap-3 !bg-violet-deep p-3.5">
          <input aria-label="What changed" className="field min-w-[200px] flex-1" placeholder="What changed, for the history" maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} />
          <button type="button" className="btn btn-ghost" onClick={() => setBody(policy.latest.body)}>Discard</button>
          <button className="btn btn-primary" disabled={save.isPending}><Save size={16} /> Save as v{policy.latest.number + 1}</button>
        </div>
      )}
      <GlassPanel title="Version history">
        <Loaded query={versions} rows={2}>{(items) => <ul className="divide-y divide-holo/12">{items.map((v) => <li key={v.id} className="flex flex-wrap items-center gap-x-5 gap-y-1 py-2.5"><span className="font-semibold">v{v.number}</span><span className="flex-1 text-soft">{v.note || "No note"}</span><span className="text-soft">{dateTime(v.created_at)}</span>{canEdit && v.number !== policy.latest.number && <button type="button" className="btn btn-ghost btn-sm" onClick={() => setBody(v.body)}>Load v{v.number}</button>}</li>)}</ul>}</Loaded>
      </GlassPanel>
    </form>
  );
}

export default function PoliciesPage() {
  const toast = useToast();
  const canEdit = useCanEdit();
  const owner = useMe().data?.effective_role === "owner";
  const [params, setParams] = useUrlState();
  const policies = usePolicies();
  const items = policies.data?.items ?? [];
  const policy = items.find((p) => p.id === params.get("policy")) ?? items.find((p) => p.is_default);
  const id = policy?.id;
  useEffect(() => { if (id && params.get("policy") !== id) setParams({ policy: id }); }, [id, params, setParams]);
  const copy = useAction((p: Policy) => api<Policy>("/policies", { method: "POST", body: { name: `${p.name} copy ${new Date().toISOString().slice(11, 19)}`, description: p.description, body: p.latest.body, note: `Copied from ${p.name} v${p.latest.number}` } }), (p) => { toast(`Created ${p.name}.`); setParams({ policy: p.id }); });
  const makeDefault = useAction((p: Policy) => api(`/policies/${p.id}/default`, { method: "POST" }), (_, p) => toast(`${p.name} is now the default.`));
  const rename = useAction(({ p, name }: { p: Policy; name: string }) => api(`/policies/${p.id}`, { method: "PATCH", body: { name } }), () => toast("Policy renamed."));
  const archive = useAction((p: Policy) => api(`/policies/${p.id}`, { method: "DELETE" }), () => setParams({ policy: null }));
  const archived = usePolicies(true);
  const restore = useAction((p: Policy) => api(`/policies/${p.id}/restore`, { method: "POST" }), (_, p) => { toast(`${p.name} is back.`); setParams({ policy: p.id }); });
  const error = copy.error ?? makeDefault.error ?? rename.error ?? restore.error;
  return (
    <>
      <PageHeader title="Quality policies" description="A policy turns evidence into a decision: what blocks a release, what only warns, and what is ignored." />
      <Loaded query={policies}>{() => policy && (
        <div className="space-y-5">
          <GlassPanel>
            <div className="flex flex-wrap items-end gap-4">
              <Field label="Policy" className="min-w-[220px]">{(p) => <select {...p} className="field" value={policy.id} onChange={(e) => setParams({ policy: e.target.value })}>{items.map((x) => <option key={x.id} value={x.id}>{x.name}{x.is_default ? " (default)" : ""}</option>)}</select>}</Field>
              {canEdit && <Field label="Name" className="min-w-[220px]">{(p) => <input {...p} key={policy.id + policy.name} className="field" defaultValue={policy.name} maxLength={120} onBlur={(e) => { const name = e.target.value.trim(); if (name && name !== policy.name) rename.mutate({ p: policy, name }); }} />}</Field>}
              <p className="min-w-[220px] flex-1 pb-2 text-soft">{policy.description}</p>
              {canEdit && <button className="btn btn-ghost" disabled={copy.isPending} onClick={() => copy.mutate(policy)}><Copy size={15} /> Duplicate</button>}
              {owner && !policy.is_default && <button className="btn btn-ghost" onClick={() => makeDefault.mutate(policy)}><Star size={15} /> Make default</button>}
              {canEdit && !policy.is_default && <ConfirmButton className="btn btn-ghost" title={`Archive ${policy.name}?`} message="It can no longer be chosen. Past decisions keep it." confirm="Archive policy" onConfirm={() => archive.mutateAsync(policy)}><Archive size={15} /> Archive</ConfirmButton>}
            </div>
            {error && <InlineError message={error.message} />}
          </GlassPanel>
          <PolicyEditor key={policy.latest.id} policy={policy} />
          {!!archived.data?.items.length && (
            <GlassPanel title="Archived policies">
              <ul className="divide-y divide-holo/12">{archived.data.items.map((p) => <li key={p.id} className="flex flex-wrap items-center gap-4 py-2.5"><span className="font-medium">{p.name}</span><span className="flex-1 text-soft">{p.description}</span>{canEdit && <button type="button" className="btn btn-ghost btn-sm" onClick={() => restore.mutate(p)}><ArchiveRestore size={14} /> Restore</button>}</li>)}</ul>
            </GlassPanel>
          )}
        </div>
      )}</Loaded>
    </>
  );
}
