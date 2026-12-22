import { expect, test } from "@playwright/test";
test("Easy and Advanced preserve settings across view and theme changes", async ({
  page,
  baseURL,
}) => {
  const email = process.env.AGENT_HISTORY_TEST_EMAIL,
    password = process.env.PRIVATE_TEST_PASSWORD;
  test.skip(
    !email || !password || !baseURL?.startsWith("https://localhost:"),
    "Requires disposable HTTPS candidate",
  );
  const login = await page.request.post("/api/v1/auth/login", {
    headers: { origin: baseURL! },
    data: { email, password },
  });
  expect(login.ok()).toBeTruthy();
  const read = async () => (await page.request.get("/api/v1/agent")).json();
  const before = await read();
  await page.goto("/settings?mode=easy");
  for (const theme of ["light", "dark"]) {
    await page.getByLabel("Account menu", { exact: true }).click();
    await page
      .getByRole("button", {
        name: theme === "dark" ? "Dark" : "Light",
        exact: true,
      })
      .click();
    await page.keyboard.press("Escape");
    await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
    for (const width of [1440, 390]) {
      await page.setViewportSize({ width, height: width === 390 ? 844 : 990 });
      for (const mode of ["Easy", "Advanced"]) {
        await page
          .getByRole("link", { name: mode + " Configuration", exact: true })
          .click();
        await expect(
          page.getByLabel(
            mode === "Easy" ? "OpenAI API key" : "Interface locale",
            { exact: true },
          ),
        ).toBeVisible();
        await expect
          .poll(() => page.evaluate(() => document.documentElement.scrollWidth))
          .toBeLessThanOrEqual(width);
        if (process.env.UX_SCREENSHOTS)
          await page.screenshot({
            path:
              process.env.UX_SCREENSHOTS +
              "/easy-" +
              mode +
              "-" +
              theme +
              "-" +
              width +
              ".png",
            fullPage: true,
          });
      }
    }
  }
  const after = await read();
  expect(after.policy).toEqual(before.policy);
  expect(after.state).toEqual(before.state);
});

test("New candidate can check models, review prices and save incomplete setup", async ({
  page,
  baseURL,
}) => {
  const email = process.env.EASY_TEST_EMAIL,
    password = process.env.PRIVATE_TEST_PASSWORD;
  test.skip(
    !email || !password || !baseURL?.startsWith("https://localhost:"),
    "Requires new disposable candidate",
  );
  const response = await page.request.post("/api/v1/auth/login", {
    headers: { origin: baseURL! },
    data: { email, password },
  });
  expect(response.ok()).toBeTruthy();
  await page.goto("/settings");
  await expect(
    page.getByRole("link", { name: "Easy Configuration" }),
  ).toHaveAttribute("aria-current", "page");
  const field = page.getByLabel("OpenAI API key", { exact: true });
  await expect(field).toHaveAttribute("type", "password");
  let luna = false;
  await page.route("**/api/v1/easy/models", (route) =>
    route.fulfill({
      json: {
        models: {
          "gpt-4.1-mini": "GPT-4.1 mini",
          ...(luna ? { "gpt-6-luna": "GPT-6 Luna (recommended)" } : {}),
        },
        recommended: luna ? "gpt-6-luna" : null,
      },
    }),
  );
  await field.fill("synthetic-demo-1");
  await page.getByText("Check available models").click();
  await expect(page.getByText(/Luna is unavailable/)).toBeVisible();
  const select = page.getByRole("combobox", { name: "Model", exact: true });
  await expect(select).toHaveValue("");
  await select.selectOption("gpt-4.1-mini");
  await expect(page.getByText("Test and save key")).toBeEnabled();
  luna = true;
  await field.fill("synthetic-demo-2");
  await page.getByText("Check available models").click();
  await expect(select).toHaveValue("gpt-6-luna");
  expect(await page.evaluate(() => JSON.stringify(localStorage))).not.toContain(
    "synthetic-demo",
  );
  await field.clear();
  await page.getByLabel(/Allow AI to use verified/).check();
  await page.getByRole("button", { name: "Save configuration" }).click();
  await expect(page.getByText("Configuration saved.")).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Start agent" }),
  ).toBeDisabled();
  await expect(
    page.getByRole("link", { name: "Confirm your languages" }),
  ).toHaveAttribute("href", "/profile?tab=languages");
});
