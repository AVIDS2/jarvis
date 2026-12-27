"use strict";
const $ = id => document.getElementById(id);
let token = localStorage.getItem("mesh") || "", state, file, editing, timer;
let lastNodes = "", lastTasks = "", busy = false, pendingUpload;
const labels = {planning:"正在规划",queued:"排队中",running:"计算中",waiting:"等待重新领取",done:"已核验",cancelled:"已取消"};
const caps = {hub:"核验 · 授权接续",worker:"CSV 统计",witness:"摘要回执",phone:"提交与接收"};
const icons = {
  hub:"M5 5h14v14H5z M9 9h6v6H9z M9 2v3m6-3v3M9 19v3m6-3v3M2 9h3m-3 6h3M19 9h3m-3 6h3",
  worker:"M2 4h20v13H2z M12 17v4M7 21h10",
  witness:"M3 3h18v7H3z M3 14h18v7H3z M6 6.5h2M6 17.5h2",
  phone:"M6 2h12v20H6z M11 19h2"
};
function el(tag, text, cls){
  const node = document.createElement(tag);
  if(text!==undefined) node.textContent = text;
  if(cls) node.className=cls;
  return node;
}
function toast(message,keep=false){
  clearTimeout(timer);
  $("status").textContent=message;
  $("status").hidden=false;
  if(!keep) timer=setTimeout(()=>$("status").hidden=true,4200);
}
function reset(){
  clearNotebook();
  lastMissions="";$("missions").replaceChildren();$("verification").textContent="";
  token=""; state=null; lastNodes=lastTasks=""; localStorage.removeItem("mesh");
  $("board").hidden=$("logout").hidden=$("inviteBox").hidden=true;
  $("tasks").replaceChildren(); $("nodes").replaceChildren();
  $("pair").hidden=false; $("code").value=""; $("who").textContent="跨端工作台";
  if($("edit").open) $("edit").close();
}
async function api(method,data={}){
  const current=token;
  const response=await fetch("/api/"+method,{method:"POST",headers:{"Content-Type":"application/json",
    ...(current?{Authorization:"Bearer "+current}:{})},body:JSON.stringify(data),signal:AbortSignal.timeout(12000)});
  if(!response.ok){
    const error=await response.json();
    if(response.status===401 && current===token && current) reset();
    throw new Error(error.error || "请求失败");
  }
  return method==="download"?response.blob():response.json();
}
async function action(fn){
  try {await fn()} catch(e){toast(e.message || "操作失败")}
}
function button(text,handler,cls){
  const node=el("button",text,cls); node.type="button";
  node.onclick=()=>action(handler); return node;
}
function renderNode(d){
  const box=el("div",undefined,"node"), row=el("div",undefined,"bar");
  const svg=document.createElementNS("http://www.w3.org/2000/svg","svg");
  svg.setAttribute("viewBox","0 0 24 24");
  const path=document.createElementNS(svg.namespaceURI,"path");
  for(const [k,v] of Object.entries({d:icons[d.role],fill:"none",stroke:"currentColor","stroke-width":1.5,"stroke-linejoin":"round"}))path.setAttribute(k,v);
  svg.append(path);
  row.append(svg,el("span",d.revoked?"已停用":d.online?"在线":"离线",d.online?"live":"off"));
  if(state.role==="admin"&&d.role!=="hub"){
    row.append(button("管理",()=>{
      editing=d; $("rename").value=d.name;
      $("details").textContent=d.id+" · "+caps[d.role]+" · "+(d.age===null?"尚未连接":(state.devices.find(x=>x.id===d.id)?.age ?? d.age)+" 秒前在线");
      $("disable").textContent=d.role==="phone"?"撤销配对":d.revoked?"重新启用":"停用";
      $("edit").showModal();
    },"link"));
  }
  box.append(row,el("b",d.name),el("small",caps[d.role]));
  return box;
}
async function hash(buffer){
  const bytes=new Uint8Array(await crypto.subtle.digest("SHA-256",buffer));
  return Array.from(bytes,b=>b.toString(16).padStart(2,"0")).join("");
}
function renderManifest(t,box){
  const done=t.parts.filter(p=>p.checked).length;
  const delegated=t.parts.filter(p=>p.source==="hub").length;
  const track=el("div",undefined,"track");
  const steps=el("details"), title=el("summary","查看文件与执行端");
  steps.append(title);
  for(const p of t.parts){
    const source=p.source==="hub"?"X3":p.source==="win"?"Windows":"";
    const label=p.checked?source+" · 已核验":p.signature?"已保存，待确认":"待处理";
    const cell=el("span",String(p.idx),p.checked?(source==="X3"?"edge":"verified"):p.signature?"stored":"");
    cell.title=p.name+" · "+label;
    track.append(cell);
    const line=el("div",undefined,"bar part");
    line.append(el("span",p.name),el("span",label));
    steps.append(line);
  }
  const rule=t.manifest.allow_edge?"允许 X3 接手":"仅 Windows";
  box.append(el("small","已核验 "+done+" / "+t.parts.length+"　·　"+rule),track);
  if(delegated)box.append(el("small","X3 从第 "+t.parts.find(p=>p.source==="hub").idx+" 份接手，共处理 "+delegated+" 份","live"));
  if(t.events.some(e=>e.action.startsWith("reused:"))){
    const n=t.events.find(e=>e.action.startsWith("reused:")).action.split(":")[1];
    box.append(el("small","第 "+n+" 份已保存，核对后复用"));
  }
  if(t.manifest.reported>done&&t.state!=="cancelled")box.append(el("small","电脑报告已处理 "+t.manifest.reported+" 份，等待核验"));
  box.append(steps);
}
function renderTask(t){
  const box=el("div",undefined,"item"), row=el("div",undefined,"bar");
  const waiting=t.state==="waiting"||(t.state==="queued"&&!state.devices.some(d=>d.role==="worker"&&d.online));
  row.append(el("b",t.name),el("span",waiting?(t.manifest?.allow_edge?"等待接续":"等待电脑恢复"):labels[t.state],"stage"));
  box.append(row,el("small",new Date(t.created*1000).toLocaleString()+" · 任务 "+t.id));
  if(t.manifest)renderManifest(t,box);
  if(t.state==="done"){
    if(!t.manifest){
    const table=el("table"), tr=el("tr");
    for(const text of ["通道","行数","均值","> "+t.bound])tr.append(el("th",text));
    table.append(tr);
    for(const r of t.result){
      const line=el("tr");
      for(const text of [r.column,r.rows,r.mean,r.above])line.append(el("td",text));
      table.append(line);
    }
    box.append(table);
    }
    const info=el("small",(t.manifest?"已生成汇总表 · ":"Windows 计算 → 协调端核验 · ")+(t.witnessed?"VPS 已回执":"等待 VPS 回执"));
    box.append(info,button("下载汇总表",async()=>{
      const blob=await api("download",{id:t.id});
      if(await hash(await blob.arrayBuffer())!==t.checksum)throw Error("下载摘要不一致");
      const a=el("a");a.download="summary-"+t.id+".csv";a.href=URL.createObjectURL(blob);
      a.click();setTimeout(()=>URL.revokeObjectURL(a.href),10000);
    }));
  }else if(t.state!=="cancelled"){
    box.append(button("取消任务",async()=>{await api("cancel",{id:t.id});await refresh()}));
  }
  const detail=el("details"), summary=el("summary","执行记录");
  const verbs={submitted:"提交任务",claimed:"领取任务",computed:"提交计算结果",verified:"核验完成",witnessed:"保存摘要回执",cancelled:"已取消"};
  detail.append(summary);
  const names={hub:"协调端",vps:"VPS",win:"Windows"};
  for(const step of [...t.events].reverse()){
    const [verb,reason]=step.action.split(":");
    const title={progress:"报告进度",stored:"已保存",checked:"已核验",reused:"复用产物",invalid:"产物失效",claimed:"开始处理",rejected:"拒绝回传"};
    const description=verbs[step.action]||(title[verb]||verb)+" · "+(verb==="rejected"?reason:"第 "+reason+" 份");
    detail.append(el("small",new Date(step.time*1000).toLocaleTimeString()+"　"+(names[step.device]||"提交端")+" · "+description));
  }
  detail.append(el("small","输入 SHA-256　"+t.sha));
  if(t.checksum)detail.append(el("small","输出 SHA-256　"+t.checksum));
  box.append(detail);
  return box;
}
let editNote=null,rendered="";
function clearNotebook(){
  rendered="";editNote=null;
  for(const id of ["notes","shares","alerts","nudge","telemetry"])$(id).replaceChildren();
  $("remember").reset();$("search").value="";$("notebook").open=false;
  $("abortEdit").hidden=true;$("saveNote").textContent="保存记忆";
}
async function save(data){
  await api("notebook",data);
  await refresh();
}
function notesList(){
  const term=$("search").value.trim().toLowerCase();
  $("notes").replaceChildren();
  for(const n of state.ambient.notes.filter(n=>n.text.toLowerCase().includes(term))){
    const item=el("div",undefined,"bar"),text=el("span",n.text);
    const meta=[n.mine?"本端":"共享",new Date(n.created*1000).toLocaleString(),n.voice?"语音可读":"仅本地"];
    if(n.due)meta.push(n.ack?"已确认":"提醒 "+new Date(n.due*1000).toLocaleString());
    text.append(el("small",meta.join(" · ")));item.append(text);
    if(state.role==="admin"||n.mine){
      item.append(button("修改",()=>{
        editNote={id:n.id,revision:n.revision};$("memo").value=n.text;$("voice").checked=!!n.voice;
        $("minutes").value="0";$("abortEdit").hidden=false;$("saveNote").textContent="更新并重设提醒";$("memo").focus();
      },"link"),button("删除",async()=>{
        if(confirm("从所有共享终端删除这条记忆及提醒？")){
          await save({op:"forget",id:n.id,revision:n.revision});
          if(editNote?.id===n.id)$("abortEdit").click();
        }
      },"link"));
    }
    $("notes").append(item);
  }
}
function renderAmbient(){
  const a=state.ambient,admin=state.role==="admin";
  const phones=state.devices.filter(d=>d.role==="phone").map(d=>[d.id,d.name]);
  const key=JSON.stringify([a,phones]);if(rendered===key)return;
  if(!a.shared)clearNotebook();
  rendered=key;
  $("telemetry").replaceChildren(...[["X3 芯片",a.soc_c==null?"未知":a.soc_c+" °C"],
    ["30 秒趋势",({normal:"平稳",pressure:"注意负载"})[a.trend]||"采样中"],
    ["可用内存",a.free_mb==null?"未知":a.free_mb+" MiB"],
    ...(a.shared?[["电脑",({active:"近期有操作",idle:"暂时空闲",locked:"已锁屏",unknown:"状态未知"})[a.desktop_state]]]:[]),
    ["ESP32-C3",a.c3?(a.activity?"近期有活动":"已连接"):"未连接"]].map(([label,v])=>{
      const s=el("span",label+"  ");s.append(el("b",v));return s;
    }));
  $("notebook").hidden=!a.shared;
  $("routeLabel").textContent=!a.shared?"记忆未授权":a.quiet?"免打扰":"提醒 · "+({desktop:"灵动岛",phone:"手机",inbox:"收件箱"})[a.destination];
  if(!a.shared)return;
  $("noteCount").textContent=a.notes.length+" 条 · "+a.alerts.length+" 条待确认";
  $("controls").hidden=$("voiceLabel").hidden=!admin;
  $("route").value=a.route;$("quiet").textContent=a.quiet?"关闭免打扰":"开启免打扰";
  $("shares").replaceChildren();
  if(admin)for(const [id,name] of phones){
    const row=el("div",undefined,"bar"),on=a.readers.includes(id);
    row.append(el("span",name+" · "+id.slice(-6)),button(on?"撤销共享":"授权共享",async()=>{
      if(on||confirm("允许此手机访问全部共享记忆和提醒？"))await save({op:"share",id,enabled:!on});
    },"link"));$("shares").append(row);
  }
  $("alerts").replaceChildren();
  for(const alert of a.alerts){
    const row=el("div",undefined,"bar");
    row.append(el("span",alert.text),button("已处理",()=>save({op:"ack",id:alert.id}),"link"));$("alerts").append(row);
  }
  const message=a.prompt&&a.alerts.length?a.alerts[0].text:"";
  if($("nudge").textContent!==message)$("nudge").textContent=message;
  notesList();
}
$("quiet").onclick=()=>action(()=>save({op:"prefs",quiet:!state.ambient.quiet,route:state.ambient.route}));
$("route").onchange=()=>action(()=>save({op:"prefs",quiet:state.ambient.quiet,route:$("route").value}));
$("search").oninput=notesList;
$("abortEdit").onclick=()=>{editNote=null;$("remember").reset();$("abortEdit").hidden=true;$("saveNote").textContent="保存记忆"};
$("remember").onsubmit=e=>{
  e.preventDefault();
  action(async()=>{
    $("saveNote").disabled=true;
    try{
      await save({op:"save",...editNote,text:$("memo").value.trim(),voice:$("voice").checked,minutes:Number($("minutes").value)});
      $("abortEdit").click();
    }finally{$("saveNote").disabled=false}
  });
};
async function refresh(){
  if(!token||busy)return;
  const current=token;
  busy=true;
  try {
    const fresh=await api("state",{visible:!document.hidden});
    if(current!==token)return;
    state=fresh;
    renderAmbient();
    renderMissions();
    $("pair").hidden=true; $("board").hidden=$("logout").hidden=false;
    $("invite").hidden=state.role!=="admin";
    $("who").textContent=state.role==="admin"?"管理控制台":"移动工作台";
    $("count").textContent=state.devices.filter(d=>d.online).length+" / "+state.devices.length+" 在线";
    const nodes=JSON.stringify(state.devices,(k,v)=>k==="age"?undefined:v);
    if(nodes!==lastNodes){
      $("nodes").replaceChildren(...state.devices.map(renderNode)); lastNodes=nodes;
    }
    const tasks=JSON.stringify([state.tasks,state.devices.some(d=>d.role==="worker"&&d.online)]);
    if(tasks!==lastTasks){
      $("tasks").replaceChildren(...state.tasks.map(renderTask));
      $("tasks").parentNode.classList.toggle("active",!!state.tasks.length);
      lastTasks=tasks;
    }
  } catch(e){
    if(e instanceof ReferenceError){console.error(e);toast("显示失败，请刷新后重试");return}
    if(token){ $("who").textContent="连接中断 · 重试中";$("count").textContent="状态未更新"; $("nodes").replaceChildren(); lastNodes=""; }
    else toast(e.message);
  } finally { busy=false }
}
$("auth").onsubmit=e=>{
  e.preventDefault();action(async()=>{
    const result=await api("pair",{name:$("deviceName").value,code:$("code").value});
    token=result.token;localStorage.setItem("mesh",token);$("code").value="";
    await refresh();
  });
};
$("refresh").onclick=refresh;
$("compose").onclick=()=>{ $("upload").scrollIntoView({block:"center"}); $("demo").focus({preventScroll:true}); };
$("logout").onclick=()=>action(async()=>{await api("logout");reset();location.reload()});
$("invite").onclick=()=>action(async()=>{
  const data=await api("ticket");
  $("inviteBox").hidden=false;
  $("inviteBox").textContent="手机配对码　"+data.code+"　·　5 分钟内一次有效";
  setTimeout(()=>{if($("inviteBox").textContent.includes(data.code))$("inviteBox").hidden=true},300000);
});
$("close").onclick=()=>$("edit").close();
async function change(data){
  await api("device",{id:editing.id,...data});$("edit").close();await refresh();
}
$("editForm").onsubmit=e=>{e.preventDefault();action(()=>change({name:$("rename").value}))};
$("disable").onclick=()=>action(()=>{
  if(!editing.revoked&&!confirm("确定停用此设备？手机撤销后需要重新配对，未完成任务将被取消。"))return;
  return change({disable:!editing.revoked});
});
function choose(f){
  $("allow").checked=false;
  file=f?(Array.isArray(f)?f:[f]):[]; pendingUpload=null;
  $("policy").hidden=file.length<2;
  $("filename").textContent=file.length>1?"已选择 "+file.length+" 份 CSV":file[0]?.name||"选择 CSV 文件";
}
$("csv").onchange=()=>choose(Array.from($("csv").files).sort((a,b)=>a.name.localeCompare(b.name,"zh",{numeric:true})));
$("demo").onclick=()=>{ $("csv").value="";choose(new File(["温度,湿度,转速\n23,54,980\n25,48,1100\n27,51,1050\n25,47,1070\n"],"示例.csv")) };
$("ten").onclick=()=>{
  $("csv").value="";
  choose(Array.from({length:10},(_,i)=>{
    const n=i+1, rows=["温度,湿度,转速"];
    for(let j=0;j<100*n;j++){
      const a=j*n%87-16;
      rows.push(a+".5,"+(j+50+n)%101+","+(900+(j*13+n)%245));
    }
    return new File([rows.join("\n")+"\n"],"sensor-"+String(n).padStart(2,"0")+".csv");
  }));
};
for(const key of ["bound","version","allow","smart"])$(key).onchange=()=>pendingUpload=null;
async function serialize(selected){
  const raw=await selected.arrayBuffer(),bytes=new Uint8Array(raw);
  let binary="";
  for(let i=0;i<bytes.length;i+=8192)binary+=String.fromCharCode(...bytes.subarray(i,i+8192));
  return {name:selected.name,sha:await hash(raw),raw:btoa(binary)};
}
$("upload").onsubmit=e=>{
  e.preventDefault();
  action(async()=>{
    if(!file?.length||file.length>10||file.reduce((s,f)=>s+f.size,0)>524288)throw Error("请选择 1–10 份 CSV，合计不超过 512 KiB");
    $("submit").disabled=true;
    try{
      if(!pendingUpload){
        const info={bound:Number($("bound").value),nonce:crypto.randomUUID()};
        const policy={goal:$("smart").checked?"statistics":undefined,allow_edge:$("allow").checked,version:$("version").value.trim()};
        const files=await Promise.all(file.map(serialize));
        pendingUpload=files.length>1?{...info,...policy,files}:{...info,...files[0]};
      }
      const {id}=await api(pendingUpload.goal?"mission":pendingUpload.files?"batch":"submit",pendingUpload);
      choose(null);$("allow").checked=false;$("csv").value="";toast("任务已提交 · "+id);
      await refresh();$("tasks").scrollIntoView({block:"nearest"});
    }finally{$("submit").disabled=false}
  });
};

