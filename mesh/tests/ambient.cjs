// Pair short-lived test browsers. Credentials stay in the browser profile and stdin/stdout pipes.
const {chromium}=require("playwright");
const {execFileSync}=require("node:child_process");
const assert=require("node:assert/strict");
const ticket=role=>execFileSync("python",["-B","-c",
  'import sys;sys.path.insert(0,"mesh");from launch import direct;print(direct().call("ticket",role="'+role+'")["code"])'
]).toString().trim();
(async()=>{
 const browser=await chromium.launch({channel:"msedge"});
 const opened=[];
 const pair=async role=>{
   const page=await browser.newPage({ignoreHTTPSErrors:true,viewport:role==="admin"?{width:1280,height:930}:{width:393,height:852},hasTouch:role==="phone"});
   page.setDefaultTimeout(12000);
   page.on("pageerror",e=>{console.error(e.message);process.exitCode=1});
   page.on("dialog",d=>d.accept());
   await page.goto("https://127.0.0.1:19443");
   await page.fill("#deviceName",role==="phone"?"测试手机":"验收控制台");
   await page.fill("#code",ticket(role));
   await page.click("#auth button");
   await page.locator("#telemetry b").first().waitFor();
   opened.push(page);
   return page;
 };
 try {
   const admin=await pair("admin");
   const phone=await pair("phone");
   assert(await phone.isHidden("#notebook"));
   await admin.click("#refresh");
   await admin.click("#notebook summary");
   const own=admin.locator("#shares .bar").filter({hasText:"测试手机"});
   await own.getByText("授权共享").click();
   await phone.locator("#notebook summary").click();
   await phone.fill("#memo","验收记录 · 确认演示版");
   await phone.selectOption("#minutes","1");
   await phone.click("#saveNote");
   await phone.locator("#notes").getByText(/验收记录/).waitFor();
   const note=admin.locator("#notes .bar").filter({hasText:"验收记录 · 确认演示版"});
   await note.waitFor();
   await admin.click("#search");await admin.fill("#search","无匹配记录");
   assert(await note.count()===0);
   await admin.fill("#search","");
   await note.waitFor();
   assert.equal(await phone.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
   await phone.locator(".ambient").scrollIntoViewIfNeeded();
   await phone.screenshot({path:"output/week4/mobile.png"});
   await admin.locator(".ambient").scrollIntoViewIfNeeded();
   await admin.screenshot({path:"output/week4/dashboard.png"});
   console.log("PASS isolated browser pairing, opt-in sharing, phone -> desktop, search, mobile layout");
   await phone.locator("#nudge").getByText("验收记录 · 确认演示版").waitFor({timeout:75000});
   await phone.locator(".ambient").scrollIntoViewIfNeeded();
   await phone.screenshot({path:"output/week4/reminder.png"});
   await phone.locator("#alerts .bar").filter({hasText:"验收记录 · 确认演示版"}).getByText("已处理").click();
   await admin.locator("#alerts .bar").filter({hasText:"验收记录 · 确认演示版"}).waitFor({state:"hidden"});
   await note.getByText("删除").click();
   await note.waitFor({state:"hidden"});
   await own.getByText("撤销共享").click();
   await phone.locator("#notebook").waitFor({state:"hidden"});
   console.log("PASS timed prompt, global acknowledgment, deletion and revocation");
 } finally {
   for(const page of opened){
     await page.click("#logout",{timeout:3500}).catch(()=>{});
     await page.locator("#pair").waitFor({timeout:4500}).catch(()=>{});
   }
   await browser.close();
 }
})().catch(e=>{console.error(e.message);process.exitCode=1});
