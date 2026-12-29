// Same Pi execution loop in the Android WebView, Windows worker and X3.
// This module has no transport, provider credentials, shell or ambient filesystem.
import {runAgentLoop} from "@earendil-works/pi-agent-core";
import {createAssistantMessageEventStream} from "@earendil-works/pi-ai";
import {toolsFor} from "./portable-tools.mjs";

// Pi clones JSON tool arguments before schema validation. QuickJS has no DOM clone API.
globalThis.structuredClone??=(value=>JSON.parse(JSON.stringify(value)));
globalThis.performance??={now:()=>Date.now()};
const sessions=new Map();
function pause(s,action){
  return new Promise((resolve,reject)=>{
    s.resume=resolve;
    s.fail=reject;
    s.send(action);
  });
}
async function run(s,packet){
  const tools=toolsFor(packet).map(spec=>({...spec,label:spec.description,
    async execute(id,args){
      if(s.cancelled)throw Error("expired");
      const result=await pause(s,{type:"tool",id,kind:spec.name.slice(7),arg:args.arg??""});
      if(result.error)throw Error("未获授权或参数错误");
      return {content:[{type:"text",text:JSON.stringify(result.data)}],details:{}};
    }
  }));
  const user={role:"user",content:packet.text,timestamp:Date.now()};
  const model={id:"paired",api:"openai-completions",provider:"paired"};
  await runAgentLoop([user],{messages:[],tools},
    {model,convertToLlm:m=>m,toolExecution:"sequential"},()=>{},undefined,
    async(_,ctx)=>{
      if(s.cancelled)throw Error("expired");
      // The model gateway supplies the canonical transcript, including prior turns.
      const next=await pause(s,{type:"infer",observations:ctx.messages.filter(m=>m.role==="toolResult").length});
      const out=createAssistantMessageEventStream();
      const message={...next.message,role:"assistant",provider:model.provider,api:model.api,model:model.id,timestamp:Date.now()};
      out.push({type:"done",message,reason:message.stopReason});
      out.end(message);
      return out;
    });
}
function drop(id){
  const s=sessions.get(id);
  if(s){sessions.delete(id);s.cancelled=true;s.fail?.(Error("expired"))}
}
globalThis.qiloStep=async p=>{
  const now=Date.now();
  for(const [id,s] of sessions)if(s.expires<now)drop(id);
  const id=p.turn;
  if(p.op==="close"){drop(id);return {type:"closed"}}
  let s=sessions.get(id);
  if(!s){
    if(p.op!=="start"||sessions.size>=6)return {type:"expired"};
    s={seq:-1};sessions.set(id,s);
  }
  if(s.seq===p.seq)return s.last;
  if(p.seq!==s.seq+1)return {type:"expired"};
  s.seq=p.seq;
  s.expires=now+90000;
  s.last=new Promise(resolve=>{s.send=resolve});
  if(p.op==="start"){
    run(s,p).then(()=>s.send({type:"done"}),()=>s.send({type:"failed"}));
  }else s.resume(p);
  const reply=await s.last;
  if(["done","failed"].includes(reply.type))sessions.delete(id);
  return reply;
};
