import { dashboardJourney } from "./dashboard";
import { expect, test, type BrowserContext } from "@playwright/test";

const email = process.env.INITIAL_ADMIN_EMAIL;
const temporaryPassword = process.env.INITIAL_ADMIN_PASSWORD;
const testPassword = process.env.CAREERPILOT_TEST_NEW_PASSWORD;
let documentReviewSession: Awaited<ReturnType<BrowserContext["cookies"]>> = [];

test("redirects signed-out workspace requests to sign-in", async ({ page }) => {
  await page.goto("/profile");
  await expect(page).toHaveURL(/\/login$/);
  await expect(page.getByRole("heading", { name: "Sign in" })).toBeVisible();
  expect((await page.request.get("/api/v1/profile")).status()).toBe(401);
});

test("serves the approved JobRovo lockup and icons", async ({ page }) => {
  await page.goto("/login");
  await expect(page.getByRole("img", { name: "JobRovo, AI Career Agent" })).toBeVisible();
  for (const asset of ["logo-light.png", "logo-dark.png", "orbital-mark.png", "favicon.ico", "apple-touch-icon.png"]) {
    const response = await page.request.get(`/brand/${asset}`);
    expect(response.ok()).toBe(true);
    expect(response.headers()["content-type"]).toMatch(/^image\//);
  }
  await expect(page.locator('link[rel="icon"]')).toHaveAttribute("href", "/brand/favicon.ico");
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
  await expect(page.getByRole("heading", { name: "Home", exact: true })).toBeVisible();
  const cookies = await page.context().cookies();
  expect(cookies.find((cookie) => cookie.name === "cp_session")).toMatchObject({
    httpOnly: true, sameSite: "Strict",
  });

  await page.getByRole("link", { name: "My profile", exact: true }).click();
  await page.getByRole("link", { name: "Personal", exact: true }).click();
  await expect(page.getByLabel("Display name")).toBeVisible();
  const nameBox = await page.getByLabel("Display name").boundingBox();
  const localeBox = await page.getByRole("combobox", { name: "Application locale" }).boundingBox();
  expect(nameBox).not.toBeNull();
  expect(localeBox).not.toBeNull();
  expect(Math.abs(nameBox!.y - localeBox!.y)).toBeLessThan(1);
  expect(Math.abs(nameBox!.height - localeBox!.height)).toBeLessThan(1);
  expect(nameBox!.height).toBe(44);
  await page.getByLabel("Display name").fill("Integration candidate");
  const locale = page.getByRole("combobox", { name: "Application locale" });
  await locale.fill("de-DE");
  await page.getByRole("option", { name: /German.*Germany/ }).click();
  await page.setViewportSize({ width: 390, height: 844 });
  const zone = page.getByRole("combobox", { name: "Timezone", exact: true });
  await zone.fill("Myanmar");
  await expect(page.getByRole("option", { name: /Yangon/ })).toBeVisible();
  await zone.press("Enter");
  await zone.click();
  await zone.fill("no-result-city");
  await expect(page.getByText("No matching options.")).toBeVisible();
  await zone.press("Escape");
  await expect(zone).toHaveValue(/Yangon/);
  await page.getByLabel("City").fill("Berlin");
  await page.getByRole("link", { name: "Eligibility", exact: true }).click();
  await expect(page).toHaveURL(/tab=eligibility$/);
  await page.goBack();
  await expect(page.getByLabel("City")).toHaveValue("Berlin");
  await page.goForward();
  await expect(page.getByRole("link", { name: "Eligibility", exact: true })).toHaveAttribute("aria-current", "page");
  await page.getByRole("link", { name: "Personal", exact: true }).click();
  await page.getByRole("button", { name: "Save profile" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Saved." })).toBeVisible();
  await page.reload();
  await expect(page.getByLabel("City")).toHaveValue("Berlin");
  await expect(locale).toHaveValue(/German/);
  await expect(zone).toHaveValue(/Yangon/);
  const savedProfile = await (await page.request.get("/api/v1/profile")).json();
  expect(savedProfile).toMatchObject({ locale: "de-DE", timezone: "Asia/Yangon" });
  const identity = await (await page.request.get("/api/v1/auth/me")).json();
  const origin = new URL(page.url()).origin;
  for (const invalid of [{ timezone: "Invalid/Zone" }, { locale: "!invalid" }]) {
    const response = await page.request.put("/api/v1/profile", {
      headers: { origin, "x-csrf-token": identity.csrf }, data: { ...savedProfile, ...invalid },
    });
    expect(response.status()).toBe(422);
  }
  await page.setViewportSize({ width: 1366, height: 768 });

  await page.getByRole("link", { name: "Settings", exact: true }).click();
  const settingsLocale = page.getByRole("textbox", { name: "Interface locale", exact: true });
  const settingsTimezone = page.getByRole("combobox", { name: "Application timezone", exact: true });
  await expect(settingsLocale).toHaveAccessibleDescription("Used for date and time formatting.");
  const settingsLocaleBox = await settingsLocale.boundingBox();
  const settingsTimezoneBox = await settingsTimezone.boundingBox();
  expect(settingsLocaleBox?.height).toBe(44);
  expect(settingsTimezoneBox?.height).toBe(44);
  expect(Math.abs(settingsLocaleBox!.y - settingsTimezoneBox!.y)).toBeLessThan(1);
  await settingsLocale.fill("de-DE");
  await page.getByRole("button", { name: "Save settings" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Saved." })).toBeVisible();

  await page.goto("/profile?tab=documents");
  const png = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAQAAAAECAIAAAAmkwkpAAAAFElEQVR4nGP8//8/AwwwMSAB3BwAlm4DBfIlvvkAAAAASUVORK5CYII=", "base64");
  await page.getByLabel("Supporting documents", { exact: true }).setInputFiles({
    name: "integration.png", mimeType: "image/png", buffer: png,
  });
  await page.getByRole("button", { name: "Upload documents" }).click();
  await expect(page.getByText("integration.png · Uploaded")).toBeVisible();
  await page.getByRole("link", { name: "integration.png", exact: true }).click();
  const documentLink = page.getByRole("link", { name: "Download original" });
  await expect(documentLink).toBeVisible();
  const download = await page.request.get((await documentLink.getAttribute("href"))!);
  expect(download.headers()["content-disposition"]).toContain("attachment");
  expect(await download.body()).toEqual(png);

  await page.getByRole("link", { name: "Platform administration" }).click();
  await page.getByRole("link", { name: "Operations", exact: true }).click();
  await expect(page.getByText("Background worker", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Run diagnostic" }).click();
  await expect(page.getByText("Queued. The result appears in execution history.")).toBeVisible();
  await page.getByRole("link", { name: "Activity history", exact: true }).click();
  await expect(page.getByText("Succeeded", { exact: true }).first()).toBeVisible({ timeout: 20000 });
  await page.getByText("System diagnostic", { exact: true }).first().click();
  await expect(page.getByText("PostgreSQL", { exact: true })).toBeVisible();

  await page.getByRole("link", { name: "Platform administration" }).click();
  await page.getByRole("link", { name: "Operations", exact: true }).click();
  await page.getByLabel("Interval (minutes)").fill("1");
  await page.getByLabel("Enable scheduled diagnostics").check();
  await page.getByRole("button", { name: "Save schedule" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Saved." })).toBeVisible();
  await page.getByRole("link", { name: "Activity history", exact: true }).click();
  await expect(page.getByText(/^Scheduled ·/).first()).toBeVisible({ timeout: 85_000 });
  await expect(page.locator("summary").filter({ hasText: "Scheduled" }).first()).toContainText("Succeeded");

  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole("button", { name: "Open navigation" }).click();
  const navigation = page.getByRole("dialog", { name: "Workspace navigation" });
  await expect(navigation).toBeVisible();
  await expect(navigation.getByRole("link", { name: "Settings" })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(navigation).toBeHidden();
  await expect(page.getByRole("button", { name: "Open navigation" })).toBeFocused();
  await page.getByRole("button", { name: "Open navigation" }).click();
  await page.getByRole("link", { name: "Home", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Home", exact: true })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.getByLabel("Account menu", { exact: true }).click();
  await page.getByRole("button", { name: "Dark" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");

  let release: () => void = () => {};
  const wait = new Promise<void>((resolve) => { release = resolve; });
  await page.route("**/api/v1/profile/setup/home", async (route) => {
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
  await page.unroute("**/api/v1/profile/setup/home");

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
  await page.getByRole("link", { name: "My profile", exact: true }).click();
  await page.getByRole("link", { name: "Open onboarding" }).click();
  await page.locator(".setup-group > summary").filter({hasText:"Languages"}).click();
  await page.getByRole("region", { name: "Languages", exact: true }).getByRole("button", { name: "Add fact" }).click();
  await page.getByLabel("Name", { exact: true }).fill("German");
  await page.getByRole("combobox", { name: "Level", exact: true }).selectOption("A1");
  await page.getByRole("button", { name: "Add verified fact" }).click();
  await expect(page.getByText("German · Verified")).toBeVisible();
  await page.reload();
  await page.locator(".setup-group > summary").filter({hasText:"Languages"}).click();
  await expect(page.getByText("German · Verified")).toBeVisible();
  await page.goto("/settings?tab=assessment");
  await page.getByLabel("Minimum", { exact: true }).fill("75");
  const threshold = page.getByRole("region", { name: "Professional JD Matching · Minimum score", exact: true });
  // Scope the save to the threshold editor rather than the independent policy forms.
  await threshold.getByRole("button", { name: "Save", exact: true }).click();
  await expect(threshold.getByRole("status").filter({ hasText: "Saved." })).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
});

test("imports a vacancy, preserves both sources, and restores a skipped job", async ({ page }) => {
  test.skip(!email || !testPassword, "Configure the disposable test account");
  await page.goto("/login");
  await page.getByLabel("Email address").fill(email!);
  await page.getByLabel("Password", { exact: true }).fill(testPassword!);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.getByRole("link", { name: "Jobs", exact: true }).click();
  await page.getByRole("link", { name: "Import jobs", exact: true }).click();
  await page.getByLabel("Job posting URL").fill("https://www.linkedin.com/jobs/view/101010");
  await page.getByLabel("Job title", { exact: true }).fill("Finance Analyst");
  await page.getByRole("textbox", { name: "Employer", exact: true }).fill("Discovery Example");
  await page.getByLabel("Employer requisition").fill("FIN-67");
  await page.getByLabel("Job description", { exact: true }).fill(
    "Maintain accurate financial reporting and coordinate monthly reconciliation with the company controller.",
  );
  await page.getByRole("button", { name: "Import job", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Finance Analyst", exact: true })).toBeVisible();
  const url = page.url();

  await page.getByRole("link", { name: "Back to discovered jobs" }).click();
  await page.getByRole("link", { name: "Import jobs", exact: true }).click();
  await page.getByLabel("Job posting URL").fill("https://de.indeed.com/viewjob?jk=example");
  await page.getByLabel("Job title", { exact: true }).fill("Finance Analyst");
  await page.getByRole("textbox", { name: "Employer", exact: true }).fill("Discovery Example");
  await page.getByLabel("Employer requisition").fill("FIN-67");
  await page.getByRole("button", { name: "Import job", exact: true }).click();
  await expect(page).toHaveURL(url);
  await page.getByText("Quellen", { exact: true }).click();
  await page.getByText("Aktionen", { exact: true }).click();
  await expect(page.getByRole("link", { name: "Open original listing" })).toHaveCount(2);
  page.once("dialog", dialog => dialog.accept("Saved a manual skip for testing"));
  await page.getByRole("button", { name: "Skip vacancy" }).click();
  await expect(page.getByRole("button", { name: "Restore vacancy" })).toBeVisible();
  await page.getByRole("button", { name: "Restore vacancy" }).click();
  await expect(page.getByRole("button", { name: "Skip vacancy" })).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.getByRole("link", { name: "Back to discovered jobs" }).click();
  await page.getByLabel("Search vacancies").fill("Finance Analyst");
  await page.getByRole("button", { name: "Apply filters" }).click();
  await expect(page.getByText("1 matching vacancies")).toBeVisible();
  await page.getByRole("button", { name: "Advanced filters" }).click();
  await page.getByRole("textbox", { name: "Employer", exact: true }).fill("No matching employer");
  await page.getByRole("button", { name: "Apply filters" }).click();
  await expect(page.getByText("No vacancies match these filters")).toBeVisible();
  await page.getByRole("button", { name: "Reset filters" }).click();
  await expect(page.getByLabel("Search vacancies")).toHaveValue("");
  await expect(page.getByRole("link", { name: "Finance Analyst", exact: true })).toBeVisible();
  const vacancyPage = await (await page.request.get("/api/v1/jobs?limit=1")).json();
  await page.route(/\/api\/v1\/jobs\?/, async route => {
    const offset = new URL(route.request().url()).searchParams.get("offset");
    await route.fulfill({ json: { ...vacancyPage, total: 26, items: offset === "25" ? [] : vacancyPage.items } });
  });
  await page.reload();
  const pagination = page.getByRole("navigation", { name: "Vacancy pagination" });
  await expect(pagination.getByRole("button", { name: "Previous" })).toBeDisabled();
  await pagination.getByRole("button", { name: "Next" }).click();
  await expect(pagination.getByText("Page 2 of 2")).toBeVisible();
  await expect(pagination.getByRole("button", { name: "Next" })).toBeDisabled();
  await pagination.getByRole("button", { name: "Previous" }).click();
  await expect(pagination.getByText("Page 1 of 2")).toBeVisible();
});

test("configures assessment permission and explains a blocked vacancy", async ({ page }) => {
  test.skip(!email || !testPassword, "Configure the disposable test account");
  await page.goto("/login");
  await page.getByLabel("Email address").fill(email!);
  await page.getByLabel("Password", { exact: true }).fill(testPassword!);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.getByRole("link", { name: "Jobs", exact: true }).click();
  await page.getByRole("link", { name: "Assessments", exact: true }).click();
  await page.getByRole("link", { name: "Assessment settings", exact: true }).click();
  await page.getByLabel(/Allow sending job description/).check();
  await page.getByLabel("Maximum vacancies per run").fill("3");
  await page.getByRole("button", { name: "Save assessment settings" }).click();
  await expect(page.getByText("Assessment settings saved.")).toBeVisible();
  await page.getByRole("link", { name: "Jobs", exact: true }).click();
  await page.getByRole("link", { name: "Finance Analyst", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Professional JD match" })).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "Mandatory language eligibility" })).toHaveCount(0);
  await expect(page.locator(".fit-panel").getByText("Verified professional profile required", { exact: true })).toBeVisible();
  await page.getByText("Aktivität und frühere Bewertungen", { exact: true }).click();
  await page.getByRole("button", { name: "Assess vacancy", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Bewertung pausiert", exact: true })).toBeVisible();
  await expect(page.getByText("Decision history")).toBeVisible({timeout:20000});
  await page.getByRole("link", { name: "Assessments", exact: true }).first().click();
  await expect(page.locator("summary").filter({ hasText: "Assessment blocked" }).first()).toBeVisible({ timeout: 15000 });
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
});

test("configures a discovery integration and multiple geographic targets", async ({ page }) => {
  test.skip(!email || !testPassword, "Configure the disposable test account");
  await page.goto("/login");
  await page.getByLabel("Email address").fill(email!);
  await page.getByLabel("Password", { exact: true }).fill(testPassword!);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Home", exact: true })).toBeVisible();
  await page.goto("/administration?tab=discovery");
  const source = page.locator("section.panel").filter({ has: page.getByRole("heading", { name: "Arbeitnow", exact: true }) });
  await source.getByRole("button", { name: "Configure provider" }).click();
  await source.getByLabel("I confirm permission to retrieve and retain data from this provider").check();
  await source.getByLabel("Enable this integration").check();
  await source.getByRole("button", { name: "Save integration", exact: true }).click();
  await expect(source.getByText("Enabled", { exact: true })).toBeVisible();
  await page.goto("/integrations?tab=job-sources");
  await page.getByRole("button", { name: "Add Arbeitnow integration" }).click();
  await page.getByLabel("I confirm permission to retrieve and retain data from this provider").check();
  await page.getByLabel("Enable this integration").check();
  await page.getByRole("button", { name: "Save integration", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Arbeitnow", exact: true })).toBeVisible();
  await page.getByRole("link", { name: "Settings", exact: true }).click();
  await page.getByRole("link", { name: "Locations", exact: true }).click();
  await page.getByLabel("Country code or name").fill("DE");
  await page.getByRole("button", { name: "Add country", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Germany", exact: true })).toBeVisible();
  await page.getByLabel("Country code or name").fill("SG");
  await page.getByRole("button", { name: "Add country", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Singapore", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Save search geography" }).click();
  await expect(page.getByText("Search geography saved.")).toBeVisible();
});

test("shows document preparation and saves writing preferences on mobile", async ({ page }) => {
  test.skip(!email || !testPassword, "Configure the disposable test account");
  await page.goto("/login");
  await page.getByLabel("Email address").fill(email!);
  await page.getByLabel("Password", { exact: true }).fill(testPassword!);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.getByRole("navigation", { name: "Main navigation" }).getByRole("link", { name: "Applications", exact: true }).click();
  await page.getByRole("navigation", { name: "Applications pages" }).getByRole("link", { name: "Documents", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Application packages" })).toBeVisible();
  await page.getByLabel("Cover letter requirement").selectOption("optional");
  await page.getByRole("button", { name: "Prepare qualified batch" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "Select currently qualified vacancies" })).toBeVisible();
  await page.getByText("Writing style preferences", { exact: true }).click();
  await page.getByLabel("Professional context").fill("Keep verified responsibilities concise.");
  await page.getByRole("button", { name: "Save writing preferences" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Writing preferences saved" })).toBeVisible();
  await page.reload();
  await page.getByText("Writing style preferences", { exact: true }).click();
  await expect(page.getByLabel("Professional context")).toHaveValue("Keep verified responsibilities concise.");
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
});

test("reviews package evidence, opens downloads, and updates readiness", async ({ page }) => {
  test.skip(!email || !testPassword, "Configure the disposable test account");
  const documentId = "d87a4fde-925d-43e4-8ad5-806a305cc4dc";
  const jobId = "1bf34680-0a40-4601-8cfe-6cae10dd5a3b";
  const claim = { evidence_id: "fixture-skill:description:0", text: "Reconciled the monthly general ledger." };
  let status = "awaiting_approval";
  await page.route(/\/api\/v1\/application-packages\?/, async route => route.fulfill({ json: [{
    id: jobId, job_id: jobId, status, quality_result: status === "stale" ? "stale" : "passed",
    manifest: { title: "Financial reporting analyst", employer: "Example AG" },
    issues: status === "stale" ? [{ code: "stale", message: "Revalidation required after editing.", severity: "major" }] : [],
    documents: { cv: {
      id: documentId, approval: status === "awaiting_approval" ? "pending" : "approved",
      validation: { status: "passed" },
      artifacts: ["pdf", "docx"].map(format => ({ format, sha256: "fixture-sha256" })),
    } },
  }] }));
  await page.route(new RegExp(`/api/v1/documents/versions/${documentId}\\?compare`), async route => route.fulfill({
    json: { content: { mode: "moderate", claims: [claim] }, master_text: "Original candidate CV",
      rendered_text: "Prepared candidate CV" },
  }));
  await page.route(`**/documents/versions/${documentId}/approve`, async route => {
    status = "ready";
    await route.fulfill({ json: { status } });
  });
  await page.route(`**/documents/versions/${documentId}/edit`, async route => {
    status = "stale";
    expect(route.request().postDataJSON()).toEqual({ claims: [claim] });
    await route.fulfill({ status: 202, json: { status: "queued" } });
  });

  await page.goto("/login");
  await page.getByLabel("Email address").fill(email!);
  await page.getByLabel("Password", { exact: true }).fill(testPassword!);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.getByRole("navigation", { name: "Main navigation" }).getByRole("link", { name: "Applications", exact: true }).click();
  await page.getByRole("navigation", { name: "Applications pages" }).getByRole("link", { name: "Documents", exact: true }).click();
  await expect(page.getByText("awaiting approval", { exact: true })).toBeVisible();
  await expect(page.getByRole("link", { name: "Preview PDF" })).toHaveAttribute("href", /preview=true$/);
  await expect(page.getByRole("link", { name: "Download DOCX" })).toHaveAttribute("href", /format=docx$/);
  await page.getByRole("button", { name: "Verified evidence and edits" }).click();
  await expect(page.getByText(claim.text)).toBeVisible();
  await expect(page.getByText("Prepared candidate CV")).toBeVisible();
  await page.getByText("Compare with master CV text", { exact: true }).click();
  await expect(page.getByText("Original candidate CV")).toBeVisible();
  await page.getByRole("button", { name: "Approve version" }).click();
  await expect(page.getByText("ready", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Render edited version" }).click();
  await expect(page.getByText("Revalidation required after editing.")).toBeVisible();
  documentReviewSession = await page.context().cookies();
});

test("authorizes a manual application and records its confirmation on mobile", async ({ page }) => {
  test.skip(!email || !testPassword, "Configure the disposable test account");
  const identifier = "7277fa73-db96-40d5-bd2a-0ee32b29b17d";
  const destination = "https://boards.greenhouse.io/example/jobs/123";
  let state = "prepared";
  await page.route(/\/api\/v1\/application-executions\?/, async route => route.fulfill({ json: [{
    id: identifier, state, manifest_key: "c".repeat(64), authorization_current: state === "approved",
    manifest: { title: "Reporting analyst", employer: "Example AG", method: "manual",
      destination: { url: destination, provider: "greenhouse", methods: ["manual"] },
      documents: { cv: { artifacts: [{ filename: "Candidate-CV.pdf", download: "/api/v1/example", sha256: "a".repeat(64) }] } },
    },
    receipt: state === "submitted" ? { source: "candidate_attested", reference: "receipt-43" } : null,
  }] }));
  for (const [command, next] of [["approve", "approved"], ["submit", "manual_handoff"], ["resolve", "submitted"]]) {
    await page.route(`**/application-executions/${identifier}/${command}`, async route => {
      if (command === "resolve") expect(route.request().postDataJSON()).toEqual({ submitted: true, reference: "receipt-43" });
      else expect(route.request().postDataJSON()).toEqual({ authorize: true, manifest_key: "c".repeat(64) });
      state = next;
      await route.fulfill({ json: { state } });
    });
  }
  // Reuse the disposable workspace session to respect the production login limit.
  if (documentReviewSession.length) {
    await page.context().addCookies(documentReviewSession);
    await page.goto("/");
  } else {
    await page.goto("/login");
    await page.getByLabel("Email address").fill(email!);
    await page.getByLabel("Password", { exact: true }).fill(testPassword!);
    await page.getByRole("button", { name: "Sign in" }).click();
  }
  await page.getByRole("link", { name: "Applications", exact: true }).click();
  await page.getByText("Review exact documents").click();
  await expect(page.getByRole("link", { name: "Candidate-CV.pdf" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Authorize application" })).toBeDisabled();
  await page.getByLabel("I authorize this destination, method, and document package").check();
  await page.getByRole("button", { name: "Authorize application" }).click();
  await page.getByRole("button", { name: "Start manual handoff" }).click();
  await expect(page.getByRole("link", { name: "Open application website" })).toHaveAttribute("href", destination);
  await page.getByLabel("Confirmation reference").fill("receipt-43");
  await page.getByLabel("I verified that the application was submitted").check();
  await page.getByRole("button", { name: "Record confirmed submission" }).click();
  await expect(page.getByText("Confirmation source candidate attested · receipt-43")).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
});

test("persists agent mode and scheduling controls in the workspace", async ({ page }) => {
  test.skip(!email || !testPassword, "Configure the disposable test account");
  if (documentReviewSession.length) {
    await page.context().addCookies(documentReviewSession);
    await page.goto("/settings#agent");
  } else {
    await page.goto("/login");
    await page.getByLabel("Email address").fill(email!);
    await page.getByLabel("Password", { exact: true }).fill(testPassword!);
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page.getByRole("heading", { name: "Home", exact: true })).toBeVisible();
    await page.getByRole("link", { name: "Agent activity", exact: true }).click();
    await expect(page.getByRole("heading", { name: "JobRovo agent", exact: true })).toBeVisible();
    await page.getByRole("link", { name: "Agent settings", exact: true }).click();
  }
  const agent = page.getByRole("region", { name: "Agent policy", exact: true });
  await agent.getByLabel("Operation mode").selectOption("discovery");
  await agent.getByRole("combobox", { name: "Scheduling time zone" }).fill("Europe/Berlin");
  await page.getByRole("option", { name: /Berlin/ }).click();
  await agent.getByLabel("Discovery interval (minutes)").fill("60");
  const saved = page.waitForResponse(response =>
    response.url().endsWith("/api/v1/agent/settings") && response.request().method() === "PUT");
  await agent.getByRole("button", { name: "Save agent settings" }).click();
  expect((await saved).ok()).toBe(true);
  await page.reload();
  await expect(agent.getByLabel("Operation mode")).toHaveValue("discovery");
  await expect(agent.getByLabel("Discovery interval (minutes)")).toHaveValue("60");
  await page.getByRole("link", { name: "Home", exact: true }).click();
  await expect(page.getByRole("status").filter({ hasText: "Discovery only" })).toBeVisible();
});

test("opens recruitment views and separates fixture analytics", async ({ page }) => {
  test.skip(!email || !testPassword, "Configure the disposable test account");
  if (documentReviewSession.length) {
    await page.context().addCookies(documentReviewSession);
    await page.goto("/");
  } else {
    await page.goto("/login");
    await page.getByLabel("Email address").fill(email!);
    await page.getByLabel("Password", { exact: true }).fill(testPassword!);
    await page.getByRole("button", { name: "Sign in" }).click();
  }
  await page.getByRole("link", { name: "Recruitment", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Recruitment inbox", exact: true })).toBeVisible();
  await page.getByLabel("Unmatched messages only").check();
  await expect(page.getByText("No events in this view.")).toBeVisible();
  await page.getByRole("link", { name: "Interviews", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Interviews", exact: true })).toBeVisible();
  await page.getByRole("link", { name: "Applications", exact: true }).click();
  await page.getByRole("link", { name: "Insights", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Real applications" })).toBeVisible();
  await page.getByRole("link", { name: "Controlled fixtures", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Controlled fixtures" })).toBeVisible();
  await page.getByLabel("Submission cohort").selectOption("90");
  await expect(page.getByRole("heading", { name: "Controlled fixtures" })).toBeVisible();
});

test("opens compatible section links and pauses inactive QA polling", async ({ page }) => {
  test.skip(!email || !testPassword, "Configure the disposable test account");
  if (documentReviewSession.length) {
    await page.context().addCookies(documentReviewSession);
    await page.goto("/");
  } else {
    await page.goto("/login");
    await page.getByLabel("Email address").fill(email!);
    await page.getByLabel("Password", { exact: true }).fill(testPassword!);
    await page.getByRole("button", { name: "Sign in" }).click();
  }
  await expect(page.getByRole("heading", { name: "Home", exact: true })).toBeVisible();

  for (const [hash, label] of [
    ["agent", "Agent policy"], ["general", "General"], ["locations", "Locations"], ["preferences", "Job preferences"],
  ]) {
    await page.goto(`/settings#${hash}`);
    const tabs = page.getByRole("navigation", { name: "Settings sections" });
    await expect(tabs.getByRole("link", { name: label, exact: true })).toHaveAttribute("aria-current", "page");
  }
  await page.goto("/settings?tab=assessment");
  await expect(page.getByRole("heading", { name: "Professional JD Matching · Minimum score" })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("heading", { name: "Professional JD Matching · Minimum score" })).toBeVisible();
  const assessment = page.getByRole("link", { name: "Assessment", exact: true });
  await assessment.focus();
  await page.keyboard.press("ArrowDown");
  const docs = page.getByRole("navigation", { name: "Settings sections" }).getByRole("link", { name: "Documents", exact: true });
  await expect(docs).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/tab=documents$/);

  await page.goto("/integrations?gmail=connected");
  await expect(page.getByRole("link", { name: "Email", exact: true })).toHaveAttribute("aria-current", "page");
  await expect(page.getByText("Gmail mailbox connected.")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Gmail permissions" })).toBeVisible();

  let requests = 0;
  let overviewRequests = 0;
  page.on("request", request => {
    if (new URL(request.url()).pathname === "/api/v1/platform/overview") overviewRequests++;
  });
  await page.route("**/api/v1/admin/qa", async route => {
    requests++;
    await route.fulfill({ json: {
      enabled: true, online: true, origin: "https://qa.example.test", revision: "fixture",
      modules: ["authorization"], prerequisites: ["Run isolated fixtures separately."],
      runs: [{
        id: "fixture-run", mode: "smoke", status: "completed", revision: "fixture",
        created_at: "2026-01-01T10:00:00Z", finished_at: "2026-01-01T10:00:03Z",
        summary: { planned: 1, executed: 1, execution_coverage: 1, executed_pass_rate: 0,
          release_ready: false, gates: { isolation: "FAIL" } },
        results: [{ id: "roles", module: "authorization", title: "Platform access is restricted",
          status: "FAIL", layer: "deployed" }],
      }],
    } });
  });
  await page.goto("/administration#qa");
  await expect(page.getByRole("link", { name: "Debug and QA", exact: true })).toHaveAttribute("aria-current", "page");
  await expect(page.getByRole("heading", { name: "QA Automation" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Download JSON" })).toHaveAttribute("href", "/api/v1/admin/qa/runs/fixture-run/report/json");
  await expect(page.getByText("Release gates incomplete or failed")).toBeVisible();
  await page.getByLabel("Filter results").selectOption("PASS");
  await expect(page.getByText("authorization · Platform access is restricted")).toHaveCount(0);
  await page.getByLabel("Filter results").selectOption("FAIL");
  await expect(page.getByRole("button", { name: "Re-run this check" })).toBeEnabled();
  await expect.poll(() => requests).toBeGreaterThan(0);
  expect(overviewRequests).toBe(0);
  await page.getByRole("navigation", { name: "Administration sections" }).getByRole("link", { name: "Operations" }).click();
  await expect(page.getByRole("heading", { name: "Service health" })).toBeVisible();
  const atSwitch = requests;
  await page.waitForTimeout(3000); // QA normally polls every 2500 ms.
  expect(requests).toBe(atSwitch);
  await page.goBack();
  await expect(page.getByRole("heading", { name: "QA Automation" })).toBeVisible();
  await expect.poll(() => requests).toBeGreaterThan(atSwitch);
});

test("keeps candidate routes, decisions and appearance separate from platform access", async ({ page, browser, baseURL }) => {
  test.skip(!email || !testPassword, "Configure the disposable test account");
  test.setTimeout(180_000);
  const capture = async (name: string) => {
    if (!process.env.UX_SCREENSHOTS) return;
    await page.waitForLoadState("networkidle");
    await page.evaluate(() => document.fonts.ready);
    if (!name.startsWith("drawer")) await page.evaluate(() => window.scrollTo(0,0));
    // Include the complete form in long captures and the live sticky bar in viewport shots.
    const viewport = name.startsWith("drawer") || name.endsWith("-viewport");
    await page.screenshot({ path: `${process.env.UX_SCREENSHOTS}/${name}.png`, fullPage: !viewport, style: viewport ? undefined : ".setup-footer { position: static !important }" });
  };
  const fit = async (width: number) => {
    await page.setViewportSize({ width, height: 900 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
  };
  await page.goto("/login");
  await capture("login");
  if (documentReviewSession.length) {
    await page.context().addCookies(documentReviewSession);
    await page.goto("/");
  } else {
    await page.getByLabel("Email address").fill(email!);
    await page.getByLabel("Password", { exact: true }).fill(testPassword!);
    await page.getByRole("button", { name: "Sign in" }).click();
  }
  await page.getByRole("link", { name: "Platform administration" }).click();
  await expect(page.getByRole("navigation", { name: "Main navigation" })).toHaveCount(0);
  await expect(page.getByRole("navigation", { name: "Administration sections" })).toBeVisible();
  for (const width of [1440, 1024, 768, 360, 1280]) await fit(width);
  await capture("administration");
  await page.getByRole("link", { name: "Candidate workspace" }).click();
  await expect(page.getByRole("heading", { name: "Home", exact: true })).toBeVisible();

  const actor = await (await page.request.get("/api/v1/auth/me")).json();
  const address = `ux-${crypto.randomUUID()}@example.net`;
  const created = await page.request.post("/api/v1/platform/users", {
    headers: { origin: baseURL!, "x-csrf-token": actor.csrf },
    data: { display_name: "Mia König", email: address },
  });
  expect(created.status()).toBe(201);
  const temporary = (await created.json()).temporary_password;
  await page.context().clearCookies();
  await page.goto("/login");
  await page.getByLabel("Email address").fill(address);
  await page.getByLabel("Password", { exact: true }).fill(temporary);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.getByLabel("Current password").fill(temporary);
  await page.getByLabel("New password").fill(crypto.randomUUID());
  await page.getByRole("button", { name: "Change password" }).click();

  const heading = (name: string) => page.getByRole("heading", { name, exact: true, level: 1 });
  const button = (name: string) => page.getByRole("button", { name, exact: true });
  await expect(heading("Your profile")).toBeVisible();
  const started = Date.now();
  await capture("01-entry");
  await capture("01-entry-viewport");
  await button("Continue").click();
  await expect(page.getByText(/Verify personal details/)).toBeVisible();
  await button("Save and exit").click();
  await expect(page.getByRole("link",{name:"Continue setup"})).toBeVisible();
  await expect(page.getByRole("heading",{name:"Search progress"})).toHaveCount(0);
  await capture("dashboard-incomplete");
  await page.getByRole("link", { name: "Continue setup" }).click();
  await page.getByLabel("Drop your CV").setInputFiles("tests/fixtures/analyst.pdf");
  await capture("02-upload");
  await button("Upload master CV").click();
  await expect(page.getByText(/Active · Text extracted/)).toBeVisible({timeout:30000});
  await expect(button("Parse with AI")).toBeDisabled();
  let processing = true;
  await page.route("**/api/v1/profile/cv/*/parse", async route => {
    expect(route.request().postDataJSON().consent).toBe(true);
    await route.fulfill({ json: { id:"controlled-parse", status:"queued" } });
  });
  await page.route("**/api/v1/executions/controlled-parse", route => route.fulfill({
    json: { id:"controlled-parse", status:processing ? "running" : "succeeded" },
  }));
  await page.getByLabel(/I agree to send extracted/).check();
  await button("Parse with AI").click();
  await expect(page.getByText(/Processing your CV/)).toBeVisible();
  await capture("03-processing");
  processing = false;
  await expect(button("Parse with AI")).toBeEnabled();
  for (const [section, label, value] of [["Personal Details","Full name","Mia König"],["Skills","Name","Financial reporting"],["Languages","Name","English"]]) {
    const group = page.locator(".setup-group > summary").filter({hasText:section}).locator("..");
    await group.locator(":scope > summary").click();
    await group.getByText("Add fact", {exact:true}).click();
    await group.getByLabel(label,{exact:true}).fill(value);
    if(section==="Languages") await group.getByRole("combobox",{name:"Level",exact:true}).selectOption("C1");
    await button("Add verified fact").click();
    await expect(group.getByText(value+" · Verified")).toBeVisible();
  }
  await expect(page.getByText(/3 verified · 0 pending/)).toBeVisible();
  await capture("04-facts");
  await button("Continue").click();
  await expect(heading("Career goals")).toBeVisible();
  const instructions = "Finance analyst in Germany, preferably hybrid. Flexible on seniority.";
  await page.getByLabel("Describe your ideal role").fill(instructions);
  await capture("05-goals");
  await fit(360);
  await capture("05-goals-mobile-viewport");
  await fit(1280);
  let fail = true;
  await page.route("**/api/v1/preferences/interpret", async route => {
    expect(route.request().postDataJSON()).toEqual({consent:true,draft:instructions});
    await route.fulfill(fail ? {status:503,json:{detail:"Try later"}} : {json:{id:"controlled-goals"}});
  });
  await page.route("**/api/v1/executions/controlled-goals", route => route.fulfill({json:{
    status:"succeeded", result:{ proposal:{roles:["Finance analyst"],arrangements:["hybrid"]}, ambiguities:["Which seniority levels?"] },
  }}));
  await button("Send to AI for suggestions").click();
  await expect(page.getByText(/continue manually/)).toBeVisible();
  fail = false;
  await button("Send to AI for suggestions").click();
  await expect(page.getByText(/Please clarify/)).toBeVisible();
  await expect(page.getByLabel("Target roles")).toHaveValue("");
  await button("Copy preferences for review").click();
  await page.getByLabel("Country code or name").fill("Germany");
  await button("Add country").click();
  await expect(page.getByLabel("Nationwide search")).toBeChecked();
  await page.getByLabel("Minimum match").fill("81");
  await capture("06-strategy");
  await page.route("**/api/v1/profile/setup", route=>route.fulfill({status:401,json:{}}),{times:1});
  await button("Continue").click();
  await expect(page.getByText(/Your session expired/)).toBeVisible();
  await page.route("**/api/v1/profile/setup", route=>route.fulfill({status:503,json:{detail:"Temporary outage"}}),{times:1});
  await button("Continue").click();
  await expect(page.getByText("Save failed",{exact:true})).toBeVisible();
  await expect(page.getByLabel("Target roles")).toHaveValue("Finance analyst");
  await button("Continue").click();
  await expect(heading("Automation")).toBeVisible();
  await page.reload();
  await expect(heading("Automation")).toBeVisible();
  await capture("07-automation");
  await expect(page.getByLabel(/Prepare applications for me/)).toBeChecked();
  await page.getByLabel("Account menu").click();
  await button("Dark").click();
  for (const width of [1440,1024,768,390,360,1280]) {
    await fit(width);
    if(width===360 || width===1280) await capture("07-dark-"+width);
  }
  await page.getByLabel("Account menu").click();
  await button("Light").click();
  await button("Continue").click();
  await expect(heading("Review and activate")).toBeVisible();
  await expect(page.getByText(/Match threshold · 81%/)).toBeVisible();
  await capture("08-review");
  await fit(390);
  await capture("09-blockers");
  await button("Complete setup").click();
  await expect(page.getByText("Setup complete. Your agent is not active.")).toBeVisible();
  await expect(button("Activate JobRovo")).toHaveCount(0);
  console.log("Automated setup including captures and recovery (ms)",Date.now()-started);
  await fit(1280);
  await capture("10-complete");
  await page.getByRole("link",{name:"Return home"}).click();
  await expect(heading("Home")).toBeVisible();
  await page.reload();
  await expect(heading("Home")).toBeVisible();
  await expect(page.getByRole("link",{name:"Continue setup"})).toHaveCount(0);

  await dashboardJourney(page,capture,fit);
  const main = page.getByRole("navigation", { name: "Main navigation" });
  const manage = page.getByRole("navigation", { name: "Manage", exact: true });
  await expect(main.getByRole("link")).toHaveCount(5);
  await expect(manage.getByRole("link")).toHaveCount(2);
  await expect(page.getByRole("link", { name: "Platform administration" })).toHaveCount(0);
  await expect(button("Collapse sidebar")).toHaveAttribute("title", "Collapse sidebar");
  await button("Collapse sidebar").press("Enter");
  await expect(button("Expand sidebar")).toHaveAttribute("title", "Expand sidebar");
  await expect(main.getByRole("link", { name: "Home" })).toBeVisible();
  await capture("collapsed-light");
  await page.getByRole("button", { name: "Expand sidebar" }).click();
  for (const name of ["Home", "Decisions", "Jobs", "Applications", "Recruitment", "My profile", "Settings"]) {
    const link = page.locator("aside").getByRole("link", { name, exact: true });
    await link.click();
    await expect(link).toHaveAttribute("aria-current", "page");
    await expect(page.locator("main h1")).toHaveText(name === "Recruitment" ? "Recruitment inbox" : name);
    await page.waitForLoadState("networkidle");
    for (const width of [1440, 1024, 768, 390, 360, 1280]) {
      await fit(width);
      if (width === 360 && ["Home", "Jobs", "Settings"].includes(name)) await capture(name + "-mobile");
    }
    await capture(name);
  }
  await page.getByRole("link", { name: "Connections", exact: true }).click();
  await expect(page).toHaveURL(/\/integrations$/);
  await page.getByRole("link", { name: "Advanced", exact: true }).click();
  await page.getByRole("link", { name: "Live Browser", exact: true }).click();
  await expect(page).toHaveURL(/\/browser$/);
  await expect(manage.getByRole("link", { name: "Settings" })).toHaveAttribute("aria-current", "page");
  await page.goto("/administration?tab=debug");
  await expect(page.getByRole("heading", { name: "Access restricted" })).toBeVisible();
  for (const path of ["/admin/qa", "/admin/system", "/platform/users"]) {
    expect((await page.request.get("/api/v1" + path)).status()).toBe(403);
  }
  await page.goto("/");
  await page.getByLabel("Account menu").click();
  await page.keyboard.press("Escape");
  await expect(page.getByLabel("Account menu")).toBeFocused();
  await page.getByLabel("Account menu").click();
  await page.getByRole("button", { name: "Dark" }).click();
  await capture("Home-dark");
  await button("Collapse sidebar").click();
  await capture("collapsed-dark");
  await button("Expand sidebar").click();
  await fit(390);
  await page.getByRole("button", { name: "Open navigation" }).click();
  await capture("drawer-dark");
  await page.getByRole("dialog").getByRole("link", { name: "Decisions", exact: true }).click();
  await expect(page).toHaveURL(/\/actions$/);
  await page.getByLabel("Account menu").click();
  await page.getByRole("button", { name: "Light" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");

  await page.route("**/api/v1/agent", route => route.fulfill({
    status: 503, json: { error: { message: "Agent unavailable", correlation_id: "synthetic-reference" } },
  }));
  await page.goto("/agent");
  await expect(page.getByRole("alert").filter({ hasText: "Reference synthetic-reference" })).toBeVisible();
  await page.getByRole("button", { name: "Open navigation" }).click();
  await expect(page.getByRole("dialog").getByRole("link", { name: "Agent · Status unavailable" })).toBeVisible();
  await page.keyboard.press("Escape");
  await page.unroute("**/api/v1/agent");
  await page.route("**/api/v1/agent/action-required", route => route.fulfill({ status: 401, json: {} }));
  await page.goto("/actions");
  await expect(page.getByRole("link", { name: "Sign in again" })).toHaveAttribute("href", "/login");

  const previous = await browser.newContext({ storageState: await page.context().storageState() });
  await page.getByLabel("Account menu").click();
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/login$/);
  expect((await previous.request.get(baseURL + "/api/v1/auth/me")).status()).toBe(401);
  await previous.close();
});
