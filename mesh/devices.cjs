// The registry stores addresses and labels, never passwords or private keys.
const fs=require("node:fs"),path=require("node:path"),os=require("node:os")
const {randomUUID}=require("node:crypto")
const execute=require("node:util").promisify(require("node:child_process").execFile)
const script="LC_ALL=C; export LC_ALL; df -Pk / | awk 'NR==2 {print $4}'; awk '/^MemAvailable:/ {print $2}' /proc/meminfo"
function clean(x){
 const name=String(x.name||"").trim(),host=String(x.host||"").trim().toLowerCase(),user=String(x.user||"").trim()
 const port=Number(x.port||22)
 if(name==="本机"||!/^[\p{L}\p{N} _.-]{1,30}$/u.test(name)||!["server","board","computer"].includes(x.kind)||
 !/^[a-z0-9][a-z0-9.-]{0,251}$/.test(host)||!/^[a-z_][a-z0-9_-]{0,31}$/i.test(user)||!Number.isInteger(port)||port<1||port>65535)
 throw Error("请检查设备名、主机地址、SSH 用户和端口")
 return {name,host,user,port,kind:x.kind,direct:x.direct===true||x.direct==="on"}
}
async function probe(entry,run=execute){
 const d=clean(entry)
 const exe=process.platform==="win32"?path.join(process.env.SystemRoot,"System32","OpenSSH","ssh.exe"):"ssh"
 const bind=[]
 if(d.direct){
  const ip=Object.entries(os.networkInterfaces()).filter(([name])=>/^(WLAN|Wi-Fi|Ethernet|以太网|无线局域网)/i.test(name))
    .flatMap(([,ips])=>ips||[]).find(n=>!n.internal&&n.family==="IPv4"&&!/^(169\.254|198\.1[89])\./.test(n.address))
  if(!ip)throw Error("没有可用物理网卡")
  bind.push("-b",ip.address)
 }
 const {stdout}=await run(exe,["-T",...bind,"-o","BatchMode=yes","-o","StrictHostKeyChecking=yes","-o","ClearAllForwardings=yes","-o","ForwardAgent=no","-o","ProxyCommand=none","-o","ProxyJump=none","-o","ConnectTimeout=4","-p",String(d.port),d.user+"@"+d.host,script],{timeout:6500,windowsHide:true,maxBuffer:8192})
 if(!/^\d+\s+\d+$/.test(stdout.trim()))throw Error("无法读取 Linux 资源")
 const [disk,memory]=stdout.trim().split(/\s+/).map(Number)
 if(![disk,memory].every(Number.isSafeInteger))throw Error("无效读数")
 return {diskMiB:Math.floor(disk/1024),memoryMiB:Math.floor(memory/1024),time:Date.now()}
}
function registry(root=process.env.QILO_TEST_PROFILE||path.join(__dirname,"../runtime"),run=execute){
 const file=path.join(root,"user-devices.json")
 const read=()=>fs.existsSync(file)?JSON.parse(fs.readFileSync(file,"utf8")):[]
 const save=items=>{
  fs.mkdirSync(root,{recursive:true})
  const temp=file+"."+randomUUID()
  fs.writeFileSync(temp,JSON.stringify(items),{mode:0o600})
  fs.renameSync(temp,file)
 }
 return async input=>{
  if(input.action==="add"){
   const d=clean(input)
   try{await probe(d,run)}catch{throw Error("未能连接。请确认本机已信任主机，且 SSH 密钥可免密登录 Linux。")}
   const items=read()
   if(items.some(x=>x.name===d.name||(x.host===d.host&&x.port===d.port)))throw Error("名称或主机已添加")
   save([...items,{...d,id:randomUUID()}])
  }else if(input.action==="remove")save(read().filter(x=>x.id!==input.id))
  else if(input.action!=="read")throw Error("不支持此操作")
  const items=read()
  const results=[]
  for(let i=0;i<items.length;i+=4)results.push(...await Promise.all(items.slice(i,i+4).map(async x=>{
   const base={name:x.name,kind:x.kind,id:x.id}
   try{return {...base,online:true,...await probe(x,run)}}catch{return {...base,online:false}}
  })))
  const disk=fs.statfsSync(__dirname)
  return [{name:"本机",kind:"computer",id:"local",online:true,diskMiB:Math.floor(disk.bavail*disk.bsize/1048576),memoryMiB:Math.floor(os.freemem()/1048576),time:Date.now()},...results]
 }
}
module.exports={registry}
if(require.main===module)registry()({action:"read"}).then(x=>console.log(JSON.stringify(x)))
