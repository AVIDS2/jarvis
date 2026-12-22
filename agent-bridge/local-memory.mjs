import { spawn } from "node:child_process";
import { resolve } from "node:path";
import { createInterface } from "node:readline";

export function localMemory(root, dataRoot) {
  let sequence = 0, worker, retryAfter = 0;
  const pending = new Map();
  const status = { ready: false, failures: 0 };
  const start = () => {
    if (worker || Date.now() < retryAfter) return;
    const child = spawn(resolve(root, "runtime/memory-env/Scripts/python.exe"),
      ["-X", "utf8", resolve(root, "agent-bridge/memory-worker.py"), dataRoot],
      { windowsHide: true, stdio: ["pipe", "pipe", "ignore"] });
    worker = child;
    const fail = () => {
      if (child !== worker) return;
      worker = null;
      status.ready = false;
      status.failures++;
      retryAfter = Date.now() + 5000;
      for (const item of pending.values()) item.finish({ error: "Mem0 worker offline" });
    };
    child.on("error", fail);
    child.on("close", fail);
    child.stdin.on("error", fail);
    createInterface({ input: child.stdout }).on("line", line => {
      if (child !== worker) return;
      try {
        const msg = JSON.parse(line);
        if (msg.ready) status.ready = true;
        else pending.get(msg.id)?.finish(msg);
      } catch { status.failures++; }
    });
  };
  start();
  function send(op, user, text, session) {
    start();
    return new Promise((resolve, reject) => {
      if (!worker || pending.size >= 10) return reject(new Error("Local memory unavailable"));
      const id = ++sequence;
      const finish = msg => {
        clearTimeout(timer);
        pending.delete(id);
        if (msg.error) reject(new Error(msg.error));
        else resolve(msg);
      };
      const timer = setTimeout(() => finish({error: "Mem0 " + op + " timed out"}), op === "add" ? 45000 : 1500);
      pending.set(id, {finish});
      worker.stdin.write(JSON.stringify({id, op, user, text, session}) + "\n");
    });
  }
  return {
    status, start,
    search: (text, {filters}) => send("search", filters.user_id, text),
    add: (messages, options) => send("add", options.userId, messages[0].content, options.metadata.session_id),
    close: () => worker?.stdin.end(),
  };
}
