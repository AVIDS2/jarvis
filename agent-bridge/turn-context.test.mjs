import test from "node:test";
import assert from "node:assert/strict";
import { modelContext } from "./turn-context.mjs";
test("spoken progress cannot separate a provider tool result from its call", () => {
  const call={role:"assistant",content:[{type:"toolCall",id:"a"}]};
  const result={role:"toolResult",toolCallId:"a"};
  const ack={role:"custom",customType:"realtime-voice-transcript",details:{source:"tool_acknowledgement"}};
  const saved=[call,ack,result];
  assert.deepEqual(modelContext(saved),[call,result]);
  assert.equal(saved[1],ack);
});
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
