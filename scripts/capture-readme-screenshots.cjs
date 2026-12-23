/**
 * Capture README / docs screenshots (core UI + assistant panel).
 *
 * Prereq: app on APP_URL (default http://127.0.0.1:5173).
 *
 *   docker run --rm --network host -v "$PWD":/work -w /work mcr.microsoft.com/playwright:v1.49.1-jammy \
 *     bash -lc 'npm install --silent playwright@1.49.1 --prefix /tmp/pw && NODE_PATH=/tmp/pw/node_modules node /work/scripts/capture-readme-screenshots.cjs'
 */
const { chromium } = require("playwright");
const { mkdir } = require("node:fs/promises");
const path = require("node:path");

// Use localhost (not 127.0.0.1) so origin matches backend CORS allowlist.
const BASE = process.env.APP_URL ?? "http://localhost:5173";
const OUT_DIR = path.resolve(__dirname, "..", "docs/screenshots");
const DETAIL_TICKET_ID = process.env.SCREENSHOT_TICKET_ID ?? "1";
const VIEWPORT = { width: 1280, height: 800 };

async function main() {
  await mkdir(OUT_DIR, { recursive: true });
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: VIEWPORT });

  await page.goto(`${BASE}/login`, { waitUntil: "networkidle" });
  await page.screenshot({ path: path.join(OUT_DIR, "login.png"), fullPage: false });

  await page.locator("#email").fill("admin@admin.com");
  await page.locator("#password").fill("admin");
  await page.getByRole("button", { name: /sign in/i }).click();
  await page.getByRole("heading", { name: "All Tickets" }).waitFor({ timeout: 60_000 });
  await page.screenshot({ path: path.join(OUT_DIR, "tickets-list.png"), fullPage: false });

  await page.getByPlaceholder("Search tickets…").fill("password");
  await page.getByRole("button", { name: "Apply Filters" }).click();
  await page.waitForLoadState("networkidle");
  await page.screenshot({ path: path.join(OUT_DIR, "tickets-filter.png"), fullPage: false });

  await page.goto(`${BASE}/tickets/${DETAIL_TICKET_ID}`, { waitUntil: "networkidle" });
  await page.getByRole("heading", { level: 2 }).first().waitFor();
  await page.screenshot({ path: path.join(OUT_DIR, "ticket-detail.png"), fullPage: false });

  await page.goto(`${BASE}/users`, { waitUntil: "networkidle" });
  await page.getByRole("heading", { name: "Team Members" }).waitFor();
  await page.screenshot({ path: path.join(OUT_DIR, "team-users.png"), fullPage: false });

  await page.goto(`${BASE}/tickets`, { waitUntil: "networkidle" });
  await page.getByRole("button", { name: "Open assistant" }).click();
  await page.getByRole("dialog", { name: "AI assistant" }).waitFor();
  await page.screenshot({ path: path.join(OUT_DIR, "assistant-open.png"), fullPage: false });

  await browser.close();
  console.log("Wrote screenshots under", OUT_DIR);
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});