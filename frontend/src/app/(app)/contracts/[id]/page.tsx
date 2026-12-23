"use client";

import { Plus, Save, Trash2 } from "lucide-react";
import { useParams, useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { AnalysesTable } from "@/components/features/analysis";
import { cx, EmptyState, ErrorState, Field, GlassPanel, InlineError, Loaded, LoadingState, PageHeader, SeverityBadge, TabPanel, Tabs, useToast } from "@/components/ui";
import { CodeBlock } from "@/components/ui/code";
import { api, type AnalysisSummary, type Contract, type ContractVersion, type Page, type Rule, type Severity } from "@/lib/api";
import { dateTime, plural, sentence } from "@/lib/format";
import { useAction, useCanEdit, useDatasets, useVersion } from "@/lib/hooks";
import { describeRule, LOGICAL_TYPES, newRule, RULE_GROUPS, RULE_INFO, SEVERITIES, type RuleType } from "@/lib/rules";

type Change = (changes: Partial<Record<string, unknown>>) => void;
const list = (text: string) => text.split(/[\n,]/).map((v) => v.trim()).filter(Boolean);
const optional = (text: string) => (text === "" ? null : Number(text));

function ListField({ label, help, value, onChange, disabled }: { label: string; help?: string; value: string[]; onChange: (v: string[]) => void; disabled: boolean }) {
  const [text, setText] = useState(value.join("\n"));
  return <Field label={label} help={help ?? "One per line, or separated by commas."}>{(p) => <textarea {...p} disabled={disabled} className="field font-mono text-[14px]" rows={Math.min(8, Math.max(3, value.length))} value={text} onChange={(e) => { setText(e.target.value); onChange(list(e.target.value)); }} />}</Field>;
}

function RuleForm({ rule, columns, change, disabled }: { rule: Rule; columns: string[]; change: Change; disabled: boolean }) {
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
      {"tolerance" in rule && share("tolerance", "Exceptions allowed, %", "Share of values that may break the rule before it fails.")}
      <Field label="Severity" help="The policy decides what a failure of this severity does.">{(p) => <select {...p} disabled={disabled} className="field" value={rule.severity} onChange={(e) => change({ severity: e.target.value as Severity })}>{SEVERITIES.map((s) => <option key={s} value={s}>{sentence(s)}</option>)}</select>}</Field>
      <Field label="Advice when it fails" help="Optional. Replaces the standard recommendation.">{(p) => <input {...p} disabled={disabled} className="field" maxLength={300} value={rule.recommendation ?? ""} onChange={(e) => change({ recommendation: e.target.value || null })} />}</Field>
      <Field label="Rule id" help="Letters, digits, dots, dashes and underscores. Reports refer to it.">{(p) => <input {...p} disabled={disabled} className="field font-mono text-[14px]" pattern="[A-Za-z0-9_.\-]+" maxLength={80} value={rule.id} onChange={(e) => change({ id: e.target.value })} />}</Field>
    </div>
  );
}

/** Local ids keep the selection stable while a rule id is being edited. */
type Draft = { key: number; rule: Rule };
let counter = 0;
const toDrafts = (rules: Rule[]): Draft[] => rules.map((rule) => ({ key: ++counter, rule }));

