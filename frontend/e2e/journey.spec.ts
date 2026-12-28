import { expect, test } from "@playwright/test";
import { readFile } from "node:fs/promises";
import { customers, signUp, upload } from "./helpers";

test("upload, profile, validate, compare, decide and report", async ({ page }) => {
  const problems: string[] = [];
  page.on("pageerror", (error) => problems.push(error.message));
  await signUp(page);

  await test.step("upload the baseline", async () => {
    await page.getByRole("link", { name: "Upload a dataset" }).click();
    await upload(page, "customers.csv", customers(1500, 7));
    await expect(page.getByText("1,500 rows, 5 columns")).toBeVisible();
    await page.getByRole("link", { name: "Open the dataset" }).click();
  });

  await test.step("the profile appears by itself", async () => {
    await page.getByRole("tab", { name: "Profiling" }).click();
    await page.getByRole("button", { name: "income", exact: true }).click();
    await expect(page.getByRole("img", { name: "Distribution of income" })).toBeVisible();
    await expect(page.getByText("Standard deviation")).toBeVisible();
  });

  await test.step("draft a contract and set the baseline", async () => {
    await page.getByRole("tab", { name: "Overview" }).click();
    await page.getByRole("button", { name: /Draft a contract from v1/ }).click();
    await expect(page.getByLabel("Contract", { exact: true })).not.toHaveValue("");
    await page.getByLabel("Baseline version").selectOption({ label: "v1" });
    await expect(page.getByText("Release settings saved.")).toBeVisible();
  });

  await test.step("upload a spoiled second version", async () => {
    await page.getByRole("link", { name: "New version" }).click();
    await upload(page, "customers.csv", customers(1500, 11, (row, i) => {
      row.income = Number(row.income) + 12_000;
      if (i < 40) row.age = -1;
      if (i >= 1460) row.customer_id = 11 * 100_000 + (i - 1460);
    }));
    await page.getByRole("button", { name: "Save and analyze" }).click();
  });

  await test.step("the gate blocks it and shows why", async () => {
    await expect(page.getByText(/Blocked by \d+ policy violation/)).toBeVisible();
    await expect(page.getByText(/'customer_id' has no repeated values: 40 repeated/).first()).toBeVisible();
    await expect(page.getByText(/critical contract violation/).first()).toBeVisible();
  });

  await test.step("review the evidence", async () => {
    await page.getByRole("tab", { name: /^Contract/ }).click();
    await expect(page.getByText(/40 of 1,500 values break the rule/).first()).toBeVisible();
    await page.getByRole("tab", { name: /^Drift/ }).click();
    await page.getByRole("button", { name: "income" }).click();
    await expect(page.getByText("Kolmogorov–Smirnov test")).toBeVisible();
    await expect(page.getByRole("img", { name: /Distribution of income: reference compared/ })).toBeVisible();
    await page.getByRole("tab", { name: "Provenance" }).click();
    await expect(page.getByText("Decision hash", { exact: true })).toBeVisible();
  });

  await test.step("download the report", async () => {
    const [download] = await Promise.all([page.waitForEvent("download"), page.getByRole("link", { name: "Markdown" }).click()]);
    const text = await readFile((await download.path())!, "utf8");
    expect(text).toContain("**Decision: BLOCK**");
    expect(text).toContain("customer_id");
  });

  await test.step("the rest of the application agrees at once", async () => {
    await page.getByRole("link", { name: "Command Center", exact: true }).click();
    await expect(page.getByRole("link", { name: /^1 100% Blocked/ })).toBeVisible();
    await page.getByRole("button", { name: /^Notifications, 1 unread/ }).click({ timeout: 5000 });
    await expect(page.getByText("customers v2 is blocked")).toBeVisible();
    await page.keyboard.press("Escape");
    await page.getByRole("link", { name: "Lineage", exact: true }).click();
    await expect(page.getByText("Full analysis").first()).toBeVisible();
  });
  expect(problems).toEqual([]);
});

