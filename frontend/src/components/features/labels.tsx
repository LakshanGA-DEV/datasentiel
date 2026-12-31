"use client";

import { useState } from "react";
import type { LabelCheck } from "@/lib/api";
import { integer, percent, plural } from "@/lib/format";
import { DataTable, EmptyState, Facts, FilterBar, GlassPanel } from "../ui";

const TRUST: Record<LabelCheck["reliability"], [string, string]> = {
  reliable: ["Good", "The check tested itself on a copy of this data. Most of the rows it names really have a wrong label."],
  hint: ["Fair", "The check tested itself on a copy of this data. About half of what it points out is right, so look before you change anything."],
  none: ["Too low", ""],
};

const NOTHING = "No label stands out. That does not prove that every label is right: the share of planted errors that the check found shows how much it can miss in this data.";

export function LabelWorkspace({ labels: l }: { labels: LabelCheck }) {
  const [given, setGiven] = useState("");
  const rows = l.listed.filter((x) => !given || x.given === given);
  const names = [...new Set(l.listed.map((x) => x.given))].sort();
  if (l.status === "not_checked") return <GlassPanel><EmptyState title="The labels were not checked">{l.reason}</EmptyState></GlassPanel>;
  const [trust, explained] = TRUST[l.reliability];
  return (
    <div className="space-y-5">
      <GlassPanel title={`Labels in ${l.column}`}>
        <Facts columns="grid-cols-2 sm:grid-cols-3 xl:grid-cols-6" items={[
          ["Checked", integer(l.checked)],
          [l.reliability === "hint" ? "Look odd" : "Probably wrong", l.reliability === "none" ? "No answer" : integer(l.suspects)],
          ["Trust in this answer", trust],
          ["Planted errors found", l.self_test ? percent(l.self_test.found) : "None"],
          ["Models agree with labels", percent(l.agreement)],
          ["Always guessing the most common", percent(l.baseline)],
        ]} />
        <p className="mt-4 max-w-[75ch] text-soft">{l.reliability !== "none" && !l.suspects ? NOTHING : explained || l.reason}</p>
        <p className="mt-2 max-w-[75ch] text-soft">A mistake that runs through the whole dataset is not found this way. For that, compare with a version you trust, or write a rule for what must hold.</p>
      </GlassPanel>
      {l.reliability !== "none" && (
        <GlassPanel title="Rows to look at">
          {names.length > 1 && (
            <FilterBar>
              <select className="field !w-auto" aria-label="Label" value={given} onChange={(e) => setGiven(e.target.value)}><option value="">All labels</option>{names.map((n) => <option key={n}>{n}</option>)}</select>
            </FilterBar>
          )}
          <DataTable caption="Labels that are probably wrong" rows={rows} rowKey={(x) => String(x.row)} maxHeight={520}
            empty={<EmptyState title="No label stands out" />}
            columns={[
              { key: "row", header: "Row", align: "right", sort: (x) => x.row, cell: (x) => integer(x.row) },
              { key: "given", header: "Label", sort: (x) => x.given, cell: (x) => <span className="font-medium">{x.given}</span> },
              { key: "suggested", header: "Rows like it say", sort: (x) => x.suggested, cell: (x) => x.suggested },
              { key: "probability", header: "Chance that it is wrong", align: "right", sort: (x) => x.probability, cell: (x) => percent(x.probability) },
            ]} />
          {l.listed.length < l.suspects && <p className="mt-3 text-[13.5px] text-muted">Showing the {integer(l.listed.length)} most likely of {plural(l.suspects, "suspect label")}.</p>}
        </GlassPanel>
      )}
    </div>
  );
}
