// Pi providers omit aborted assistant messages. Do not leave the abandoned
// user request immediately next to a fresh one in the model's input. The
// persisted transcript and any actual tool calls/results remain untouched.
export function modelContext(messages) {
  const result = [];
  for (const message of messages) {
    // UI/audio progress may be persisted between tool calls and results.
    // Providers reject a custom (user) message inside that atomic exchange.
    if (message.role === "custom" && message.customType === "realtime-voice-transcript" &&
        ["tool_acknowledgement","tool_progress"].includes(message.details?.source)) continue;
    if (message.role === "assistant" && message.stopReason === "aborted" &&
        result.at(-1)?.role === "user" && !message.content?.some?.(part => part.type === "toolCall")) {
      result.pop();
      continue;
    }
    result.push(message);
  }
  return result;
}
