"""The coordinator owns authority and state. Planner output contains tool IDs only."""
import base64
import json
import re
import secrets
from contextlib import closing

import handoff
from protocol import clock, require, event
from stats import digest

CATALOG = {"v1":"112c7b5b84bd98e32421ae0c788053a71126ae82d77406ee50373852ddbe47fc","v2":"9994e45a30d08a8271e632e23a91e30ead765d6150a9b46b62d8245fb0530ea2","v3":"81a8ea53452657c30cff769d0d26807584756b42e6c4be30d26cc834dcc5e7b9"}
SCHEMA = """
CREATE TABLE IF NOT EXISTS missions(id TEXT PRIMARY KEY, owner TEXT, phase TEXT, created REAL, data TEXT);
CREATE TABLE IF NOT EXISTS destination(slot INTEGER PRIMARY KEY, version TEXT, verified INTEGER);
INSERT OR IGNORE INTO destination VALUES(1,'',0);
"""
TERMINAL = {"complete","reverted","failed","cancelled","readonly"}
TOOLS = {"inspect","export","activate","probe","rollback","input","windows","edge","summary","wait"}


def site(db):
    return dict(db.execute("SELECT version,verified FROM destination WHERE slot=1").fetchone())


def save(db,m):
    m["revision"]+=1
    db.execute("INSERT OR REPLACE INTO missions VALUES(?,?,?,?,?)",
               (m["id"],m["owner"],m["phase"],m["created"],json.dumps(m)))


def log(m,actor,action,**evidence):
    m["history"].append(dict(at=clock(),source=actor,action=action,**evidence))


def load(db,mid):
    require(isinstance(mid,str))
    row=db.execute("SELECT data FROM missions WHERE id=?",(mid,)).fetchone()
    require(row,"任务不存在",404)
    return json.loads(row[0])


def path_for(hub,version):
    require(version in CATALOG,"版本未批准",403)
    return hub.root/"showcase"/(CATALOG[version]+".html")


def read_page(hub):
    with hub.lock,closing(hub.connect()) as db:
        version=site(db)["version"]
        if not version:
            return None
        try:
            raw=path_for(hub,version).read_bytes()
        except OSError:
            return None
        return raw if digest(raw)==CATALOG[version] else None


def facts(hub,db,m):
    now=clock()
    devices=db.execute("SELECT id,role FROM devices WHERE revoked=0 AND role IN ('phone','worker')")
    live=[r["id"] for r in devices if now-hub.seen.get(r["id"],-1e12)<16]
    dest=site(db)
    data={"windows":"win" in live,"phone":any(x.startswith("ui-") for x in live),
          "current":dest["version"],"verified":bool(dest["verified"]),
          "target":m["target"],"goal":m["goal"],"allow_edge":m.get("allow_edge",False),
          "rollback":m.get("previous",""),"write":m["write"],"reason":m["reason"],
          "tools":sorted(TOOLS)}
    if m["goal"]=="statistics":
        data["files"]=db.execute("SELECT count(*) FROM parts WHERE task=?",(m["id"],)).fetchone()[0]
    return data


def begin(hub,db,who,role,b):
    goal=b.get("goal")
    require(goal in ("inspect","publish","statistics","draft"))
    require(role in ("admin","phone"),"未授权",403)
    require(goal!="publish" or (role=="admin" and who!="admin" and b.get("confirm") is True),
            "仅已配对管理控制台可确认发布",403)
    target=b.get("target","")
    require(isinstance(target,str) and (target in CATALOG or (target=="" and goal in ("inspect","statistics"))))
    nonce=b.get("nonce")
    require(isinstance(nonce,str) and re.fullmatch(r"[\w-]{12,80}",nonce))
    if goal=="statistics":
        result=handoff.submit(db,who,b)
        mid=result["id"]
        if result.get("duplicate"):
            return load(db,mid)
        db.execute("UPDATE tasks SET state='planning' WHERE id=?",(mid,))
    else:
        mid=digest((who+":"+nonce).encode())[:16]
        prior=db.execute("SELECT data FROM missions WHERE id=?",(mid,)).fetchone()
        if prior:
            old=json.loads(prior[0])
            require(old["target"]==target and old["initial"]==goal,"重复请求冲突",409)
            return old
    m=dict(id=mid,owner=who,goal=goal,initial=goal,target=target,revision=0,
           history=[],created=clock(),phase="draft" if goal=="draft" else "plan",
           write=goal=="publish",reason="initial",allow_edge=goal=="statistics" and b["allow_edge"])
    log(m,"hub","accepted",goal=goal,target=target)
    if goal=="publish":
        authorize(db,m)
    save(db,m)
    return m


