"use client";

import { useState } from "react";
import type { Profile, RelationshipChange, Relationships } from "@/lib/api";
import { integer, percent, plural, pValue } from "@/lib/format";
import { cx, DataTable, EmptyState, GlassPanel, StatusIndicator } from "../ui";

const side = (name: string, level?: string | null) => (level ? `${name} = ${level}` : name);
const signed = (value: number) => `${value > 0 ? "+" : value < 0 ? "−" : ""}${Math.abs(value).toFixed(2)}`;

/** Before and after on one line from -1 to 1. */
function Movement({ from, to }: { from: number; to: number }) {
  const at = (v: number) => `${((v + 1) / 2) * 100}%`;
  return (
    <span aria-hidden className="relative block h-3 w-[120px]">
      <span className="absolute inset-x-0 top-[5px] h-0.5 rounded-full bg-[#3b2650]" />
      <span className="absolute left-1/2 top-0.5 h-2 w-px bg-soft/50" />
      <span className="absolute top-[5px] h-0.5 bg-gold/70" style={{ left: at(Math.min(from, to)), width: `${(Math.abs(to - from) / 2) * 100}%` }} />
      <span className="absolute top-[1.5px] h-[9px] w-[9px] -translate-x-1/2 rounded-full border-2 border-midnight" style={{ left: at(from), background: "var(--color-reference)" }} />
      <span className="absolute top-[1.5px] h-[9px] w-[9px] -translate-x-1/2 rounded-full border-2 border-midnight" style={{ left: at(to), background: "var(--color-current)" }} />
    </span>
  );
}

export function ChangedRelations({ changes, compared }: { changes: RelationshipChange[]; compared: number }) {
  return (
    <GlassPanel title="How columns go together" hint="Two columns can each look unchanged while the relation between them breaks, for example after a wrong join. Correlation runs from −1 to +1; 0 means no relation.">
      {changes.length ? (
        <>
          <DataTable caption="Relations that changed" rows={changes} rowKey={(r) => `${r.a}|${r.b}`} columns={[
            { key: "pair", header: "Columns", sort: (r) => r.a, cell: (r) => <span className="font-medium">{side(r.a, r.a_level)} <span className="font-normal text-soft">and</span> {side(r.b, r.b_level)}</span> },
            { key: "class", header: "Result", cell: (r) => <StatusIndicator status={r.classification} label={r.classification === "significant_drift" ? "Broken" : "Changed"} /> },
            { key: "move", header: "−1 to +1", cell: (r) => <Movement from={r.reference} to={r.current} /> },
            { key: "before", header: "Before", align: "right", sort: (r) => r.reference, cell: (r) => signed(r.reference) },
            { key: "now", header: "Now", align: "right", sort: (r) => r.current, cell: (r) => signed(r.current) },
            { key: "q", header: "Adjusted p", align: "right", sort: (r) => r.q_value, cell: (r) => <span className="whitespace-nowrap">{pValue(r.q_value)}</span> },
          ]} />
          <p className="mt-3 text-[13.5px] text-muted">{plural(changes.length, "pair")} of {integer(compared)} changed. Compare a few records with the source: values may sit on the wrong rows.</p>
        </>
      ) : <p className="text-soft">{compared ? `All ${integer(compared)} pairs of columns go together as in the reference.` : "Relations need at least two suitable columns and 200 rows on each side."}</p>}
    </GlassPanel>
  );
}

