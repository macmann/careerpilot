import { expect, test } from "@playwright/test";

const email = process.env.INITIAL_ADMIN_EMAIL;
const temporaryPassword = process.env.INITIAL_ADMIN_PASSWORD;
const testPassword = process.env.CAREERPILOT_TEST_NEW_PASSWORD;

test("redirects signed-out workspace requests to sign-in", async ({ page }) => {
  await page.goto("/profile");
  await expect(page).toHaveURL(/\/login$/);
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
  expect((await page.request.get("/api/v1/profile")).status()).toBe(401);
});

test("supports onboarding, configuration, file storage and real diagnostics", async ({ page }) => {
  if (!email || !temporaryPassword || !testPassword) {
    throw new Error("Provide disposable administrator credentials and CAREERPILOT_TEST_NEW_PASSWORD.");
  }

  await page.goto("/login");
  await page.getByLabel("Email address").fill(email);
  await page.getByLabel("Password", { exact: true }).fill("incorrect-password");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "Invalid email or password" })).toBeVisible();
  await page.getByLabel("Password", { exact: true }).fill(temporaryPassword);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Secure your account" })).toBeVisible();
  await page.getByLabel("Current password").fill(temporaryPassword);
  await page.getByLabel("New password").fill(testPassword);
  await page.getByRole("button", { name: "Change password" }).click();
  await expect(page.getByRole("heading", { name: "Dashboard", exact: true })).toBeVisible();
  const cookies = await page.context().cookies();
  expect(cookies.find((cookie) => cookie.name === "cp_session")).toMatchObject({
    httpOnly: true, sameSite: "Strict",
  });

  await page.getByRole("link", { name: "Candidate Profile", exact: true }).click();
  await page.getByLabel("Display name").fill("Integration candidate");
  await page.getByLabel("Application locale").fill("de-DE");
  await page.getByLabel("City").fill("Berlin");
  await page.getByRole("button", { name: "Save profile" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Saved." })).toBeVisible();
  await page.reload();
  await expect(page.getByLabel("City")).toHaveValue("Berlin");

  await page.getByRole("link", { name: "Agent Settings", exact: true }).click();
  await page.getByLabel("Interface locale").fill("de-DE");
  await page.getByRole("button", { name: "Save settings" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Saved." })).toBeVisible();

  await page.getByRole("link", { name: "Documents", exact: true }).click();
  const pdf = Buffer.from("%PDF-1.4\n%%EOF");
  await page.getByLabel("PDF file").setInputFiles({ name: "integration.pdf", mimeType: "application/pdf", buffer: pdf });
  await page.getByRole("button", { name: "Upload PDF" }).click();
  const documentLink = page.getByRole("link", { name: "integration.pdf" });
  await expect(documentLink).toBeVisible();
  const download = await page.request.get((await documentLink.getAttribute("href"))!);
  expect(download.headers()["content-disposition"]).toContain("attachment");
  expect(await download.body()).toEqual(pdf);

  await page.getByRole("link", { name: "Administration" }).click();
  await expect(page.getByText("Background worker", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Run diagnostic" }).click();
  await expect(page.getByText("Queued. The result appears in execution history.")).toBeVisible();
  await page.getByRole("link", { name: "Execution History", exact: true }).click();
  await expect(page.getByText("Succeeded", { exact: true }).first()).toBeVisible({ timeout: 20000 });
  await page.getByText("System diagnostic", { exact: true }).first().click();
  await expect(page.getByText("PostgreSQL", { exact: true })).toBeVisible();

  await page.getByRole("link", { name: "Administration" }).click();
  await page.getByLabel("Interval (minutes)").fill("1");
  await page.getByLabel("Enable scheduled diagnostics").check();
  await page.getByRole("button", { name: "Save schedule" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Saved." })).toBeVisible();
  await page.getByRole("link", { name: "Execution History", exact: true }).click();
  await expect(page.getByText(/^Scheduled ·/).first()).toBeVisible({ timeout: 85_000 });
  await expect(page.locator("summary").filter({ hasText: "Scheduled" }).first()).toContainText("Succeeded");

  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole("button", { name: "Open navigation" }).click();
  await page.getByRole("link", { name: "Dashboard", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Dashboard", exact: true })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.getByLabel("Theme", { exact: true }).click();
  await page.getByRole("button", { name: "Dark" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");

  let release: () => void = () => {};
  const wait = new Promise<void>((resolve) => { release = resolve; });
  await page.route("**/api/v1/profile", async (route) => {
    await wait;
    await route.fulfill({ status: 503, json: { error: { message: "Profile service unavailable" } } });
  });
  await page.reload();
  try {
    await expect(page.getByRole("status").filter({ hasText: "Loading" }).first()).toBeVisible();
  } finally {
    release();
  }
  await expect(page.getByRole("alert").filter({ hasText: "Profile service unavailable" })).toBeVisible();
  await page.unroute("**/api/v1/profile");

  await page.getByLabel("Account menu").click();
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/login$/);
  expect((await page.request.get("/api/v1/auth/me")).status()).toBe(401);
});

test("persists Phase 02 onboarding and edits verified candidate facts", async ({ page }) => {
  test.skip(!email || !testPassword, "Configure the disposable test account");
  await page.goto("/login");
  await page.getByLabel("Email address").fill(email!);
  await page.getByLabel("Password", { exact: true }).fill(testPassword!);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.getByRole("link", { name: "Candidate Profile", exact: true }).click();
  await page.getByRole("button", { name: "Open onboarding" }).click();
  await page.getByLabel("Go to step").selectOption("4");
  await expect(page.getByRole("heading", { name: "Step 4 of 10 · Languages" })).toBeVisible();
  await page.getByRole("button", { name: "Add fact" }).click();
  await page.getByLabel("Name", { exact: true }).fill("German");
  await page.getByRole("combobox", { name: "Level", exact: true }).selectOption("A1");
  await page.getByRole("button", { name: "Add verified fact" }).click();
  await expect(page.getByText("German · Verified")).toBeVisible();
  await page.reload();
  await page.getByRole("button", { name: "Open onboarding" }).click();
  await expect(page.getByRole("heading", { name: "Step 4 of 10 · Languages" })).toBeVisible();
  await expect(page.getByText("German · Verified")).toBeVisible();
  await page.getByLabel("Go to step").selectOption("6");
  await page.getByLabel("Minimum", { exact: true }).fill("75");
  const threshold = page.getByRole("region").filter({ has: page.getByRole("heading", {
    name: "Professional JD Matching · Minimum score",
  }) });
  // Scope the save to the threshold editor rather than the independent policy forms.
  await threshold.getByRole("button", { name: "Save", exact: true }).click();
  await expect(threshold.getByRole("status").filter({ hasText: "Saved." })).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
});
