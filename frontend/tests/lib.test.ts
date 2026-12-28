import { describe, expect, it, vi } from "vitest";
import { safeNext } from "@/app/(auth)/form";
import { layout } from "@/components/features/lineage";
import { stepStates } from "@/components/features/analysis";
import { api, ApiError, query } from "@/lib/api";
import { ago, bytes, number, percent, pValue } from "@/lib/format";
import { detectDelimiter, parseCsv, parsePreview } from "@/lib/preview";
import { describeRule, newRule, RULE_INFO, type RuleType } from "@/lib/rules";
import { analysis } from "./helpers";

vi.mock("next/navigation", () => ({ useRouter: () => ({}), useSearchParams: () => new URLSearchParams() }));

describe("format", () => {
  it("never shows a small share as zero", () => {
    expect(percent(0.0002)).toBe("<0.1%");
    expect(percent(0)).toBe("0%");
    expect(percent(0.1234)).toBe("12.3%");
    expect(percent(null)).toBe("–");
  });
  it("keeps numbers readable at every scale", () => {
    expect([number(0), number(12), number(1234.56), number(0.01234), number(2e12), number(null)]).toEqual(["0", "12", "1,235", "0.0123", "2.00e+12", "–"]);
  });
  it("does not print a p-value of zero", () => expect(pValue(1e-300)).toBe("< 0.0001"));
  it("counts bytes", () => expect([bytes(10), bytes(2048), bytes(5 * 1024 ** 2)]).toEqual(["10 B", "2.0 KB", "5.0 MB"]));
  it("tells time", () => {
    const now = Date.parse("2026-01-10T12:00:00Z");
    const at = (s: number) => ago(new Date(now - s * 1000).toISOString(), now);
    expect([at(5), at(120), at(3600), at(7200), at(86400), at(5 * 86400), ago(null)]).toEqual(["just now", "2 min ago", "1 hr ago", "2 hrs ago", "1 day ago", "5 days ago", "never"]);
  });
});

describe("file preview", () => {
  it("honours quotes, escaped quotes and line breaks", () => {
    expect(parseCsv('a,"b ""x"", y"\r\n"line\n2",3\n', ",", 9)).toEqual([["a", 'b "x", y'], ["line\n2", "3"]]);
  });
  it("detects the delimiter", () => expect(["a;b;c", "a\tb", "a|b", "a"].map(detectDelimiter)).toEqual([";", "\t", "|", ","]));
  it.each([
    ["x.csv", "", "is empty"],
    ["x.csv", "a,b\n", "no data rows"],
    ["x.csv", "PAR1....", "not a CSV"],
    ["x.parquet", "a,b\n1,2", "not a Parquet"],
    ["x.xlsx", "PK..", "unsupported type"],
  ])("refuses %s with content %j", async (name, content, message) => {
    expect(await parsePreview(new File([content], name))).toEqual({ problem: expect.stringContaining(message) });
  });
  it("reads a small file without a final line break", async () => {
    expect(await parsePreview(new File(["a,b\n1,2"], "x.CSV"))).toEqual({ kind: "csv", columns: ["a", "b"], rows: [["1", "2"]] });
  });
});

describe("api", () => {
  it("turns the error body into a message with a request id", async () => {
    vi.stubGlobal("fetch", async () => new Response(JSON.stringify({ error: { code: "conflict", message: "Taken.", request_id: "r1" } }), { status: 409 }));
    await expect(api("/x")).rejects.toMatchObject({ status: 409, code: "conflict", message: "Taken.", requestId: "r1" });
  });
  it("explains a gateway answer that is not JSON", async () => {
    vi.stubGlobal("fetch", async () => new Response("<html>Bad gateway", { status: 502 }));
    await expect(api("/x")).rejects.toThrow("not responding");
  });
  it("explains a lost connection", async () => {
    vi.stubGlobal("fetch", async () => { throw new TypeError("failed"); });
    await expect(api("/x")).rejects.toBeInstanceOf(ApiError);
  });
  it("sends the header that protects cookie requests", async () => {
    let headers: Record<string, string> = {};
    vi.stubGlobal("fetch", async (_: string, init: RequestInit) => { headers = init.headers as never; return new Response(null, { status: 204 }); });
    await api("/x", { method: "POST" });
    expect(headers["X-DataSentinel-Client"]).toBe("web");
  });
  it("leaves empty filters out", () => expect(query({ a: "", b: undefined, c: 0, d: "x y" })).toBe("?c=0&d=x+y"));
});