test("compare two versions with custom thresholds", async ({ page }) => {
  await signUp(page);
  await page.goto("/datasets/new");
  await upload(page, "sales.csv", customers(1200, 3));
  await page.goto("/datasets");
  await page.getByRole("link", { name: "sales" }).click();
  await page.getByRole("link", { name: "New version" }).click();
  await upload(page, "sales.csv", customers(1200, 5, (row) => { row.income = Number(row.income) + 2_000; }));
  await page.goto("/drift");
  await page.getByLabel("Reference: dataset").selectOption({ label: "sales" });
  await page.getByLabel("Reference: version").selectOption({ index: 1 });
  await page.getByLabel("Current: dataset").selectOption({ label: "sales" });
  await page.getByRole("button", { name: "Thresholds" }).click();
  await page.getByLabel("Shift in σ, potential").fill("0.05");
  await page.getByLabel("Shift in σ, significant").fill("0.08");
  await page.getByRole("button", { name: "Compare" }).click();
  await expect(page.getByText("sales v2 compared with sales v1")).toBeVisible();
  await expect(page.getByRole("row", { name: /income Significant/ })).toBeVisible();
});

test("look for anomalies with chosen methods and thresholds", async ({ page }) => {
  await signUp(page);
  await page.goto("/datasets/new");
  await upload(page, "readings.csv", customers(1200, 3, (row, i) => { if (i === 41) row.income = 900_000; }));
  await page.goto("/anomalies");
  await page.getByLabel("Dataset: dataset").selectOption({ label: "readings" });
  await page.getByRole("button", { name: "Methods" }).click();
  for (const name of ["IQR fences", "Z-score", "Isolation Forest"]) await page.getByRole("checkbox", { name, exact: true }).uncheck();
  // One income is 95 times the usual distance away, everything else is ordinary.
  await page.getByLabel("Robust z-score above").fill("50");
  await page.getByRole("button", { name: "Detect" }).click();
  await expect(page.getByRole("heading", { name: "Row 42" })).toBeVisible();
  await expect(page.getByRole("table", { name: "Unusual rows" }).getByRole("row")).toHaveCount(2);
});

test("edit a contract and a policy", async ({ page }) => {
  await signUp(page);
  await page.goto("/contracts/new");
  await page.getByLabel("Name", { exact: true }).fill("orders");
  await page.getByLabel("Add a rule: Identity and time").selectOption("expression");
  await page.getByLabel("Condition").fill("total >= ");
  await page.getByRole("button", { name: "Create contract" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "end of expression" })).toBeVisible();
  await page.getByLabel("Condition").fill("total >= price");
  await page.getByRole("button", { name: "Create contract" }).click();
  await expect(page.getByRole("heading", { name: "orders v1" })).toBeVisible();
  await page.getByLabel("Severity").selectOption("critical");
  await page.getByRole("button", { name: "Save as v2" }).click();
  await expect(page.getByRole("heading", { name: "orders v2" })).toBeVisible();

  await page.goto("/policies");
  await page.getByRole("radiogroup", { name: "Significant drift" }).getByRole("radio", { name: "block" }).click();
  await page.getByRole("button", { name: "Save as v2" }).click();
  await expect(page.getByText("Saved Standard release v2.")).toBeVisible();
  await page.reload();
  await expect(page.getByRole("radiogroup", { name: "Significant drift" }).getByRole("radio", { name: "block" })).toBeChecked();
});

test("API key is shown once and works", async ({ page, request, baseURL }) => {
  await signUp(page);
  await page.goto("/developer");
  await page.getByRole("tab", { name: "API keys" }).click();
  await page.getByRole("button", { name: "New key" }).click();
  await page.getByLabel("Name").fill("ci");
  await page.getByRole("button", { name: "Create key" }).click();
  const key = await page.getByRole("dialog").locator("code").innerText();
  expect(key).toMatch(/^dsk_/);
  const headers = { Authorization: `Bearer ${key}` };
  expect((await request.get(`${baseURL}/api/v1/me`, { headers })).status()).toBe(200);
  await page.getByRole("button", { name: "I stored it" }).click();
  await expect(page.getByText(key)).toHaveCount(0);
  await page.getByRole("button", { name: "Revoke" }).click();
  await page.getByRole("button", { name: "Revoke key" }).click();
  await expect(page.getByText("Revoked")).toBeVisible();
  expect((await request.get(`${baseURL}/api/v1/me`, { headers })).status()).toBe(401);
});

