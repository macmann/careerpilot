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
  const captureMatrix = async (label: string) => {
    for (const mode of ["Light","Dark"]) {
      await theme(mode);
      for (const width of [1440,1280,390]) {
        await page.setViewportSize({width,height:width===390?844:920});
        await capture("ux08-"+label+"-"+mode+"-"+width);
      }
    }
    await page.setViewportSize({width:1366,height:900});
  };
  await page.goto("/setup");
  await expect(page.getByLabel("Drop your CV")).toBeVisible({ timeout: 20000 });
  await captureMatrix("initial");
  await page.getByLabel(/I agree to send extracted/).check();
  await page.getByLabel("Drop your CV").setInputFiles("tests/fixtures/analyst.pdf");
  await capture("02-upload");
  await button("Upload master CV").click();
  if (process.env.UX08_CONTROLLED_TIMEOUT) {
    await expect(page.getByRole("status").filter({hasText:"You can leave and return later."})).toBeVisible({timeout:20000});
    await capture("ux08-processing");
    await expect(page.getByText("Support reference")).toBeVisible({timeout:45000});
    await captureMatrix("failure");
    await page.reload();
    await expect(button("Retry CV analysis")).toBeVisible({timeout:20000});
    await page.getByLabel(/I agree to send extracted/).check();
    await button("Retry CV analysis").click();
  }
  await expect(button("Confirm personal details")).toBeVisible({
    timeout: 30000,
  });
  await page.reload();
  await expect(button("Confirm languages")).toBeVisible({ timeout: 15000 });
  await captureMatrix("review");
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
  await captureMatrix("confirmed");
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
          /Understanding the role|Checking language requirements|Comparing your experience/,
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
        page.getByText("A mandatory language requirement is not met."),
      ).toBeVisible();
    await capture("07-" + index + "-dark");
    await theme("Light");
    await page.setViewportSize({ width: 390, height: 844 });
    await capture("08-" + index + "-light-mobile");
    await page.setViewportSize({ width: 1366, height: 900 });
    await theme("Dark");
  }
});

