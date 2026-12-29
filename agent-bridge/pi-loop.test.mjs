import test from "node:test";
import assert from "node:assert/strict";
import {createAssistantMessageEventStream,getCurrentTools} from "@earendil-works/pi-ai";
import {runPortableAgent} from "./model-hub.mjs";

test("Pi plans from each previous receipt, without a permission tool",async()=>{
  const sequence=Array.from({length:10},(_,i)=>["x3|list","vps|list","pc|list"][i%3]);
  const completed=[],deltas=[];
  const result=await runPortableAgent({
    history:[{role:"user",content:"列出各个交换区",timestamp:Date.now()}],
    system:"test",model:{api:"openai-completions",provider:"deepseek",id:"test"},
    context:{plugins:[{key:"workdir",name:"交换区",hint:"site|list"}],
      invoke:async({kind,arg})=>{
        assert.equal(kind,"workdir");
        assert.equal(arg,sequence[completed.length]);
        completed.push(arg);
        return {data:{state:"done",result:arg}};
      }},
    emit:e=>deltas.push(e.delta),signal:new AbortController().signal,
    streamFn:(model,ctx)=>{
      if(ctx.messages.at(-1)?.isError)throw Error(JSON.stringify(ctx.messages.at(-1)));
      assert.equal(ctx.messages[0].content,"test");
      assert.deepEqual(getCurrentTools(ctx.messages).map(t=>t.name),["kernel_workdir","kernel_progress"]);
      const i=completed.length;
      if(i){
        const receipt=ctx.messages.at(-1);
        assert.equal(receipt.role,"toolResult");
        assert.equal(JSON.parse(receipt.content[0].text).result,sequence[i-1]);
      }
      const out=createAssistantMessageEventStream(),arg=sequence[i];
      const message={role:"assistant",api:model.api,provider:model.provider,model:model.id,
        content:[arg?{type:"toolCall",id:"call"+i,name:"kernel_workdir",arguments:{arg}}:{type:"text",text:"已查完"}],
        timestamp:Date.now(),stopReason:arg?"toolUse":"stop"};
      queueMicrotask(()=>{
        out.push({type:"start",partial:message});
        if(!arg)out.push({type:"text_delta",contentIndex:0,delta:"已查完",partial:message});
        out.push({type:"done",reason:message.stopReason,message});
        out.end(message);
      });
      return out;
    }
  });
  assert.deepEqual(completed,sequence);
  assert.equal(result,"已查完");
  assert.deepEqual(deltas,[result]);
});
