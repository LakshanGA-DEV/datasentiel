"use client";

import { Plus, Save, Trash2 } from "lucide-react";
import { useParams, useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { AnalysesTable } from "@/components/features/analysis";
import { RuleForm } from "@/components/features/rules";
import { cx, EmptyState, ErrorState, Field, GlassPanel, InlineError, Loaded, LoadingState, PageHeader, SeverityBadge, TabPanel, Tabs, useToast } from "@/components/ui";
import { CodeBlock } from "@/components/ui/code";
import { api, type AnalysisSummary, type Contract, type ContractVersion, type Page, type Rule } from "@/lib/api";
import { dateTime, plural } from "@/lib/format";
import { useAction, useCanEdit, useDatasets, useVersion } from "@/lib/hooks";
import { describeRule, newRule, RULE_GROUPS, RULE_INFO, type RuleType } from "@/lib/rules";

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
