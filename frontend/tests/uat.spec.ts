import { expect, test } from "@playwright/test";

test("UX-06 · CV confirmation, feed recovery and inline decisions", async ({
  page,
  baseURL,
}) => {
  const email = process.env.UAT_TEST_EMAIL,
    password = process.env.PRIVATE_TEST_PASSWORD;
  test.skip(
    !email || !password || !baseURL?.startsWith("https://localhost:"),
    "Requires disposable candidate, local controlled provider and feed",
  );
  test.setTimeout(240000);
  const login = await page.request.post("/api/v1/auth/login", {
    headers: { origin: baseURL! },
    data: { email, password },
  });
  expect(login.ok()).toBeTruthy();
  const headers = {
    origin: baseURL!,
    "x-csrf-token": (await login.json()).csrf,
  };
  const button = (name: string) =>
    page.getByRole("button", { name, exact: true });
  const capture = async (name: string) => {
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBeLessThanOrEqual(page.viewportSize()!.width);
    if (process.env.UX_SCREENSHOTS)
      await page.screenshot({
        path: process.env.UX_SCREENSHOTS + "/uat-" + name + ".png",
        fullPage: true,
      });
  };
  const theme = async (name: string) => {
    await page.getByLabel("Account menu", { exact: true }).click();
    await button(name).click();
    await page.keyboard.press("Escape");
  };
  await page.goto("/setup");
  await expect(page.getByLabel("Drop your CV")).toBeVisible({ timeout: 20000 });
  await theme("Light");
  await capture("01-missing");
  await page
    .getByLabel("Drop your CV")
    .setInputFiles("tests/fixtures/analyst.pdf");
  await capture("02-upload");
  await button("Upload master CV").click();
  await expect(page.getByText(/Active · Text extracted/)).toBeVisible({
    timeout: 40000,
  });
  await page.getByLabel(/I agree to send extracted/).check();
  await button("Parse with AI").click();
  await expect(button("Confirm personal details")).toBeVisible({
    timeout: 30000,
  });
  await page.reload();
  await expect(button("Confirm languages")).toBeVisible({ timeout: 15000 });
  await capture("03-review");
  await page.setViewportSize({ width: 390, height: 844 });
  await theme("Dark");
  await capture("04-review-dark-mobile");
  for (const name of [
    "Confirm personal details",
    "Confirm languages",
    "Confirm skills",
  ]) {
    await button(name).click();
    await expect(button(name)).toHaveCount(0, { timeout: 15000 });
  }
  await expect(page.getByText("Confirmed profile")).toBeVisible();
  await page.setViewportSize({ width: 1366, height: 900 });
  const source = await page.request.put(
    "/api/v1/discovery/configuration/job-sources",
    {
      headers,
      data: {
        boards: [
          {
            adapter: "greenhouse",
            account: "agent-fixture",
            employer: "Controlled AG",
            authorized: true,
            enabled: true,
          },
        ],
      },
    },
  );
  expect(source.ok()).toBeTruthy();
  for (const [index, name] of [
    "Qualified",
    "Not qualified",
    "Assessment failed",
  ].entries()) {
    const data =
      index === 0
        ? {
            source_url: "https://boards.greenhouse.io/agent-fixture/jobs/42",
            title: "Finance Analyst",
          }
        : {
            title: index === 1 ? "Reporting manager" : "Reporting specialist",
            employer: "Example " + index,
            source_url: "https://linkedin.com/jobs/view/66" + index,
            description:
              "Financial reporting is required. English C2 required." +
              (index === 2 ? " Failure case" : ""),
          };
    const imported = await page.request.post("/api/v1/jobs/import-url", {
      headers,
      data,
    });
    expect(imported.ok()).toBeTruthy();
    const path = "/jobs/" + (await imported.json()).job_id;
    await page.goto(path);
    if (!index) {
      await button("Retrieve job details").click();
      await expect(
        page.getByText(/Checking the authorized employer feed/),
      ).toBeVisible({ timeout: 15000 });
      await capture("05-retrieving-dark");
      await expect(
        page.getByText(/Financial reporting is required/).first(),
      ).toBeVisible({ timeout: 35000 });
    }
    await button("Assess vacancy").click();
    if (!index) {
      await expect(
        page.getByText(
          /Extracting job requirements|Checking language requirements|Evaluating professional compatibility/,
        ),
      ).toBeVisible({ timeout: 25000 });
      await capture("06-progress-dark");
      await page.reload();
    }
    await expect(page.getByText(name, { exact: true }).first()).toBeVisible({
      timeout: 45000,
    });
    expect(new URL(page.url()).pathname).toBe(path);
    if (index < 2)
      await expect(
        page.getByText("95%", { exact: true }).first(),
      ).toBeVisible();
    else await expect(button("Retry assessment")).toBeVisible();
    if (index === 1)
      await expect(
        page.locator("li").filter({ hasText: /^Skipped language$/ }),
      ).toBeVisible();
    await capture("07-" + index + "-dark");
    await theme("Light");
    await page.setViewportSize({ width: 390, height: 844 });
    await capture("08-" + index + "-light-mobile");
    await page.setViewportSize({ width: 1366, height: 900 });
    await theme("Dark");
  }
});
