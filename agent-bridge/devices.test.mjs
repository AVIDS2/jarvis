import {test} from "node:test"
import assert from "node:assert/strict"
import {mkdtempSync,rmSync} from "node:fs"
import {tmpdir} from "node:os"
import {join} from "node:path"
import api from "../mesh/devices.cjs"
const demo={action:"add",kind:"server",name:"Study",user:"reader",host:"study.example.org"}
function registry(t,run){
  const root=mkdtempSync(join(tmpdir(),"qilo-dev-"))
  t.after(()=>rmSync(root,{recursive:true,force:true}))
  return api.registry(root,run)
}
test("only verified hosts appear, no address is returned to Pi",async t=>{
 let offline=false
 const act=registry(t,async(_,args)=>{
   assert.ok(args.includes("StrictHostKeyChecking=yes")&&args.includes("BatchMode=yes"))
   if(offline)throw Error("offline")
   return {stdout:"102400\n4096\n"}
 })
 assert.equal((await act({action:"read"})).length,1)
 const rows=await act(demo)
 assert.equal(rows[1].memoryMiB,4)
 assert.equal(rows[1].diskMiB,100)
 assert.ok(!JSON.stringify(rows).includes(demo.host))
 await assert.rejects(act(demo))
 offline=true
 assert.equal((await act({action:"read"}))[1].online,false)
 assert.equal((await act({action:"remove",id:rows[1].id})).length,1)
 await assert.rejects(act(demo))
 assert.equal((await act({action:"read"})).length,1)
})
test("invalid endpoints are rejected before starting SSH",async t=>{
 let calls=0
 const act=registry(t,async()=>{calls++;return {stdout:"bad"}})
 for(const fields of [{name:"本机"},{host:"-config"},{port:99999},{user:"root x"},{kind:"unknown"}])
   await assert.rejects(act({...demo,...fields}))
 assert.equal(calls,0)
 await assert.rejects(act(demo))
 assert.equal((await act({action:"read"})).length,1)
})
