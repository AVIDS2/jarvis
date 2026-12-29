// Profile data is copied only at a cold start, before Pi and Mem0 open their files.
const fs=require("node:fs"), p=require("node:path"), crypto=require("node:crypto")
const io=fs.promises
const finalModel="sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2024-07-17"
const entries=["pi-sessions","pi-session-index.json","user-sessions.json","pi-agent","pi-worker-26",
  "tool-controls","mem0","embeddings","asr-stream",finalModel,"vits-melo-tts-zh_en"]
async function safe(dir){
  if(!p.isAbsolute(dir)||dir.startsWith("\\\\")||/[&|%!^;[\]]/.test(dir))throw Error("请选择不含特殊符号的本地目录")
  for(let d=dir;;d=p.dirname(d)){
    const stat=await io.lstat(d)
    if(!stat.isDirectory()||stat.isSymbolicLink())throw Error("目录不可用或经过了链接")
    if(d===p.dirname(d))break
  }
}
async function inventory(root,hash=false){
  const rows=[]
  async function walk(file){
    const src=p.join(root,file),st=await io.lstat(src)
    if(st.isSymbolicLink())throw Error("目录包含链接，无法安全迁移")
    if(st.isDirectory()){
      for(const name of (await io.readdir(src)).sort())await walk(p.join(file,name))
    }else if(st.isFile()){
      let digest=""
      if(hash){
        const h=crypto.createHash("sha256")
        for await(const part of fs.createReadStream(src))h.update(part)
        digest=h.digest("hex")
      }
      rows.push([file,st.size,digest])
    }else throw Error("遇到非常规文件")
  }
  const contents=await io.readdir(root)
  for(const name of entries)if(contents.includes(name))await walk(name)
  return rows
}
function storage(runtime){
  const config=p.join(runtime,"storage.json")
  const read=()=>fs.existsSync(config)?JSON.parse(fs.readFileSync(config,"utf8")):{active:runtime}
  async function save(value){
    const tmp=config+"."+crypto.randomUUID()
    await io.writeFile(tmp,JSON.stringify(value),{flag:"wx"})
    await io.rename(tmp,config)
  }
  async function validate(from,target){
    await safe(from)
    await safe(p.dirname(target))
    const rel=p.relative(from,target)
    if(p.basename(target)!=="Qilo Data" || fs.existsSync(target) ||
       (!p.isAbsolute(rel) && !rel.startsWith(".."+p.sep)))
      throw Error("请选择其他目录，不能覆盖已有 Qilo Data 或嵌套存放")
    const space=await io.statfs(p.dirname(target))
    const bytes=(await inventory(from)).reduce((sum,row)=>sum+row[1],0)
    if(space.bavail*space.bsize<bytes+16*1024*1024)throw Error("目标磁盘可用空间不足")
    return bytes
  }
  return {
    read,validate,
    async plan(target){
      const {active}=read()
      if(target)await validate(active,target)
      await save({active,pending:target||undefined})
    },
    async apply(){
      const {active,pending}=read()
      await safe(active)
      if(active!==runtime&&!fs.existsSync(p.join(active,".qilo-data")))throw Error("数据磁盘不可用")
      if(!pending)return
      try{
        await validate(active,pending)
        const stage=await io.mkdtemp(p.join(p.dirname(pending),".qilo-copy-"))
        const source=await inventory(active,true)
        for(const [name] of source){
          const file=p.join(stage,name)
          await io.mkdir(p.dirname(file),{recursive:true})
          await io.copyFile(p.join(active,name),file,fs.constants.COPYFILE_EXCL)
        }
        if(JSON.stringify(source)!==JSON.stringify(await inventory(stage,true))||
           JSON.stringify(source)!==JSON.stringify(await inventory(active,true)))throw Error("迁移期间源数据发生变化")
        await io.writeFile(p.join(stage,".qilo-data"),"1")
        await io.rename(stage,pending)
        await save({active:pending,backup:active})
      }catch(e){
        await save({active,failed:true})
        console.error("Qilo storage migration failed. Original data retained.",e.code||"check")
      }
    }
  }
}
module.exports={storage}
if(require.main===module)storage(p.resolve(__dirname,"../runtime")).apply().catch(()=>{process.exitCode=1})
