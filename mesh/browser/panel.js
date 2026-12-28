const el=id=>document.getElementById(id),statusLine=document.querySelector("output")
chrome.storage.local.get(["key","domains"]).then(v=>{el("key").value=v.key||"";el("domains").value=(v.domains||[]).join(", ")})
el("save").onclick=async()=>{
  const key=el("key").value.trim(),domains=el("domains").value.toLowerCase().split(/[\s,，]+/).filter(Boolean)
  if(key&&!/^[0-9a-f]{36}$/.test(key)||domains.some(d=>!/^[a-z0-9.-]+\.[a-z]+$/.test(d)))return statusLine.textContent="检查连接码与域名"
  if(key&&domains.length){
    if(!await chrome.permissions.request({permissions:["tabs"]}))return statusLine.textContent="未授予权限，设置未更改"
  }else await chrome.permissions.remove({permissions:["tabs"]})
  await chrome.storage.local.set({key,domains:key?domains:[]})
  statusLine.textContent=key?"设置已保存":"已断开"
}
el("send").onclick=async()=>{statusLine.textContent=await chrome.runtime.sendMessage("capture")?"已提交到本机，敏感内容会被过滤":"请检查连接、页面类型与连接码"}