/** Strength of every pair. One hue from faint to full, so it reads without a legend of colours. */
function Matrix({ data, selected, onSelect }: { data: Relationships; selected: string | null; onSelect: (pair: string) => void }) {
  const small = data.columns.length > 14;
  return (
    <div className="overflow-auto pb-1" tabIndex={0} role="region" aria-label="Strength of every pair of columns">
      <table className="border-separate border-spacing-[3px]">
        <caption className="sr-only">Strength of the relation between columns, from 0 to 1</caption>
        <thead>
          <tr>
            <td />
            {data.columns.slice(0, -1).map((c) => <th key={c} scope="col" className="h-[104px] p-0 align-bottom font-normal"><span className="mx-auto block max-h-[100px] rotate-180 overflow-hidden text-ellipsis whitespace-nowrap text-left text-[13px] text-soft [writing-mode:vertical-rl]" title={c}>{c}</span></th>)}
          </tr>
        </thead>
        <tbody>
          {data.columns.slice(1).map((row, i) => (
            <tr key={row}>
              <th scope="row" className="max-w-[150px] truncate pr-2 text-right text-[13px] font-normal text-soft" title={row}>{row}</th>
              {data.columns.slice(0, i + 1).map((column, j) => {
                const value = data.matrix[i + 1]![j]!;
                const key = `${column}|${row}`;
                return (
                  <td key={column} className="p-0">
                    <button type="button" title={`${column} and ${row}: ${value.toFixed(2)}`} aria-label={`${column} and ${row}: ${value.toFixed(2)}`} aria-pressed={selected === key} onClick={() => onSelect(key)}
                      className={cx("tabular block rounded-[7px] text-center text-[12.5px] transition-shadow hover:shadow-[0_0_0_2px_var(--color-gold)]", small ? "h-6 w-6" : "h-9 w-11", selected === key && "shadow-[0_0_0_2px_var(--color-gold)]", value < 0.3 ? "text-muted" : "text-ink")}
                      style={{ background: `rgb(139 63 240 / ${(0.07 + 0.88 * value).toFixed(2)})` }}>
                      {!small && value.toFixed(2).replace("0.", ".")}
                    </button>
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

const strength = (value: number) => { const v = Math.abs(value); return v >= 0.8 ? "very strong" : v >= 0.6 ? "strong" : v >= 0.3 ? "moderate" : "weak"; };

export function RelationsPanel({ data }: { data: Relationships | null | undefined }) {
  const [selected, setSelected] = useState<string | null>(null);
  const names = data?.columns ?? [];
  const [a, b] = selected?.split("|") ?? [];
  const value = a && b && data ? (data.matrix[names.indexOf(a)]?.[names.indexOf(b)] ?? null) : null;
  return (
    <GlassPanel title="How columns go together" hint="Strength from 0 (no relation) to 1. For numbers it is the rank correlation. For categories it is the strongest relation of any single value.">
      {data ? (
        <div className="grid grid-cols-1 gap-7 xl:grid-cols-[auto_minmax(0,1fr)]">
          <div className="min-w-0">
            <Matrix data={data} selected={selected} onSelect={setSelected} />
            <p role="status" className="mt-3 min-h-6 text-soft">{value !== null ? <><span className="font-medium text-ink">{a}</span> and <span className="font-medium text-ink">{b}</span>: {value.toFixed(2)}, {strength(value)}.</> : "Select a cell to read it."}</p>
          </div>
          <div className="min-w-0">
            <DataTable caption="Strongest relations" rows={data.strongest} rowKey={(r) => `${r.a}|${r.b}`} selectedKey={selected} onRowClick={(r) => setSelected(`${r.a}|${r.b}`)} maxHeight={430}
              empty={<EmptyState title="No relation of 0.3 or more">The columns are largely independent of each other.</EmptyState>}
              columns={[
                { key: "pair", header: "Strongest pairs", sort: (r) => r.a, cell: (r) => <span>{side(r.a, r.a_level)} <span className="text-soft">and</span> {side(r.b, r.b_level)}</span> },
                { key: "v", header: "Strength", align: "right", sort: (r) => Math.abs(r.strength), cell: (r) => <span className="font-medium">{signed(r.strength)}</span> },
              ]} />
            <p className="mt-3 text-[13.5px] text-muted">From {integer(data.rows_used)} rows. A relation does not say which column causes the other.</p>
          </div>
        </div>
      ) : <p className="text-soft">Relations need at least two suitable columns and 200 rows. Versions profiled by an older release are measured again with their next analysis.</p>}
    </GlassPanel>
  );
}

export function LeakagePanel({ profile }: { profile: Profile }) {
  const hints = profile.leakage ?? [];
  if (!hints.length) return null;
  return (
    <GlassPanel title={`Columns that may give ${profile.target_column} away`} hint="A column that predicts the label almost perfectly on its own is often recorded after the outcome. A model trained on it looks excellent and then fails.">
      <ul className="space-y-3">{hints.map((h) => <li key={h.column}><span className="font-medium">{h.column}</span> <span className="tabular text-gold">{percent(h.score, 0)}</span><span className="block text-soft">{h.message}</span></li>)}</ul>
    </GlassPanel>
  );
}

