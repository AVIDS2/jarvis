"""Small, single-owner task coordinator. Restrict listeners to configured addresses."""
import argparse
import base64
import json
import os
import re
import secrets
import sqlite3
import ssl
import threading
import time
from collections import deque
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import handoff
import missions
import ambient
from protocol import Problem, require, event, calibrate, clock
from stats import analyze, digest, report

HERE = Path(__file__).resolve().parent
TTL = 16
LEASE = 30
ROLES = {"admin": ["manage", "submit", "read"], "phone": ["submit", "read"],
         "worker": ["csv.stats.v1"], "witness": ["digest.ack.v1"]}
SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS devices(
 id TEXT PRIMARY KEY, role TEXT, name TEXT, secret TEXT UNIQUE, revoked INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS tickets(
 secret TEXT PRIMARY KEY, role TEXT, until REAL);
CREATE TABLE IF NOT EXISTS tasks(
 id TEXT PRIMARY KEY, owner TEXT, nonce TEXT, name TEXT, raw BLOB, sha TEXT,
 bound REAL, created REAL, state TEXT, generation INTEGER DEFAULT 0, lease REAL,
 worker TEXT, result TEXT, checksum TEXT, witnessed REAL, UNIQUE(owner,nonce));
CREATE TABLE IF NOT EXISTS events(
 seq INTEGER PRIMARY KEY, task TEXT, time REAL, device TEXT, action TEXT);
CREATE INDEX IF NOT EXISTS task_events ON events(task,seq);
"""


def token():
    return secrets.token_urlsafe(32)


def key(text):
    return digest(text.encode())


def task_view(db, item):
    data = {k: item[k] for k in ("id", "name", "owner", "sha", "bound", "created", "state",
                                 "generation", "worker", "checksum", "witnessed")}
    if item["state"] == "running" and item["lease"] <= clock():
        data["state"] = "waiting"
    data["result"] = json.loads(item["result"]) if item["result"] else None
    handoff.describe(db, data)
    data["events"] = [dict(r) for r in db.execute(
        "SELECT time,device,action FROM events WHERE task=? ORDER BY seq DESC LIMIT 64",
        (item["id"],))]
    return data


class Hub:
    def __init__(self, root, label="RDK X3"):
        self.root, self.label = root, label
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.path = root / "mesh.sqlite"
        self.lock = threading.RLock()
        self.seen = {}
        self.fails = deque()
        self.ambient = ambient.Ambient()
        with closing(self.connect()) as db, db:
            db.executescript(SCHEMA + handoff.SCHEMA + missions.SCHEMA + ambient.SCHEMA)
            db.execute("DELETE FROM tickets")
            for did, role, name in [("admin", "admin", "控制台"), ("win", "worker", "Windows"),
                                    ("brain", "planner", "规划器"), ("vps", "witness", "VPS · 洛杉矶")]:
                if not db.execute("SELECT id FROM devices WHERE id=?", (did,)).fetchone():
                    secret = token()
                    (root / (did + ".token")).write_text(secret, encoding="ascii")
                    db.execute("INSERT INTO devices VALUES(?,?,?,?,0)", (did, role, name, key(secret)))

    def connect(self):
        db = sqlite3.connect(self.path, timeout=3)
        db.row_factory = sqlite3.Row
        return db

    def tick(self):
        with self.lock, closing(self.connect()) as db, db:
            missions.monitor(self,db)
            self.ambient.tick(db)
            return handoff.edge_tick(db)

    def monitor(self):
        while True:
            try:
                time.sleep(.25 if self.tick() else 1)
            except (sqlite3.Error, Problem, ValueError) as error:
                print("handoff paused:", type(error).__name__, flush=True)
                time.sleep(3)

    def call(self, path, body, bearer=""):
        require(isinstance(body, dict))
        # One short critical section covers selection, ownership and write.
        with self.lock, closing(self.connect()) as db, db:
            now = clock()
            if path == "/api/pair":
                return self.pair(db, body, now)
            node = db.execute("SELECT * FROM devices WHERE secret=? AND revoked=0",
                              (key(bearer),)).fetchone()
            require(node, "设备未配对或已停用", 401)
            who, role = node["id"], node["role"]
            self.seen[who] = now
            if path=="/api/notebook":
                return self.ambient.edit(db,who,role,body)
            if path=="/api/sensor":
                require(who=="admin","仅本机网关可写入",403)
                return self.ambient.serial_event(db,body)
            if path[5:] in ("mission","think","decide","proof","approve","retry","restrict","discard"):
                return missions.api(self,db,who,role,path[5:],body)
            if path == "/api/logout":
                require(who.startswith("ui-"), "仅浏览器可退出", 403)
                # Signing out ends this browser's access. Already submitted work is retained.
                db.execute("UPDATE devices SET revoked=1 WHERE id=?", (who,))
                return {"ok": True}
            if path == "/api/state":
                require(role in ("phone", "admin"), "无查看权限", 403)
                devices = [{"id": "hub", "name": self.label, "role": "hub",
                            "caps": ["task.store", "verify", handoff.TOOL], "online": True, "age": 0}]
                for d in db.execute("SELECT id,role,name,revoked FROM devices WHERE role NOT IN ('admin','planner')"):
                    if d["role"] == "phone" and who != d["id"] and role != "admin":
                        continue
                    if d["revoked"] and (role != "admin" or d["role"] == "phone"):
                        continue
                    age = int(max(0, now - self.seen[d["id"]])) if d["id"] in self.seen else None
                    devices.append({**dict(d), "age": age, "caps": ROLES[d["role"]],
                                    "online": not d["revoked"] and age is not None and age < TTL})
                rows = db.execute("""SELECT id,owner,name,sha,bound,created,state,generation,worker,
                  lease,result,checksum,witnessed FROM tasks WHERE owner=? OR ?='admin'
                  ORDER BY created DESC LIMIT 20""", (who, role))
                return {**missions.view(self,db,who,role), "role": role, "id": who, "devices": devices,
                        "ambient":self.ambient.view(db,who,role,body),
                        "tasks": [task_view(db, r) for r in rows]}
            if path == "/api/ticket":
                require(role == "admin", "需要管理员", 403)
                target = body.get("role", "phone")
                require(target in ("phone", "admin"))
                require(target == "phone" or who == "admin", "仅本机可生成管理码", 403)
                code = str(10000000 + secrets.randbelow(90000000))
                db.execute("DELETE FROM tickets WHERE until<=? OR role=?", (now, target))
                db.execute("INSERT INTO tickets VALUES (?,?,?)", (key(code), target, now+300))
                return {"code": code, "expires": now+300}
            if path == "/api/device":
                require(role == "admin", "需要管理员", 403)
                target = body.get("id")
                require(isinstance(target, str))
                d = db.execute("SELECT role FROM devices WHERE id=?", (target,)).fetchone()
                require(d and d["role"] not in ("admin","planner"), "不能修改该设备", 403)
                if "name" in body:
                    name = body["name"]
                    require(isinstance(name, str) and 1 <= len(name.strip()) <= 30)
                    db.execute("UPDATE devices SET name=? WHERE id=?", (name.strip(), target))
                else:
                    disable = body.get("disable")
                    require(isinstance(disable, bool))
                    require(disable or d["role"] != "phone", "撤销后须重新配对")
                    db.execute("UPDATE devices SET revoked=? WHERE id=?", (int(disable), target))
                    if disable:
                        self.seen.pop(target, None)
                        db.execute("""UPDATE tasks SET lease=0 WHERE state='running'
                                      AND (worker=? OR owner=?)""", (target, target))
                        db.execute("""UPDATE tasks SET state='cancelled',raw=NULL
                                      WHERE state IN ('queued','running','planning') AND owner=?""", (target,))
                        db.execute("UPDATE missions SET phase='cancelled', data=json_set(data,'$.phase','cancelled') WHERE owner=? AND phase IN ('plan','paused','draft','executing')",(target,))
                event(db, None, who, "device.update:" + target)
                return {"ok": True}
            if path == "/api/batch":
                require(role in ("phone","admin"), "无提交权限",403)
                return handoff.submit(db,who,body)
            if path == "/api/submit":
                require(role in ("phone", "admin"), "无提交权限", 403)
                return self.submit(db, who, body, now)
            if path == "/api/claim":
                require(role == "worker", "无执行权限", 403)
                job = db.execute("""SELECT t.* FROM tasks t LEFT JOIN manifests m ON m.task=t.id
                                  WHERE (t.state='queued' OR (t.state='running' AND t.lease<=?))
                                  AND (m.task IS NULL OR ?=m.tool) ORDER BY t.created LIMIT 1""",
                                 (now,body.get("tool",""))).fetchone()
                if not job:
                    return {"job": None}
                manifest = handoff.lookup(db,job["id"])
                if manifest:
                    return {"job":handoff.assign(db,job,manifest,who)}
                generation = job["generation"] + 1
                db.execute("""UPDATE tasks SET state='running',worker=?,generation=?,lease=?
                              WHERE id=?""", (who, generation, now+LEASE, job["id"]))
                event(db, job["id"], who, "claimed")
                return {"job": {"id": job["id"], "generation": generation, "sha": job["sha"],
                                "raw": base64.b64encode(job["raw"]).decode(), "bound": job["bound"]}}
            if path == "/api/pending":
                require(role == "witness", "无回执权限", 403)
                item = db.execute("""SELECT id,checksum FROM tasks WHERE state='done'
                                    AND witnessed IS NULL ORDER BY created LIMIT 1""").fetchone()
                return {"receipt": dict(item) if item else None}
            require(isinstance(body.get("id"), str))
            job = db.execute("SELECT * FROM tasks WHERE id=?", (body["id"],)).fetchone()
            require(job, "无此任务", 404)
            tid = job["id"]
            manifest = handoff.lookup(db,tid)
            if path in ("/api/progress","/api/stage","/api/commit"):
                require(role=="worker" and manifest, "无执行权限",403)
                try:
                    return handoff.update(db,job,manifest,who,path[5:],body)
                except Problem as err:
                    db.rollback()
                    if err.code in (409,422):
                        msg = "rejected:"+err.message
                        if not db.execute("SELECT 1 FROM events WHERE task=? AND action=? AND device=?",
                                          (tid,msg,who)).fetchone():
                            event(db,tid,who,msg)
                            db.commit()
                    raise
            if path == "/api/finish":
                require(not manifest,"批量任务需要逐份提交",409)
                require(role == "worker" and who == job["worker"], "非当前执行端", 403)
                require(job["generation"] == body.get("generation") and
                        body.get("sha") == job["sha"], "输入版本或执行批次已失效", 409)
                if job["state"] == "done":
                    require(body.get("result") == json.loads(job["result"]), "结果冲突", 409)
                    return {"checksum": job["checksum"]}
                require(job["state"] == "running" and now < job["lease"], "已取消或超时", 409)
                # Timestamp receipt before verification. A failed check rolls back the event.
                event(db, tid, who, "computed")
                expected = analyze(job["raw"], job["bound"])
                require(body.get("result") == expected, "结果与输入不符", 422)
                checksum = digest(report(expected, job["bound"]))
                db.execute("""UPDATE tasks SET state='done',result=?,checksum=?,raw=NULL
                            WHERE id=?""", (json.dumps(expected), checksum, tid))
                event(db, tid, "hub", "verified")
                return {"checksum": checksum}
            if path == "/api/ack":
                require(role == "witness", "无回执权限", 403)
                require(job["state"] == "done" and job["checksum"] == body.get("checksum"),
                        "回执摘要不匹配", 409)
                if not job["witnessed"]:
                    db.execute("UPDATE tasks SET witnessed=? WHERE id=?", (now, tid))
                    event(db, tid, who, "witnessed")
                return {"ok": True}
            require(role == "admin" or who == job["owner"], "无权操作其他设备任务", 403)
            if path == "/api/cancel":
                require(job["state"] in ("queued", "running", "planning", "cancelled"), "任务已结束", 409)
                if job["state"] != "cancelled":
                    db.execute("UPDATE tasks SET state='cancelled',raw=NULL WHERE id=?", (tid,))
                    event(db, tid, who, "cancelled")
                    db.execute("UPDATE missions SET phase='cancelled',data=json_set(data,'$.phase','cancelled') WHERE id=?",(tid,))
                return {"ok": True}
            if path == "/api/download":
                require(job["state"] == "done", "暂时没有结果", 409)
                export = handoff.aggregate if manifest else report
                return export(json.loads(job["result"]), job["bound"])
            if path == "/api/detail":
                return task_view(db, job)
            raise Problem(404, "未知操作")

    def pair(self, db, body, now):
        while self.fails and self.fails[0] < now-60:
            self.fails.popleft()
        require(len(self.fails) < 8, "尝试过多，请稍后再试", 429)
        code = key(str(body.get("code")))
        ticket = db.execute("SELECT * FROM tickets WHERE secret=? AND until>?", (code, now)).fetchone()
        if not ticket:
            self.fails.append(now)
            raise Problem(401, "配对码无效或已过期")
        name = body.get("name", "手机")
        require(isinstance(name, str) and 1 <= len(name.strip()) <= 30)
        did = "ui-" + secrets.token_hex(5)
        secret = token()
        db.execute("DELETE FROM tickets WHERE secret=?", (code,))
        db.execute("INSERT INTO devices VALUES (?,?,?,?,0)",
                   (did, ticket["role"], name.strip(), key(secret)))
        self.seen[did] = now
        event(db, None, did, "paired")
        return {"token": secret, "role": ticket["role"], "id": did}

    def submit(self, db, who, body, now):
        name, nonce, bound = body.get("name"), body.get("nonce"), body.get("bound")
        require(isinstance(name, str) and name.lower().endswith(".csv") and 4 < len(name) <= 96)
        require(isinstance(nonce, str) and re.fullmatch(r"[\w-]{12,80}", nonce))
        require(isinstance(body.get("raw"), str))
        raw = base64.b64decode(body["raw"], validate=True)
        sha = digest(raw)
        require(sha == body.get("sha"), "文件摘要不匹配", 422)
        require(type(bound) in (int, float) and 0 <= bound <= 1e12, "阈值无效")
        prior = db.execute("SELECT * FROM tasks WHERE owner=? AND nonce=?", (who, nonce)).fetchone()
        if prior:
            require(prior["sha"] == sha and prior["bound"] == bound and prior["name"] == name,
                    "请求标识冲突", 409)
            return {"id": prior["id"], "duplicate": True}
        require(db.execute("SELECT count(*) FROM tasks WHERE raw IS NOT NULL").fetchone()[0] < 32,
                "队列已满，请稍后重试", 429)
        analyze(raw, bound)
        tid = secrets.token_hex(8)
        db.execute("""INSERT INTO tasks(id,owner,nonce,name,raw,sha,bound,created,state)
                    VALUES(?,?,?,?,?,?,?,?,'queued')""", (tid,who,nonce,name,raw,sha,bound,now))
        event(db, tid, who, "submitted")
        return {"id": tid}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, code, data, mime="application/json; charset=utf-8"):
        if not isinstance(data, bytes):
            data = json.dumps(data, allow_nan=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'")
        if mime.startswith("text/csv"):
            self.send_header("Content-Disposition", 'attachment; filename="summary.csv"')
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path=="/demo":
            raw=missions.read_page(self.server.hub)
            return self.reply(200,raw,"text/html; charset=utf-8") if raw else self.reply(404,{})
        items = {"/": ("index.html", "text/html; charset=utf-8"), "/ui.css": ("ui.css", "text/css"),
                 "/mark.svg": ("mark.svg","image/svg+xml"), "/ui.js": ("ui.js", "text/javascript; charset=utf-8")}
        if self.path not in items:
            return self.reply(404, {})
        name, mime = items[self.path]
        self.reply(200, (HERE / "web" / name).read_bytes(), mime)

    def do_POST(self):
        try:
            origin = self.headers.get("Origin")
            require(origin is None or origin == "https://" + self.headers.get("Host", ""), "来源不符", 403)
            require(self.headers.get_content_type() == "application/json", "请选择 JSON", 415)
            n = int(self.headers.get("Content-Length", "0"))
            require(0 < n <= 730000, "请求过大或为空", 413)
            obj = json.loads(self.rfile.read(n))
            auth = self.headers.get("Authorization", "")
            data = self.server.hub.call(self.path, obj, auth[7:] if auth.startswith("Bearer ") else "")
        except Problem as exc:
            return self.reply(exc.code, {"error": exc.message})
        except (ValueError, TypeError, OverflowError, RecursionError, UnicodeError) as exc:
            message = str(exc) if type(exc) is ValueError and not str(exc).isascii() else "请求格式错误"
            return self.reply(400, {"error": message})
        except sqlite3.Error:
            return self.reply(503, {"error": "存储暂时不可用"})
        if isinstance(data, bytes):
            return self.reply(200, data, "text/csv; charset=utf-8")
        self.reply(200, data)


class Server(ThreadingHTTPServer):
    def process_request_thread(self, request, client_address):
        request.settimeout(8)
        try:
            with self.tls.wrap_socket(request, server_side=True) as conn:
                self.finish_request(conn, client_address)
        except (OSError, ssl.SSLError):
            pass
        finally:
            self.shutdown_request(request)


def server(root, port, label, address="127.0.0.1", hub=None):
    srv = Server((address, port), Handler)
    srv.hub = hub or Hub(root, label)
    srv.tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    srv.tls.load_cert_chain(root / "hub.pem", root / "hub.key")
    return srv


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--port", type=int, default=19443)
    parser.add_argument("--label", default="RDK X3")
    parser.add_argument("--direct")
    parser.add_argument("--epoch",type=float)
    args = parser.parse_args()
    if args.epoch:
        calibrate(args.epoch)
    with server(args.state, args.port, args.label) as app:
        if args.direct:
            direct = server(args.state,args.port,args.label,args.direct,app.hub)
            threading.Thread(target=direct.serve_forever,daemon=True).start()
        threading.Thread(target=app.hub.monitor,daemon=True).start()
        app.serve_forever()
