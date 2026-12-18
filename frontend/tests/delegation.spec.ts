import {test,expect} from "@playwright/test";

test("local direct employer · explicit delegation and scheduled delivery",async({page,baseURL})=>{
  test.setTimeout(240000);
  test.skip(process.env.APPLICANT_SIMULATOR!=="local-only"||!baseURL?.startsWith("https://localhost:"),"Requires isolated scheduler and intercepted employer transport");
  const [email,id]=JSON.parse(process.env.FORM_CASES!).direct;
  const login=await page.request.post("/api/v1/auth/login",{headers:{origin:baseURL!},data:{email,password:process.env.PRIVATE_TEST_PASSWORD}});
  expect(login.ok()).toBeTruthy();
  const button=(name:string)=>page.getByRole("button",{name,exact:true});
  const capture=async (name:string)=>{
    await expect.poll(()=>page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize()!.width);
    if(process.env.UX_SCREENSHOTS) await page.screenshot({path:process.env.UX_SCREENSHOTS+"/"+name+".png",fullPage:true});
  };
  const path="/applications?application="+id;
  await page.goto(path);
  await expect(button("Review employer form")).toBeVisible();
  await capture("method");
  await button("Review employer form").click();
  await expect(page.getByText("Final review")).toBeVisible({timeout:40000});
  await capture("prepared");
  await page.goto("/settings?tab=agent-policy");
  await page.getByLabel("Daily submissions",{exact:true}).fill("1");
  await capture("policy");
  await button("Review delegation").click();
  await expect(button("Confirm Autopilot")).toBeDisabled();
  await page.getByLabel(/Allow transfer of my/).check();
  await expect(button("Confirm Autopilot")).toBeDisabled();
  await page.getByLabel(/Submit eligible applications/).check();
  await capture("review-policy");
  await button("Confirm Autopilot").click();
  await expect(button("Revoke delegation")).toBeVisible();
  await capture("active");
  await page.goto(path);
  await expect.poll(async()=> (await page.request.get("/api/v1/application-executions/"+id)).json().then(x=>x.state),{timeout:100000,intervals:[1500]}).toBe("queued");
  await page.reload();
  await expect(page.getByText(/Authorized for one employer/)).toBeVisible();
  await capture("authorized");
  const uncertain=process.env.CASE==="uncertain";
  if(uncertain){
    await page.getByLabel("Account menu").click();
    await button("Dark").click();
    await page.keyboard.press("Escape");
    await page.setViewportSize({width:390,height:844});
  }
  await expect(page.getByText(uncertain?/Your details may/:/Application confirmed\./)).toBeVisible({timeout:90000});
  await capture(uncertain?"uncertain":"confirmed");
  await page.goto("/settings?tab=agent-policy");
  await expect(page.getByText(/Workload limit reached/)).toBeVisible();
  await capture("limit");
  await page.goto("/agent");
  await button("Pause").click();
  await expect(button("Resume JobRovo")).toBeVisible();
  await capture("pause");
  page.once("dialog",dialog=>dialog.accept());
  await button("Stop agent").click();
  await expect(button("Stop agent")).toHaveCount(0);
  await capture("stop");
});

test("no delegation without a supported agent plan",async({page,baseURL})=>{
  test.skip(process.env.APPLICANT_SIMULATOR!=="local-only"||!baseURL?.startsWith("https://localhost:"),"Requires isolated HTTPS display test account");
  const login=await page.request.post("/api/v1/auth/login",{headers:{origin:baseURL!},data:{email:process.env.PRIVATE_TEST_EMAIL,password:process.env.PRIVATE_TEST_PASSWORD}});
  expect(login.ok()).toBeTruthy();
  await page.goto("/settings?tab=agent-policy");
  await expect(page.getByText("Autopilot unavailable",{exact:true})).toBeVisible();
  await expect(page.getByRole("button",{name:"Confirm Autopilot"})).toHaveCount(0);
  if(process.env.UX_SCREENSHOTS) await page.screenshot({path:process.env.UX_SCREENSHOTS+"/unavailable.png",fullPage:true});
});
