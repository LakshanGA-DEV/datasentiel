/**
 * Captures the pages for docs/screenshots from a running stack.
 *
 *   node scripts/screenshots.mjs http://localhost:3000
 *
 * It registers a new workspace, loads the sample files and analyses them, so
 * everything in the pictures is a real result.
 */
import { randomBytes } from "node:crypto";
import { fileURLToPath } from "node:url";
import { chromium } from "@playwright/test";

const base = process.argv[2] ?? "http://localhost:3000";
const out = fileURLToPath(new URL("../../docs/screenshots/", import.meta.url));
const browser = await chromium.launch(process.env.E2E_CHROME ? { executablePath: process.env.E2E_CHROME, args: ["--no-sandbox"] } : {});
const context = await browser.newContext({ viewport: { width: 1536, height: 960 }, reducedMotion: "reduce" });
const page = await context.newPage();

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

async function analyse(version) {
  const { id } = await api("POST", "/analyses", { dataset_version_id: version });
  for (;;) {
    const { status } = await api("GET", `/analyses/${id}/status`);
    if (status === "completed") return id;
    if (status === "failed" || status === "cancelled") throw new Error(`analysis ${status}`);
    await page.waitForTimeout(300);
  }
}

async function shoot(name, path, full = false) {
  await page.goto(base + path);
  await page.waitForLoadState("networkidle");
  await page.waitForTimeout(500);
  await page.screenshot({ path: `${out}${name}.jpg`, type: "jpeg", quality: 82, fullPage: full });
}

await shoot("sign-in", "/login");
await page.goto(`${base}/register`);
await page.getByLabel("Your name").fill("Lakshan");
await page.getByLabel("E-mail address").fill(`screenshots-${randomBytes(4).toString("hex")}@example.com`);
await page.getByLabel("Password").fill(randomBytes(12).toString("hex"));
await page.getByRole("button", { name: "Create workspace" }).click();
await page.getByText("Welcome back, Lakshan").waitFor();
await page.getByRole("button", { name: "Load sample datasets" }).click();
await page.getByRole("heading", { name: /Sample customers/ }).waitFor();

const dataset = await api("GET", `/datasets/${encodeURIComponent("Sample customers")}`);
const versions = Object.fromEntries((await api("GET", `/datasets/${dataset.id}/versions`)).items.map((v) => [v.number, v.id]));
for (const id of Object.values(versions))
  while (!(await page.evaluate(async (v) => (await fetch(`/api/v1/dataset-versions/${v}/profile`)).ok, id))) await page.waitForTimeout(300);
const draft = await api("POST", `/dataset-versions/${versions[1]}/contract-draft?name=production_contract`);
await api("PATCH", `/datasets/${dataset.id}`, { contract_id: draft.id });
const reports = {};
for (const other of (await api("GET", "/datasets")).items.filter((d) => d.id !== dataset.id))
  await analyse((await api("GET", `/datasets/${other.id}/versions`)).items[0].id);
for (const number of [1, 2, 3, 4]) reports[number] = await analyse(versions[number]);

await shoot("command-center", "/");
await shoot("datasets", "/datasets");
await shoot("upload", "/datasets/new");
await shoot("profiling", `/profiling?dataset=${dataset.id}&version=${versions[4]}&column=income`);
await shoot("contracts", `/contracts/${draft.id}`);
await shoot("drift", `/reports/${reports[3]}?tab=drift&feature=income`);
await shoot("anomalies", `/reports/${reports[4]}?tab=anomalies`);
await shoot("quality-report", `/reports/${reports[4]}`);
await shoot("lineage", `/lineage?dataset=${dataset.id}`);
await shoot("policies", "/policies");
await shoot("developer-toolkit", "/developer");
await page.setViewportSize({ width: 390, height: 844 });
await shoot("phone-command-center", "/");
await shoot("phone-report", `/reports/${reports[4]}`);
await browser.close();
console.log(`Wrote ${out}`);
