import { expect, type Page } from "@playwright/test";

const REGIONS = ["north", "south", "east", "west"];

/** Deterministic records, so that every run of the tests sees the same data. */
export function customers(rows: number, seed: number, change: (row: Record<string, string | number>, i: number) => void = () => {}): Buffer {
  let state = seed;
  const random = () => ((state = (state * 48271) % 2147483647) / 2147483647);
  const normal = () => Math.sqrt(-2 * Math.log(random())) * Math.cos(2 * Math.PI * random());
  const lines = ["customer_id,age,income,region,churned"];
  for (let i = 0; i < rows; i++) {
    const row: Record<string, string | number> = {
      customer_id: seed * 100_000 + i,
      age: Math.round(Math.min(85, Math.max(18, 42 + 12 * normal()))),
      income: Math.round(50_000 + 9_000 * normal()),
      region: REGIONS[Math.floor(random() * 4)]!,
      churned: random() < 0.2 ? 1 : 0,
    };
    change(row, i);
    lines.push(Object.values(row).join(","));
  }
  return Buffer.from(`${lines.join("\n")}\n`);
}

export async function signUp(page: Page): Promise<string> {
  const email = `e2e-${Date.now()}-${Math.floor(Math.random() * 1e6)}@example.com`;
  await page.goto("/register");
  await page.getByLabel("Your name").fill("Asha");
  await page.getByLabel("E-mail address").fill(email);
  await page.getByLabel("Password").fill("a-long-password-1");
  await page.getByRole("button", { name: "Create workspace" }).click();
  await expect(page.getByText("Welcome back, Asha")).toBeVisible();
  return email;
}

export async function upload(page: Page, name: string, buffer: Buffer) {
  await page.locator("input[type=file]").setInputFiles({ name, mimeType: "text/csv", buffer });
  await expect(page.getByRole("region", { name: "File preview" })).toBeVisible();
  await page.getByRole("button", { name: "Upload and profile" }).click();
  await expect(page.getByRole("heading", { name: "Upload complete" })).toBeVisible();
}
