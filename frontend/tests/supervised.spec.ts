import { test, expect } from "@playwright/test";

for (const name of ["challenge","approved","uncertain","manual"]) {
  test("supervised pilot · "+name,async ({page,baseURL}) => {
    const cases=JSON.parse(process.env.SUPERVISED_TEST_CASES || "{}");
    const password=process.env.PRIVATE_TEST_PASSWORD;
    test.skip(!cases[name] || !password || !baseURL?.startsWith("https://localhost:") ||
      process.env.SUPERVISED_SIMULATOR !== "local-only","Requires disposable database and isolated mock provider");
    const [email,id]=cases[name];
    const login=await page.request.post("/api/v1/auth/login",{headers:{origin:baseURL!},data:{email,password}});
    expect(login.ok()).toBeTruthy();
    await page.goto("/applications?application="+id);
    const button=(name:string)=>page.getByRole("button",{name,exact:true});
    const capture=async (label:string)=>{
      await page.evaluate(()=>window.scrollTo({top:0,behavior:"instant"}));
      await expect.poll(()=>page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize()!.width);
      if(process.env.UX_SCREENSHOTS) await page.screenshot({path:process.env.UX_SCREENSHOTS+"/"+label+".png",fullPage:true});
    };
    if(name==="manual"){
      await page.getByLabel("I authorize this destination", {exact:false}).check();
      await button("Authorize application").click();
      await button("Start manual handoff").click();
      await expect(page.getByText("Open application website")).toBeVisible();
      await capture("manual-handoff");
      return;
    }
    if(name==="challenge"){
      await button("Inspect form").click();
      await expect(button("Take control")).toBeVisible({timeout:30000});
      await capture("authentication");
      await button("Take control").click();
      await expect(page.getByText("You control Chromium")).toBeVisible({timeout:25000});
      const canvas=page.locator(".remote-browser canvas");
      await expect.poll(()=>canvas.evaluate((el:HTMLCanvasElement)=>el.getContext("2d")?.getImageData(0,0,el.width,el.height).data.some(x=>x>200))).toBeTruthy();
      await capture("takeover");
      await canvas.click();
      await page.keyboard.type("123456",{delay:120});
      await button("Return control").click();
      await expect(button("Complete this step")).toBeVisible({timeout:20000});
      await expect(canvas).toHaveCount(0);
      await capture("returned");
      await button("Close browser").click();
      return;
    }
    await expect(page.getByText("https://jobs.eu.lever.co/contract-test/7a311111-2222-4333-8444-555555555555/apply",{exact:true})).toBeVisible();
    await button("Review Lever application").click();
    await expect(page.getByText("Final review")).toBeVisible();
    const approve=button("Approve and submit");
    await expect(approve).toBeDisabled();
    await capture("transfer");
    await page.getByLabel("I allow my displayed").check();
    await expect(approve).toBeDisabled();
    await page.getByLabel("I authorize one final").check();
    await capture("approval");
    await approve.click();
    await expect(page.getByText("Approved for one Lever",{exact:false})).toBeVisible({timeout:15000});
    await capture("approved");
    await expect(page.getByText("Sending your approved",{exact:false})).toBeVisible({timeout:25000});
    await capture("submitting");
    if(name==="uncertain"){
      await page.getByLabel("Account menu").click();
      await button("Dark").click();
      await page.keyboard.press("Escape");
      await page.setViewportSize({width:390,height:844});
      await expect(page.getByText("Your details may",{exact:false})).toBeVisible({timeout:30000});
      await expect(approve).toHaveCount(0);
      await capture("uncertain");
    }else{
      await expect(page.getByText("Application confirmed.",{exact:true})).toBeVisible({timeout:30000});
      await capture("confirmed");
    }
  });
}
