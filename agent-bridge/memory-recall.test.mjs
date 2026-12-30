import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const source = readFileSync(new URL("./bridge.mjs", import.meta.url), "utf8");
const code = source.slice(source.indexOf("const recallStats ="), source.indexOf("// Long-term storage is best-effort"));
const load = new Function("memory", "MEMORY_RECALL_TIMEOUT_MS", code + ";return {recall, recallStats}");

for (const [name, search] of [
  ["errors", async () => { throw new Error("offline"); }],
  ["timeouts", () => new Promise(() => {})],
  ["misses", async () => ({results: {}})],
  ["hits", async () => [{memory: "tea"}]],
]) {
  test("Mem0 " + name + " stay isolated from the session", async () => {
    const {recall, recallStats} = load({search}, 12);
    const text = await recall("test", "qa");
    assert.equal(text.includes("tea"), name === "hits");
    assert.equal(recallStats[name], 1);
  });
}

test("cold local worker searches the first message with a fresh lookup budget", async () => {
  let starts = 0;
  const {recall, recallStats} = load({
    status:{ready:false}, start(){starts++},
    whenReady: () => new Promise(done=>setTimeout(()=>done(true),40)),
    async search(text,{filters}) {
      assert.equal(text,"hello"); assert.equal(filters.user_id,"qa");
      return {results:[{memory:"remember tea"}]};
    }
  }, 10);
  assert.match(await recall("hello", "qa"), /remember tea/);
  assert.equal(starts, 1);
  assert.equal(recallStats.warming, 1);
  assert.equal(recallStats.errors, 0);
  assert.equal(recallStats.timeouts, 0);
});

test("empty stores do not wait, unavailable workers fail open without search", async () => {
  for (const existing of [true,false]) {
    let waited = false;
    const {recall,recallStats} = load({status:{ready:false},hasStore:()=>existing,
      whenReady:async()=>{waited=true;return false},search:()=>assert.fail()}, 90);
    assert.equal(await recall("first","qa"),"");
    assert.equal(waited,existing);
    assert.equal(existing ? recallStats.startupFailures : recallStats.misses,1);
  }
});
