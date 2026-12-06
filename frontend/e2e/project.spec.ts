import { expect, test } from "@playwright/test";
import { fileURLToPath } from "node:url";
import { join } from "node:path";

const screenshots = process.env.P09_SCREENSHOT_DIR || fileURLToPath(new URL("../../docs/screenshots", import.meta.url));
const operatorKey = process.env.P09_OPERATOR_KEY ?? "";
const apiBase = process.env.P09_BASE_URL || "http://127.0.0.1:5209";

test("runs the worker runtime end to end and documents the running application", async ({ page, request }) => {
  if (!operatorKey) throw new Error("P09_OPERATOR_KEY is required for end-to-end testing");
  const failures: string[] = [];
  page.on("pageerror", (error) => failures.push(error.message));

  await page.goto("/");
  await page.getByLabel("API key", { exact: true }).fill(operatorKey);
  await page.getByRole("button", { name: "Connect", exact: true }).click();
  await expect(page.getByText("Connected workspace")).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Knowledge Base" })).toContainText("Code Explained");
  await page.screenshot({ path: join(screenshots, "knowledge-base.png"), fullPage: true });

  await page.getByRole("button", { name: "Code Explained" }).click();
  await page.getByRole("button", { name: "queue.py" }).click();
  await expect(page.locator(".source-code")).toContainText("def claim_next", { timeout: 15000 });
  await page.screenshot({ path: join(screenshots, "code-explained.png"), fullPage: true });

  // Generate a burst across several slots so the board has leases to show.
  for (let i = 0; i < 6; i += 1) {
    const response = await request.post(`${apiBase}/api/v1/tasks`, {
      headers: { "X-API-Key": operatorKey, "Idempotency-Key": `e2e-burst-${Date.now()}-${i}` },
      data: { job_type: "slow", purpose: "End-to-end burst for the runtime board", payload: { steps: 4, step_ms: 400 }, budget_units: 10 },
    });
    expect(response.status()).toBe(201);
  }
  await page.getByRole("button", { name: "Runtime Board" }).click();
  await expect(page.getByRole("heading", { name: "Runtime Board" })).toBeVisible();
  await expect(page.locator(".worker-card")).toHaveCount(4, { timeout: 15000 });
  await page.screenshot({ path: join(screenshots, "runtime-board.png"), fullPage: true });

  await page.getByRole("button", { name: "Task Console" }).click();
  await page.getByLabel("Job type").selectOption("flaky");
  await page.getByLabel("Fail times").fill("1");
  await page.getByLabel("Max attempts").fill("3");
  await page.getByRole("button", { name: "Submit task" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Queued flaky" })).toBeVisible();
  const retriedTask = page.getByRole("table", { name: "Recent tasks" }).getByRole("row")
    .filter({ has: page.getByRole("cell", { name: "flaky", exact: true }) });
  await expect(retriedTask.getByRole("cell", { name: "succeeded", exact: true })).toBeVisible({ timeout: 20000 });
  await expect(retriedTask.getByRole("cell", { name: "2 / 3", exact: true })).toBeVisible();
  await page.screenshot({ path: join(screenshots, "task-console.png"), fullPage: true });

  await page.getByRole("button", { name: "Audit Trail" }).click();
  await expect(page.getByRole("table", { name: "Audit events" })).toContainText("task.submit");
  await page.screenshot({ path: join(screenshots, "audit-trail.png"), fullPage: true });

  await page.getByRole("button", { name: "API Explorer" }).click();
  await expect(page.getByRole("table", { name: "API operations" })).toContainText("/api/v1/tasks");
  await page.screenshot({ path: join(screenshots, "api-explorer.png"), fullPage: true });

  await page.getByRole("button", { name: "Check My Understanding" }).click();
  await expect(page.locator("article.question")).toHaveCount(7);
  for (let i = 0; i < 7; i += 1) {
    const article = page.locator("article.question").nth(i);
    await article.getByRole("button").first().click();
  }
  await page.getByRole("button", { name: "Check all 7 answers" }).click();
  await expect(page.getByRole("status")).toContainText("/ 7 correct");
  await page.screenshot({ path: join(screenshots, "understanding.png"), fullPage: true });

  expect(failures).toEqual([]);
});

test("renders the console at phone width without horizontal page scroll", async ({ page }) => {
  if (!operatorKey) throw new Error("P09_OPERATOR_KEY is required for end-to-end testing");
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await page.getByLabel("API key", { exact: true }).fill(operatorKey);
  await page.getByRole("button", { name: "Connect", exact: true }).click();
  await expect(page.getByText("Connected workspace")).toBeVisible();
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow).toBeLessThanOrEqual(1);
  await page.screenshot({ path: join(screenshots, "mobile.png"), fullPage: false });
});
