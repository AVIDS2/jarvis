import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { basename, resolve } from "node:path";

// Use the listing implementation without starting the HTTP server or loading Pi plugins.
const source = readFileSync(new URL("./bridge.mjs", import.meta.url), "utf8");
const listing = source.slice(source.indexOf("function sessionListItem("), source.indexOf("async function createUserSession("));
test("history reads metadata only, respects live edits and invalidates stale rows", async () => {
  const sessions = new Map();
  const id = "jarvis-default";
  let opens = 0, size = 10;
  function manager(label) {
    return {
      getSessionId: () => id, getSessionFile: () => "sample.jsonl",
      getHeader: () => ({id}), getSessionName: () => label,
      getEntries: () => [{type:"message",message:{role:"user",content:"intro"}}],
      getTree() { assert.fail("listing should not build a tree"); },
    };
  }
  const dependencies = {
    sessions, sessionIndex:{[id]:"sample.jsonl"}, userSessionIds:[id], SESSION_ROOT:".", ROOT:".",
    basename, resolve, textFromMessage: m => m.content, defaultSessionName: () => "New",
    SessionManager:{open: () => manager("file" + ++opens)},
    statSync: () => ({isFile:()=>true, size}),
  };
  const list = new Function(...Object.keys(dependencies), listing + "; return listUserSessions;")(...Object.values(dependencies));
  assert.equal((await list())[0].firstMessage, "intro");
  assert.equal((await list())[0].sessionName, "file1");
  size++;
  assert.equal((await list())[0].sessionName, "file2");
  sessions.set(id, {sessionManager:manager("renamed")});
  assert.equal((await list())[0].sessionName, "renamed");
  assert.equal(opens, 2);
});