const phases={draft:"待确认",plan:"正在规划",executing:"执行中",paused:"等待重试",recover:"重新规划中",probe:"等待手机实测",complete:"已验证",reverted:"已回退并复查",failed:"核验失败",readonly:"只读检查完成",cancelled:"已取消"};
const toolNames={input:"核对清单",windows:"电脑统计",edge:"X3 统计",summary:"生成汇总",inspect:"检查版本",export:"导出页面",activate:"切换版本",probe:"手机核验",rollback:"恢复已验证版",wait:"等待设备"};
const reasons={initial:"首次规划",marker_mismatch:"页面标识不符",digest_mismatch:"页面摘要不符",timeout:"验证超时",permission_revoked:"已撤销修改权限",lease_expired:"执行租约到期",planner_timeout:"规划器超时",missing_device:"缺少在线设备",permission_or_precondition:"权限或执行条件不满足"};
let lastMissions="",checking=false;
function describeEvent(e){
  if(e.tools)return (e.action==="plan"?"计划":"改派")+" · "+e.tools.map(x=>toolNames[x]).join(" → ")+(e.approved===false?"（未执行）":"");
  if(e.action==="probe")return "手机读取 "+e.version+" · "+(e.ok?"标识和摘要一致":reasons[e.reason]);
  if(e.action==="inspect")return "电脑已核对 "+Object.keys(e.catalog).join(" / ")+" · X3 "+(e.current||"暂无版本");
  const title={accepted:"收到请求",authorized:"确认发布和故障回退",request_probe:"请求手机验证",restrict:"改为只读",rejected:"拒绝执行",timeout:"验证超时",dispatch:"派发任务",cancelled:"已取消",retry:"重试",waiting:"等待"}[e.action]||toolNames[e.action]||e.action;
  return [title,e.version,e.worker,reasons[e.reason]].filter(Boolean).join(" · ");
}
function releaseName(v){return v==="v3"?"v3（故障演练）":v}
function consent(v){return confirm("确认切换独立演示页至 "+releaseName(v)+"？手机验证失败时，允许恢复已核验的上一版。")}
function missionCard(m){
  const node=el("article"), row=el("div",undefined,"bar");
  const name={statistics:"批量统计",publish:"演示页发布",draft:"发布提议",inspect:"只读检查"}[m.goal];
  row.append(el("b",name+" "+releaseName(m.target)),el("span",phases[m.phase],"stage"));
  node.append(row);
  const plan=[...m.history].reverse().find(e=>e.tools);
  if(plan)node.append(el("small",describeEvent(plan)));
  const latest=m.history.at(-1);
  if(latest!==plan)node.append(el("small",describeEvent(latest)));
  if(state.role==="admin"&&["draft","plan","paused"].includes(m.phase)){
    function command(op,label){
      node.append(button(label,async()=>{
        if(op==="approve"&&!consent(m.target))return;
        await api(op,{id:m.id,revision:m.revision,confirm:op==="approve"});await refresh();
      }));
    }
    if(m.phase==="draft")command("approve","批准发布");
    if(m.phase==="paused")command("retry","重试规划");
    if(m.write||m.phase==="draft")command("restrict","改为只读");
    command("discard","取消");
  }
  const details=el("details");details.append(el("summary","计划与回执"));
  for(const e of m.history){
    details.append(el("small",new Date(e.at*1000).toLocaleTimeString()+" · "+e.source+" · "+describeEvent(e)));
    if(e.facts)details.append(el("small",[e.model,reasons[e.facts.reason],e.facts.windows?"电脑在线":"电脑离线",e.facts.phone?"手机在线":"手机离线",e.facts.write?"允许发布":"无发布权限"].join(" · ")));
    if(e.sha)details.append(el("small","SHA-256 "+e.sha));
    if(e.error)details.append(el("small","规划失败 · "+e.error));
  }
  node.append(details);
  return node;
}
async function verifyPage(c){
  if(checking||!c||document.hidden)return;
  checking=true;
  try{
    const res=await fetch("/demo",{cache:"no-store",signal:AbortSignal.timeout(8000)});
    const raw=await res.arrayBuffer();
    const html=new DOMParser().parseFromString(new TextDecoder().decode(raw),"text/html");
    const marker=html.querySelector('meta[name="mesh-release"]')?.content||"";
    const result=await api("proof",{id:c.id,proof:c.proof,sha:await hash(raw),marker});
    $("verification").textContent="手机已访问 "+c.expected+" · "+phases[result.phase];
  }finally{checking=false}
}
function renderMissions(){
  const admin=state.role==="admin";
  $("brain").textContent=state.planner?"规划器在线":"规划器离线";
  $("current").textContent="X3 演示页 · "+(state.site.version||"尚未发布")+(state.site.verified?" · 手机已核验":"");
  $("viewDemo").hidden=!state.site.version;
  $("publish").hidden=!admin;
  const key=JSON.stringify(state.missions);
  if(key!==lastMissions){
    const items=state.missions.map(missionCard);
    if(items.length>1){
      const more=el("details");more.append(el("summary","近期计划 · "+(items.length-1)),...items.splice(1));items.push(more);
    }
    $("missions").replaceChildren(...items);lastMissions=key;
  }
  if(state.challenge)action(()=>verifyPage(state.challenge));
}
async function requestMission(goal){
  const target=$("release").value;
  if(goal==="publish"&&!consent(target))return;
  await api("mission",{goal,target,confirm:goal==="publish",nonce:crypto.randomUUID()});await refresh();
}
$("publish").onclick=()=>action(()=>requestMission("publish"));
$("inspect").onclick=()=>action(()=>requestMission("inspect"));

refresh();setInterval(()=>{if(!document.hidden)refresh()},3500);
document.addEventListener("visibilitychange",()=>{if(!document.hidden)refresh()});
