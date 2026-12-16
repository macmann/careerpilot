import { expect, type Page } from "@playwright/test";

export async function dashboardJourney(
  page: Page,
  capture: (s: string) => Promise<void>,
  fit: (n: number) => Promise<void>,
) {
  const button = (name: string) => page.getByRole("button", { name, exact: true });
  const setup = async () => (await page.request.get("/api/v1/profile/setup")).json();
  const original = await setup();
  await expect(page.getByText("Setup complete · agent inactive")).toBeVisible();
  await expect(page.getByText(/Contact your administrator/).first()).toBeVisible();
  await expect(button("Activate JobRovo")).toHaveCount(0);
  await capture("dashboard-blocked");
  const agent = await (await page.request.get("/api/v1/agent")).json();
  const now = Date.now();
  const stamp = (minutes: number) => new Date(now + minutes * 60000).toISOString();
  const state = { ...agent, issues: [], state: "stopped", running: null, next_discovery_at: stamp(115) };
  const controls: string[] = [];
  await page.route("**/api/v1/status", (route) =>
    route.fulfill({ json: { worker: true, backend: true, scheduler: true } }),
  );
  await page.route("**/api/v1/agent", (route) => route.fulfill({ json: state }));
  await page.route("**/api/v1/agent/control/*", (route) => {
    const action = route.request().url().split("/").at(-1)!;
    controls.push(action);
    state.state = action === "pause" ? "paused" : action === "emergency-stop" ? "stopped" : "active";
    return route.fulfill({ json: state });
  });
  let pending = false;
  const title = "Senior Analyst für Finanzberichterstattung und Unternehmensplanung";
  await page.route("**/api/v1/agent/action-required", (route) =>
    route.fulfill({
      json: pending
        ? [
            {
              id: "synthetic",
              title,
              employer: "Beispiel AG",
              state: "prepared",
              reason: "Review and authorize the application",
              href: "/applications",
            },
          ]
        : [],
    }),
  );
  await page.route("**/api/v1/agent/outcomes?*", (route) =>
    route.fulfill({
      json: {
        timezone: "Europe/Berlin",
        end: stamp(0),
        counts: { discovered: 42, qualified: 9, prepared: 5, submitted: 3, interviews: 1 },
        activity: [
          ["qualified", "Financial Analyst", "Spree Finance"],
          ["prepared", "Reporting Specialist", "Beispiel AG"],
          ["interviews", "Finance Business Partner", "Nordwind GmbH"],
          ["submitted", "Finance Analyst", "Isar Studio"],
        ].map(([kind, title, employer], i) => ({ job: String(i), kind, title, employer, at: stamp(-12 - i * 58) })),
      },
    }),
  );
  await page.reload();
  await expect(button("Activate JobRovo")).toBeEnabled();
  expect(controls).toEqual([]);
  await expect(page.getByText(/all caught up/)).toBeVisible();
  await capture("dashboard-ready-empty");
  await button("Activate JobRovo").click();
  await expect(page.getByText("Waiting for the next scheduled search")).toBeVisible();
  await expect(page.getByText("Received an interview invitation")).toBeVisible();
  await capture("dashboard-waiting");
  await button("Pause future work").click();
  await expect(button("Resume JobRovo")).toBeEnabled();
  await capture("dashboard-paused");
  await button("Resume JobRovo").click();
  page.once("dialog", (dialog) => dialog.dismiss());
  await button("Emergency stop").click();
  expect(controls).toEqual(["activate", "pause", "resume"]);
  pending = true;
  state.running = { run_type: "job-assessment", started_at: stamp(-1) };
  await page.reload();
  await expect(page.getByText("Reviewing job suitability")).toBeVisible();
  await expect(page.getByRole("link", { name: "Review " + title })).toHaveAttribute("href", "/applications");
  await capture("dashboard-active-decisions");
  for (const width of [1440, 1280, 1024, 768, 390, 360, 1280]) {
    await fit(width);
    if (width === 360) await capture("dashboard-mobile");
  }
  await page.getByLabel("Account menu").click();
  await button("Dark").click();
  await capture("dashboard-dark");
  await page.getByLabel("Account menu").click();
  await button("Light").click();
  page.once("dialog", (dialog) => dialog.accept());
  await button("Emergency stop").click();
  await expect(button("Activate JobRovo")).toBeVisible();
  expect(controls.at(-1)).toBe("emergency-stop");
  await page.route(
    "**/api/v1/agent/action-required",
    (route) => route.fulfill({ status: 503, json: { error: { message: "Decisions unavailable" } } }),
    { times: 1 },
  );
  await page.route(
    "**/api/v1/agent/outcomes?*",
    (route) => route.fulfill({ status: 503, json: { error: { message: "Progress unavailable" } } }),
    { times: 1 },
  );
  await page.route(
    "**/api/v1/status",
    (route) => route.fulfill({ json: { backend: true, worker: false, scheduler: false } }),
    { times: 1 },
  );
  await page.reload();
  await expect(page.getByText("Decisions unavailable")).toBeVisible();
  await expect(page.getByText("Progress unavailable")).toBeVisible();
  await expect(page.getByText(/Background processing is unavailable/)).toBeVisible();
  await expect(page.getByText(/all caught up/)).toHaveCount(0);
  await capture("dashboard-unavailable");
  for (const path of [
    "agent/action-required",
    "agent/control/*",
    "agent",
    "agent/outcomes?*",
    "status",
    "preferences/interpret",
  ]) {
    await page.unroute("**/api/v1/" + path);
  }
  await page.getByRole("link", { name: "Edit search strategy" }).click();
  const input = page.getByLabel("Describe your ideal role");
  await input.fill("Include business analyst roles and raise the minimum match to 84%. Prefer central Hamburg.");
  await capture("strategy-adjustment");
  const interpret = "**/api/v1/preferences/interpret";
  await page.route(interpret, (route) => route.fulfill({ json: { id: "controlled-adjustment" } }));
  await page.route("**/api/v1/executions/controlled-adjustment", (route) =>
    route.fulfill({
      json: {
        status: "succeeded",
        result: {
          proposal: {
            roles: ["Finance analyst", "Business analyst"],
            rules: [{ field: "location", policy: "mandatory", value: "Hamburg" }],
          },
          professional_threshold: 84,
          ambiguities: ["Confirm the city and radius manually."],
        },
      },
    }),
  );
  await button("Send to AI for suggestions").click();
  await expect(page.getByText(/Confirm the city/)).toBeVisible();
  await capture("strategy-proposal");
  await button("Dismiss suggestions").click();
  await expect(page.getByText("Suggested strategy")).toHaveCount(0);
  await button("Send to AI for suggestions").click();
  await button("Use threshold").click();
  await expect(page.getByRole("spinbutton", { name: "Minimum match (%)" })).toHaveValue("84");
  expect((await setup()).minimum).toBe(original.minimum);
  await button("Save search strategy").click();
  await expect(page.getByText("Preferences saved.")).toBeVisible();
  const saved = await setup();
  expect(saved.minimum).toBe(84);
  for (const key of ["policy", "locations", "jobs", "instructions", "confirmed", "step"])
    expect(saved[key]).toEqual(original[key]);
  await page.goto("/settings?tab=schedule");
  await expect(page.getByLabel(/Prepare applications for me/)).toBeChecked();
  await capture("settings-automation");
  await page.goto("/settings?tab=agent-policy");
  await expect(page.getByLabel("Operation mode")).toBeVisible();
  await capture("settings-advanced");
  await page.goto("/");
  await expect(page.getByText(/84% · Mandatory/)).toBeVisible();
}
