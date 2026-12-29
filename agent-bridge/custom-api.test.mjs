import test from "node:test";
import assert from "node:assert/strict";
import {createServer} from "node:http";
import {customModel,endpoint,publicFetch,run} from "./model-hub.mjs";
import {ModelRuntime} from "@earendil-works/pi-coding-agent";
import {mkdtempSync,rmSync} from "node:fs";
import {tmpdir} from "node:os";
import {join} from "node:path";

test("custom endpoints isolate credentials and block local destinations on the relay",async()=>{
  assert.equal(endpoint("https://example.org/v1/chat/completions/"),"https://example.org/v1");
  for(const url of ["https://example.org/v1?key=value","https://user:pass@localhost/v1","http://example.com","file:///tmp/key"])
    assert.throws(()=>endpoint(url));
  for(const url of ["http://localhost:123/v1","https://127.0.0.1/v1","https://[::1]/v1","https://localhost/v1"])
    assert.throws(()=>endpoint(url,true));
  assert.throws(()=>customModel("bad id","https://example.com"));
  await assert.rejects(publicFetch("https://127.0.0.1/v1/chat/completions",{method:"POST"}));
});
test("Pi model test and agent runtime stream via the selected API only",async t=>{
  const dir=mkdtempSync(join(tmpdir(),"api-test-"));
  const calls=[];
  const server=createServer(async(req,res)=>{
    let data="";for await(const part of req)data+=part;
    calls.push([req.url,req.headers.authorization,JSON.parse(data).model]);
    res.writeHead(200,{"Content-Type":"text/event-stream"});
    for(const delta of [{role:"assistant",content:"OK"},{}]){
      res.write("data: "+JSON.stringify({id:"test",object:"chat.completion.chunk",model:"my/model",
        choices:[{index:0,delta,finish_reason:delta.role?null:"stop"}]})+"\n\n");
    }
    res.end("data: [DONE]\n\n");
  });
  await new Promise(resolve=>server.listen(0,"127.0.0.1",resolve));
  t.after(()=>{server.close();rmSync(dir,{recursive:true,force:true})});
  const baseUrl="http://127.0.0.1:"+server.address().port+"/v1";
  const m={type:"test",provider:"custom",baseUrl,model:"my/model",secret:"fixture-only"};
  const signal=AbortSignal.timeout(12000);
  const result=await run("desktop",m,()=>{},signal);
  assert.equal(typeof result.ms,"number");
  await assert.rejects(run("desktop",{...m,baseUrl:baseUrl+"/other",secret:""},()=>{},signal));
  const rt=await ModelRuntime.create({modelsPath:null,authPath:join(dir,"auth.json"),modelsStorePath:join(dir,"models")});
  const model=customModel(m.model,baseUrl);
  const {api,...def}=model;
  rt.registerProvider("custom",{api,baseUrl,apiKey:"JARVIS_CUSTOM_API_KEY",models:[def]});
  await rt.setRuntimeApiKey("custom",m.secret);
  const stream=rt.streamSimple(model,{messages:[{role:"user",content:"Hello",timestamp:Date.now()}]},{signal});
  const response=await stream.result();
  assert.equal(response.stopReason,"stop",response.errorMessage);
  assert.deepEqual(calls,Array(2).fill(["/v1/chat/completions","Bearer fixture-only","my/model"]));
});
