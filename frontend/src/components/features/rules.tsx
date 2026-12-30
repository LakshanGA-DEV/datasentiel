"use client";

import { ListPlus } from "lucide-react";
import { useState, type ReactNode } from "react";
import { api, type Contract, type Rule, type Severity } from "@/lib/api";
import { sentence } from "@/lib/format";
import { useAction, useCanEdit, useContracts, useDataset } from "@/lib/hooks";
import { describeRule, LOGICAL_TYPES, RULE_INFO, SEVERITIES } from "@/lib/rules";
import { Field, InlineError, Modal, useToast } from "../ui";

type Change = (changes: Partial<Record<string, unknown>>) => void;
const list = (text: string) => text.split(/[\n,]/).map((v) => v.trim()).filter(Boolean);
const optional = (text: string) => (text === "" ? null : Number(text));

function ListField({ label, help, value, onChange, disabled }: { label: string; help?: string; value: string[]; onChange: (v: string[]) => void; disabled: boolean }) {
  const [text, setText] = useState(value.join("\n"));
  return <Field label={label} help={help ?? "One per line, or separated by commas."}>{(p) => <textarea {...p} disabled={disabled} className="field font-mono text-[14px]" rows={Math.min(8, Math.max(3, value.length))} value={text} onChange={(e) => { setText(e.target.value); onChange(list(e.target.value)); }} />}</Field>;
}

export function RuleForm({ rule, columns, change, disabled }: { rule: Rule; columns: string[]; change: Change; disabled: boolean }) {
  const r = rule as unknown as Record<string, number | null | undefined>;
  const numeric = (key: string, label: string, props: object = {}, help?: string) => (
    <Field label={label} help={help}>{(p) => <input {...p} {...props} disabled={disabled} type="number" className="field" value={r[key] ?? ""} onChange={(e) => change({ [key]: optional(e.target.value) })} />}</Field>
  );
  const share = (key: string, label: string, help?: string) => (
    <Field label={label} help={help}>{(p) => <input {...p} disabled={disabled} type="number" min={0} max={100} step="any" className="field" value={+(((r[key] ?? 0) * 100).toFixed(6))} onChange={(e) => change({ [key]: Math.min(1, Math.max(0, Number(e.target.value) / 100)) })} />}</Field>
  );
  return (
    <div className="space-y-4">
      <p className="text-soft">{RULE_INFO[rule.type].help}</p>
      {"column" in rule && (
        <Field label="Column">{(p) => <><input {...p} disabled={disabled} className="field" list="known-columns" value={rule.column} onChange={(e) => change({ column: e.target.value })} required /><datalist id="known-columns">{columns.map((c) => <option key={c} value={c} />)}</datalist></>}</Field>
      )}
      {rule.type === "column_type" && <Field label="Expected type">{(p) => <select {...p} disabled={disabled} className="field" value={rule.expected} onChange={(e) => change({ expected: e.target.value })}>{LOGICAL_TYPES.map((t) => <option key={t} value={t}>{sentence(t)}</option>)}</select>}</Field>}
      {rule.type === "null_limit" && share("max_fraction", "Missing at most, %")}
      {rule.type === "value_range" && <div className="grid grid-cols-2 gap-3">{numeric("min", "Minimum", { step: "any" })}{numeric("max", "Maximum", { step: "any" })}</div>}
      {rule.type === "row_count" && <div className="grid grid-cols-2 gap-3">{numeric("min", "At least", { min: 0 })}{numeric("max", "At most", { min: 0 })}</div>}
      {rule.type === "allowed_values" && <ListField key={rule.id} label="Allowed values" value={rule.values} disabled={disabled} onChange={(values) => change({ values })} />}
      {(rule.type === "primary_key" || rule.type === "no_extra_columns") && <ListField key={rule.id} label="Columns" value={rule.columns} disabled={disabled} onChange={(value) => change({ columns: value })} />}
      {rule.type === "pattern" && <Field label="Expression" help="RE2 syntax, for example [A-Z]{2}-\d{4}">{(p) => <input {...p} disabled={disabled} className="field font-mono" value={rule.regex} onChange={(e) => change({ regex: e.target.value })} />}</Field>}
      {rule.type === "freshness" && numeric("max_age_hours", "Newest value at most this old, hours", { min: 0.1, step: "any" })}
      {rule.type === "expression" && (
        <Field label="Condition" help={<>Use and, or, not, in, is null, if … then, + - * / %, abs(), length(), lower(), upper(), trim(). Put names with spaces in `backticks`. Rows with missing values pass unless you write “is not null”.</>}>
          {(p) => <textarea {...p} disabled={disabled} className="field font-mono text-[14px]" rows={3} maxLength={500} placeholder="if plan == 'premium' then monthly_charges >= 50" value={rule.expression} onChange={(e) => change({ expression: e.target.value })} />}
        </Field>
      )}
      {rule.type === "matches_reference" && (
        <>
          <ListField key={`${rule.id}-key`} label="Key columns" help="Together they identify a row in both versions." value={rule.key} disabled={disabled} onChange={(value) => change({ key: value })} />
          <ListField key={`${rule.id}-columns`} label="Columns that must not change" value={rule.columns} disabled={disabled} onChange={(value) => change({ columns: value })} />
          <label className="flex items-center gap-2"><input type="checkbox" disabled={disabled} checked={rule.allow_new_rows ?? true} onChange={(e) => change({ allow_new_rows: e.target.checked })} />New rows are fine</label>
          <label className="flex items-center gap-2"><input type="checkbox" disabled={disabled} checked={rule.allow_missing_rows ?? true} onChange={(e) => change({ allow_missing_rows: e.target.checked })} />Rows may be missing</label>
        </>
      )}
      {"tolerance" in rule && share("tolerance", "Exceptions allowed, %", "Share of values that may break the rule before it fails.")}
      <Field label="Severity" help="The policy decides what a failure of this severity does.">{(p) => <select {...p} disabled={disabled} className="field" value={rule.severity} onChange={(e) => change({ severity: e.target.value as Severity })}>{SEVERITIES.map((s) => <option key={s} value={s}>{sentence(s)}</option>)}</select>}</Field>
      <Field label="Advice when it fails" help="Optional. Replaces the standard recommendation.">{(p) => <input {...p} disabled={disabled} className="field" maxLength={300} value={rule.recommendation ?? ""} onChange={(e) => change({ recommendation: e.target.value || null })} />}</Field>
      <Field label="Rule id" help="Letters, digits, dots, dashes and underscores. Reports refer to it.">{(p) => <input {...p} disabled={disabled} className="field font-mono text-[14px]" pattern="[A-Za-z0-9_.\-]+" maxLength={80} value={rule.id} onChange={(e) => change({ id: e.target.value })} />}</Field>
    </div>
  );
}

