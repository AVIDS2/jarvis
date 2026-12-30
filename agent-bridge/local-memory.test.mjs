import test from "node:test";
import assert from "node:assert/strict";
import { EventEmitter } from "node:events";
import { PassThrough } from "node:stream";
import { localMemory } from "./local-memory.mjs";

function fixture(t, syncRequired = () => false) {
  t.mock.timers.enable({apis: ["setTimeout", "setInterval"]});
  const children = [];
  const memory = localMemory(".", "isolated", {
    idleMs: 50, checkMs: 10, syncRequired,
    launch(_path, _args, options) {
      assert.equal(options.env.OPENBLAS_NUM_THREADS, "1");
      const c = new EventEmitter();
      c.stdout = new PassThrough();
      c.stdin = new PassThrough();
      c.reply = obj => c.stdout.write(JSON.stringify(obj) + "\n");
      c.quit = () => { c.stdout.end(); c.emit("close", 0); };
      children.push(c);
      return c;
    }
  });
  t.after(() => { memory.close(); children.at(-1)?.quit(); });
  return {memory, children, tick: n => t.mock.timers.tick(n)};
}

test("empty databases do not reserve a worker for a prewarm", t => {
  const {memory,children}=fixture(t);
  memory.prepare();
  assert.equal(memory.hasStore(),false);
  assert.equal(children.length,0);
});

test("idle workers drain and reopen without racing the store lock", async t => {
  const {memory, children, tick} = fixture(t);
  tick(100);
  assert.equal(children.length, 0);
  memory.start();
  const first = children[0];
  first.reply({ready:true});
  tick(51);
  assert.ok(first.stdin.writableEnded);
  const opening = memory.whenReady();
  assert.equal(children.length, 1);
  first.quit();
  await Promise.resolve();
  assert.equal(children.length, 2);
  children[1].reply({ready:true});
  assert.equal(await opening,true);
  assert.equal(memory.status.ready, true);
  assert.equal(memory.status.failures, 0);
});

test("concurrent cold reads share a worker and a failed start releases both", async t=>{
  const {memory,children}=fixture(t);
  const a=memory.whenReady(), b=memory.whenReady();
  assert.equal(children.length,1);
  children[0].quit();
  assert.deepEqual(await Promise.all([a,b]),[false,false]);
});

test("long memory writes keep the worker alive and reset the idle interval", async t => {
  const {memory, children, tick} = fixture(t);
  memory.start();
  const child = children[0];
  child.reply({ready:true});
  const save = memory.add([{content:"test"}], {userId:"x", metadata:{session_id:"y"}});
  tick(150);
  assert.equal(child.stdin.writableEnded, false);
  child.reply({id:1,results:[]});
  await save;
  tick(45);
  assert.equal(child.stdin.writableEnded, false);
  tick(5);
  assert.ok(child.stdin.writableEnded);
});

test("granting mobile sync wakes an idle worker and pins it until revocation", t => {
  let shared = false;
  const {children,tick} = fixture(t, () => shared);
  shared = true;
  tick(11);
  const child = children[0];
  child.reply({ready:true});
  tick(150);
  assert.equal(child.stdin.writableEnded, false);
  shared = false;
  tick(60);
  assert.ok(child.stdin.writableEnded);
});
