// Opt-in paid live acceptance. Use an isolated bridge, user ID and database.
import { spawn } from "node:child_process";
import { randomUUID } from "node:crypto";
import { mkdirSync, mkdtempSync } from "node:fs";
import { resolve } from "node:path";
import { setTimeout as sleep } from "node:timers/promises";
import assert from "node:assert/strict";

const root = resolve(import.meta.dirname, "..");
mkdirSync(resolve(root, "runtime"), { recursive: true });
const data = mkdtempSync(resolve(root, "runtime/accept-memory-"));
const port = 15000 + Math.floor(Math.random() * 10000);
const url = "http://127.0.0.1:" + port;
const user = "qa-" + randomUUID();
const bridge = spawn(process.execPath, ["agent-bridge/bridge.mjs"], {
  cwd: root, windowsHide: true, stdio: "ignore",
  env: { ...process.env, JARVIS_MEMORY_DISABLED: "0", JARVIS_MEMORY_MODE: "local",
    JARVIS_DATA_ROOT: data, JARVIS_MEMORY_PREWARM: "1", JARVIS_VOICE_PROFILE: "streaming", JARVIS_PORT: String(port) }
});
async function health() {
  return (await fetch(url+"/health",{signal:AbortSignal.timeout(1500)})).json();
}
async function until(condition) {
  for(let n=0;n<120;n++) {
    if (bridge.exitCode !== null) throw Error("test bridge exited");
    const state = await health().catch(()=>null);
    if(state && condition(state)) return state;
    await sleep(500);
  }
  throw Error("timed out waiting for local memory");
}
async function ask(id, content) {
  const res = await fetch(url + "/v1/chat/completions", {
    method:"POST", headers:{"content-type":"application/json"},signal:AbortSignal.timeout(60000),
    body:JSON.stringify({session_id:id,user_id:user,stream:true,messages:[{role:"user",content}]})
  });
  assert.equal(res.status,200);
  const events = (await res.text()).split("\n").filter(l=>l.startsWith("data: {")).map(l=>JSON.parse(l.slice(6)));
  assert.ok(!events.some(e=>e.error));
  return events.map(e=>e.choices?.[0]?.delta?.content||"").join("");
}
try {
  await until(s=>s.localMemory?.ready);
  await ask("tea-a","我最喜欢喝白桃乌龙茶，每周日都会去茶馆喝。只回复收到，不使用工具。");
  await until(s=>s.memorySave.lastSavedAt && !s.memorySave.pending);
  const reply = await ask("tea-b","我周日喜欢去茶馆喝什么茶？只回答茶名，不使用工具。");
  const info = await health();
  console.log("recall",info.memoryRecall,"write errors",Boolean(info.memorySave.lastError));
  assert.ok(info.memoryRecall.hits>0);
  assert.match(reply,/白桃.*乌龙/);
  console.log("PASS: recovered the synthetic preference from a different Pi session");
  await until(s=>!s.memorySave.pending);
} finally {
  bridge.kill();
}
