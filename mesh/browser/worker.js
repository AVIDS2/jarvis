async function submit(tab,manual=false){
  const {key,domains=[]}=await chrome.storage.local.get(["key","domains"])
  if(!key||!tab?.url||tab.incognito||!tab.active)return false
  const u=new URL(tab.url)
  if(!["http:","https:"].includes(u.protocol)||u.username||u.password||(!manual&&!domains.includes(u.hostname)))return false
  if(/(?:login|password|checkout|oauth|signin|reset|payment|authorize)/i.test(u.pathname))return false
  let selection=""
  if(manual){
    const [result]=await chrome.scripting.executeScript({target:{tabId:tab.id},func:()=>window.getSelection()?.toString().slice(0,260)||""})
    selection=result.result
    if((await chrome.tabs.get(tab.id)).url!==tab.url)return false
  }
  const response=await fetch("http://127.0.0.1:19449/page",{method:"POST",redirect:"error",credentials:"omit",
    headers:{"Content-Type":"application/json","X-Jarvis":key},
    body:JSON.stringify({url:u.origin,title:tab.title?.slice(0,100)||"",selection})})
  return response.ok
}
chrome.tabs.onUpdated.addListener((id,change,tab)=>{if(change.status==="complete")submit(tab).catch(()=>{})})
chrome.tabs.onActivated.addListener(({tabId})=>chrome.tabs.get(tabId).then(tab=>submit(tab)).catch(()=>{}))
chrome.runtime.onMessage.addListener((m,s,reply)=>{
  if(m!=="capture"||s.id!==chrome.runtime.id)return
  chrome.tabs.query({active:true,currentWindow:true}).then(([tab])=>submit(tab,true)).then(reply,()=>reply(false))
  return true
})
