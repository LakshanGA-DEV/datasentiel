"use client";

import { CheckCircle2, CircleDashed, Download, Wand2 } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { api, type CleaningPlan } from "@/lib/api";
import { integer } from "@/lib/format";
import { EmptyState, GlassPanel, Loaded } from "../ui";
import { CodeBlock } from "../ui/code";

function Steps({ plan, active }: { plan: CleaningPlan; active: boolean }) {
  const steps = plan.steps.filter((s) => s.active === active);
  if (!steps.length) return null;
  const Icon = active ? CheckCircle2 : CircleDashed;
  return (
    <section>
      <h3 className="mb-2 font-semibold text-gold">{active ? "Repaired by the script" : "Left for you to decide"}</h3>
      <ul className="space-y-2">
        {steps.map((s, i) => (
          <li key={i} className="flex items-start gap-2.5">
            <Icon aria-hidden size={17} className={active ? "mt-0.5 shrink-0 text-good" : "mt-0.5 shrink-0 text-holo"} />
            <span>{s.title}{s.column && <>: <span className="font-medium">{s.column}</span></>}{s.affected ? <span className="text-soft"> ({integer(s.affected)})</span> : null}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}

/** A script to run on one's own copy. The server never changes stored data. */
export function CleaningPanel({ versionId, name }: { versionId: string; name: string }) {
  const plan = useQuery({ queryKey: ["cleaning", versionId], queryFn: () => api<CleaningPlan>(`/dataset-versions/${versionId}/cleaning`) });
  const download = (script: string) => {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([script], { type: "text/x-python" }));
    link.download = `clean-${name.replace(/[^A-Za-z0-9_-]+/g, "-").toLowerCase()}.py`;
    link.click();
    URL.revokeObjectURL(link.href);
  };
  return (
    <GlassPanel title="Repair script" hint="Written from this profile. DataSentinel never changes stored data: you read the script, run it on your own copy and upload the result as the next version."
      actions={plan.data && plan.data.steps.length > 0 && <button type="button" className="btn btn-ghost btn-sm" onClick={() => download(plan.data.script)}><Download size={14} /> Download</button>}>
      <Loaded query={plan}>
        {(p) => p.steps.length ? (
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-[minmax(260px,1fr)_minmax(0,1.6fr)]">
            <div className="space-y-5"><Steps plan={p} active /><Steps plan={p} active={false} /></div>
            <div className="max-h-[420px] min-w-0 overflow-y-auto rounded-2xl"><CodeBlock title="clean.py" code={p.script} /></div>
          </div>
        ) : <EmptyState icon={Wand2} title="Nothing to repair">No duplicates, placeholders, unreadable values or mixed spellings were found.</EmptyState>}
      </Loaded>
    </GlassPanel>
  );
}
