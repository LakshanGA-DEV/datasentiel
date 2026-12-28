"use client";

import { useId, useMemo, type ReactNode } from "react";
import { Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, ComposedChart, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { ColumnProfile, FeatureDrift, Overview, QualityScore } from "@/lib/api";
import { dateTime, integer, number, percent, score as formatScore, words } from "@/lib/format";
import { useReducedMotion } from "@/lib/hooks";
import { cx, StatusIndicator } from "../ui";

const REFERENCE = "var(--color-reference)";
const CURRENT = "var(--color-current)";
const axis = { stroke: "transparent", tick: { fill: "#cbbbd6", fontSize: 12.5 }, tickLine: false } as const;
const grid = <CartesianGrid vertical={false} stroke="rgb(192 132 252 / 0.13)" />;

const TipBox = ({ title, rows }: { title: ReactNode; rows: { name: string; value: ReactNode; colour?: string }[] }) => (
  <div className="rounded-xl border border-holo/35 bg-violet-deep/95 px-3 py-2 text-[13.5px] shadow-panel">
    <p className="mb-1 font-semibold">{title}</p>
    {rows.map((row) => (
      <p key={row.name} className="tabular flex items-center gap-2 text-soft">
        {row.colour && <span aria-hidden className="h-2 w-2 rounded-full" style={{ background: row.colour }} />}
        {row.name}
        <span className="ml-auto pl-4 font-medium text-ink">{row.value}</span>
      </p>
    ))}
  </div>
);

export const SeriesLegend = ({ reference = "Reference", current = "Current" }: { reference?: string; current?: string }) => (
  <ul className="flex flex-wrap gap-x-5 gap-y-1 text-[13.5px] text-soft">
    {[[reference, REFERENCE], [current, CURRENT]].map(([name, colour]) => (
      <li key={colour} className="flex items-center gap-2">
        <span aria-hidden className="h-1 w-5 rounded-full" style={{ background: colour }} />
        {name}
      </li>
    ))}
  </ul>
);

/* ---------------------------------------------------------------- score */

export function QualityGauge({ value, coverage, size = 176 }: { value: number | null; coverage?: number; size?: number }) {
  const id = useId();
  const radius = 78;
  const length = 2 * Math.PI * radius;
  const share = (value ?? 0) / 100;
  return (
    <div role="img" aria-label={value === null ? "No quality score" : `Quality score ${formatScore(value)} out of 100`} className="relative shrink-0" style={{ width: size * 1.3, height: size }}>
      <svg viewBox="-130 -100 260 200" className="absolute inset-0 h-full w-full overflow-visible" aria-hidden>
        <defs>
          <linearGradient id={`${id}g`} x1="0" y1="1" x2="1" y2="0">
            <stop offset="0" stopColor="#8b3ff0" />
            <stop offset="0.5" stopColor="#ed4fcb" />
            <stop offset="1" stopColor="#ffd18a" />
          </linearGradient>
          <radialGradient id={`${id}b`}>
            <stop offset="0.55" stopColor="#a855f7" stopOpacity="0" />
            <stop offset="0.8" stopColor="#a855f7" stopOpacity="0.32" />
            <stop offset="1" stopColor="#ed4fcb" stopOpacity="0" />
          </radialGradient>
        </defs>
        <circle r="98" fill={`url(#${id}b)`} />
        {/* The far half of the orbit passes behind the ring. */}
        <path d="M-124 14A124 30 0 0 1 124 14" fill="none" stroke="#c084fc" strokeOpacity="0.35" transform="rotate(-9)" />
        <circle r={radius} fill="#160c22" fillOpacity="0.72" stroke="#3b2650" strokeWidth="13" />
        <circle
          r={radius} fill="none" stroke={`url(#${id}g)`} strokeWidth="13" strokeLinecap="round" transform="rotate(-90)"
          strokeDasharray={length} strokeDashoffset={length * (1 - share)}
          style={{ transition: "stroke-dashoffset 1100ms var(--ease-out-expo)" }}
          opacity={value === null ? 0 : 1}
        />
        <path d="M-124 14A124 30 0 0 0 124 14" fill="none" stroke="#ffd18a" strokeOpacity="0.55" transform="rotate(-9)" />
        <circle cx="96" cy="19" r="3.4" fill="#ffd18a" transform="rotate(-9)" />
      </svg>
      <div className="absolute inset-0 flex flex-col items-center justify-center">
        <span className="tabular text-[39px] font-semibold leading-none">{formatScore(value)}</span>
        <span className="mt-1.5 text-[13.5px] text-soft">Quality score</span>
        {coverage !== undefined && coverage < 1 && <span className="mt-0.5 text-[12.5px] text-gold">{percent(coverage, 0)} of weight</span>}
      </div>
    </div>
  );
}

/** Six dimensions. "No evidence" is a state of its own, not a full or empty bar. */
export function DimensionBars({ scores, detailed }: { scores: QualityScore; detailed?: boolean }) {
  return (
    <ul className={cx("min-w-0 flex-1", detailed ? "space-y-4" : "space-y-2.5")}>
      {scores.dimensions.map((d) => (
        <li key={d.name}>
          <div className="grid grid-cols-[minmax(0,140px)_minmax(48px,1fr)_auto] items-center gap-3">
            <span className="text-[14px] capitalize">{words(d.name)}</span>
            <span aria-hidden className="h-[7px] overflow-hidden rounded-full bg-[#3b2650]">
              {d.score !== null && (
                <span className="block h-full rounded-full bg-gradient-to-r from-[#8b3ff0] via-magenta to-gold" style={{ width: `${d.score}%`, backgroundSize: `${10000 / Math.max(d.score, 1)}% 100%`, transition: "width 900ms var(--ease-out-expo)" }} />
              )}
            </span>
            <span className={cx("tabular min-w-[42px] text-right text-[14px]", d.score === null ? "text-muted" : "font-medium")}>{d.score === null ? "No evidence" : formatScore(d.score)}</span>
          </div>
          {detailed && (
            <div className="mt-1.5 text-[13.5px] text-soft">
              <p>{d.details.join(" ")}</p>
              <p className="mt-0.5 text-muted">
                {d.formula}
                {d.score !== null && `. Adds ${d.contribution.toFixed(1)} points at ${percent(d.effective_weight, 0)} weight.`}
              </p>
            </div>
          )}
        </li>
      ))}
    </ul>
  );
}

/* ---------------------------------------------------------------- drift */

type DistributionRow = { x?: number; label: string; reference: number; current: number };

function toRows(d: FeatureDrift["distribution"]): DistributionRow[] {
  if (!d) return [];
  if (d.kind === "categories") return d.labels!.map((label, i) => ({ label, reference: d.reference[i]!, current: d.current[i]! }));
  return d.reference.map((share, i) => {
    const [low, high] = [d.edges![i]!, d.edges![i + 1]!];
    return { x: (low + high) / 2, label: `${number(low)} to ${number(high)}`, reference: share, current: d.current[i]! };
  });
}

/** Reference and current on shared bins. The unit is the share of each side's rows. */
export function DriftChart({ feature, height = 250 }: { feature: FeatureDrift; height?: number }) {
  const id = useId();
  const still = useReducedMotion();
  const d = feature.distribution;
  const data = toRows(d);
  if (!d) return <p className="py-10 text-center text-soft">There is not enough data to draw this distribution.</p>;
  const tip = (
    <Tooltip
      cursor={{ stroke: "#ffd18a", strokeOpacity: 0.5, fill: "rgb(192 132 252 / 0.08)" }}
      content={({ active, payload }) => {
        const row = payload?.[0]?.payload as DistributionRow | undefined;
        return active && row ? (
          <TipBox title={row.label} rows={[
            { name: "Reference", value: percent(row.reference), colour: REFERENCE },
            { name: "Current", value: percent(row.current), colour: CURRENT },
          ]} />
        ) : null;
      }}
    />
  );
  const description = `Distribution of ${feature.feature}: reference compared with current.`;
  if (d.kind === "categories") {
    return (
      <div role="img" aria-label={description}>
        <ResponsiveContainer width="100%" height={Math.max(height, data.length * 38 + 30)}>
          <BarChart data={data} layout="vertical" barGap={2} barCategoryGap="26%" margin={{ left: 0, right: 14, top: 4, bottom: 0 }} accessibilityLayer>
            <CartesianGrid horizontal={false} stroke="rgb(192 132 252 / 0.13)" />
            <XAxis type="number" {...axis} tickFormatter={(v: number) => percent(v, 0)} />
            <YAxis type="category" dataKey="label" width={112} {...axis} interval={0} tickFormatter={(v: string) => (v.length > 15 ? `${v.slice(0, 14)}…` : v)} />
            {tip}
            <Bar dataKey="reference" fill={REFERENCE} radius={[0, 4, 4, 0]} maxBarSize={13} isAnimationActive={!still} />
            <Bar dataKey="current" fill={CURRENT} radius={[0, 4, 4, 0]} maxBarSize={13} isAnimationActive={!still} />
          </BarChart>
        </ResponsiveContainer>
      </div>
    );
  }
  return (
    <div role="img" aria-label={description}>
      <ResponsiveContainer width="100%" height={height}>
        <AreaChart data={data} margin={{ left: 0, right: 14, top: 8, bottom: 0 }} accessibilityLayer>
          <defs>
            {[["r", "#a855f7"], ["c", "#ffc24b"]].map(([key, colour]) => (
              <linearGradient key={key} id={`${id}${key}`} x1="0" y1="0" x2="0" y2="1">
                <stop offset="0" stopColor={colour} stopOpacity="0.5" />
                <stop offset="1" stopColor={colour} stopOpacity="0.04" />
              </linearGradient>
            ))}
          </defs>
          {grid}
          <XAxis dataKey="x" type="number" domain={["dataMin", "dataMax"]} {...axis} tickFormatter={(v: number) => number(v)} minTickGap={36} />
          <YAxis {...axis} width={46} tickFormatter={(v: number) => percent(v, 0)} />
          {tip}
          <Area dataKey="reference" type="monotone" stroke={REFERENCE} strokeWidth={2} fill={`url(#${id}r)`} isAnimationActive={!still} />
          <Area dataKey="current" type="monotone" stroke={CURRENT} strokeWidth={2} fill={`url(#${id}c)`} isAnimationActive={!still} />
        </AreaChart>
      </ResponsiveContainer>
      {d.clipped && <p className="mt-1.5 text-[13px] text-muted">Extreme values lie outside this range. They are counted in the outermost bins.</p>}
    </div>
  );
}

/* -------------------------------------------------------------- profile */

export function DistributionChart({ column, height = 240 }: { column: ColumnProfile; height?: number }) {
  const still = useReducedMotion();
  const data = useMemo(() => {
    if (column.numeric) {
      return column.numeric.histogram.map((b) => ({ label: `${number(b.lower)} to ${number(b.upper)}`, tick: number((b.lower + b.upper) / 2), count: b.count, other: false }));
    }
    if (column.categorical) {
      const rows = column.categorical.top_values.slice(0, 12).map((v) => ({ label: v.value, tick: v.value, count: v.count, other: false }));
      const rest = column.categorical.other_count + column.categorical.top_values.slice(12).reduce((sum, v) => sum + v.count, 0);
      return rest ? [...rows, { label: "All other values", tick: "Other", count: rest, other: true }] : rows;
    }
    return [];
  }, [column]);
  if (!data.length) return <p className="py-10 text-center text-soft">This column has no values to draw.</p>;
  const total = column.count - column.missing_count;
  const tip = (
    <Tooltip
      cursor={{ fill: "rgb(192 132 252 / 0.1)" }}
      content={({ active, payload }) => {
        const row = payload?.[0]?.payload as (typeof data)[number] | undefined;
        return active && row ? <TipBox title={row.label} rows={[{ name: "Rows", value: integer(row.count) }, { name: "Share", value: percent(row.count / total) }]} /> : null;
      }}
    />
  );
  const categorical = !column.numeric;
  return (
    <div role="img" aria-label={`Distribution of ${column.name}`}>
      <ResponsiveContainer width="100%" height={categorical ? Math.max(height, data.length * 30 + 20) : height}>
        {categorical ? (
          <BarChart data={data} layout="vertical" barCategoryGap="28%" margin={{ left: 0, right: 14, top: 4, bottom: 0 }} accessibilityLayer>
            <CartesianGrid horizontal={false} stroke="rgb(192 132 252 / 0.13)" />
            <XAxis type="number" {...axis} tickFormatter={(v: number) => integer(v)} allowDecimals={false} />
            <YAxis type="category" dataKey="tick" width={112} {...axis} interval={0} tickFormatter={(v: string) => (v.length > 15 ? `${v.slice(0, 14)}…` : v)} />
            {tip}
            <Bar dataKey="count" radius={[0, 4, 4, 0]} maxBarSize={18} isAnimationActive={!still}>
              {data.map((row) => <Cell key={row.label} fill={row.other ? "#6d5683" : "#b26bf8"} />)}
            </Bar>
          </BarChart>
        ) : (
          <BarChart data={data} barCategoryGap={1.5} margin={{ left: 0, right: 14, top: 8, bottom: 0 }} accessibilityLayer>
            {grid}
            <XAxis dataKey="tick" {...axis} minTickGap={34} />
            <YAxis {...axis} width={50} tickFormatter={(v: number) => integer(v)} allowDecimals={false} />
            {tip}
            <Bar dataKey="count" fill="#b26bf8" radius={[3, 3, 0, 0]} isAnimationActive={!still} />
          </BarChart>
        )}
      </ResponsiveContainer>
    </div>
  );
}

/* ---------------------------------------------------------------- trend */

export function QualityTrend({ points, onSelect, height = 230 }: { points: Overview["trend"]; onSelect?: (analysisId: string) => void; height?: number }) {
  const id = useId();
  const still = useReducedMotion();
  const times = points.map((p) => new Date(p.completed_at).getTime());
  // Within two days a date alone would repeat on every tick.
  const format: Intl.DateTimeFormatOptions = Math.max(...times) - Math.min(...times) < 2 * 86_400_000 ? { hour: "2-digit", minute: "2-digit" } : { day: "numeric", month: "short" };
  const data = points.map((p, i) => ({ ...p, i, short: new Date(p.completed_at).toLocaleString("en-GB", format) }));
  const lowest = Math.min(...points.map((p) => p.quality_score));
  const floor = Math.max(0, Math.floor((lowest - 5) / 10) * 10);
  return (
    <div role="img" aria-label={`Quality score of the last ${points.length} analyses, lowest ${formatScore(lowest)}.`}>
      <ResponsiveContainer width="100%" height={height}>
        <AreaChart data={data} margin={{ left: 0, right: 14, top: 10, bottom: 0 }} accessibilityLayer onClick={(state) => {
          const point = data[Number(state?.activeTooltipIndex)];
          if (point) onSelect?.(point.analysis_id);
        }} style={{ cursor: onSelect ? "pointer" : undefined }}>
          <defs>
            <linearGradient id={id} x1="0" y1="0" x2="0" y2="1">
              <stop offset="0" stopColor="#ed4fcb" stopOpacity="0.42" />
              <stop offset="1" stopColor="#a855f7" stopOpacity="0.03" />
            </linearGradient>
          </defs>
          {grid}
          <XAxis dataKey="i" {...axis} tickFormatter={(i: number) => data[i]?.short ?? ""} minTickGap={46} />
          <YAxis domain={[floor, 100]} {...axis} width={40} />
          <Tooltip
            cursor={{ stroke: "#ffd18a", strokeOpacity: 0.55 }}
            content={({ active, payload }) => {
              const p = payload?.[0]?.payload as (typeof data)[number] | undefined;
              return active && p ? (
                <div className="space-y-1.5">
                  <TipBox title={`${p.dataset_name} v${p.version}`} rows={[{ name: "Quality score", value: formatScore(p.quality_score), colour: "var(--color-gold)" }, { name: "Finished", value: dateTime(p.completed_at) }]} />
                  <StatusIndicator status={p.decision} />
                </div>
              ) : null;
            }}
          />
          <Area dataKey="quality_score" type="linear" stroke="#ffd18a" strokeWidth={2} fill={`url(#${id})`} isAnimationActive={!still}
            dot={data.length <= 40 ? { r: 3.5, fill: "#ffd18a", stroke: "#1b1027", strokeWidth: 2 } : false} activeDot={{ r: 5.5, fill: "#fff8ff", stroke: "#ed4fcb", strokeWidth: 2 }} />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  );
}

/* ------------------------------------------------------- over versions */

export type VersionPoint = { number: number; value: number | null; low?: number | null; high?: number | null; note?: string | null };

/** One measure from version to version. Versions without a value leave a gap. */
export function VersionChart({ title, points, format, floor, height = 170 }: { title: string; points: VersionPoint[]; format: (value: number) => string; floor?: number; height?: number }) {
  const still = useReducedMotion();
  const data = points.map((p) => ({ ...p, name: `v${p.number}`, band: p.low != null && p.high != null ? [p.low, p.high] : null }));
  const known = points.filter((p) => p.value !== null);
  const latest = known.at(-1);
  const banded = data.some((d) => d.band);
  return (
    <figure className="min-w-0">
      <figcaption className="mb-2 flex items-baseline justify-between gap-3"><span className="text-[14px] text-soft">{title}</span><span className="tabular text-[17px] font-semibold">{latest ? format(latest.value!) : "–"}</span></figcaption>
      {known.length ? (
        <div role="img" aria-label={`${title}: ${known.map((p) => `v${p.number} ${format(p.value!)}`).join(", ")}.`}>
          <ResponsiveContainer width="100%" height={height}>
            <ComposedChart data={data} margin={{ left: 0, right: 10, top: 8, bottom: 0 }} accessibilityLayer>
              {grid}
              <XAxis dataKey="name" {...axis} minTickGap={18} padding={{ left: 12, right: 12 }} />
              <YAxis {...axis} width={58} tickCount={4} tickFormatter={(v: number) => format(v)} domain={[floor ?? "auto", "auto"]} allowDecimals />
              <Tooltip cursor={{ stroke: "#ffd18a", strokeOpacity: 0.55 }} content={({ active, payload }) => {
                const p = payload?.[0]?.payload as (typeof data)[number] | undefined;
                return active && p ? <TipBox title={p.name} rows={[
                  { name: title, value: p.value === null ? "Not measured" : format(p.value), colour: "var(--color-gold)" },
                  ...(p.band ? [{ name: "Middle 90%", value: `${format(p.band[0]!)} to ${format(p.band[1]!)}` }] : []),
                  ...(p.note ? [{ name: "Note", value: p.note }] : []),
                ]} /> : null;
              }} />
              {banded && <Area dataKey="band" stroke="none" fill="#a855f7" fillOpacity={0.24} isAnimationActive={!still} />}
              <Line dataKey="value" type="linear" stroke="#ffd18a" strokeWidth={2} dot={{ r: 3.5, fill: "#ffd18a", stroke: "#1b1027", strokeWidth: 2 }} activeDot={{ r: 5.5, fill: "#fff8ff", stroke: "#ed4fcb", strokeWidth: 2 }} isAnimationActive={!still} />
            </ComposedChart>
          </ResponsiveContainer>
        </div>
      ) : <p className="grid place-items-center rounded-xl border border-dashed border-holo/25 text-[14px] text-muted" style={{ height }}>Not measured yet</p>}
    </figure>
  );
}
