"""One ordered manifest per task. A progress report is never a checkpoint."""
import base64
import csv
import io
import json
import math
import re
import secrets

from protocol import clock, event, require
from stats import MAX_BYTES, analyze, digest, parse, report

LEASE = 12
TOOL = "csv.stats.v1"
SCHEMA = """
CREATE TABLE IF NOT EXISTS manifests(
 task TEXT PRIMARY KEY, version TEXT NOT NULL, allow_edge INTEGER NOT NULL,
 tool TEXT NOT NULL, reported INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS parts(
 task TEXT, idx INTEGER, name TEXT, sha TEXT, raw BLOB,
 artifact TEXT, signature TEXT, source TEXT, batch INTEGER, checked INTEGER DEFAULT 0,
 PRIMARY KEY(task, idx));
CREATE TRIGGER IF NOT EXISTS clean_inputs AFTER UPDATE OF raw ON tasks
 WHEN NEW.raw IS NULL BEGIN UPDATE parts SET raw=NULL WHERE task=NEW.id; END;
CREATE INDEX IF NOT EXISTS handoff_queue ON tasks(state,lease);
"""


def pack(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def aggregate(rows, threshold):
    out = io.StringIO(newline="")
    writer = csv.writer(out)
    writer.writerow(["index","file","input_sha256","source","generation","column",
                     "rows","mean","min","max","threshold","above"])
    for part in rows:
        for v in part["result"]:
            writer.writerow([part[k] for k in ("idx","name","sha","source","batch")] +
                            [v[k] for k in ("column","rows","mean","min","max")] +
                            [threshold,v["above"]])
    return out.getvalue().encode("utf-8-sig")


def submit(db, owner, body):
    files, nonce, bound = (body.get(k) for k in ("files","nonce","bound"))
    version, allow = body.get("version"), body.get("allow_edge")
    require(isinstance(files,list) and 2 <= len(files) <= 10, "批量任务需要 2 至 10 份文件")
    require(isinstance(nonce,str) and re.fullmatch(r"[\w-]{12,80}",nonce))
    require(isinstance(version,str) and re.fullmatch(r"[\w.-]{1,32}",version))
    require(type(allow) is bool and type(bound) in (int,float) and 0 <= bound <= 1e12)
    parts, seen, size = [], set(), 0
    for f in files:
        require(isinstance(f,dict))
        name = f.get("name")
        require(isinstance(name,str) and re.fullmatch(r"\w[\w .()-]{0,84}\.csv",name,re.I)
                and name.casefold() not in seen, "文件名需唯一，以文字、数字或下划线开头")
        seen.add(name.casefold())
        require(isinstance(f.get("raw"),str))
        raw = base64.b64decode(f["raw"],validate=True)
        size += len(raw)
        require(size <= MAX_BYTES, "批量文件合计不能超过 512 KiB", 413)
        sha = digest(raw)
        require(sha == f.get("sha"), "输入摘要不匹配", 422)
        parse(raw,bound)
        parts.append((name,sha,raw))
    identity = digest(pack([version, TOOL, float(bound), allow, [p[:2] for p in parts]]).encode())
    prior = db.execute("SELECT id,sha FROM tasks WHERE owner=? AND nonce=?", (owner,nonce)).fetchone()
    if prior:
        require(prior["sha"] == identity, "任务清单或权限冲突", 409)
        return {"id":prior["id"],"duplicate":True}
    require(db.execute("SELECT count(*) FROM tasks WHERE raw IS NOT NULL").fetchone()[0]<32,
            "队列已满",429)
    tid = secrets.token_hex(8)
    db.execute("""INSERT INTO tasks(id,owner,nonce,name,raw,sha,bound,created,state)
                  VALUES(?,?,?,?,?,?,?,?, 'queued')""",
               (tid,owner,nonce,f"批量统计 · {version}",b"",identity,bound,clock()))
    db.execute("INSERT INTO manifests(task,version,allow_edge,tool) VALUES(?,?,?,?)",
               (tid,version,allow,TOOL))
    db.executemany("INSERT INTO parts(task,idx,name,sha,raw) VALUES(?,?,?,?,?)",
                   [(tid,i,*p) for i,p in enumerate(parts,1)])
    event(db,tid,owner,"submitted")
    return {"id":tid}


def lookup(db, tid):
    return db.execute("SELECT * FROM manifests WHERE task=?",(tid,)).fetchone()


def describe(db, data):
    tid = data["id"]
    manifest = lookup(db,tid)
    if not manifest:
        return
    data["manifest"] = dict(manifest)
    data["parts"] = [dict(p) for p in db.execute(
        """SELECT idx,name,sha,source,batch,signature,checked FROM parts
           WHERE task=? ORDER BY idx""",(tid,))]
    if data["state"] == "done":
        # Keep summary lists small. Download uses the full stored report.
        data["result"] = None


def first(db, tid):
    return db.execute("SELECT * FROM parts WHERE task=? AND checked=0 ORDER BY idx LIMIT 1",
                      (tid,)).fetchone()


def identity(job, m, p):
    return dict(id=job["id"], generation=job["generation"], manifest=job["sha"],
                idx=p["idx"], sha=p["sha"], version=m["version"], tool=m["tool"])


def signed(meta, result):
    return digest(pack([meta,result]).encode())


def assignment(db, job, m):
    p = first(db,job["id"])
    if p is None:
        return None
    require(p["raw"] is not None and digest(p["raw"]) == p["sha"] and m["tool"] == TOOL,
            "输入副本或工具版本不匹配",409)
    return dict(**identity(job,m,p), bound=job["bound"],raw=base64.b64encode(p["raw"]).decode())


def finalize(db, job):
    tid = job["id"]
    rows = []
    for part in db.execute("SELECT * FROM parts WHERE task=? ORDER BY idx",(tid,)):
        require(part["checked"], "清单未完成",409)
        row = {k:part[k] for k in ("idx","name","sha","source","batch")}
        rows.append(dict(row,result=json.loads(part["artifact"])))
    checksum = digest(aggregate(rows,job["bound"]))
    db.execute("UPDATE tasks SET state='done',raw=NULL,result=?,checksum=? WHERE id=?",
               (pack(rows),checksum,tid))
    event(db,tid,"hub","verified")


def checkpoint(db, job, idx, reused=False):
    tid = job["id"]
    db.execute("UPDATE parts SET checked=1 WHERE task=? AND idx=?", (tid,idx))
    event(db,tid,"hub",("reused:" if reused else "checked:")+str(idx))
    if not first(db,tid):
        finalize(db,job)
        return True
    return False


def recover(db, job, m):
    # Only an artifact accepted in an earlier authorized lease can be reused.
    tid = job["id"]
    p = first(db,tid)
    if p and p["artifact"]:
        meta = dict(identity(job,m,p),generation=p["batch"])
        try:
            valid = signed(meta,json.loads(p["artifact"])) == p["signature"]
        except (TypeError,ValueError):
            valid = False
        if (valid and p["batch"] <= job["generation"] and p["raw"] is not None
                and digest(p["raw"]) == p["sha"]):
            return checkpoint(db,job,p["idx"],True)
        db.execute("""UPDATE parts SET artifact=NULL,signature=NULL,source=NULL,batch=NULL
                      WHERE task=? AND idx=?""",(tid,p["idx"]))
        event(db,tid,"hub","invalid:"+str(p["idx"]))
    return False


def assign(db, job, m, worker):
    tid = job["id"]
    if recover(db,job,m):
        return None
    db.execute("""UPDATE tasks SET worker=?,generation=generation+1,state='running',lease=?
                  WHERE id=?""",(worker,clock()+LEASE,tid))
    new = db.execute("SELECT * FROM tasks WHERE id=?",(tid,)).fetchone()
    item = assignment(db,new,m)
    event(db,tid,worker,"claimed:"+str(item["idx"]))
    return item


def validate(p, job, m, result):
    require(p["raw"] is not None and digest(p["raw"]) == p["sha"], "输入已变动",409)
    # When edge execution is forbidden, only validate the format and envelope.
    headers, values = parse(p["raw"],job["bound"])
    require(isinstance(result,list) and len(result)==len(headers), "结果列数错误",422)
    for name, col, row in zip(headers,values,result):
        require(isinstance(row,dict) and set(row)=={"rows","column","mean","min","max","above"}
                and row["column"]==name and type(row["rows"]) is int and row["rows"]==len(col)
                and type(row["above"]) is int and 0<=row["above"]<=len(col)
                and all(type(row[k]) in (int,float) and math.isfinite(row[k]) for k in ("mean","min","max"))
                and row["min"]-1e-6 <= row["mean"] <= row["max"]+1e-6, "产物格式不符",422)
    if m["allow_edge"] and job["worker"]=="win":
        require(result==analyze(p["raw"],job["bound"]), "计算结果不一致",422)


def update(db, job, m, who, op, body):
    tid, idx = job["id"],body.get("idx")
    require(type(idx) is int and type(body.get("generation")) is int)
    require(job["worker"]==who and body["generation"]==job["generation"],
            "执行批次已失效",409)
    require(job["state"]=="done" or (job["state"]=="running" and clock()<job["lease"]),
            "租约过期或任务取消",409)
    p = db.execute("SELECT * FROM parts WHERE task=? AND idx=?",(tid,idx)).fetchone()
    require(p is not None)
    meta = identity(job,m,p)
    require(all(body.get(k)==v for k,v in meta.items()) and m["tool"]==TOOL,
            "文件、版本或处理规则冲突",409)
    if op=="stage":
        require(signed(meta,body.get("result"))==body.get("signature"), "产物摘要错误",422)
    if p["checked"] or (op=="stage" and p["artifact"]):
        require(p["batch"]==job["generation"] and p["source"]==who and
                (op=="progress" or body.get("signature")==p["signature"]), "已保存结果冲突",409)
        return {"duplicate":True,"next":assignment(db,job,m)}
    require(first(db,tid)["idx"]==idx, "检查点顺序错误",409)
    if op=="progress":
        if m["reported"]<idx:
            db.execute("UPDATE manifests SET reported=? WHERE task=?",(idx,tid))
            event(db,tid,who,"progress:"+str(idx))
        return {"ok":True}
    if op=="stage":
        validate(p,job,m,body["result"])
        db.execute("""UPDATE parts SET artifact=?,signature=?,source=?,batch=?
                      WHERE task=? AND idx=?""",(pack(body["result"]),body["signature"],who,
                                                job["generation"],tid,idx))
        event(db,tid,who,"stored:"+str(idx))
    else:
        require(p["artifact"] and p["batch"]==job["generation"] and p["source"]==who and
                signed(meta,json.loads(p["artifact"]))==p["signature"]==body.get("signature"),
                "缺少有效产物",409)
        if checkpoint(db,job,idx):
            return {"next":None}
    db.execute("UPDATE tasks SET lease=? WHERE id=?",(clock()+LEASE,tid))
    return {"next":assignment(db,job,m)} if op=="commit" else {"ok":True}


def edge_tick(db):
    """Process at most one file per transaction on the shared board."""
    now = clock()
    job = db.execute("""SELECT t.* FROM tasks t JOIN manifests m ON t.id=m.task
        WHERE m.allow_edge=1 AND m.tool=? AND
        ((t.state='running' AND (t.lease<=? OR t.worker='hub'))
        OR (t.state='queued' AND t.created<=?)) ORDER BY t.created LIMIT 1""",
        (TOOL,now,now-LEASE)).fetchone()
    if not job:
        return False
    tid = job["id"]
    m = lookup(db,tid)
    if job["worker"]!="hub" or job["lease"]<=now:
        if not assign(db,job,m,"hub"):
            return True
        job = db.execute("SELECT * FROM tasks WHERE id=?",(tid,)).fetchone()
    part = first(db,tid)
    require(part["raw"] is not None and digest(part["raw"])==part["sha"], "输入不可用",409)
    meta = identity(job,m,part)
    result = analyze(part["raw"],job["bound"])
    sig = signed(meta,result)
    update(db,job,m,"hub","stage",dict(meta,result=result,signature=sig))
    update(db,job,m,"hub","commit",dict(meta,signature=sig))
    return True