test("UX-07 · synthetic vacancy visual contracts", async ({
  page,
  baseURL,
}) => {
  const email = process.env.UAT_TEST_EMAIL,
    password = process.env.PRIVATE_TEST_PASSWORD,
    folder = process.env.UX_SCREENSHOTS;
  test.skip(
    !email ||
      !password ||
      !baseURL?.startsWith("https://localhost:") ||
      !folder,
    "Local synthetic workspace only",
  );
  test.setTimeout(360000);
  expect(
    (
      await page.request.post("/api/v1/auth/login", {
        headers: { origin: baseURL! },
        data: { email, password },
      })
    ).ok(),
  ).toBeTruthy();
  const id = "30000000-0000-4000-8000-000000000007";
  const stamp = "2026-03-16T08:00:00Z";
  const original =
    "About the role\nHelp industrial teams turn earth observation data into practical decisions. You will work with our Bremen team to launch services across Europe.\n\nResponsibilities\n• Own the product roadmap and measure customer outcomes.\n• Lead discovery with customers and engineering.\n• Deliver AI solutions with multidisciplinary teams.\n\nRequirements\n1. Five years in product management\n2. German C1 and professional English\n\nBenefits\nFlexible hours and a learning budget.";
  const coverage = {
    counts: {
      employment: 3,
      skills: 12,
      projects: 2,
      achievements: 4,
      education: 1,
    },
    excluded: 0,
    profile_version: 7,
    cv_version: 2,
    updated: stamp,
  };
  let state = "";
  await page.route("**/api/v1/jobs/" + id + "**", async (route) => {
    const before = ["waiting", "retrieving", "missing", "editing"].includes(
      state,
    );
    const low = state === "low",
      provisional = state === "provisional",
      failed = state === "failure",
      language = state === "language";
    const outcome = low
      ? "skipped_low_match"
      : language
        ? "skipped_language"
        : provisional
          ? "requires_review"
          : "qualified";
    const score = low ? 38 : provisional ? 50 : 92;
    const active = state === "progress",
      current = !before && !active && state !== "ready";
    const job = {
      id,
      created_at: stamp,
      last_seen_at: stamp,
      state: before ? "details_pending" : "pending_assessment",
      availability: "active",
      automatic_retrieval: state === "waiting",
      candidate_status: before
        ? state === "retrieving"
          ? "finding_job_details"
          : state === "waiting"
            ? "ready_for_retrieval"
            : "job_description_needed"
        : active
          ? "assessing"
          : failed
            ? "assessment_failed"
            : !current
              ? "ready_for_assessment"
              : low || language
                ? "not_qualified"
                : provisional
                  ? "needs_confirmation"
                  : "qualified",
      details: {
        title: "Product Manager – Satellite Monitoring Systems",
        employer: "Orbit Systems",
        location: "Bremen",
        work_arrangement: "Hybrid",
        employment_type: "Full-time",
        posted: "2026-03-15",
        country: "Germany",
      },
      sources: [
        {
          id,
          source: "linkedin",
          details: { source_url: "https://example.invalid/job" },
          created_at: stamp,
          last_seen_at: stamp,
        },
      ],
      history: [],
      versions: [],
      decision: {},
      enrichment: before
        ? {
            state:
              state === "waiting"
                ? "retrieval_available"
                : state === "retrieving"
                  ? "retrieving"
                  : "input_required",
            reason:
              state === "retrieving"
                ? "Checking the authorized employer feed."
                : "The listing could not be verified. Add the full description to continue.",
          }
        : {},
      description: before
        ? null
        : { id, original, metadata: { method: "feed", complete: true } },
    };
    const result = failed
      ? { error: "The provider returned an incomplete response. Try again." }
      : {
          outcome,
          score,
          threshold: 75,
          method: "ux07.1",
          provisional,
          coverage: provisional
            ? { ...coverage, excluded: 11, incomplete: true }
            : coverage,
          professional_gate: low ? "fail" : provisional ? "review" : "pass",
          language: {
            status: language ? "fail" : "pass",
            requirements: [
              {
                id: "L1",
                language: "German",
                level: "C1",
                description: "German C1",
                necessity: "mandatory",
                result: language ? "fail" : "pass",
              },
            ],
          },
          additional: {
            status: "pass",
            requirements: [
              {
                id: "G1",
                description: "Work authorization",
                necessity: "mandatory",
                result: "pass",
              },
            ],
          },
          categories: {
            experience: {
              score,
              explanation:
                "Product ownership and launch experience across three roles.",
            },
          },
          configured_weights: { experience: 30 },
          effective_weights: { experience: 100 },
          matches: [
            "Product roadmaps",
            "Customer discovery",
            "AI solution delivery",
            "Satellite monitoring",
          ].map((description, i) => ({
            requirement: { id: String(i), description, necessity: "mandatory" },
            status:
              i === 3 || (provisional && i > 0)
                ? "insufficient"
                : low
                  ? "partial"
                  : "matched",
            candidate_ids: [],
            explanation: description,
          })),
        };
    const detail = {
      current,
      coverage,
      verified_languages: [{ name: "German", level: language ? "A1" : "C1" }],
      artifacts: {},
      run: active
        ? { id, status: "running", stage: "professional-assessment" }
        : null,
      decision: current ? { id, result, created_at: stamp, outcome } : null,
    };
    await route.fulfill({
      json: route.request().url().endsWith("/assessment-history")
        ? []
        : route.request().url().endsWith("/assessment")
          ? detail
          : job,
    });
  });
  for (const key of [
    "waiting",
    "retrieving",
    "missing",
    "editing",
    "ready",
    "progress",
    "eligible",
    "language",
    "low",
    "provisional",
    "failure",
    "advanced",
    "description",
  ]) {
    state = key;
    await page.goto("/jobs/" + id);
    await expect(page.locator(".vacancy-title")).toBeVisible({
      timeout: 20000,
    });
    if (key === "editing")
      await page.getByRole("button", { name: "Add job description" }).click();
    if (!["waiting", "retrieving", "missing", "editing"].includes(key))
      await expect(page.locator(".fit-panel h2")).toBeVisible();
    if (key === "advanced")
      await page.getByText("Assessment details", { exact: true }).click();
    for (const theme of ["Light", "Dark"]) {
      await page.getByLabel("Account menu", { exact: true }).click();
      await page.getByRole("button", { name: theme, exact: true }).click();
      await page.keyboard.press("Escape");
      for (const width of [1440, 1280, 390]) {
        await page.setViewportSize({
          width,
          height: width === 390 ? 844 : 920,
        });
        await page.evaluate(() => document.fonts.ready);
        if (key === "description")
          await page
            .locator(".vacancy-copy")
            .evaluate((node) => node.scrollIntoView());
        else await page.evaluate(() => window.scrollTo(0, 0));
        expect(
          await page.evaluate(() => document.documentElement.scrollWidth),
          key,
        ).toBeLessThanOrEqual(width);
        await page.screenshot({
          path: folder + "/ux07-" + key + "-" + theme + "-" + width + ".png",
          fullPage: key !== "description",
          animations: "disabled",
        });
      }
    }
  }
});

