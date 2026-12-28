import {getModel,getModels,getEnvApiKey,streamSimple} from "@earendil-works/pi-ai/compat";
import {readFileSync,writeFileSync,renameSync,existsSync,unlinkSync,mkdirSync} from "node:fs";
import {resolve,dirname} from "node:path";
import {fileURLToPath} from "node:url";
import {createInterface} from "node:readline";
import {spawnSync} from "node:child_process";

const catalog = [
  ["deepseek","DeepSeek","DEEPSEEK_API_KEY","deepseek-v4-flash"],
  ["xiaomi","小米 MiMo","XIAOMI_API_KEY","mimo-v2.5"],
  ["moonshotai-cn","Kimi · 国内","MOONSHOT_API_KEY","kimi-k2.5"],
  ["minimax-cn","MiniMax · 国内","MINIMAX_CN_API_KEY","MiniMax-M2.7"],
  ["openai","OpenAI","OPENAI_API_KEY","gpt-4.1-mini"],
  ["anthropic","Claude","ANTHROPIC_API_KEY","claude-haiku-4-5"],
  ["google","Gemini","GEMINI_API_KEY","gemini-2.5-flash"],
  ["xai","Grok","XAI_API_KEY","grok-4"],
].map(([id,name,env,preferred])=>{
  const models=getModels(id).filter(m=>m.input.includes("text")&&!/computer-use|image|deep-research|tts|audio/.test(m.id))
    .map(m=>({id:m.id,name:m.name,context:m.contextWindow}));
  return {id,name,env,models,preferred:models.find(m=>m.id===preferred)?.id||models.at(-1)?.id};
}).filter(p=>p.models.length);

const service=Boolean(process.env.CREDENTIALS_DIRECTORY);
const folder=service?process.cwd():resolve(dirname(fileURLToPath(import.meta.url)),"../runtime/models");
const defaultKey=service?readFileSync(resolve(process.env.CREDENTIALS_DIRECTORY,"provider"),"utf8").trim():"";
function location(scope){
  if(service?!/^[a-f0-9]{64}$/.test(scope):scope!=="desktop")throw Error();
  return resolve(folder,scope+".profile");
}
function protect(text,encode){
  if(process.platform!=="win32")return text;
  const op=encode?"Protect":"Unprotect";
  const command="Add-Type -AssemblyName System.Security; $s=[Console]::In.ReadToEnd(); $b="+
    (encode?"[Text.Encoding]::UTF8.GetBytes($s)":"[Convert]::FromBase64String($s)")+
    ";$r=[Security.Cryptography.ProtectedData]::"+op+"($b,$null,'CurrentUser');[Console]::Write("+
    (encode?"[Convert]::ToBase64String($r)":"[Text.Encoding]::UTF8.GetString($r)")+")";
  const r=spawnSync("powershell.exe",["-NoProfile","-NonInteractive","-Command",command],
    {input:text,encoding:"utf8",windowsHide:true,timeout:6000});
  if(r.status!==0||!r.stdout)throw Error();
  return r.stdout;
}
function read(scope){
  const path=location(scope);
  if(existsSync(path))return JSON.parse(protect(readFileSync(path,"utf8"),false));
  return {provider:"deepseek",model:"deepseek-v4-flash",keys:{}};
}
function keyFor(profile,id){
  return profile.keys[id]||(service?(id==="deepseek"?defaultKey:""):getEnvApiKey(id))||"";
}
export function desktopChoice(){
  if(service||!existsSync(location("desktop")))return;
  const profile=read("desktop");
  const p=catalog.find(x=>x.id===profile.provider);
  const key=keyFor(profile,p.id);
  if(!key||!getModel(p.id,profile.model))throw Error("Selected model is not available");
  process.env[p.env]=key;
  return {provider:p.id,model:profile.model};
}
function describe(profile){
  return {provider:profile.provider,model:profile.model,providers:catalog.map(({env,...p})=>({
    ...p,configured:!!keyFor(profile,p.id),custom:!!profile.keys[p.id]}))};
}
async function stream(profile,messages,emit,signal,probe){
  const model=getModel(profile.provider,profile.model);
  const apiKey=keyFor(profile,profile.provider);
  if(!model||!apiKey)throw Error();
  const system=messages.filter(m=>m.role==="system").map(m=>m.content).join("\n");
  const history=messages.filter(m=>m.role!=="system").map(m=>m.role==="user"?
    {role:"user",content:m.content,timestamp:Date.now()}:
    {role:"assistant",content:[{type:"text",text:m.content}],timestamp:Date.now(),
     api:model.api,provider:model.provider,model:model.id,stopReason:"stop"});
  const result=streamSimple(model,{messages:history,systemPrompt:system||undefined},
    {apiKey,signal,reasoning:"off",maxTokens:probe?32:512,maxRetries:0});
  let answer="";
  for await(const e of result){
    if(e.type==="error")throw Error();
    if(e.type==="text_delta"){answer+=e.delta;if(!probe)emit({delta:e.delta});}
  }
  if(!answer.trim()||signal.aborted)throw Error();
  return answer;
}
async function run(scope,m,emit,signal){
  if(m.type==="purge"){if(existsSync(location(scope)))unlinkSync(location(scope));return {};}
  const profile=read(scope);
  if(m.type==="chat")return {answer:await stream(profile,m.messages,emit,signal,false)};
  if(m.type==="models")return describe(profile);
  const p=catalog.find(x=>x.id===m.provider);
  if(!p)throw Error();
  if(m.type==="remove"){
    delete profile.keys[p.id];
    if(profile.provider===p.id&&!keyFor(profile,p.id)){
      profile.provider="deepseek";profile.model="deepseek-v4-flash";
    }
  }else{
    if(!["test","apply"].includes(m.type)||!p.models.some(x=>x.id===m.model))throw Error();
    profile.provider=p.id;profile.model=m.model;
    if(m.secret){
      if(!/^[!-~]{8,512}$/.test(m.secret))throw Error();
      profile.keys[p.id]=m.secret;
    }
    const now=Date.now();
    await stream(profile,[{role:"user",content:"Reply OK."}],emit,signal,true);
    if(m.type==="test")return {ms:Date.now()-now};
  }
  mkdirSync(folder,{recursive:true,mode:0o700});
  const target=location(scope);
  writeFileSync(target+".tmp",protect(JSON.stringify(profile),true),{mode:0o600});
  renameSync(target+".tmp",target);
  return describe(profile);
}
if(process.argv[1]&&resolve(process.argv[1])===fileURLToPath(import.meta.url)){
  const active=new Map();
  createInterface({input:process.stdin}).on("line",async line=>{
    const {id,scope,m}=JSON.parse(line);
    if(m.type==="cancel"){active.get(id)?.abort();return;}
    const abort=new AbortController();active.set(id,abort);
    const respond=result=>process.stdout.write(JSON.stringify({id,...result})+"\n");
    try{
      const data=await run(scope,m,respond,AbortSignal.any([abort.signal,AbortSignal.timeout(m.type==="chat"?45000:18000)]));
      respond({data,ok:true});
    }catch{respond({ok:false});}
    finally{active.delete(id);}
  });
}
