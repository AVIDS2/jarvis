import test from "node:test"
import assert from "node:assert/strict"
import {mkdtempSync, mkdirSync, rmSync, writeFileSync} from "node:fs"
import {tmpdir} from "node:os"
import {join,dirname} from "node:path"
import pkg from "../../whispera/electron-app/voice-profile.cjs"

function fixture(t) {
  const root=mkdtempSync(join(tmpdir(),"qilo-modes-"))
  t.after(()=>rmSync(root,{recursive:true,force:true}))
  function install(...files) {
    for(const name of files){
      const path=join(root,name)
      mkdirSync(dirname(path),{recursive:true})
      writeFileSync(path,"")
    }
  }
  return {...pkg.profiles(root),install}
}
const python="pipecat-env/Scripts/python.exe"
test("new profiles need only the API runtime and both speech endpoints",t=>{
  const {read,install,save}=fixture(t)
  assert.equal(read().profile,"cloud")
  assert.equal(read().missing.length,3)
  install(python,"cloud.enabled","models/asr.profile")
  assert.deepEqual(read().missing,["语音合成 API"])
  install("models/tts.profile")
  assert.deepEqual(read().missing,[])
  assert.deepEqual(save("balanced").missing,["话轮控制器"])
  install("voice-lab/env/Scripts/python.exe","voice-lab/turn.ready")
  assert.deepEqual(read().missing,[])
  assert.deepEqual(save("local").missing,["本地语音模型"])
  assert.throws(()=>save("unknown"))
  assert.equal(read().profile,"local")
})
test("upgrades keep local or mixed routing until explicitly changed",t=>{
  const {read,install,save}=fixture(t)
  install(python,"streaming.enabled","melo.enabled")
  assert.equal(read().profile,"local")
  install("models/asr.profile")
  assert.equal(read().profile,"custom")
  assert.deepEqual(read().missing,[])
  save("cloud")
  install("models/tts.profile")
  assert.equal(read().profile,"cloud")
  assert.equal(save("local").tts,true)
  assert.equal(read().profile,"local")
})
