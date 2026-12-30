// Opt-in, uses a disposable local vector database and paid DeepSeek extraction.
import assert from "node:assert/strict";
import { mkdtempSync, mkdirSync } from "node:fs";
import { resolve } from "node:path";
import { setTimeout as delay } from "node:timers/promises";
import { localMemory } from "./local-memory.mjs";
const root = resolve(import.meta.dirname, "..");
mkdirSync(resolve(root, "runtime"), {recursive:true});
const data = mkdtempSync(resolve(root, "runtime/qa-memory-"));
async function open() {
  const worker = localMemory(root, data);
  worker.start();
  for (let i = 0; i < 300 && !worker.status.ready && !worker.status.failures; ++i) await delay(100);
  assert.ok(worker.status.ready, "local Mem0 not ready");
  return worker;
}
const opts = {userId:"demo",metadata:{session_id:"first"}};
const search = async (w, id) => (await w.search("周日我喜欢去哪里喝什么茶？", {filters:{user_id:id}})).results;
let worker = await open();
try {
  const result = await worker.add([{role:"user",content:"我每周日都会去茶馆喝白桃乌龙茶。"}], opts);
  assert.ok(result.results.length);
  worker.close();
  await delay(1500);
  worker = await open();
  const start = performance.now();
  const items = await search(worker, "demo");
  console.log("first recall ms", Math.round(performance.now()-start));
  assert.ok(items.some(item=>item.memory.includes("白桃")));
  assert.deepEqual(await search(worker, "other"), []);
  const times = [];
  for(let i=0; i<10; i++) {
    const start = performance.now();
    assert.ok((await search(worker,"demo")).length);
    times.push(Math.round(performance.now()-start));
  }
  console.log("PASS restart, isolation and 10 searches (ms)", times.sort((a,b)=>a-b));
} finally {
  worker.close();
}
