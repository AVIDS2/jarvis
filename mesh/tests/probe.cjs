// Loopback only. The harness supplies the bytes selected by the actual hub.
const {chromium}=require("playwright");
const http=require("node:http");
const readline=require("node:readline");
(async()=>{
  let body;
  const server=http.createServer((req,res)=>{
    res.setHeader("Content-Type","text/html; charset=utf-8");
    res.setHeader("Cache-Control","no-store");
    res.end(req.url==="/demo"?body:"<main>probe</main>");
  });
  await new Promise(resolve=>server.listen(0,"127.0.0.1",resolve));
  const browser=await chromium.launch({channel:"msedge"});
  try {
    const page=await browser.newPage({viewport:{width:393,height:852},hasTouch:true});
    await page.goto("http://127.0.0.1:"+server.address().port);
    for await (const line of readline.createInterface({input:process.stdin})) {
      body=Buffer.from(line,"base64");
      console.log(JSON.stringify(await page.evaluate(async()=>{
        const raw=await (await fetch("/demo")).arrayBuffer();
        const doc=new DOMParser().parseFromString(new TextDecoder().decode(raw),"text/html");
        const bytes=new Uint8Array(await crypto.subtle.digest("SHA-256",raw));
        return {sha:Array.from(bytes,x=>x.toString(16).padStart(2,"0")).join(""),
                marker:doc.querySelector('meta[name="mesh-release"]').content};
      })));
    }
  } finally {await browser.close();server.close();}
})().catch(e=>{console.error(e.message);process.exit(1)});
