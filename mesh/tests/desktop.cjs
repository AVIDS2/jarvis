const path = require("node:path");
const { _electron: electron } = require("playwright");
const appDir=path.resolve("whispera/electron-app");
(async()=>{
  const app=await electron.launch({
    cwd:appDir, executablePath:path.join(appDir,"node_modules/electron/dist/electron.exe"),
    args:[appDir,"--user-data-dir="+path.resolve("output/playwright/week4/desktop-profile")],
    env:{...process.env,JARVIS_RENDERER:"react",JARVIS_DISABLE_GPU:"1",JARVIS_WEB_URL:"",
      MINIMIND_BACKEND_HTTP_BASE:"http://127.0.0.1:19998",MINIMIND_JARVIS_BRIDGE_URL:"http://127.0.0.1:19997"}
  });
  try{
    const page=await app.firstWindow();
    const panel=page.getByRole("button",{name:/在线/}).first();
    await panel.waitFor({timeout:20000});
    console.log(await panel.innerText());
    await panel.click();
    await page.getByText("跨端工作台",{exact:true}).first().waitFor({timeout:5000});
    await page.getByText(/手机已核验/).first().waitFor({timeout:5000});
    await page.evaluate(() => Promise.all(document.getAnimations().filter(a=>a.effect?.target?.closest("section") && a.effect?.getTiming().iterations===1).map(a=>a.finished.catch(()=>{}))));
    await page.getByText(/芯片.*MiB/).first().waitFor({timeout:5000});
    await page.screenshot({path:"output/week4/island.png"});
    await panel.click();
    console.log("PASS native Electron IPC, deployed X3, expanded and collapsed");
  }finally{await app.close()}
})().catch(e=>{console.error(e.message);process.exitCode=1});
