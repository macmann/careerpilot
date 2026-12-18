import { test, expect } from "@playwright/test";

test("decision centre · counts, inline review and pinned uncertainty", async ({
  page,
  baseURL,
}) => {
  const cases = JSON.parse(process.env.SUPERVISED_TEST_CASES || "{}");
  const password = process.env.PRIVATE_TEST_PASSWORD;
  test.skip(
    !cases.uncertain ||
      !password ||
      !baseURL?.startsWith("https://localhost:") ||
      process.env.DECISION_SIMULATOR !== "local-only",
    "Requires the disposable decision scenarios",
  );
  const signIn = async (name: string) => {
    const response = await page.request.post("/api/v1/auth/login", {
      headers: { origin: baseURL! },
      data: { email: cases[name][0], password },
    });
    expect(response.ok()).toBeTruthy();
  };
  const capture = async (name: string) => {
    await page.evaluate(() =>
      document.fonts.ready.then(() =>
        window.scrollTo({ top: 0, behavior: "instant" }),
      ),
    );
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBeLessThanOrEqual(page.viewportSize()!.width);
    if (process.env.UX_SCREENSHOTS)
      await page.screenshot({
        path: process.env.UX_SCREENSHOTS + "/decisions-" + name + ".png",
        fullPage: true,
      });
  };
  const button = (name: string) => page.getByRole("button", { name });
  await signIn("manual");
  const items = await (
    await page.request.get("/api/v1/agent/action-required")
  ).json();
  const count = items.filter(
    (i: { lane: string }) => i.lane === "attention",
  ).length;
  expect(count).toBeGreaterThan(1);
  await page.goto("/");
  await expect(
    page.getByText("Decisions · " + count, { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("link", { name: "Decisions, " + count + " pending" }),
  ).toBeVisible();
  await expect(page.locator(".decision-count:visible")).toHaveText(
    String(count),
  );
  await page.getByText("View all decisions").click();
  await expect(button("Needs your attention")).toContainText(String(count));
  await expect(button("Verify information")).toBeVisible();
  await capture("desktop");
  await page.getByLabel("Account menu").click();
  await button("Dark").click();
  await page.keyboard.press("Escape");
  await capture("desktop-dark");
  await page.setViewportSize({ width: 390, height: 844 });
  await capture("review-mobile-dark");
  await page.getByLabel("Account menu").click();
  await button("Light").click();
  await page.keyboard.press("Escape");
  await capture("review-mobile-light");
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.getByRole("link", { name: "Open application" }).first().click();
  await page.getByText("Return to decision").click();
  await button("Verify information").focus();
  await page.keyboard.press("Enter");
  await expect(button("Verify information")).toHaveCount(0);
  await expect(button("Needs your attention")).toContainText(String(count - 1));
  await page.getByLabel("Related application").selectOption(cases.manual[1]);
  await button("Link message").click();
  await expect(button("Mark reviewed")).toBeVisible();
  await capture("interview");
  await page.getByRole("link", { name: "View invitation" }).click();
  await expect(
    page.getByRole("heading", { name: /Interview invitation/ }),
  ).toBeVisible();
  await page.getByText("Return to decision").click();
  await button("Mark reviewed").click();
  await expect(button("Mark reviewed")).toHaveCount(0);
  await button("Resolved history").click();
  await expect(page.getByText(/Verified ·/)).toBeVisible();
  await capture("history");
  await button("Agent handling").click();
  await expect(button("Agent handling")).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await page.context().clearCookies();
  await signIn("uncertain");
  await page.goto("/actions");
  const urgent = page.getByRole("heading", { name: "Verify submission" });
  await expect(urgent).toBeVisible();
  await capture("urgent-light");
  await page.getByLabel("Account menu").click();
  await button("Dark").click();
  await page.keyboard.press("Escape");
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await capture("urgent-dark");
  await page.setViewportSize({ width: 390, height: 844 });
  await capture("mobile-dark");
  await button("Resolved history").click();
  await expect(urgent).toBeVisible();
  await button("Agent handling").click();
  await expect(urgent).toBeVisible();
  await page.reload();
  await expect(urgent).toBeVisible();
  await page.getByLabel("Account menu").click();
  await button("Light").click();
  await page.keyboard.press("Escape");
  await capture("mobile-light");
});

test("decision centre · optional reuse and waiting count", async ({
  page,
  baseURL,
}) => {
  const email = process.env.DECISION_FIXTURE_EMAIL;
  const password = process.env.PRIVATE_TEST_PASSWORD;
  test.skip(
    !email ||
      !password ||
      !baseURL?.startsWith("https://localhost:") ||
      process.env.DECISION_SIMULATOR !== "local-only",
    "Requires a disposable screening fixture and a queued discovery run",
  );
  const login = await page.request.post("/api/v1/auth/login", {
    headers: { origin: baseURL! },
    data: { email, password },
  });
  expect(login.ok()).toBeTruthy();
  const capture = async (name: string) => {
    if (process.env.UX_SCREENSHOTS)
      await page.screenshot({
        path: process.env.UX_SCREENSHOTS + "/decisions-" + name + ".png",
        fullPage: true,
      });
  };
  const button = (name: string) => page.getByRole("button", { name });
  await page.goto("/actions");
  const answer = page.getByLabel(
    "Are you available for a follow-up interview?",
  );
  await expect(answer).toBeVisible();
  await expect(button("Needs your attention")).toContainText("1");
  await expect(button("Agent handling")).toContainText("1");
  await expect(
    page.getByRole("link", { name: "Decisions, 1 pending" }),
  ).toBeVisible();
  await button("Agent handling").click();
  await expect(page.getByText("Finding vacancies")).toBeVisible();
  await capture("waiting");
  await button("Needs your attention").click();
  const reuse = page.getByRole("checkbox", { name: /Save for 30 days/ });
  await expect(reuse).not.toBeChecked();
  await answer.selectOption("yes");
  await reuse.check();
  await capture("screening");
  await button("Save answer").click();
  await expect(answer).toHaveCount(0);
  await page.reload();
  await page.getByText(/Reusable answer ·/).click();
  await expect(button("Change to No")).toBeVisible();
  await capture("saved");
  await button("Change to No").click();
  await expect(button("Change to Yes")).toBeVisible();
  await button("Revoke reuse").click();
  await expect(page.getByText(/Reusable answer ·/)).toHaveCount(0);
  await page.reload();
  await expect(
    page.getByRole("heading", { name: "Review application" }),
  ).toBeVisible();
  await expect(page.getByText(/Reusable answer ·/)).toHaveCount(0);
});
