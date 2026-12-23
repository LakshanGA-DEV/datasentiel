const LOCALE = "en-US";

export const integer = (value: number | null | undefined) => (value == null ? "–" : value.toLocaleString(LOCALE));

/** Four significant digits for ordinary numbers, exponent for extreme ones. */
export function number(value: number | null | undefined): string {
  if (value == null) return "–";
  if (value === 0) return "0";
  const size = Math.abs(value);
  if (size >= 1e9 || size < 1e-4) return value.toExponential(2);
  if (Number.isInteger(value)) return value.toLocaleString(LOCALE);
  return value.toLocaleString(LOCALE, { maximumFractionDigits: size >= 1000 ? 0 : size >= 100 ? 1 : size >= 1 ? 2 : 4 });
}

export const fixed = (value: number | null | undefined, digits = 3) => (value == null ? "–" : value.toFixed(digits));

export function percent(share: number | null | undefined, digits = 1): string {
  if (share == null) return "–";
  if (share > 0 && share < 0.001) return "<0.1%";
  return `${(share * 100).toFixed(share === 0 || share === 1 ? 0 : digits)}%`;
}

export const score = (value: number | null | undefined) => (value == null ? "–" : value.toFixed(1));

export function pValue(value: number | null | undefined): string {
  if (value == null) return "–";
  return value < 0.0001 ? "< 0.0001" : value.toFixed(4);
}

export function bytes(value: number): string {
  if (value < 1024) return `${value} B`;
  if (value < 1024 ** 2) return `${(value / 1024).toFixed(1)} KB`;
  if (value < 1024 ** 3) return `${(value / 1024 ** 2).toFixed(1)} MB`;
  return `${(value / 1024 ** 3).toFixed(2)} GB`;
}

export function ago(iso: string | null | undefined, now = Date.now()): string {
  if (!iso) return "never";
  const seconds = Math.round((now - new Date(iso).getTime()) / 1000);
  if (seconds < 45) return "just now";
  const units: [number, string][] = [
    [60, "min"],
    [60, "hr"],
    [24, "day"],
  ];
  let value = seconds;
  let name = "sec";
  for (const [size, next] of units) {
    if (Math.round(value) < size) break;
    value /= size;
    name = next;
  }
  if (name === "day" && value > 30) return dateTime(iso, false);
  const rounded = Math.round(value);
  return `${rounded} ${name}${rounded === 1 || name === "min" ? "" : "s"} ago`;
}

export function dateTime(iso: string | null | undefined, time = true): string {
  if (!iso) return "–";
  return new Date(iso).toLocaleString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
    ...(time ? { hour: "2-digit", minute: "2-digit" } : {}),
  });
}

export const words = (code: string) => code.replaceAll("_", " ");
export const sentence = (code: string) => {
  const text = words(code);
  return text.charAt(0).toUpperCase() + text.slice(1);
};
export const shortHash = (hash: string) => hash.slice(0, 12);
export const plural = (count: number, one: string, many = `${one}s`) => `${integer(count)} ${count === 1 ? one : many}`;
