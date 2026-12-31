import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { DimensionBars, DriftChart, QualityGauge, QualityTrend } from "@/components/charts";
import { AnalysesTable, RuleResults, RunningPanel } from "@/components/features/analysis";
import { CleaningPanel } from "@/components/features/cleaning";
import { FeatureDetail } from "@/components/features/drift";
import { LabelWorkspace } from "@/components/features/labels";
import { ChangedRelations } from "@/components/features/relations";
import { RemovalActions } from "@/components/features/removal";
import { RuleButton } from "@/components/features/rules";
import { Shell } from "@/components/shell/shell";
import { ConfirmButton, DataTable, Loaded, StatusIndicator } from "@/components/ui";
import CommandCenter from "@/app/(app)/page";
import UploadPage from "@/app/(app)/datasets/new/page";
import { AuthForm } from "@/app/(auth)/form";
import ContractPage from "@/app/(app)/contracts/[id]/page";
import { ApiError } from "@/lib/api";
import { analysis, feature, scores, serve, show } from "./helpers";

const router = { push: vi.fn(), replace: vi.fn() };
vi.mock("next/navigation", () => ({
  useRouter: () => router, usePathname: () => "/datasets", useSearchParams: () => new URLSearchParams(), useParams: () => ({ id: "new" }),
}));
beforeEach(() => { router.push.mockReset(); router.replace.mockReset(); });

const me = { user: { id: "u", email: "l@example.com", name: "Lakshan", role: "owner", active: true, created_at: "2026-01-01" }, workspace: { id: "w", name: "Lab", created_at: "2026-01-01" }, effective_role: "owner" };
const page = (items: unknown[]) => ({ items, total: items.length, limit: 50, offset: 0 });
const empty = { days: 30, datasets: { total: 0, new_in_range: 0 }, versions: { total: 0, new_in_range: 0 }, analyses: { total: 0, new_in_range: 0 }, healthy: 0, attention: 0, blocked: 0, not_evaluated: 0, score_buckets: [], latest_quality: null, latest_drift: null, drift_alerts: [], recent: [], trend: [], activity: [], queue: { queued: 0, running: 0, failed_in_range: 0, last_heartbeat: null }, setup: { dataset: true, contract: true, baseline: false, analysis: false, api_key: false } };

