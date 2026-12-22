import test from "node:test";
import assert from "node:assert/strict";
import { modelContext } from "./turn-context.mjs";
test("interruption cannot carry a cancelled request into a subsequent turn", () => {
  const user = {role:"user",content:"story"};
  const cancelled = {role:"assistant",stopReason:"aborted",content:[{type:"text",text:"once"}]};
  const next = {role:"user",content:"new question"};
  const prior = [{role:"user",content:"context"}, {role:"assistant",stopReason:"stop"}];
  const input = [...prior,user,cancelled,next];
  assert.deepEqual(modelContext(input),[...prior,next]);
  assert.equal(input.length,5);
  const withTool = [user,{role:"assistant",stopReason:"toolUse"},{role:"toolResult"},cancelled,next];
  assert.deepEqual(modelContext(withTool),withTool);
});
