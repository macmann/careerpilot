import { expect, test } from "@playwright/test";

// Dedicated local HTTPS database only. Values are [disposable email, application ID].
for (const scenario of ["english","salary","login","certificate","evidence","manual"]) {
  test("controlled preparation · " + scenario, async ({ page, baseURL }) => {
    const password = process.env.PRIVATE_TEST_PASSWORD;
    test.skip(!process.env.FORM_CASES || !password || !baseURL?.startsWith("https://localhost:"), "Requires seeded local HTTPS application cases");
    const cases = JSON.parse(process.env.FORM_CASES!);
    test.skip(!cases[scenario], "The disposable case was not seeded");
    const [email, id] = cases[scenario];
    const login = await page.request.post("/api/v1/auth/login", {
      headers: { origin: baseURL! }, data: { email, password },
    });
    expect(login.ok()).toBeTruthy();
    const button = (name: string) => page.getByRole("button", { name, exact: true });
    const capture = async (name: string) => {
      await page.evaluate(() => window.scrollTo({top: 0, behavior: "instant"}));
      await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize()!.width);
      if (process.env.UX_SCREENSHOTS) await page.screenshot({path: process.env.UX_SCREENSHOTS + "/" + name + ".png", fullPage:true});
    };
    const path = "/applications?application=" + id;
    await page.goto(path);
    if (scenario === "manual") {
      await expect(button("Authorize application")).toBeVisible();
      await expect(button("Inspect form")).toHaveCount(0);
      await capture("manual");
      return;
    }
    await expect(button("Inspect form")).toBeVisible();
    await expect(button("Authorize application")).toHaveCount(0);
    if (scenario === "english") {
      await capture("start");
      await page.route("**/application-executions/*/form", async route => {
        if (route.request().method() === "POST") {
          await expect(page.getByText("Opening and reading the form…")).toBeVisible();
          await capture("starting");
        }
        await route.continue();
      }, { times: 1 });
    }
    await button("Inspect form").click();
    await expect(button("Close browser")).toBeVisible({timeout:30000});
    try {
      if (scenario === "english") {
        await expect(page.getByText("Review the questions")).toBeVisible();
        await capture("questions");
        await button("Complete this step").click();
        await expect(page.getByText("Ready for review")).toBeVisible();
        await capture("review");
        await page.getByText("Observe in Live Browser").click();
        await button("Observe").click();
        await expect(page.getByText("Watching Chromium")).toBeVisible({timeout:30000});
        await expect.poll(() => page.locator(".remote-browser canvas").evaluate((el: HTMLCanvasElement) =>
          el.getContext("2d")?.getImageData(0,0,el.width,el.height).data.some(x=>x>200))).toBeTruthy();
        await capture("observe");
        await page.goto(path);
      } else if (scenario === "evidence") {
        await expect(page.getByText("certificate.pdf", {exact:true})).toBeVisible();
        await capture("selected");
        await button("Complete this step").click();
        await expect(page.getByText("Ready for review")).toBeVisible();
        await expect(page.getByText("attached", {exact:true})).toHaveCount(2);
        await capture("attached");
      } else if (scenario === "salary") {
        await page.getByLabel("Account menu").click();
        await button("Dark").click();
        await page.keyboard.press("Escape");
        await page.setViewportSize({width:390,height:844});
        await expect(page.getByRole("spinbutton")).toBeVisible();
        await capture("salary-mobile-dark");
        await page.getByRole("spinbutton").fill("78000");
        await button("Complete this step").click();
        await expect(page.getByText("Ready for review")).toBeVisible();
        await page.getByText("Ready for review").click();
        await capture("review-mobile-dark");
      } else {
        await expect(button("Complete this step")).toHaveCount(0);
        await expect(page.getByText(scenario === "login" ? "Sign-in or verification required" : "Information needed")).toBeVisible();
        await capture(scenario);
      }
    } finally {
      await button("Close browser").click();
      if (scenario === "english") {
        await expect(page.getByText("Preparation interrupted")).toBeVisible();
        await capture("interrupted");
      }
    }
  });
}
