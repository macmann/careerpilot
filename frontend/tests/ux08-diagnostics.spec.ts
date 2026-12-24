import { expect, test } from "@playwright/test";

test("administrator can inspect a controlled CV failure", async ({ page, baseURL }) => {
  const email = process.env.UX08_ADMIN_EMAIL;
  const password = process.env.UX08_ADMIN_PASSWORD;
  const folder = process.env.UX_SCREENSHOTS;
  test.skip(!email || !password || !folder || !baseURL?.startsWith("https://localhost:"), "Requires a disposable HTTPS workspace and a seeded platform administrator");
  const signIn = await page.request.post("/api/v1/auth/login", {
    headers: { origin: baseURL! },
    data: { email, password },
  });
  expect(signIn.ok()).toBeTruthy();
  await page.goto("/administration?tab=processing");
  await expect(page.getByRole("heading", { name: "Recent processing failures" })).toBeVisible();
  await page.getByLabel("Operation", { exact: true }).fill("cv-parsing");
  await page.getByLabel("Failure category").fill("response_timeout");
  await page.getByText(/cv-parsing · response timeout/).first().click();
  await expect(page.locator(".diagnostic-details pre:visible").first()).toContainText("correlation_id");
  for (const mode of ["Light", "Dark"]) {
    await page.getByLabel("Account menu", { exact: true }).click();
    await page.getByRole("button", { name: mode, exact: true }).click();
    await page.keyboard.press("Escape");
    for (const width of [1440, 1280, 390]) {
      await page.setViewportSize({ width, height: width === 390 ? 844 : 920 });
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
      await page.screenshot({path: folder + "/ux08-diagnostics-" + mode + "-" + width + ".png", fullPage:true});
    }
  }
});
