import { expect, test } from "@playwright/test";

test("observes, closes and reopens the private display on a disposable account", async ({ page, baseURL }) => {
  const email = process.env.PRIVATE_TEST_EMAIL;
  const password = process.env.PRIVATE_TEST_PASSWORD;
  test.skip(!email || !password || !baseURL?.startsWith("https://localhost:"), "Requires isolated HTTPS display test");
  const login = await page.request.post("/api/v1/auth/login", {
    headers: { origin: baseURL! }, data: { email, password },
  });
  expect(login.ok()).toBeTruthy();
  await page.goto("/browser");
  const button = (name: string) => page.getByRole("button", { name, exact: true });
  for (const action of ["Open display check", "Reopen session"]) {
    await button(action).click();
    await expect(page.getByText("Watching Chromium")).toBeVisible({ timeout: 35000 });
    await expect(button("Take control")).toHaveCount(0);
    const screen = page.locator(".remote-browser canvas");
    await expect(screen).toBeVisible();
    await expect.poll(() => screen.evaluate((node: HTMLCanvasElement) => {
      const pixels = node.getContext("2d")?.getImageData(0, 0, node.width, node.height).data;
      return pixels && pixels.some((channel, i) => i % 4 === 1 && channel > 170 && pixels[i - 1] < 100 && pixels[i + 1] > 120);
    }), {timeout: 20000}).toBeTruthy();
    if (action === "Reopen session") {
      await page.getByLabel("Account menu").click();
      await button("Dark").click();
      await expect(page.locator("html")).toHaveAttribute("data-theme","dark");
      await page.keyboard.press("Escape");
      await page.setViewportSize({ width: 390, height: 844 });
      await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
    }
    if (process.env.UX_SCREENSHOTS) await page.screenshot({
      path: process.env.UX_SCREENSHOTS + "/private-" + (action.startsWith("Open") ? "desktop" : "mobile") + ".png",
      fullPage: true,
    });
    await button("Close browser").click();
    await expect(button("Reopen session")).toBeVisible();
  }
  page.once("dialog", dialog => dialog.accept());
  await button("Delete profile").click();
  await expect(button("Open display check")).toBeVisible();
});
