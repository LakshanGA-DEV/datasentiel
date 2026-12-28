/**
 * Captures one picture per feature for docs/screenshots from a running stack.
 *
 *   node scripts/screenshots.mjs http://localhost:3000 [name ...]
 *
 * It registers a new workspace, loads the sample files and works through them
 * like a person would, so everything in the pictures is a real result. With
 * names, only those pictures are written.
 */
import { randomBytes } from "node:crypto";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { chromium } from "@playwright/test";

const base = process.argv[2] ?? "http://localhost:3000";
const only = new Set(process.argv.slice(3));
const at = (path) => fileURLToPath(new URL(`../../${path}`, import.meta.url));
const out = at("docs/screenshots/");
const browser = await chromium.launch(process.env.E2E_CHROME ? { executablePath: process.env.E2E_CHROME, args: ["--no-sandbox"] } : {});
const context = await browser.newContext({ viewport: { width: 1536, height: 960 }, reducedMotion: "reduce" });
const page = await context.newPage();
const problems = [];
page.on("pageerror", (e) => problems.push(`${page.url()} ${e.message}`));
page.on("console", (m) => m.type() === "error" && !m.text().includes("409") && !m.text().includes("401") && problems.push(`${page.url()} ${m.text().slice(0, 200)}`));

const api = (method, path, body) =>
  page.evaluate(
    async ([method, path, body]) => {
      const response = await fetch(`/api/v1${path}`, {
        method,
        headers: { "X-DataSentinel-Client": "web", ...(body ? { "Content-Type": "application/json" } : {}) },
        body: body ? JSON.stringify(body) : undefined,
      });
      if (!response.ok) throw new Error(`${method} ${path}: ${response.status} ${await response.text()}`);
      return response.status === 204 ? null : response.json();
    },
    [method, path, body],
  );

async function analyse(body) {
  const { id } = await api("POST", "/analyses", body);
  for (;;) {
    const { status } = await api("GET", `/analyses/${id}/status`);
    if (status === "completed") return id;
    if (status === "failed" || status === "cancelled") throw new Error(`analysis ${status}`);
    await page.waitForTimeout(300);
  }
}

const wanted = (name) => !only.size || only.has(name);
const settle = async (target = page) => {
  await target.waitForLoadState("networkidle");
  await target.waitForTimeout(500);
};
const save = (target, name, options = {}) => target.screenshot({ path: `${out}${name}.jpg`, type: "jpeg", quality: 82, ...options });

/** One picture: open the page, prepare it, then take the window, the whole page or one panel. */
async function shoot(name, path, { full = false, panel, before, on = page } = {}) {
  if (!wanted(name)) return;
  if (path) await on.goto(base + path);
  await settle(on);
  if (before) {
    await before(on);
    // The ring for keyboard users would only distract in a picture.
    await on.evaluate(() => document.querySelector('[role="tab"]:focus')?.blur());
    await settle(on);
  }
  if (panel) {
    // The panel with some of the scene around it.
    const box = await on.locator("section, form, div.glass").filter({ has: on.getByRole("heading", { name: panel }) }).last();
    await box.scrollIntoViewIfNeeded();
    await on.evaluate(() => document.querySelector("header.no-print")?.style.setProperty("visibility", "hidden"));
    await on.waitForTimeout(150);
    const area = await box.evaluate((node) => {
      const r = node.getBoundingClientRect();
      return { x: r.x + scrollX, y: r.y + scrollY, width: r.width, height: r.height };
    });
    const pad = 20;
    await save(on, name, { fullPage: true, clip: { x: Math.max(0, area.x - pad), y: Math.max(0, area.y - pad), width: area.width + 2 * pad, height: Math.min(area.height + 2 * pad, 1400) } });
  } else if (full) {
    // A window as tall as the page, so that the sidebar reaches the end too.
    const window = on.viewportSize();
    const height = await on.evaluate(() => document.documentElement.scrollHeight);
    await on.setViewportSize({ width: window.width, height: Math.max(height, window.height) });
    await on.waitForTimeout(400);
    await save(on, name);
    await on.setViewportSize(window);
  } else await save(on, name);
  console.log(name);
}

