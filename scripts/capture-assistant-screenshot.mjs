/**
 * Capture the assistant panel for README/docs.
 * Run (from repo root, stack up on :5173):
 *   docker run --rm --network host -v "$PWD":/work -w /work mcr.microsoft.com/playwright:v1.49.1-jammy \
 *     node scripts/capture-assistant-screenshot.mjs
 */
import { chromium } from "playwright";
import { mkdir } from "node:fs/promises";
import path from "node:path";

const BASE = process.env.APP_URL ?? "http://127.0.0.1:5173";
const OUT = path.resolve("docs/screenshots/assistant-widget.png");

async function main() {
  await mkdir(path.dirname(OUT), { recursive: true });
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1280, height: 800 } });
  await page.goto(`${BASE}/login`, { waitUntil: "networkidle" });
  await page.getByLabel(/email/i).fill("admin@admin.com");
  await page.getByLabel(/password/i).fill("admin");
  await page.getByRole("button", { name: /sign in/i }).click();
  await page.waitForURL(/\/tickets/);
  await page.getByRole("button", { name: "Open assistant" }).click();
  await page.getByRole("dialog", { name: "AI assistant" }).waitFor();
  // Frame the ticket list plus the open panel.
  await page.screenshot({ path: OUT, fullPage: false });
  await browser.close();
  console.log("Wrote", OUT);
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});