function Editor({ contract }: { contract: Contract | null }) {
  const router = useRouter();
  const toast = useToast();
  const canEdit = useCanEdit() && !contract?.archived_at;
  const datasets = useDatasets();
  const [sample, setSample] = useState("");
  const columns = useVersion(datasets.data?.items.find((d) => d.id === (sample || datasets.data?.items.find((x) => contract && x.contract_id === contract.id)?.id))?.latest_version?.id).data?.ingest.columns.map((c) => c.name) ?? [];
  const [drafts, setDrafts] = useState<Draft[]>(() => toDrafts(contract?.latest.body.rules ?? []));
  const [selected, setSelected] = useState<number | null>(drafts[0]?.key ?? null);
  const [name, setName] = useState(contract?.name ?? "");
  const [description, setDescription] = useState(contract?.description ?? "");
  const [note, setNote] = useState("");
  const [search, setSearch] = useState("");
  const rules = drafts.map((d) => d.rule);
  const saved = JSON.stringify(contract?.latest.body.rules ?? []);
  const dirty = JSON.stringify(rules) !== saved;
  const save = useAction(
    async () => {
      const body = { rules };
      if (!contract) return api<Contract>("/contracts", { method: "POST", body: { name, description, body, note } });
      if (name !== contract.name || description !== contract.description) await api(`/contracts/${contract.id}`, { method: "PATCH", body: { name, description } });
      return dirty ? api<Contract>(`/contracts/${contract.id}/versions`, { method: "POST", body: { body, note } }) : contract;
    },
    (c) => {
      toast(contract && !dirty ? "Details saved." : `Saved ${c.name} v${c.latest.number}.`);
      setNote("");
      if (!contract) router.replace(`/contracts/${c.id}`);
    },
  );
  const add = (type: RuleType) => {
    const draft = { key: ++counter, rule: newRule(type, rules.map((r) => r.id)) };
    setDrafts([...drafts, draft]);
    setSelected(draft.key);
  };
  const current = drafts.find((d) => d.key === selected);
  const visible = (types: RuleType[]) => drafts.filter((d) => types.includes(d.rule.type) && `${describeRule(d.rule)} ${d.rule.id}`.toLowerCase().includes(search.toLowerCase()));
  return (
    <form className="space-y-5" onSubmit={(e) => { e.preventDefault(); save.mutate(undefined); }}>
      <GlassPanel>
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-[1fr_1.4fr_1fr_auto] lg:items-start">
          <Field label="Name">{(p) => <input {...p} disabled={!canEdit} className="field" value={name} onChange={(e) => setName(e.target.value)} required maxLength={120} />}</Field>
          <Field label="Description">{(p) => <input {...p} disabled={!canEdit} className="field" value={description} onChange={(e) => setDescription(e.target.value)} maxLength={2000} />}</Field>
          <Field label="What changed">{(p) => <input {...p} disabled={!canEdit} className="field" value={note} onChange={(e) => setNote(e.target.value)} maxLength={300} />}</Field>
          {canEdit && <button className="btn btn-primary lg:mt-[27px]" disabled={save.isPending || !rules.length || (!!contract && !dirty && name === contract.name && description === contract.description)}><Save size={16} /> {contract ? (dirty ? `Save as v${contract.latest.number + 1}` : "Save") : "Create contract"}</button>}
        </div>
        {save.error && <InlineError message={save.error.message} />}
      </GlassPanel>
      <div className="grid grid-cols-1 gap-5 xl:grid-cols-[minmax(0,1.35fr)_minmax(340px,1fr)]">
        <GlassPanel title={plural(rules.length, "rule")} actions={<input type="search" className="field !min-h-9 !w-44" placeholder="Find a rule" aria-label="Find a rule" value={search} onChange={(e) => setSearch(e.target.value)} />}>
          <div className="space-y-6">
            {RULE_GROUPS.map((group) => {
              const items = visible(group.types.map((t) => t.type));
              return (
                <section key={group.name} aria-label={group.name}>
                  <div className="mb-2 flex items-center justify-between gap-3">
                    <h3 className="font-semibold text-gold">{group.name}</h3>
                    {canEdit && (
                      <select aria-label={`Add a rule: ${group.name}`} className="field !min-h-8 !w-auto !py-1 text-[14px]" value="" onChange={(e) => e.target.value && add(e.target.value as RuleType)}>
                        <option value="">Add a rule</option>{group.types.map((t) => <option key={t.type} value={t.type}>{t.label}</option>)}
                      </select>
                    )}
                  </div>
                  {items.length ? (
                    <ul className="max-h-[330px] divide-y divide-holo/12 overflow-y-auto rounded-xl border border-holo/15">
                      {items.map((d) => (
                        <li key={d.key}>
                          <button type="button" aria-pressed={selected === d.key} onClick={() => setSelected(d.key)} className={cx("flex w-full items-center gap-3 px-3.5 py-2 text-left transition-colors hover:bg-violet/10", selected === d.key && "bg-violet/20")}>
                            <span className="min-w-0 flex-1"><span className="block truncate">{describeRule(d.rule)}</span><span className="block text-[13px] text-muted">{RULE_INFO[d.rule.type].label}</span></span>
                            <SeverityBadge severity={d.rule.severity ?? "high"} />
                          </button>
                        </li>
                      ))}
                    </ul>
                  ) : <p className="text-[14.5px] text-muted">{search ? "No match." : "No rules of this kind."}</p>}
                </section>
              );
            })}
          </div>
        </GlassPanel>
        <GlassPanel title={current ? RULE_INFO[current.rule.type].label : "Rule"} className="self-start xl:sticky xl:top-20"
          actions={current && canEdit && <button type="button" className="btn btn-danger btn-sm" onClick={() => { setDrafts(drafts.filter((d) => d.key !== current.key)); setSelected(null); }}><Trash2 size={14} /> Remove</button>}>
          {current ? (
            <RuleForm key={current.key} rule={current.rule} columns={columns} disabled={!canEdit} change={(changes) => setDrafts((all) => all.map((d) => (d.key === current.key ? { ...d, rule: { ...d.rule, ...changes } as Rule } : d)))} />
          ) : (
            <EmptyState icon={Plus} title="Select or add a rule">Choose a rule on the left to edit it.</EmptyState>
          )}
          {canEdit && (
            <Field label="Suggest column names from" className="mt-5 border-t border-holo/15 pt-4">{(p) => <select {...p} className="field" value={sample} onChange={(e) => setSample(e.target.value)}><option value="">{contract ? "The dataset that uses this contract" : "No dataset"}</option>{datasets.data?.items.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}</select>}</Field>
          )}
        </GlassPanel>
      </div>
    </form>
  );
}