describe("sign-in redirect", () => {
  it("only accepts paths of this app", () => {
    expect(["/datasets", "//evil.example", "https://evil.example", "/\\evil.example", null].map(safeNext)).toEqual(["/datasets", "/", "/", "/", "/"]);
  });
});

describe("rules", () => {
  it("creates and describes every rule type", () => {
    for (const type of Object.keys(RULE_INFO) as RuleType[]) {
      const rule = newRule(type, [], "age");
      expect(rule.type).toBe(type);
      expect(describeRule(rule)).not.toContain("undefined");
    }
  });
  it("gives new rules an unused id", () => expect(newRule("unique", ["unique.my_col", "unique.my_col_2"], "my col").id).toBe("unique.my_col_3"));
});

describe("workflow state", () => {
  it("follows the stage of a running analysis", () => {
    expect(stepStates(analysis({ status: "running", stage: "drift", decision: null }))).toEqual({ upload: "completed", profile: "completed", validate: "completed", drift: "running", gate: "pending", report: "pending" });
  });
  it("shows unused steps as skipped, not as done", () => {
    expect(stepStates(analysis({ contract: null, reference: null }))).toMatchObject({ validate: "skipped", drift: "skipped", gate: "completed" });
  });
  it("shows where a failed run stopped", () => {
    expect(stepStates(analysis({ status: "failed", decision: null, stage: "drift" }))).toEqual({ upload: "completed", profile: "completed", validate: "completed", drift: "failed", gate: "pending", report: "pending" });
    expect(stepStates(analysis({ status: "failed", decision: null, stage: "anomalies" })).gate).toBe("failed");
    expect(stepStates(analysis({ status: "failed", decision: null }))).toMatchObject({ profile: "failed", gate: "pending", report: "pending" });
  });
  it("is pending before anything ran", () => expect(new Set(Object.values(stepStates(null)))).toEqual(new Set(["pending"])));
});

describe("lineage layout", () => {
  const node = (id: string, type = "version") => ({ id, type, label: id, detail: "", created_at: "2026-01-01", data: {} }) as never;
  it("gives each version a band, with its past on the left and its use on the right", () => {
    const at = (day: number, id: string, type: string) => ({ ...(node(id, type) as object), created_at: `2026-01-0${day}` }) as never;
    const places = layout({
      dataset_id: "d",
      nodes: [at(4, "check2", "analysis"), at(1, "file", "source"), at(1, "v1", "version"), at(3, "v2", "version"), at(2, "check1", "analysis")],
      edges: [
        { source: "file", target: "v1", relation: "source" }, { source: "v1", target: "v2", relation: "parent of" },
        { source: "v1", target: "check1", relation: "analysed by" }, { source: "v2", target: "check2", relation: "analysed by" },
        { source: "v1", target: "check2", relation: "reference for" },
      ],
    });
    const p = (id: string) => places.get(id)!;
    expect(p("file").x).toBeLessThan(p("v1").x);
    expect(p("v1").x).toBeLessThan(p("check1").x);
    expect(p("v1").x).toBe(p("v2").x);
    expect(p("v1").y).toBeLessThan(p("v2").y);
    expect(p("check1").y).toBe(p("v1").y);
    expect(p("check2").y).toBe(p("v2").y);
    expect(new Set([...places.values()].map((v) => `${v.x},${v.y}`)).size).toBe(5);
  });
  it("survives a cycle", () => {
    const places = layout({ dataset_id: "d", nodes: [node("a"), node("b")], edges: [{ source: "a", target: "b", relation: "" }, { source: "b", target: "a", relation: "" }] });
    expect(places.size).toBe(2);
  });
});