def authorize(db,m):
    require(not db.execute("""SELECT 1 FROM missions WHERE id<>? AND phase IN
            ('plan','probe','recover','paused') AND json_extract(data,'$.write')=1""",(m["id"],)).fetchone(),
            "已有发布任务，请先完成或撤销",409)
    previous=site(db)
    m["previous"]=previous["version"] if previous["verified"] else ""
    m["base"]=previous["version"]
    require(m["target"]!="v3" or m["previous"],"故障演练需要已有手机核验版本",409)
    m.update(goal="publish",phase="plan",write=True)
    log(m,"admin","authorized",rollback=m["previous"])


def challenge(db,m,version,restoring=False):
    m.update(phase="probe",expected=version,proof=secrets.token_hex(16),
             deadline=clock()+75,restoring=restoring)
    log(m,"hub","request_probe",version=version)


def switch(hub,db,m,version):
    require(m["write"] and m["goal"]=="publish","只读任务禁止修改",403)
    p=path_for(hub,version)
    require(p.is_file() and digest(p.read_bytes())==CATALOG[version],"页面摘要失效",409)
    db.execute("UPDATE destination SET version=?,verified=0 WHERE slot=1",(version,))
    log(m,"hub","activate" if version==m["target"] else "rollback",version=version,sha=CATALOG[version])


def restore(hub,db,m):
    require(m["reason"] in ("marker_mismatch","timeout","digest_mismatch") and m.get("previous")
            and m["previous"]!=m["target"] and site(db)["version"]==m["target"],"没有可回退的已核验版本",409)
    switch(hub,db,m,m["previous"])
    challenge(db,m,m["previous"],True)


def failed_probe(m,reason):
    m["reason"]=reason
    if not m["restoring"] and m["previous"] and m["previous"]!=m["target"]:
        m.update(phase="recover",deadline=clock()+25)
    else:
        m["phase"]="failed"


def probe(db,m,b,who,role):
    require(role=="phone","仅手机可核验",403)
    require(m["phase"]=="probe" and m["deadline"]>clock() and b.get("proof")==m["proof"]
            and site(db)["version"]==m["expected"],"已过期或版本已切换",409)
    expected=m["expected"]
    sha,marker=b.get("sha"),b.get("marker")
    require(isinstance(sha,str) and re.fullmatch("[a-f0-9]{64}",sha)
            and isinstance(marker,str) and len(marker)<=48)
    reason="digest_mismatch" if sha!=CATALOG[expected] else "marker_mismatch" if marker!=expected else ""
    log(m,"phone","probe",version=expected,sha=sha,marker=marker,ok=not reason,reason=reason,device=who)
    if reason:
        failed_probe(m,reason)
    else:
        db.execute("UPDATE destination SET verified=1 WHERE slot=1")
        m["phase"]="reverted" if m["restoring"] else "complete"
        m["write"]=False
    save(db,m)
    return {"phase":m["phase"]}


def monitor(hub,db):
    for row in db.execute("SELECT data FROM missions WHERE phase IN ('probe','recover','executing')").fetchall():
        m=json.loads(row[0])
        if m["phase"]=="executing":
            job=db.execute("SELECT * FROM tasks WHERE id=?",(m["id"],)).fetchone()
            if job["worker"]=="hub" and m.get("assigned")=="windows":
                parts=db.execute("SELECT idx FROM parts WHERE task=? AND source='hub' ORDER BY idx",(m["id"],)).fetchall()
                if not parts:
                    continue
                m["assigned"]="edge"
                log(m,"hub","replan",reason="lease_expired",tools=["edge","summary"],start=parts[0][0])
            elif job["state"] not in ("done","cancelled"):
                continue
            if job["state"]=="done":
                log(m,"hub","summary",sha=job["checksum"])
                m["phase"]="complete"
            elif job["state"]=="cancelled":
                m["phase"]="cancelled"
        elif clock()<=m["deadline"]:
            continue
        elif m["phase"]=="probe":
            log(m,"hub","timeout")
            failed_probe(m,"timeout")
        else:
            log(m,"hub","replan",reason="planner_timeout",tools=["rollback","probe"])
            restore(hub,db,m)
        save(db,m)


def allowed(m,f,steps):
    if m["goal"]=="inspect":
        return steps==["inspect"]
    if m["goal"]=="statistics":
        return (steps==["input","windows","summary"] and f["windows"] or
                steps==["input","edge","summary"] and m["allow_edge"] or
                steps==["wait"] and not f["windows"])
    if not m["write"]:
        return False
    if m["phase"]=="recover":
        return steps==["rollback","probe"]
    if not f["phone"] or not f["windows"]:
        return steps==["wait"]
    return steps==(["inspect","probe"] if m["target"]==f["current"] else
                   ["inspect","export","activate","probe"])