function History({ id }: { id: string }) {
  const versions = useQuery({ queryKey: ["contract-versions", id], queryFn: () => api<ContractVersion[]>(`/contracts/${id}/versions`) });
  const [shown, setShown] = useState<string | null>(null);
  return (
    <GlassPanel title="Versions">
      <Loaded query={versions}>{(items) => (
        <ul className="divide-y divide-holo/12">{items.map((v) => (
          <li key={v.id} className="py-3">
            <div className="flex flex-wrap items-center gap-x-5 gap-y-1"><span className="font-semibold">v{v.number}</span><span className="flex-1 text-soft">{v.note || "No note"}</span><span className="text-soft">{plural(v.body.rules.length, "rule")}, {dateTime(v.created_at)}</span><button className="btn btn-ghost btn-sm" aria-expanded={shown === v.id} onClick={() => setShown(shown === v.id ? null : v.id)}>{shown === v.id ? "Hide" : "Show"} rules</button></div>
            {shown === v.id && <ul className="mt-3 grid grid-cols-1 gap-x-8 gap-y-1 text-[14.5px] text-soft md:grid-cols-2">{v.body.rules.map((r) => <li key={r.id}>{describeRule(r)}</li>)}</ul>}
          </li>
        ))}</ul>
      )}</Loaded>
    </GlassPanel>
  );
}

export default function ContractPage() {
  const { id } = useParams<{ id: string }>();
  const creating = id === "new";
  const [tab, setTab] = useState("rules");
  const contract = useQuery({ queryKey: ["contract", id], queryFn: () => api<Contract>(`/contracts/${id}`), enabled: !creating });
  const history = useQuery({ queryKey: ["contract-analyses", id], queryFn: () => api<Page<AnalysisSummary>>(`/contracts/${id}/analyses`), enabled: !creating && tab === "history" });
  const file = useMemo(() => {
    if (!contract.data) return "";
    const rules = contract.data.latest.body.rules.map((r) => Object.fromEntries(Object.entries(r).filter(([, v]) => v !== null)));
    return JSON.stringify({ name: contract.data.name, rules }, null, 2);
  }, [contract.data]);
  const back = { href: "/contracts", label: "All contracts" };
  if (creating) return <><PageHeader title="New contract" description="Add rules by group. Nothing is stored until you create the contract." back={back} /><Editor contract={null} /></>;
  if (contract.error) return <><PageHeader title="Contract" back={back} /><GlassPanel><ErrorState error={contract.error} /></GlassPanel></>;
  if (!contract.data) return <div className="pt-14"><LoadingState rows={8} /></div>;
  const c = contract.data;
  return (
    <>
      <PageHeader title={<>{c.name} <span className="text-gold">v{c.latest.number}</span></>} description={c.archived_at ? "This contract is archived and can no longer be edited." : c.description} back={back} />
      <Tabs label="Contract sections" value={tab} onChange={setTab} tabs={[{ value: "rules", label: "Rules" }, { value: "history", label: "Validation history" }, { value: "versions", label: "Versions" }, { value: "file", label: "As a file" }]}>
        <TabPanel value="rules"><Editor key={c.latest.id} contract={c} /></TabPanel>
        <TabPanel value="history"><GlassPanel title="Analyses that used this contract"><Loaded query={history}>{(p) => <AnalysesTable rows={p.items} empty={<EmptyState title="Not used yet">Set it as the contract of a dataset, or choose it when you start an analysis.</EmptyState>} />}</Loaded></GlassPanel></TabPanel>
        <TabPanel value="versions"><History id={c.id} /></TabPanel>
        <TabPanel value="file"><p className="mb-4 max-w-[75ch] text-soft">Keep the contract in your repository and update it from CI with <code className="font-mono text-[14px] text-gold">datasentinel contract-push contract.json</code>.</p><CodeBlock title="contract.json" code={file} /></TabPanel>
      </Tabs>
    </>
  );
}
