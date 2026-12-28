import { expect, test } from "@playwright/test";
import axe from "axe-core";
import { signUp } from "./helpers";

const PAGES = ["/", "/datasets", "/datasets/new", "/profiling", "/contracts", "/contracts/new", "/drift", "/anomalies", "/reports", "/lineage", "/policies", "/integrations", "/developer", "/settings", "/settings?tab=workspace", "/settings?tab=audit", "/developer?tab=keys", "/guide", "/datasets?show=archived"];

test("every page renders with real data and fits the screen", async ({ page }) => {
  const problems: string[] = [];
  page.on("pageerror", (error) => problems.push(`${page.url()} ${error.message}`));
  page.on("response", (response) => response.status() >= 500 && problems.push(`${response.status()} ${response.url()}`));
  await signUp(page);
  await page.getByRole("button", { name: "Load sample datasets" }).click();
  await expect(page.getByRole("heading", { name: /Sample customers/ })).toBeVisible();
  await page.getByRole("button", { name: "Analyze", exact: true }).click();
  await page.getByRole("button", { name: "Start analysis" }).click();
  await expect(page.getByText(/issues to review|Blocked by/)).toBeVisible();
  const report = new URL(page.url()).pathname;
  for (const path of [...PAGES, report, `${report}?tab=drift`, `${report}?tab=anomalies`]) {
    await page.goto(path);
    await expect(page.locator("main h1").first()).toBeVisible();
    await page.waitForLoadState("networkidle");
    await expect(page.getByRole("alert").filter({ hasText: /\S/ })).toHaveCount(0);
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(overflow, `${path} scrolls sideways`).toBeLessThanOrEqual(0);
    // Every button and link must have a name for assistive technology.
    const unnamed = await page.evaluate(() => [...document.querySelectorAll("button, a")].filter((e) => !(e.textContent?.trim() || e.getAttribute("aria-label") || e.getAttribute("title"))).map((e) => e.outerHTML.slice(0, 120)));
    expect(unnamed, path).toEqual([]);
    // The automatic part of a WCAG 2.2 AA check: contrast, labels, roles, structure.
    await page.evaluate(axe.source);
    const found = await page.evaluate(() => (window as unknown as { axe: typeof import("axe-core") }).axe.run(document, { runOnly: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"] }));
    expect(found.violations.map((v) => `${v.id}: ${v.nodes[0]?.html}`), path).toEqual([]);
  }
  expect(problems).toEqual([]);
});

test("navigation works on this screen", async ({ page, isMobile }) => {
  await signUp(page);
  if (isMobile) await page.getByRole("button", { name: "Open menu" }).click();
  await page.getByRole("link", { name: "Quality Policies" }).click();
  await expect(page.getByRole("heading", { name: "Quality policies" })).toBeVisible();
  await expect(page.getByRole("dialog")).toHaveCount(0);
});
