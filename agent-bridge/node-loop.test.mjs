import test from "node:test";
import assert from "node:assert/strict";
import "../mesh/native-pi.js";

test("device Pi executes the same frame once, rejects gaps and resumes with its receipt",async()=>{
  const turn="test-a";
  const start={turn,seq:0,op:"start",text:"check",plugins:[{key:"diagnose",name:"诊断",hint:"site|item"}]};
  const step=globalThis.qiloStep;
  const [a,b]=await Promise.all([step(start),step(start)]);
  assert.deepEqual(a,b);
  assert.equal(a.type,"infer");
  assert.equal((await step({turn,seq:2,op:"result"})).type,"expired");
  const frame={turn,seq:1,op:"model",message:{stopReason:"toolUse",content:[
    {type:"toolCall",name:"kernel_diagnose",id:"first",arguments:{arg:"vps|disk"}}
  ]}};
  const request=await step(frame);
  assert.deepEqual(request,{type:"tool",id:"first",kind:"diagnose",arg:"vps|disk"});
  assert.deepEqual(await step(frame),request);
  assert.deepEqual(await step({turn,seq:2,op:"result",data:{state:"done"}}),{type:"infer",observations:1});
  const final={turn,seq:3,op:"model",message:{stopReason:"stop",content:[{type:"text",text:"done"}]}};
  assert.equal((await step(final)).type,"done");
  assert.equal((await step(frame)).type,"expired");
});

test("device does not accept a permission edit as a model tool",async()=>{
  const turn="test-b",step=globalThis.qiloStep;
  await step({turn,seq:0,op:"start",text:"check",plugins:[]});
  const response=await step({turn,seq:1,op:"model",message:{stopReason:"toolUse",content:[
    {type:"toolCall",name:"kernel_permission",id:"bad",arguments:{}}
  ]}});
  assert.equal(response.type,"infer");
  assert.equal(response.observations,1);
  await step({turn,op:"close"});
});
