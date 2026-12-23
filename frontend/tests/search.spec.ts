import { test, expect } from "@playwright/test";

test("UX-07.01 • consent, Gmail, logout, background search and preparation", async ({
  page,
  baseURL,
}) => {
  const email = process.env.SEARCH_TEST_EMAIL,
    password = process.env.PRIVATE_TEST_PASSWORD,
    folder = process.env.UX_SCREENSHOTS;
  test.skip(
    !email || !password || !baseURL?.startsWith("https://localhost:"),
    "Requires isolated synthetic search, Gmail, model and ATS transports",
  );
  test.setTimeout(360000);
  const login = async () => {
    const auth = await page.request.post("/api/v1/auth/login", {
      headers: { origin: baseURL! },
      data: { email, password },
    });
    expect(auth.ok()).toBeTruthy();
    return { origin: baseURL!, "x-csrf-token": (await auth.json()).csrf };
  };
  const headers = await login();
  const button = (name: string) =>
    page.getByRole("button", { name, exact: true });
  const capture = async (name: string) => {
    if (!folder) return;
    for (const theme of ["Light", "Dark"]) {
      await page.getByLabel("Account menu", { exact: true }).click();
      await button(theme).click();
      await page.keyboard.press("Escape");
      for (const width of [1440, 390]) {
        await page.setViewportSize({
          width,
          height: width === 390 ? 844 : 920,
        });
        expect(
          await page.evaluate(() => document.documentElement.scrollWidth),
        ).toBeLessThanOrEqual(width);
        await page.screenshot({
          path: folder + "/ux701-" + name + "-" + theme + "-" + width + ".png",
          fullPage: true,
          animations: "disabled",
        });
      }
    }
    await page.setViewportSize({ width: 1366, height: 900 });
  };
  const easy = "/settings?mode=easy";
  await page.goto(easy);
  await page
    .getByLabel("OpenAI API key", { exact: true })
    .fill("synthetic-personal-credential");
  await button("Check available models").click();
  await button("Test and save key").click();
  await expect(button("Test and enable search")).toBeEnabled({
    timeout: 15000,
  });
  await button("Test and enable search").click();
  await expect(button("Turn off search")).toBeVisible({ timeout: 20000 });
  await capture("easy");
  await page.getByText("Search settings", { exact: true }).click();
  await expect(page.getByLabel("OpenAI search model")).toBeVisible();
  await capture("advanced");
  await page.goto("/setup");
  await page
    .getByLabel("Drop your CV")
    .setInputFiles("tests/fixtures/analyst.pdf");
  await button("Upload master CV").click();
  await expect(page.getByText(/Active · Text extracted/)).toBeVisible({
    timeout: 40000,
  });
  await page.getByLabel(/I agree to send extracted/).check();
  await button("Parse with AI").click();
  for (const section of ["personal details", "languages", "skills"]) {
    const confirm = button("Confirm " + section);
    await expect(confirm).toBeVisible({ timeout: 35000 });
    await confirm.click();
    await expect(confirm).toHaveCount(0, { timeout: 15000 });
  }
  expect(
    (
      await page.request.put("/api/v1/preferences/jobs", {
        headers,
        data: { roles: ["Finance"] },
      })
    ).ok(),
  ).toBeTruthy();
  await page.goto(easy);
  await page.route("https://accounts.google.com/**", async (route) => {
    const state = new URL(route.request().url()).searchParams.get("state");
    await route.fulfill({
      status: 302,
      headers: {
        location:
          baseURL +
          "/api/v1/integrations/gmail/callback?code=controlled&state=" +
          state,
      },
    });
  });
  await page.getByLabel("Gmail address").fill(email!);
  await button("Connect Gmail").click();
  await expect(button("Reconnect Gmail")).toBeVisible({ timeout: 20000 });
  await page.getByLabel(/Allow AI to use verified/).check();
  const started = page.waitForResponse((r) => r.url().endsWith("/easy/start"));
  await button("Start agent").click();
  expect((await started).ok()).toBeTruthy();
  expect(
    (await page.request.post("/api/v1/auth/logout", { headers })).ok(),
  ).toBeTruthy();
  await page.goto("about:blank");
  await page.waitForTimeout(Number(process.env.SEARCH_OFFLINE_MS ?? 120000));
  await login();
  const jobs = async () =>
    (await (await page.request.get("/api/v1/jobs")).json()).items;
  await expect
    .poll(
      async () =>
        (await jobs()).map(
          (j: { assessment_summary?: { state: string } }) =>
            j.assessment_summary?.state,
        ),
      { timeout: 80000 },
    )
    .toContain("qualified");
  const job = (await jobs())[0];
  await page.goto("/jobs/" + job.id);
  await expect(page.getByText("Verified employer posting")).toBeVisible();
  await expect(page.getByText(/Qualified/i).first()).toBeVisible();
  await capture("resolved");
  await expect
    .poll(
      async () =>
        (
          await (await page.request.get("/api/v1/application-packages")).json()
        ).map((p: { status: string }) => p.status),
      { timeout: 65000 },
    )
    .toContain("awaiting_approval");
  const status = await (
    await page.request.get("/api/v1/vacancy-search")
  ).json();
  expect(status.requests).toBe(2);
  console.log(
    "Controlled search journey",
    job.assessment_summary.score,
    status.requests,
    status.estimated_usd,
    "awaiting approval",
  );
  await page.goto("/settings?tab=vacancy-search");
  await page.getByLabel("Searches per day").clear();
  await button("Turn off search").click();
  await expect(button("Test and enable search")).toBeVisible();
  expect(
    (await (await page.request.get("/api/v1/vacancy-search")).json())
      .preferences.enabled,
  ).toBe(false);
});