test("a rejected file explains itself", async ({ page }) => {
  await signUp(page);
  await page.goto("/datasets/new");
  await page.locator("input[type=file]").setInputFiles({ name: "x.csv", mimeType: "text/csv", buffer: Buffer.from("a,b\n1,2\n1\n1\n1\n") });
  await page.getByRole("button", { name: "Upload and profile" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "do not have the 2 fields" })).toBeVisible();
});

test("find placeholders, take the repair script, write a rule and follow the history", async ({ page }) => {
  await signUp(page);
  await page.goto("/datasets/new");
  await upload(page, "members.csv", customers(1200, 3, (row, i) => { if (i % 40 === 0) row.age = -999; }));
  await page.getByRole("link", { name: "Open the dataset" }).click();
  await page.getByRole("tab", { name: "Profiling" }).click();
  await expect(page.getByText("Repaired by the script")).toBeVisible();
  const [download] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Download" }).click()]);
  expect(download.suggestedFilename()).toBe("clean-members-v1.py");
  expect(await readFile((await download.path())!, "utf8")).toContain("-999");

  await page.getByRole("button", { name: "age", exact: true }).click();
  await page.getByRole("button", { name: "Make this a rule" }).first().click();
  await page.getByLabel("Maximum").fill("90");
  await page.getByRole("button", { name: "Save rule" }).click();
  await expect(page.getByText(/Saved in members contract v1/)).toBeVisible();

  await page.getByRole("link", { name: "New version" }).click();
  await upload(page, "members.csv", customers(1200, 5));
  await page.getByRole("link", { name: "Open the dataset" }).click();
  await page.getByRole("tab", { name: "History" }).click();
  await expect(page.getByRole("img", { name: "Rows: v1 1,200, v2 1,200." })).toBeVisible();
  await page.getByLabel("Column", { exact: true }).selectOption("age");
  await expect(page.getByRole("img", { name: /v2/ }).nth(3)).toBeVisible();
});

test("archive, restore and erase a dataset", async ({ page }) => {
  await signUp(page);
  await page.goto("/datasets/new");
  await upload(page, "old.csv", customers(200, 3));
  await page.goto("/datasets");
  await page.getByRole("button", { name: "Archive old" }).click();
  await page.getByRole("button", { name: "Archive dataset" }).click();
  await expect(page.getByRole("link", { name: "old", exact: true })).toHaveCount(0);
  await page.goto("/datasets?show=archived");
  await page.getByRole("button", { name: "Restore old" }).click();
  await expect(page.getByText("old is back.")).toBeVisible();
  await page.goto("/datasets");
  await page.getByRole("button", { name: "Archive old" }).click();
  await page.getByRole("button", { name: "Archive dataset" }).click();
  await page.goto("/datasets?show=archived");
  await page.getByRole("button", { name: "Erase old" }).click();
  await expect(page.getByRole("button", { name: "Erase for good" })).toBeDisabled();
  await page.getByLabel("Type old to confirm").fill("old");
  await page.getByRole("button", { name: "Erase for good" }).click();
  await expect(page.getByText("old is erased.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Erase old" })).toHaveCount(0);
});

test("the guide explains a term and the API reference works offline", async ({ page }) => {
  await signUp(page);
  await page.getByRole("link", { name: "Guide", exact: true }).first().click();
  await page.getByLabel("Find a term").fill("leak");
  await expect(page.getByText("Label leakage")).toBeVisible();
  await expect(page.getByText("Isolation score")).toHaveCount(0);
  const outside: string[] = [];
  page.on("request", (r) => !r.url().startsWith("http://localhost") && !/^(data|blob):/.test(r.url()) && outside.push(r.url()));
  await page.goto("/api/v1/docs");
  await expect(page.locator(".opblock").first()).toBeVisible();
  expect(outside).toEqual([]);
});
