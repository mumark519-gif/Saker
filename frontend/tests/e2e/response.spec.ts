import { test, expect } from "@playwright/test";

// Run with playwright.response.config.ts; its lifecycle owns isolated QA services.
// This uses a disposable browser context and never contacts a paid model.
test.use({ channel: "msedge" });
test.setTimeout(60_000);

test.beforeEach(async ({ page }) => {
  await page.goto("/", { waitUntil: "domcontentloaded" });
  await page.getByLabel("Username", { exact: true }).fill("falcon_response_qa");
  await page.getByLabel("Password", { exact: true }).fill("FalconResponse-QA-Only-2026!");
  await page.getByRole("button", { name: /Enter Falcon/ }).click();
  await expect(page.getByRole("textbox", { name: "Message Falcon" })).toBeVisible();
});

async function openFixture(page: import("@playwright/test").Page) {
  const navigation = page.getByRole("button", { name: "Open navigation", exact: true });
  if (await navigation.isVisible()) await navigation.click();
  await page.getByRole("button", { name: "Development fixture — rich responses", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Development rendering fixture", exact: true })).toBeVisible();
}

test("persisted rich responses render and keep citations scoped to each answer", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", error => errors.push(error.message));
  await page.setViewportSize({ width: 1280, height: 900 });
  await openFixture(page);
  await expect(page.getByRole("region", { name: "Response table" }).first()).toBeVisible();
  await expect(page.locator(".katex")).toHaveCount(1);
  await expect(page.locator(".response-code .hljs-keyword").first()).toBeVisible();
  await expect(page.getByRole("button", { name: "Copy code", exact: true })).toBeEnabled();
  const links = await page.locator("a[data-footnote-ref]").evaluateAll(elements => elements.map(element => {
    const target = document.getElementById(element.getAttribute("href")!.slice(1));
    return { href: element.getAttribute("href"), correctMessage: target?.closest(".response-content") === element.closest(".response-content") };
  }));
  expect(links).toHaveLength(2);
  expect(new Set(links.map(link => link.href)).size).toBe(2);
  expect(links.every(link => link.correctMessage)).toBe(true);
  await expect(page.locator(".response-content").first()).toHaveCSS("white-space", "normal");
  expect(errors).toEqual([]);
  await page.getByRole("heading", { name: "Development rendering fixture", exact: true }).scrollIntoViewIfNeeded();
  await page.screenshot({ path: "../.scratch/response-qa/desktop.png", fullPage: true });
});

test("mobile rich responses stay within the viewport and tables remain keyboard accessible", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await openFixture(page);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  const table = page.getByRole("region", { name: "Response table" }).first();
  await expect(table).toHaveAttribute("tabindex", "0");
  await table.focus();
  await expect(table).toBeFocused();
  await page.getByRole("heading", { name: "Development rendering fixture", exact: true }).scrollIntoViewIfNeeded();
  await page.screenshot({ path: "../.scratch/response-qa/mobile.png", fullPage: true });
  await page.getByRole("button", { name: "Copy code", exact: true }).scrollIntoViewIfNeeded();
  await page.screenshot({ path: "../.scratch/response-qa/mobile-code.png", fullPage: true });
});

test("prompt editing preserves drafts and history without submitting automatically", async ({ page }) => {
  await openFixture(page);
  const before = await page.locator("article.message-block").count();
  const writes: string[] = [];
  page.on("request", request => { if (request.method() === "POST") writes.push(request.url()); });
  const edit = page.getByRole("button", { name: "Edit and resend", exact: true });
  await edit.click();
  const composer = page.getByRole("textbox", { name: "Message Falcon" });
  await expect(composer).toHaveValue("Show the labeled development rendering fixture.");
  await expect(composer).toBeFocused();
  await composer.fill("Do not overwrite this unsaved draft.");
  await expect(edit).toBeDisabled();
  await expect(page.locator("article.message-block")).toHaveCount(before);
  expect(writes).toEqual([]);
});

test("numeric chart disclosure is keyboard accessible and preserves signed source values", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await openFixture(page);
  const summary = page.getByText("Chart preview · Growth", { exact: true });
  await summary.focus();
  await summary.press("Enter");
  const chart = page.getByRole("figure", { name: "Growth by Period", exact: true });
  await expect(chart).toBeVisible();
  await expect(chart).toContainText("not independently verified");
  await expect(chart.locator("strong")).toHaveText(["-10%", "0%", "20%"]);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await chart.scrollIntoViewIfNeeded();
  await page.screenshot({ path: "../.scratch/response-qa/mobile-chart.png", fullPage: true });
});

test("real local chat stream completes once and survives history reload", async ({ page }) => {
  test.setTimeout(120_000);
  // No request interception: exercise the real API/provider/stream/persistence
  // path. The QA provider is local core, not evidence of external-model quality.
  const prompt = `Explain a variable briefly. QA ${Date.now()}`;
  await page.getByRole("button", { name: /New chat/ }).click();
  await page.getByRole("textbox", { name: "Message Falcon" }).fill(prompt);
  const streamed = page.waitForResponse(response => response.url().endsWith("/chat-stream") && response.request().method() === "POST");
  await page.getByRole("button", { name: "Send message", exact: true }).click();
  const response = await streamed;
  expect(response.ok()).toBe(true);
  await response.finished();
  await expect(page.getByRole("button", { name: "Stop generating", exact: true })).toHaveCount(0);
  const answer = page.locator("article.message-block.assistant .response-content");
  await expect(answer).toHaveCount(1);
  await expect(answer).not.toBeEmpty();
  const observed = await answer.innerText();
  await expect(page.locator("article.message-block.user")).toHaveCount(1);
  await expect(page.getByRole("button", { name: "Copy", exact: true })).toBeEnabled();
  await openFixture(page);
  await page.getByRole("button", { name: prompt.slice(0, 60), exact: true }).click();
  await expect(answer).toHaveCount(1);
  await expect(answer).toHaveText(observed);
  await expect(page.locator("article.message-block.user")).toHaveCount(1);
  await expect(page.getByRole("alert")).toHaveCount(0);
});
