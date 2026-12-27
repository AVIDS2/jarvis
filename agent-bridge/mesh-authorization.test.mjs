import {test} from "node:test";
import assert from "node:assert/strict";
import {allowSample} from "./mesh-authorization.mjs";

test("mesh quantity gate requires an independent positive decision", async () => {
  const answer = text => async () => ({stopReason:"stop",content:[{type:"text",text}]});
  assert.equal(await allowSample({}, "处理十份", undefined, answer("TEN")), true);
  for (const decision of ["DENY", "TEN?", "", "TEN DENY"]) {
    assert.equal(await allowSample({}, "一份", undefined, answer(decision)), false);
  }
  assert.equal(await allowSample({}, "", undefined, answer("TEN")), false);
  assert.equal(await allowSample({}, "十份", AbortSignal.abort(), answer("TEN")), false);
  assert.equal(await allowSample({}, "十份", undefined, async () => {throw new Error()}), false);
});
