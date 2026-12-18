import { expect, test } from "@playwright/test";

test("historical runs keep candidate counts and browser capacity available", async ({ page, baseURL }) => {
  const email = process.env.AGENT_HISTORY_TEST_EMAIL;
  const password = process.env.PRIVATE_TEST_PASSWORD;
  test.skip(!email || !password || !baseURL?.startsWith("https://localhost:"),
    "Requires a disposable candidate seeded with populate_history and disabled browser execution");

  const response = await page.request.post("/api/v1/auth/login", {
    headers: { origin: baseURL! }, data: { email, password },
  });
  expect(response.ok()).toBeTruthy();
  await page.goto("/");
  await expect(page.getByText("Decisions · 1", { exact: true })).toBeVisible();
  await expect(page.getByRole("link", { name: "Decisions, 1 pending" })).toBeVisible();
  await expect(page.locator(".decision-count:visible")).toHaveText("1");
  await page.getByText("View all decisions").click();
  await expect(page.getByRole("button", { name: /Needs your attention/ })).toContainText("1");
  const waiting = page.getByRole("button", { name: /Agent handling/ });
  await expect(waiting).toContainText("1");
  await waiting.click();
  await expect(page.getByRole("heading", { name: "Allowance exhausted" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Verify submission" })).toHaveCount(1);
  await page.reload();
  await expect(page.getByRole("heading", { name: "Verify submission" })).toBeVisible();

  const settings = await (await page.request.get("/api/v1/agent")).json();
  expect(settings.policy.mode).toBe("supervised");
  const headers = { origin: baseURL!, "x-csrf-token": (await response.json()).csrf };
  const checkCapacity = async () => {
    const capacity = page.waitForResponse(r => r.url().endsWith("/api/v1/agent/browser-capacity"));
    await page.goto("/agent");
    expect(await (await capacity).json()).toEqual({ status: "disabled", limit: 0, available: 0, queued: 0 });
    await expect(page.getByText(/Browser automation is unavailable/)).toBeVisible();
  };
  await checkCapacity();
  // Save a stopped fixture-only policy. Neither the browser service nor the agent is enabled.
  try {
    const saved = await page.request.put("/api/v1/agent/settings", {
      headers, data: { ...settings.policy, mode: "authorized", fixture_authorized: true },
    });
    expect(saved.ok()).toBeTruthy();
    await checkCapacity();
    await expect(page.getByText(/Authorized fixture application/)).toBeVisible();
  } finally {
    const restored = await page.request.put("/api/v1/agent/settings", { headers, data: settings.policy });
    expect(restored.ok()).toBeTruthy();
  }
});