test("UX-07.01 • controlled recovery and progress visuals", async ({
  page,
  baseURL,
}) => {
  const email = process.env.UAT_TEST_EMAIL,
    password = process.env.PRIVATE_TEST_PASSWORD,
    folder = process.env.UX_SCREENSHOTS;
  test.skip(
    !email ||
      !password ||
      !baseURL?.startsWith("https://localhost:") ||
      !folder,
    "Controlled local screenshots only",
  );
  test.setTimeout(180000);
  const auth = await page.request.post("/api/v1/auth/login", {
    headers: { origin: baseURL! },
    data: { email, password },
  });
  expect(auth.ok()).toBeTruthy();
  const id = "30000000-0000-4000-8000-000000000701";
  const stamp = "2026-03-16T08:00:00Z";
  const states = {
    discovery: "Searching approved employer sites.",
    reading: "Reading and verifying the employer posting.",
    ambiguous:
      "Several postings may match. Compare the employer listings before adding the description.",
    budget: "Search or AI budget reached. Check your limits or retry later.",
    unsupported:
      "This source requires authorization. Open the original listing or add the description.",
  };
  let state = "";
  await page.route("**/api/v1/jobs/" + id, async (route) => {
    const working = ["discovery", "reading"].includes(state);
    await route.fulfill({
      json: {
        id,
        created_at: stamp,
        last_seen_at: stamp,
        state: "details_pending",
        candidate_status: working
          ? "finding_job_details"
          : "job_description_needed",
        availability: "active",
        automatic_retrieval: true,
        details: {
          title: "AI Product Manager – Kundenprojekte",
          employer: "Lucid Labs",
          location: "Berlin",
          source: "linkedin",
          source_url: "https://example.invalid/job",
        },
        sources: [],
        history: [],
        versions: [],
        decision: {},
        description: null,
        enrichment: {
          state: working ? "retrieving" : "input_required",
          reason: states[state as keyof typeof states],
          search: true,
          shared: state === "budget" ? "budget" : null,
          links:
            state === "ambiguous"
              ? [
                  "https://careers.example.org/jobs/451",
                  "https://careers.example.org/jobs/453",
                ]
              : [],
        },
      },
    });
  });
  for (const key of [...Object.keys(states), "decisions"]) {
    state = key;
    if (key === "decisions") {
      const headers = {
        origin: baseURL!,
        "x-csrf-token": (await auth.json()).csrf,
      };
      const imported = await page.request.post("/api/v1/jobs/import-url", {
        headers,
        data: {
          title: "AI Product Manager – Kundenprojekte",
          employer: "Lucid Labs",
          location: "Berlin",
          source_url: "https://linkedin.com/jobs/view/91701",
        },
      });
      expect(imported.ok()).toBeTruthy();
      await page.goto("/actions");
      await expect(page.getByText(/Kundenprojekte/).first()).toBeVisible({
        timeout: 18000,
      });
      const second = await page.request.post("/api/v1/jobs/import-url", {
        headers,
        data: {
          title: "Enterprise Product Manager",
          employer: "Synthetic Analytics",
          location: "Hamburg",
          source_url: "https://linkedin.com/jobs/view/91702",
        },
      });
      expect(second.ok()).toBeTruthy();
      await page.reload();
      const group = page.locator("summary").filter({hasText:"Vacancies missing descriptions"});
      await expect(group).toBeVisible({timeout:18000});
      await group.click();
      await expect(page.getByRole("link",{name:/Enterprise Product Manager/})).toBeVisible();
      await page.getByRole("checkbox",{name:"Retry Enterprise Product Manager"}).check();
      await expect(page.getByRole("button",{name:"Retry selected (1)"})).toBeEnabled();
    } else {
      await page.goto("/jobs/" + id);
      await expect(page.locator(".vacancy-title")).toBeVisible({
        timeout: 15000,
      });
      if (key === "ambiguous")
        await page.getByText("Compare possible matches").click();
    }
    for (const theme of ["Light", "Dark"]) {
      await page.getByLabel("Account menu", { exact: true }).click();
      await page.getByRole("button", { name: theme, exact: true }).click();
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
          path: folder + "/ux701-" + key + "-" + theme + "-" + width + ".png",
          fullPage: true,
          animations: "disabled",
        });
      }
    }
  }
});
