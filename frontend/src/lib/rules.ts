import type { Rule, Severity } from "./api";

export type RuleType = Rule["type"];
export const SEVERITIES: Severity[] = ["critical", "high", "medium", "low", "informational"];
export const LOGICAL_TYPES = ["integer", "float", "boolean", "datetime", "string"] as const;

/** Rule kinds in the order people usually think about them. */
export const RULE_GROUPS: { name: string; types: { type: RuleType; label: string; help: string }[] }[] = [
  {
    name: "Structure",
    types: [
      { type: "required_column", label: "Required column", help: "The column must exist." },
      { type: "column_type", label: "Data type", help: "Values must read as this type. Whole numbers are valid floats." },
      { type: "no_extra_columns", label: "No other columns", help: "Only the listed columns may exist." },
      { type: "row_count", label: "Row count", help: "The dataset must have a plausible size." },
    ],
  },
  {
    name: "Values",
    types: [
      { type: "null_limit", label: "Missing-value limit", help: "At most this share may be missing." },
      { type: "value_range", label: "Value range", help: "Numbers must lie between the limits." },
      { type: "allowed_values", label: "Allowed categories", help: "Only the listed values may appear." },
      { type: "pattern", label: "Text pattern", help: "The whole value must match an RE2 expression." },
    ],
  },
  {
    name: "Identity and time",
    types: [
      { type: "unique", label: "Unique values", help: "No value may repeat. Missing values are ignored." },
      { type: "primary_key", label: "Primary key", help: "The columns together identify each row and are never missing." },
      { type: "freshness", label: "Freshness", help: "The newest timestamp must be recent enough." },
      { type: "expression", label: "Row expression", help: "A condition every row must meet, such as end_date >= start_date." },
      { type: "matches_reference", label: "Matches the trusted version", help: "Each row, found again by its key, keeps the values it had in the reference version. Finds a single swapped label." },
    ],
  },
];
export const RULE_INFO = Object.fromEntries(RULE_GROUPS.flatMap((g) => g.types.map((t) => [t.type, t]))) as Record<RuleType, { type: RuleType; label: string; help: string }>;

export function newRule(type: RuleType, taken: string[], column = ""): Rule {
  const slug = column.replace(/[^A-Za-z0-9_.-]+/g, "_").slice(0, 50);
  const base = slug ? `${type}.${slug}` : type;
  let id = base;
  for (let n = 2; taken.includes(id); n++) id = `${base}_${n}`;
  const common = { id, severity: "high" as Severity, description: null, recommendation: null };
  const byType: Record<RuleType, object> = {
    required_column: { column },
    column_type: { column, expected: "integer" },
    no_extra_columns: { columns: [] },
    row_count: { min: 1, max: null },
    null_limit: { column, max_fraction: 0 },
    value_range: { column, min: 0, max: null, tolerance: 0 },
    allowed_values: { column, values: [], tolerance: 0 },
    pattern: { column, regex: "", tolerance: 0 },
    unique: { column },
    primary_key: { columns: [] },
    freshness: { column, max_age_hours: 24 },
    expression: { expression: "", tolerance: 0 },
    matches_reference: { key: [], columns: column ? [column] : [], tolerance: 0, allow_new_rows: true, allow_missing_rows: true },
  };
  return { ...common, type, ...byType[type] } as Rule;
}

const range = (min?: number | null, max?: number | null) => (min != null && max != null ? `${min} to ${max}` : min != null ? `at least ${min}` : `at most ${max}`);

export function describeRule(r: Rule): string {
  switch (r.type) {
    case "required_column": return `${r.column || "?"} exists`;
    case "column_type": return `${r.column || "?"} is ${r.expected}`;
    case "no_extra_columns": return `Only ${r.columns.length} listed columns`;
    case "row_count": return `Rows: ${range(r.min, r.max)}`;
    case "null_limit": return `${r.column || "?"}: at most ${+(r.max_fraction * 100).toFixed(4)}% missing`;
    case "value_range": return `${r.column || "?"}: ${range(r.min, r.max)}`;
    case "allowed_values": return `${r.column || "?"} is one of ${r.values.slice(0, 4).join(", ") || "?"}${r.values.length > 4 ? ` and ${r.values.length - 4} more` : ""}`;
    case "pattern": return `${r.column || "?"} matches ${r.regex || "?"}`;
    case "unique": return `${r.column || "?"} never repeats`;
    case "primary_key": return `${r.columns.join(" + ") || "?"} identifies each row`;
    case "freshness": return `${r.column || "?"} is at most ${r.max_age_hours} hours old`;
    case "expression": return r.expression || "?";
    case "matches_reference": return `${r.key.join(" + ") || "?"} keeps its trusted ${r.columns.slice(0, 4).join(", ") || "?"}${r.columns.length > 4 ? ` and ${r.columns.length - 4} more` : ""}`;
  }
}
