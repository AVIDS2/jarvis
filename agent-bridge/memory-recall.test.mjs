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