def decide(hub,db,m,b):
    require(m["phase"] in ("plan","recover") and m["revision"]==b.get("revision"),"计划已失效",409)
    f=facts(hub,db,m)
    steps=b.get("steps")
    require(isinstance(steps,list) and len(steps)<=6 and all(isinstance(v,str) and v in TOOLS for v in steps))
    valid=allowed(m,f,steps)
    log(m,"planner","replan" if m["phase"]=="recover" else "plan",tools=steps,
        approved=valid,facts=f,model="deepseek-v4-flash",error=b.get("error","")[:60])
    if not valid:
        log(m,"hub","rejected",reason="permission_or_precondition")
        if m["phase"]!="recover":
            m["phase"]="paused"
        else:
            restore(hub,db,m)
    elif steps==["wait"]:
        m["phase"]="paused"
        log(m,"hub","waiting",reason="missing_device")
    elif m["goal"]=="statistics":
        m.update(phase="executing",assigned=steps[1])
        tid=m["id"]
        require(db.execute("SELECT state FROM tasks WHERE id=?",(tid,)).fetchone()[0]=="planning",
                "统计任务已取消",409)
        db.execute("UPDATE tasks SET state='queued' WHERE id=?",(tid,))
        if steps[1]=="edge":
            job=db.execute("SELECT * FROM tasks WHERE id=?",(tid,)).fetchone()
            handoff.assign(db,job,handoff.lookup(db,tid),"hub")
        log(m,"hub","dispatch",worker=m["assigned"])
    elif m["phase"]=="recover":
        restore(hub,db,m)
    else:
        version=m["target"]
        catalog=b.get("catalog")
        require(isinstance(catalog,dict) and all(k in CATALOG and v==CATALOG[k] for k,v in catalog.items()),
                "电脑版本清单不匹配",422)
        log(m,"windows","inspect",catalog=catalog,current=f["current"])
        if m["goal"]=="inspect":
            m["phase"]="readonly"
        else:
            require(site(db)["version"]==m["base"] and version in catalog,"发布基线或文件发生变化",409)
            if "activate" in steps:
                raw=base64.b64decode(b.get("page",""),validate=True)
                require(digest(raw)==CATALOG[version],"发布包不在批准清单内",422)
                log(m,"windows","export",version=version,sha=digest(raw))
                p=path_for(hub,version)
                p.parent.mkdir(exist_ok=True,mode=0o700)
                if not p.exists():
                    temp=p.with_suffix(".part")
                    temp.write_bytes(raw)
                    temp.replace(p)
                switch(hub,db,m,version)
            challenge(db,m,version)
    save(db,m)
    return {"phase":m["phase"],"approved":valid}


def view(hub,db,who,role):
    rows=db.execute("""SELECT data FROM missions WHERE owner=? OR ?='admin'
                       ORDER BY created DESC LIMIT 6""",(who,role))
    items=[json.loads(row[0]) for row in rows]
    for m in items:
        m.pop("proof",None)
    proof=None
    if role=="phone":
        pending=db.execute("SELECT data FROM missions WHERE phase='probe' LIMIT 1").fetchone()
        if pending:
            m=json.loads(pending[0])
            proof={k:m[k] for k in ("id","proof","expected","deadline")}
    return {"missions":items,"site":site(db),"challenge":proof,
            "planner":clock()-hub.seen.get("brain",-1e12)<30}


def api(hub,db,who,role,name,b):
    if name=="mission":
        return begin(hub,db,who,role,b)
    if name=="think":
        require(who=="brain","需要规划器",403)
        row=db.execute("""SELECT data FROM missions WHERE phase IN ('recover','plan')
                       ORDER BY phase='recover' DESC,created LIMIT 1""").fetchone()
        if not row:
            return {}
        m=json.loads(row[0])
        return dict(id=m["id"],revision=m["revision"],facts=facts(hub,db,m))
    m=load(db,b.get("id"))
    if name=="decide":
        require(who=="brain","需要规划器",403)
        return decide(hub,db,m,b)
    if name=="proof":
        return probe(db,m,b,who,role)
    require(role=="admin" and who!="admin","请在管理端确认",403)
    require(m["phase"] in ("draft","plan","paused") and m["revision"]==b.get("revision"),
            "操作已失效",409)
    if name=="approve":
        require(m["phase"]=="draft" and b.get("confirm") is True,"缺少发布确认",403)
        authorize(db,m)
    elif name=="restrict":
        require(m["goal"]!="statistics")
        m.update(write=False,phase="plan",goal="inspect",reason="permission_revoked")
        log(m,"admin","restrict")
    elif name=="retry":
        require(m["phase"]=="paused")
        m["phase"]="plan"
        log(m,"admin","retry")
    elif name=="discard":
        m.update(phase="cancelled",write=False)
        db.execute("UPDATE tasks SET state='cancelled',raw=NULL WHERE id=? AND state='planning'",(m["id"],))
        log(m,"admin","cancelled")
    else:
        require(False,"未知操作",404)
    save(db,m)
    return {"phase":m["phase"]}
