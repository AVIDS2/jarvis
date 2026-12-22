// Opt-in hosted smoke test. Never read or change the normal user.
import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { setTimeout as delay } from "node:timers/promises";
import { MemoryClient } from "mem0ai";

const userId = "jarvis-qa-" + randomUUID();
const filters = { user_id: userId };
const client = new MemoryClient({ apiKey: process.env.MEM0_API_KEY });
const query = "我最喜欢哪种茶？";
const get = async () => (await client.getAll({ filters, pageSize: 30 })).results;
const sample = "我最喜欢喝的是白桃乌龙茶。";
try {
  assert.equal((await get()).length, 0);
  const added = await client.add([{ role: "user", content: sample }], { userId, metadata: { source: userId } });
  console.log("submitted", added.status ?? "ok");
  let found = false;
  for (let i = 0; i < 15 && !found; i++) {
    await delay(2000);
    const start = performance.now();
    const { results } = await client.search(query, { filters, topK: 5 });
    console.log("search ms", Math.round(performance.now() - start), "hits", results.length);
    found = results.some(r => /乌龙|oolong/i.test(r.memory));
  }
  assert.ok(found, "extracted fact not recalled");
  assert.equal((await client.search(query, { filters: {user_id: userId + "-other"}, topK: 5 })).results.length, 0);
  console.log("PASS hosted extraction, recall and isolation");
} finally {
  const items = await get();
  for (const item of items) {
    assert.ok(item.userId === userId || item.user_id === userId || item.metadata?.source === userId);
    await client.delete(item.id);
  }
  assert.equal((await get()).length, 0);
  console.log("cleaned", items.length);
}