/* ------------------------------------------------------------ first visit */
await shoot("sign-in", "/login");
await page.goto(`${base}/register`);
await page.getByLabel("Your name").fill("Lakshan");
await page.getByLabel("E-mail address").fill(`screens-${randomBytes(4).toString("hex")}@example.com`);
await page.getByLabel("Password").fill(randomBytes(12).toString("hex"));
await page.getByRole("button", { name: "Create workspace" }).click();
await page.getByText("Welcome back, Lakshan").waitFor();
await shoot("start", "/");
await shoot("upload", "/datasets/new", {
  before: async (p) => {
    await p.locator("input[type=file]").setInputFiles(at("sample_data/customers_v1_reference.csv"));
    await p.getByRole("region", { name: "File preview" }).waitFor();
  },
});

/* ---------------------------------------------------- real work with samples */
const [customers, orders] = await api("POST", "/samples");
const versions = (await api("GET", `/datasets/${customers.id}/versions`)).items.toReversed();
const [v1, , v3, v4, v5] = versions.map((v) => v.id);
for (const id of [...versions.map((v) => v.id), orders.latest_version.id]) {
  for (let i = 0; i < 200 && !(await api("GET", `/dataset-versions/${id}`)).profiled; i++) await page.waitForTimeout(300);
}
await shoot("first-steps", "/", { panel: /First steps/ });
const contract = await api("POST", `/dataset-versions/${v1}/contract-draft?name=Customer%20contract`);
await api("PATCH", `/datasets/${customers.id}`, { contract_id: contract.id });
await api("POST", `/contracts/${contract.id}/rules`, { rule: { id: "expression.long_tenure", type: "expression", severity: "medium", expression: "if support_calls > 12 then tenure_months >= 1" }, note: "Heavy callers must have a history" });
const reports = [];
for (const version of versions) reports.push(await analyse({ dataset_version_id: version.id }));
await analyse({ dataset_version_id: orders.latest_version.id });
const [passed, , drifted, blocked, misaligned] = reports;

// An older export, archived, to show how things are removed.
await page.evaluate(async (csv) => {
  const form = new FormData();
  form.set("name", "Old CRM export");
  form.set("description", "Replaced by Sample customers");
  form.set("file", new File([csv], "crm.csv"));
  const response = await fetch("/api/v1/datasets", { method: "POST", headers: { "X-DataSentinel-Client": "web" }, body: form });
  const { dataset } = await response.json();
  await fetch(`/api/v1/datasets/${dataset.id}`, { method: "DELETE", headers: { "X-DataSentinel-Client": "web" } });
}, readFileSync(at("sample_data/customers_v2_healthy.csv"), "utf8").split("\n").slice(0, 400).join("\n"));
for (const [kind, name, uri] of [["transformation", "clean_customers.sql", "git://warehouse/clean_customers.sql"], ["model", "churn-model 4.2", "models:/churn/42"], ["experiment", "churn-2026-12", ""]])
  await api("POST", `/dataset-versions/${v1}/links`, { kind, name, uri });

const dataset = `/datasets/${customers.id}`;
const click = (role, name) => async (p) => { await p.getByRole(role, { name }).first().click(); };

/* -------------------------------------------------------------- overview */
await shoot("command-center", "/", { full: true });
await shoot("search", "/", { before: async (p) => { await p.keyboard.press("Control+k"); await p.getByRole("combobox", { name: "Search" }).fill("customer"); await p.getByRole("option").first().waitFor(); } });
await shoot("notifications", "/", { before: click("button", /^Notifications/) });
await shoot("guide", "/guide", { full: true });

/* -------------------------------------------------------------- datasets */
await shoot("datasets", "/datasets");
await shoot("dataset", `${dataset}?version=${v3}`, { full: true });
await shoot("schema", `${dataset}?tab=schema&version=${v4}`);
await shoot("history", `${dataset}?tab=history&column=income`, { full: true });
await shoot("versions", `${dataset}?tab=versions`);
await shoot("lineage", `/lineage?dataset=${customers.id}`);
await shoot("archived", "/datasets?show=archived");
await shoot("erase", "/datasets?show=archived", { before: async (p) => { await p.getByRole("button", { name: "Erase Old CRM export" }).click(); await p.getByText("uploaded files").waitFor(); } });

