import { spawn } from "node:child_process";
import { resolve } from "node:path";
import { createInterface } from "node:readline";
import { existsSync, readFileSync } from "node:fs";
import { homedir } from "node:os";

// A phone can start sharing while the desktop is closed. Keep the existing
// mirror alive for active grants, including the final revocation cleanup.
export function needsMirror(root, dataRoot) {
  if (resolve(root, "runtime") !== resolve(dataRoot) && process.env.JARVIS_MOBILE_SYNC !== "1") return false;
  const read = path => {
    try { return JSON.parse(readFileSync(path, "utf8")); }
    catch (err) { if (err.code !== "ENOENT") throw err; }
  };
  const grants = read(resolve(process.env.LOCALAPPDATA || homedir(), "JarvisMesh/mobile-grants.json"));
  if (Object.values(grants || {}).some(g => g?.mem0 && g.share && g.cloud && !g.retired)) return true;
  return Boolean(read(resolve(dataRoot, "mem0/mobile-index.json"))?.length);
}

export function localMemory(root, dataRoot, {
  idleMs = 300_000, checkMs = 12_000, launch = spawn,
  syncRequired = () => needsMirror(root, dataRoot),
} = {}) {
  let sequence = 0, worker, retryAfter = 0, idle, draining, closed = false;
  const pending = new Map();
  const waiting = new Set();
  const store = resolve(dataRoot, "mem0/vectors/collection/jarvis_v1/storage.sqlite");
  function settleReady(ready) {
    for (const finish of waiting) finish(ready);
  }
  function whenReady(timeout = 8000) {
    if (closed) return Promise.resolve(false);
    start();
    if (status.ready) return Promise.resolve(true);
    if ((!worker && !draining) || waiting.size >= 10) return Promise.resolve(false);
    return new Promise(resolve => {
      function finish(ready) {
        clearTimeout(timer);
        waiting.delete(finish);
        resolve(ready);
      }
      const timer = setTimeout(() => finish(false), timeout);
      waiting.add(finish);
    });
  }
  const status = { ready: false, failures: 0, state: "idle" };
  function retire() {
    clearTimeout(idle);
    if (!worker || draining) return draining;
    status.ready = false;
    status.state = "stopping";
    // EOF drains the Python executors. Never open the same vector store twice.
    draining = new Promise(done => worker.once("close", done));
    worker.stdin.end();
    return draining;
  }
  function arm() {
    clearTimeout(idle);
    if (closed || !status.ready || pending.size) return;
    idle = setTimeout(() => {
      try { if (!syncRequired()) return retire(); }
      catch { /* Recheck after a transient grant file error. */ }
      arm();
    }, idleMs).unref();
  }
  const start = () => {
    if (closed || Date.now() < retryAfter) return;
    if (draining) return draining.then(start);
    if (worker) return arm();
    const child = launch(resolve(root, "runtime/memory-env/Scripts/python.exe"),
      ["-B", "-X", "utf8", resolve(root, "agent-bridge/memory-worker.py"), dataRoot],
      { windowsHide: true, stdio: ["pipe", "pipe", "ignore"],
        env: { ...process.env, OPENBLAS_NUM_THREADS: "1", MKL_NUM_THREADS: "1",
          OMP_NUM_THREADS: "1", RAYON_NUM_THREADS: "2" } });
    worker = child;
    status.state = "starting";
    const fail = () => {
      if (child !== worker) return;
      clearTimeout(idle);
      worker = null;
      status.ready = false;
      status.state = "idle";
      if (!draining) {
        settleReady(false);
        status.failures++;
        retryAfter = Date.now() + 5000;
      }
      draining = null;
      for (const item of pending.values()) item.finish({ error: "Mem0 worker offline" });
    };
    child.on("error", fail);
    child.on("close", fail);
    child.stdin.on("error", fail);
    createInterface({ input: child.stdout }).on("line", line => {
      if (child !== worker) return;
      try {
        const msg = JSON.parse(line);
        if (msg.ready) {
          if (draining) return;
          status.ready = true;
          status.state = "ready";
          settleReady(true);
          arm();
        }
        else pending.get(msg.id)?.finish(msg);
      } catch { status.failures++; }
    });
  };
  function checkMirror() {
    if (!worker && !closed) {
      try { if (syncRequired()) start(); }
      catch { /* Retry on the next sync interval. */ }
    }
  }
  const monitor = setInterval(checkMirror, checkMs).unref();
  checkMirror();
  function prepare() {
    // No semantic search can hit an empty profile. Writes still start the worker.
    if (worker || pending.size || existsSync(store)) start();
    else checkMirror();
  }
  if (process.env.JARVIS_MEMORY_PREWARM === "1") prepare();
  async function send(op, user, text, session) {
    if (draining) await draining;
    if (closed) throw new Error("Local memory closed");
    start();
    return new Promise((resolve, reject) => {
      if (!worker || pending.size >= 10) return reject(new Error("Local memory unavailable"));
      const id = ++sequence;
      clearTimeout(idle);
      const finish = msg => {
        clearTimeout(timer);
        pending.delete(id);
        arm();
        if (msg.error) reject(new Error(msg.error));
        else resolve(msg);
      };
      const timer = setTimeout(() => finish({error: "Mem0 " + op + " timed out"}), op === "add" ? 45000 : 1500);
      pending.set(id, {finish});
      worker.stdin.write(JSON.stringify({id, op, user, text, session}) + "\n");
    });
  }
  return {
    status, start, prepare, whenReady,
    // A new profile has no vectors yet. Never wait for a first-time empty store.
    hasStore: () => existsSync(store) || pending.size > 0 || syncRequired(),
    search: (text, {filters}) => send("search", filters.user_id, text),
    add: (messages, options) => send("add", options.userId, messages[0].content, options.metadata.session_id),
    close() {
      closed = true;
      settleReady(false);
      clearInterval(monitor);
      return retire();
    },
  };
}
