import { expect, test } from "@playwright/test";

const API = process.env.KERNEL_API_URL || "http://127.0.0.1:8000";

test.describe("Kernel critical flows", () => {
  test("API health is live", async ({ request }) => {
    const res = await request.get(`${API}/health`);
    expect(res.ok()).toBeTruthy();
    const body = await res.json();
    expect(body.status || body.ok || body).toBeTruthy();
  });

  test("marketing homepage loads", async ({ page }) => {
    await page.goto("/");
    await expect(page.locator("body")).toContainText(/Kernel/i);
  });

  test("auth screens reachable", async ({ page }) => {
    await page.goto("/login");
    await expect(page.locator("body")).toContainText(/sign in|log in|email|password/i);
    await page.goto("/signup");
    await expect(page.locator("body")).toContainText(/sign up|create|email|password/i);
  });
});