/* ------------------------------------------------------------- profiling */
const profile = (version, column = "") => `/profiling?dataset=${customers.id}&version=${version}${column && `&column=${column}`}`;
await shoot("profiling", profile(v1, "income"));
await shoot("placeholders", profile(v4, "age"), { panel: /^age$/ });
await shoot("relations", profile(v1), { panel: "How columns go together" });
await shoot("leakage", profile(v5), { panel: /Columns that may give/ });
await shoot("repair-script", profile(v4), { panel: "Repair script" });
await shoot("observations", profile(v4), { panel: "Observations" });

/* ------------------------------------------------------------- contracts */
await shoot("contracts", "/contracts");
await shoot("contract-editor", `/contracts/${contract.id}`, { before: click("button", /if support_calls/) });
await shoot("contract-file", `/contracts/${contract.id}`, { before: click("tab", "As a file") });
await shoot("make-a-rule", profile(v1, "income"), { before: click("button", "Make this a rule") });

/* -------------------------------------------------------------- analyses */
await shoot("new-analysis", "/", {
  before: async (p) => {
    await p.getByRole("button", { name: /New analysis/ }).first().click();
    await p.getByLabel("Dataset to check: dataset").selectOption({ label: "Sample customers" });
  },
});
await shoot("drift", `/drift?analysis=${drifted}&feature=income`);
await shoot("drift-categories", `/drift?analysis=${drifted}&feature=channel`, { panel: /^channel$/ });
await shoot("drift-settings", `/drift?analysis=${drifted}`, { before: click("button", "Thresholds") });
await shoot("broken-relations", `/drift?analysis=${misaligned}`, { panel: "How columns go together" });
await shoot("anomalies", `/anomalies?analysis=${blocked}`);
await shoot("anomaly-methods", `/anomalies?analysis=${blocked}`, { before: click("button", "Methods") });

/* --------------------------------------------------------------- reports */
await shoot("reports", "/reports");
await shoot("report-pass", `/reports/${passed}`);
await shoot("report-warning", `/reports/${misaligned}`, { full: true });
await shoot("report-block", `/reports/${blocked}`);
await shoot("contract-results", `/reports/${blocked}?tab=contract`);
await shoot("provenance", `/reports/${blocked}?tab=provenance`);
if (wanted("report-html")) {
  const sheet = await context.newPage();
  await sheet.setViewportSize({ width: 1100, height: 900 });
  await shoot("report-html", `/api/v1/analyses/${blocked}/report?format=html`, { on: sheet });
  await sheet.close();
}
await shoot("policies", "/policies", { full: true });

/* ----------------------------------------------------- connect and manage */
await shoot("integrations", "/integrations");
await shoot("developer", "/developer");
await shoot("developer-cli", "/developer", { before: click("tab", "CLI") });
await shoot("github-action", "/developer", { before: click("tab", "GitHub Actions") });
await shoot("api-reference", "/developer", { before: click("tab", "REST API") });
await api("POST", "/api-keys", { name: "Nightly pipeline", role: "editor" });
await shoot("api-keys", "/developer", { before: click("tab", "API keys") });
await shoot("api-docs", "/api/v1/docs", { before: (p) => p.locator(".opblock").first().waitFor() });
await api("POST", "/workspace/members", { email: `asha-${randomBytes(3).toString("hex")}@example.com`, name: "Asha", role: "editor", password: randomBytes(12).toString("hex") });
await shoot("settings", "/settings");
await shoot("members", "/settings", { before: click("tab", "Workspace") });
await shoot("audit-log", "/settings", { before: click("tab", "Audit log") });

/* --------------------------------------------------------------- a phone */
const state = await context.storageState();
const phone = await (await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true, reducedMotion: "reduce", storageState: state })).newPage();
await shoot("phone-home", "/", { on: phone });
await shoot("phone-menu", "/", { on: phone, before: click("button", "Open menu") });
await shoot("phone-report", `/reports/${blocked}`, { on: phone });
await shoot("phone-drift", `/drift?analysis=${drifted}&feature=income`, { on: phone, before: (p) => p.getByRole("heading", { name: "income" }).scrollIntoViewIfNeeded() });

await browser.close();
if (problems.length) {
  console.error([...new Set(problems)].join("\n"));
  process.exitCode = 1;
}