describe("states", () => {
  it("names a state in words, not only by colour", () => {
    show(<StatusIndicator status="BLOCK" />);
    expect(screen.getByText("Block")).toBeVisible();
  });
  it("shows loading, then an error with a way out", async () => {
    const refetch = vi.fn();
    const view = show(<Loaded query={{ data: undefined, error: null, isLoading: true }}>{() => null}</Loaded>);
    expect(screen.getAllByRole("status").length).toBeGreaterThan(0);
    view.unmount();
    show(<Loaded query={{ data: undefined, error: new ApiError(500, "x", "Broken.", "r9"), isLoading: false, refetch }}>{() => null}</Loaded>);
    expect(screen.getByRole("alert")).toHaveTextContent("Broken.");
    expect(screen.getByText("Request r9")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(refetch).toHaveBeenCalled();
  });
  it("asks before destroying and reports a failure", async () => {
    const run = vi.fn().mockRejectedValueOnce(new Error("Still in use.")).mockResolvedValueOnce(undefined);
    show(<ConfirmButton title="Archive it?" message="Gone from the list." confirm="Archive" onConfirm={run}>Remove</ConfirmButton>);
    await userEvent.click(screen.getByRole("button", { name: "Remove" }));
    expect(run).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Archive" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Still in use.");
    await userEvent.click(screen.getByRole("button", { name: "Archive" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  });
});

describe("table", () => {
  it("sorts with missing values last in both directions", async () => {
    show(<DataTable caption="T" rows={[{ n: 2 }, { n: null }, { n: 10 }]} rowKey={(r) => String(r.n)} columns={[{ key: "n", header: "N", sort: (r) => r.n, cell: (r) => String(r.n) }]} />);
    const cells = () => screen.getAllByRole("cell").map((c) => c.textContent);
    const button = screen.getByRole("button", { name: /N/ });
    await userEvent.click(button);
    expect(cells()).toEqual(["10", "2", "null"]);
    await userEvent.click(button);
    expect(cells()).toEqual(["2", "10", "null"]);
    expect(screen.getByRole("columnheader")).toHaveAttribute("aria-sort", "ascending");
  });
});

describe("charts", () => {
  it("shows the score and says when evidence is missing", () => {
    show(<><QualityGauge value={91.24} coverage={0.85} /><DimensionBars scores={scores} /></>);
    expect(screen.getByRole("img", { name: "Quality score 91.2 out of 100" })).toBeInTheDocument();
    expect(screen.getByText("85% of weight")).toBeInTheDocument();
    expect(screen.getByText("No evidence")).toBeInTheDocument();
  });
  it("draws both distributions and admits clipped tails", async () => {
    const { container } = show(<DriftChart feature={feature()} />);
    await waitFor(() => expect(container.querySelectorAll(".recharts-area")).toHaveLength(2));
    expect(screen.getByText(/counted in the outermost bins/)).toBeInTheDocument();
  });
  it("draws categories", async () => {
    const { container } = show(<DriftChart feature={feature({ kind: "categorical", distribution: { kind: "categories", labels: ["web", "store"], edges: null, reference: [0.7, 0.3], current: [0.4, 0.6], clipped: false } })} />);
    await waitFor(() => expect(container.querySelectorAll(".recharts-bar")).toHaveLength(2));
  });
  it("explains a chart that cannot be drawn", () => {
    show(<DriftChart feature={feature({ distribution: null })} />);
    expect(screen.getByText(/not enough data/)).toBeInTheDocument();
  });
  it("summarises the trend for screen readers", () => {
    show(<QualityTrend points={[{ analysis_id: "a", dataset_name: "d", version: 1, quality_score: 72.5, decision: "PASS", completed_at: "2026-01-01T00:00:00Z" }]} />);
    expect(screen.getByRole("img", { name: /last 1 analyses, lowest 72.5/ })).toBeInTheDocument();
  });
});

describe("results", () => {
  it("shows exactly the measured drift numbers", () => {
    show(<FeatureDetail feature={feature()} reference="customers v1" current="customers v2" />);
    for (const text of ["0.356", "up to 0.006", "11.4%", "13,017 to 14,780"]) expect(screen.getByText(text)).toBeInTheDocument();
    expect(screen.getByText(/adjusted for all features < 0.0001/)).toBeInTheDocument();
    expect(screen.getByText("Assumes independent rows.")).toBeInTheDocument();
  });
  it("lists failed rules first and can show all", async () => {
    const rule = (id: string, status: "pass" | "fail") => ({ rule_id: id, rule_type: "unique", description: id, column: "a", severity: "high" as const, status, expected: `Rule ${id}`, actual: "Found", checked: 1, violations: 1, violation_fraction: 1, evidence: [{ row: 7, value: "x" }], recommendation: "Fix it" });
    show(<RuleResults results={[rule("ok", "pass"), rule("bad", "fail")]} />);
    expect(screen.queryByText("Rule ok")).not.toBeInTheDocument();
    expect(screen.getByText(/Rows 7: x/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "All rules (2)" }));
    expect(screen.getByText("Rule ok")).toBeInTheDocument();
  });
  it("shows the reason of a failed run and lets people retry", async () => {
    const calls = serve({ "/analyses/a1/retry": analysis({ id: "a2" }) });
    show(<RunningPanel analysis={analysis({ status: "failed", decision: null, error_message: "Out of memory." })} />);
    expect(screen.getByText("Out of memory.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Run it again/ }));
    await waitFor(() => expect(router.push).toHaveBeenCalledWith("/reports/a2"));
    expect(calls[0]!.init!.method).toBe("POST");
  });
  it("links every analysis to its report", () => {
    show(<AnalysesTable rows={[analysis()]} />);
    expect(screen.getByRole("link", { name: /View details/ })).toHaveAttribute("href", "/reports/a1");
    expect(screen.getByText("91.2")).toBeInTheDocument();
  });
});

describe("shell", () => {
  it("marks the current page and links everywhere", async () => {
    serve({ "/me": me, "/notifications": { unread: 3, items: [] } });
    show(<Shell><p>Content</p></Shell>);
    expect(await screen.findByText("Content")).toBeInTheDocument();
    const nav = screen.getByRole("navigation", { name: "Main" });
    expect(within(nav).getAllByRole("link")).toHaveLength(13);
    expect(within(nav).getByRole("link", { name: "Datasets" })).toHaveAttribute("aria-current", "page");
    expect(await screen.findByRole("button", { name: "Notifications, 3 unread" })).toBeInTheDocument();
  });
  it("sends signed-out visitors to the sign-in page and back", async () => {
    serve({ "/me": { error: { code: "unauthorized", message: "Sign in." } } }, 401);
    show(<Shell><p>Secret</p></Shell>);
    await waitFor(() => expect(router.replace).toHaveBeenCalledWith("/login?next=%2Fdatasets"));
    expect(screen.queryByText("Secret")).not.toBeInTheDocument();
  });
  it("finds things with the keyboard", async () => {
    serve({ "/me": me, "/notifications": { unread: 0, items: [] }, "/search": [{ type: "dataset", id: "d1", title: "customers", subtitle: "Dataset" }, { type: "analysis", id: "a1", title: "customers v2", subtitle: "Full" }] });
    show(<Shell><p>Content</p></Shell>);
    await screen.findByText("Content");
    fireEvent.keyDown(window, { key: "k", metaKey: true });
    await userEvent.type(await screen.findByRole("combobox", { name: "Search" }), "cust");
    await screen.findByRole("option", { name: /customers v2/ });
    await userEvent.keyboard("{ArrowDown}{Enter}");
    expect(router.push).toHaveBeenCalledWith("/reports/a1");
  });
});

describe("pages", () => {
  it("offers a start when the workspace is empty", async () => {
    serve({ "/me": me, "/overview": empty, "/samples": [{ id: "d9" }] });
    show(<CommandCenter />);
    await userEvent.click(await screen.findByRole("button", { name: "Load sample datasets" }));
    await waitFor(() => expect(router.push).toHaveBeenCalledWith("/datasets/d9"));
  });
  it("shows the numbers the API returns", async () => {
    serve({ "/me": me, "/overview": { ...empty, datasets: { total: 42, new_in_range: 4 }, blocked: 3, recent: [analysis()], latest_quality: { analysis: analysis(), scores } } });
    show(<CommandCenter />);
    expect(await screen.findByText("42")).toBeInTheDocument();
    expect(screen.getByText("+4 / 30 d")).toBeInTheDocument();
    expect(screen.getByText(/1 critical contract violation/)).toBeInTheDocument();
  });
  it("reports a server that is down", async () => {
    serve({ "/": { error: { code: "unavailable", message: "The database is not reachable." } } }, 422);
    show(<CommandCenter />);
    expect(await screen.findByRole("alert")).toHaveTextContent("The database is not reachable.");
  });
  it("refuses a wrong file before uploading and previews a right one", async () => {
    serve({ "/limits": { max_upload_mb: 1, max_rows: 10, max_columns: 5 }, "/datasets": page([]) });
    const { container } = show(<UploadPage />);
    await screen.findByText(/up to 1 MB/);
    const input = container.querySelector("input[type=file]") as HTMLInputElement;
    fireEvent.change(input, { target: { files: [new File(["x"], "photo.png")] } });
    expect(await screen.findByRole("alert")).toHaveTextContent("unsupported type");
    fireEvent.change(input, { target: { files: [new File([new Uint8Array(1024 ** 2 + 1)], "big.csv")] } });
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("The limit is 1 MB"));
    expect(screen.getByRole("button", { name: /Upload and profile/ })).toBeDisabled();
    fireEvent.change(input, { target: { files: [new File(["city,n\nOslo,1\n"], "towns.csv")] } });
    expect(await screen.findByRole("cell", { name: "Oslo" })).toBeInTheDocument();
    expect(screen.getByLabelText("Name")).toHaveValue("towns");
    expect(screen.getByRole("button", { name: /Upload and profile/ })).toBeEnabled();
  });
  it("shows sign-in errors next to the form", async () => {
    serve({ "/auth/login": { error: { code: "invalid_credentials", message: "The e-mail address or password is wrong." } } }, 401);
    show(<AuthForm mode="login" />);
    await userEvent.type(screen.getByLabelText("E-mail address"), "a@b.co");
    await userEvent.type(screen.getByLabelText("Password"), "nope");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("password is wrong");
  });
  it("builds a contract from the form", async () => {
    const calls = serve({ "/me": me, "/datasets": page([]), "/contracts": { id: "c9", name: "gate", latest: { number: 1, body: { rules: [] } } } });
    show(<ContractPage />);
    await waitFor(() => expect(screen.getByLabelText("Name")).toBeEnabled());
    await userEvent.type(screen.getByLabelText("Name"), "gate");
    await userEvent.selectOptions(await screen.findByLabelText("Add a rule: Values"), "null_limit");
    await userEvent.type(screen.getByLabelText("Column"), "age");
    const limit = screen.getByLabelText("Missing at most, %");
    await userEvent.clear(limit);
    await userEvent.type(limit, "5");
    await userEvent.click(screen.getByRole("button", { name: /Create contract/ }));
    await waitFor(() => expect(router.replace).toHaveBeenCalledWith("/contracts/c9"));
    const sent = JSON.parse(calls.find((c) => c.init?.method === "POST")!.init!.body as string);
    expect(sent.body.rules[0]).toMatchObject({ type: "null_limit", column: "age", max_fraction: 0.05, severity: "high" });
  });
});

describe("from a finding to an action", () => {
  const dataset = { id: "d1", name: "customers", contract_id: "c1", archived_at: "2026-01-01T00:00:00Z" };
  const range = (id: string, max: number) => ({ id, type: "value_range" as const, severity: "medium" as const, column: "age", min: 0, max, tolerance: 0, recommendation: null });
  const contract = { id: "c1", name: "Customer contract", latest: { number: 4, body: { rules: [range("range.age", 160)] } } };

  it("replaces the rule a contract already has instead of adding a second", async () => {
    const calls = serve({ "/me": me, "/datasets/d1": dataset, "/contracts": page([contract]), "/contracts/c1/rules": { ...contract, latest: { ...contract.latest, number: 5 } } });
    show(<RuleButton rule={range("value_range.age", 90)} datasetId="d1" />);
    await userEvent.click(await screen.findByRole("button", { name: "Make this a rule" }));
    expect(await screen.findByText(/Replaces:/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Save rule" }));
    expect(await screen.findByText(/Saved in Customer contract v5/)).toBeInTheDocument();
    const sent = calls.find((c) => c.init?.method === "POST")!;
    expect(JSON.parse(String(sent.init!.body)).rule).toMatchObject({ id: "range.age", max: 90 });
  });
  it("offers viewers nothing they cannot do", async () => {
    serve({ "/me": { ...me, effective_role: "viewer" }, "/datasets/d1": dataset, "/contracts": page([contract]) });
    show(<><RuleButton rule={range("r", 90)} datasetId="d1" /><RemovalActions dataset={dataset as never} /><p>End</p></>);
    await screen.findByText("End");
    await waitFor(() => expect(screen.queryAllByRole("button")).toHaveLength(0));
  });
  it("erases only after the name was typed", async () => {
    const report = { name: "customers", versions: 2, size_bytes: 2048, analyses: 3, analyses_of_other_datasets: 1 };
    const calls = serve({ "/me": me, "/datasets/d1/erasure": report });
    show(<RemovalActions dataset={dataset as never} />);
    await userEvent.click(await screen.findByRole("button", { name: "Erase for good" }));
    expect(await screen.findByText(/1 more of other datasets/)).toBeInTheDocument();
    const confirm = within(screen.getByRole("dialog")).getByRole("button", { name: "Erase for good" });
    expect(confirm).toBeDisabled();
    await userEvent.type(screen.getByLabelText("Type customers to confirm"), "customers");
    await userEvent.click(confirm);
    await waitFor(() => expect(calls.some((c) => c.init?.method === "POST" && String(c.init.body).includes("customers"))).toBe(true));
  });
  it("separates repairs from decisions", async () => {
    serve({ "/dataset-versions/v1/cleaning": { steps: [{ title: "Read placeholders as missing", column: "age", affected: 296, active: true }, { title: "Repeated rows", column: null, affected: 4, active: false }], script: "import pandas as pd" } });
    show(<CleaningPanel versionId="v1" name="customers" />);
    expect(await screen.findByText("Repaired by the script")).toBeInTheDocument();
    expect(screen.getByText("Left for you to decide")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Download/ })).toBeEnabled();
  });
  it("says which relation broke, and admits when none could be tested", () => {
    const change = { a: "age", b: "plan", a_level: null, b_level: "premium", reference: 0.62, current: -0.01, difference: -0.63, p_value: 0, q_value: 0, classification: "significant_drift" as const, severity: "high" as const };
    const view = show(<ChangedRelations changes={[change]} compared={55} />);
    expect(screen.getByRole("cell", { name: "age and plan = premium" })).toBeInTheDocument();
    expect(screen.getByText("Broken")).toBeInTheDocument();
    expect(screen.getByText("−0.01")).toBeInTheDocument();
    view.unmount();
    show(<ChangedRelations changes={[]} compared={0} />);
    expect(screen.getByText(/at least two suitable columns and 200 rows/)).toBeInTheDocument();
  });
  it("shows a new workspace what to do next", async () => {
    serve({ "/me": me, "/overview": { ...empty, datasets: { total: 1, new_in_range: 1 }, recent: [] } });
    show(<CommandCenter />);
    expect(await screen.findByText(/First steps: 2 of 5 done/)).toBeInTheDocument();
  });
});

describe("label check", () => {
  const labels = {
    version: 1, column: "kind", status: "checked" as const, reason: "", checked: 200, skipped: 0, classes: 2, features: ["size"], agreement: 0.95, baseline: 0.5,
    self_test: { planted: 10, found: 0.9, precision: 0.5 }, reliability: "reliable" as const, threshold: 0.5, suspects: 2,
    listed: [{ row: 12, given: "ant", suggested: "bee", probability: 0.97 }, { row: 40, given: "bee", suggested: "ant", probability: 0.6 }],
  };
  it("lists suspects and narrows them to one label", async () => {
    show(<LabelWorkspace labels={labels} />);
    expect(screen.getByText("Good")).toBeVisible();
    expect(screen.getByText("97.0%")).toBeVisible();
    await userEvent.selectOptions(screen.getByLabelText("Label"), "bee");
    expect(screen.queryByText("97.0%")).toBeNull();
  });
  it("does not call the labels right when it names none", () => {
    show(<LabelWorkspace labels={{ ...labels, self_test: { planted: 92, found: 0.087, precision: 0.6154 }, suspects: 0, listed: [] }} />);
    expect(screen.getByText(/does not prove that every label is right/)).toBeVisible();
    expect(screen.queryByText(/really have a wrong label/)).toBeNull();
  });
  it("says that it has no answer instead of showing an empty list", () => {
    show(<LabelWorkspace labels={{ ...labels, reliability: "none", reason: "So it names nobody.", suspects: 0, listed: [] }} />);
    expect(screen.getByText("No answer")).toBeVisible();
    expect(screen.getByText("So it names nobody.")).toBeVisible();
    expect(screen.queryByRole("table")).toBeNull();
  });
});