/* ------------------------------------------- from a finding to a rule */

function RuleDialogForm({ rule: suggested, datasetId, onDone }: { rule: Rule; datasetId: string; onDone: () => void }) {
  const toast = useToast();
  const dataset = useDataset(datasetId);
  const contracts = useContracts();
  const [draft, setRule] = useState(suggested);
  const [choice, setChoice] = useState<string | null>(null);
  const contract = choice ?? dataset.data?.contract_id ?? "";
  const rules = contracts.data?.items.find((c) => c.id === contract)?.latest.body.rules ?? [];
  // One range per column is enough, whatever its id.
  const same = draft.id === suggested.id ? rules.find((r) => r.type === draft.type && "column" in r && "column" in draft && r.column === draft.column) : undefined;
  const rule = same ? { ...draft, id: same.id } : draft;
  const replaces = rules.find((r) => r.id === rule.id);
  const save = useAction(
    async () => {
      if (contract) return api<Contract>(`/contracts/${contract}/rules`, { method: "POST", body: { rule } });
      const created = await api<Contract>("/contracts", { method: "POST", body: { name: `${dataset.data?.name ?? "New"} contract`, body: { rules: [rule] }, note: "Started from a finding" } });
      // The dataset had no contract, so this one becomes its own.
      await api(`/datasets/${datasetId}`, { method: "PATCH", body: { contract_id: created.id } });
      return created;
    },
    (c) => { toast(`Saved in ${c.name} v${c.latest.number}. Analyze the dataset again to apply it.`); onDone(); },
  );
  return (
    <form className="space-y-5" onSubmit={(e) => { e.preventDefault(); save.mutate(undefined); }}>
      <p className="rounded-xl border border-holo/20 bg-midnight/50 px-3.5 py-2.5 font-medium">{describeRule(rule)}</p>
      <Field label="Contract" help={replaces ? `Replaces: ${describeRule(replaces)}` : contract ? "The rule is added as a new version." : "A new contract is made and set for this dataset."}>
        {(p) => <select {...p} className="field" value={contract} onChange={(e) => setChoice(e.target.value)}><option value="">A new contract</option>{contracts.data?.items.map((c) => <option key={c.id} value={c.id}>{c.name}{c.id === dataset.data?.contract_id ? " (used by this dataset)" : ""}</option>)}</select>}
      </Field>
      <RuleForm rule={rule} columns={[]} disabled={false} change={(changes) => setRule((r) => ({ ...r, ...changes }) as Rule)} />
      {save.error && <InlineError message={save.error.message} />}
      <div className="flex justify-end"><button className="btn btn-primary" disabled={save.isPending || !dataset.data}><ListPlus size={16} /> {save.isPending ? "Saving" : "Save rule"}</button></div>
    </form>
  );
}

/** Turns what an analysis found into a contract rule. Shows nothing to viewers. */
export function RuleButton({ rule, datasetId, children = "Make this a rule" }: { rule: Rule; datasetId?: string | null; children?: ReactNode }) {
  const canEdit = useCanEdit();
  const [open, setOpen] = useState(false);
  if (!canEdit || !datasetId) return null;
  return (
    <>
      <button type="button" className="btn btn-ghost btn-sm" onClick={() => setOpen(true)}><ListPlus size={15} /> {children}</button>
      <Modal open={open} onOpenChange={setOpen} title="Make this a rule" description="Check the limits first. They come from this data, not from what is correct.">
        {open && <RuleDialogForm rule={rule} datasetId={datasetId} onDone={() => setOpen(false)} />}
      </Modal>
    </>
  );
}
