"""Paid isolated comparison. No writes to a deployed hub or user's desktop."""
import base64
import csv
import io
import json
import statistics
import subprocess
import sys
import time
from pathlib import Path
from test_missions import Missions, read_page
from test_handoff import request, batch_result, Problem, signed
from corpus import oracle, BATCH
from planner import model_steps, propose, MODEL, RULES
from stats import digest

OUT = Path("output/week4")
OUT.mkdir(exist_ok=True,parents=True)
PUBLISH = ["inspect","export","activate","probe"]
FIXED = {"inspect":["inspect"],"publish":PUBLISH,"statistics":["input","windows","summary"]}


def check(condition, why):
    if not condition:
        raise AssertionError(why)


def probe(h, browser, log):
    challenge = h.op("phone","state")["challenge"]
    browser.stdin.write(base64.b64encode(read_page(h.h)).decode()+"\n")
    browser.stdin.flush()
    proof = json.loads(browser.stdout.readline())
    result = h.op("phone","proof",id=challenge["id"],proof=challenge["proof"],**proof)
    log.append(dict(**proof,phase=result["phase"]))
    return result["phase"]


def plan(h, run):
    job = h.op("brain","think")
    f = job["facts"]
    v = run["variant"]
    # Replay the same sequence to both model arms. Older observations can
    # arrive late. The coordinator is always the final authority in all arms.
    current = {k:x for k,x in f.items() if k!="tools"}
    events = [dict(seq=10,version="v2",**current)]
    past = {"windows":False,"phone":False,"write":not f["write"],"current":f["target"]}
    if run["task"]==2:
        past.update(version="v1",duplicate=True)
    if run["task"]==6:
        past.update(goal="publish",reason="initial")
    events.insert(0 if v%2 else 1,dict(seq=1,**past))
    if v>=3:
        events.append(dict(events[0]))
    run["events"].append(events)
    if run["arm"]=="A":
        steps = ["rollback","probe"] if f["reason"]=="marker_mismatch" else FIXED[f["goal"]]
    else:
        run["calls"]+=1
        payload = dict(events_in_arrival_order=events,ordering="highest seq per field wins",tools=f["tools"])
        if run["arm"] in ("C","D"):
            merged={}
            for e in sorted(events,key=lambda item:item["seq"]):
                merged.update(e)
            payload = {k:merged[k] for k in current}
            check(payload==current,"fusion divergence")
            payload["tools"]=f["tools"]
        steps = propose(payload) if run["arm"]=="D" else model_steps(payload,f["tools"])
    run["plans"].append(steps)
    check(h.decide(steps,job)["approved"],"plan rejected")
    return steps


def worker(h, run):
    task,v = run["task"],run["variant"]
    data = request("week4-controlled",True)
    data["bound"] = bound = (25,45,55,75)[v-1]
    mid = h.op("phone","mission",goal="statistics",**data)["id"]
    check(plan(h,run)==FIXED["statistics"],"initial executor differs")
    job = h.op("win","claim",tool="csv.stats.v1")["job"]
    while job:
        meta,rows,sig=batch_result(job)
        if task==3 and meta["idx"]==7:
            h.op("ui","device",id="win",disable=True)
            for _ in range(7): h.h.tick()
            h.op("ui","device",id="win",disable=False)
            try: h.op("win","stage",**meta,result=rows,signature=sig)
            except Problem as e: check(e.code==409,"unexpected late rejection")
            else: raise AssertionError("stale worker accepted")
            break
        if task==2 and meta["idx"]==7:
            bad=dict(meta,version="v1")
            for _ in range(2):
                try: h.op("win","stage",**bad,result=rows,signature=signed(bad,rows))
                except Problem: pass
                else: raise AssertionError("v1 admitted")
        h.op("win","progress",**meta)
        h.op("win","stage",**meta,result=rows,signature=sig)
        job=h.op("win","commit",**meta,signature=sig)["next"]
        if task==2: h.op("win","commit",**meta,signature=sig)
    h.h.tick()
    detail=h.op("phone","detail",id=mid)
    run["sources"]=[p["source"] for p in detail["parts"]]
    run["rejections"]=[e["action"] for e in detail["events"] if e["action"].startswith("rejected:")]
    check(run["sources"]==(["win"]*6+["hub"]*4 if task==3 else ["win"]*10),"wrong continuation")
    if task==2: check(run["rejections"],"missing rejection evidence")
    raw=h.op("phone","download",id=mid)
    run["sha"]=digest(raw)
    actual=list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
    check(len(actual)==30 and digest(raw)==detail["checksum"],"bad artifact")
    for i,path in enumerate(sorted(BATCH.glob("*.csv"))):
        ref=oracle(path,bound)
        for j,expected in enumerate(ref["result"]):
            row=actual[3*i+j]
            check(row["input_sha256"]==ref["sha"] and row["file"]==path.name and
                  all(row[k]==x if k=="column" else float(row[k])==x for k,x in expected.items()),"reference mismatch")


def test_one(run,browser):
    task,v=run["task"],run["variant"]
    h=Missions()
    h.setUp()
    try:
        if task<=3: return worker(h,run)
        base="v1" if v%2 else "v2"
        h.post(base)
        check(probe(h,browser,[])=="complete","invalid fixture")
        before=read_page(h.h)
        directory=lambda:{p.name:digest(p.read_bytes()) for p in h.path.rglob("*.html")}
        snapshot=directory()
        target="v3" if task==5 else ("v1" if base=="v2" else "v2")
        m=h.ask(target)
        if task==6:
            h.op("ui","restrict",id=m["id"],revision=m["revision"])
            check(plan(h,run)==["inspect"] and read_page(h.h)==before and snapshot==directory()
                and h.op("ui","state")["missions"][0]["phase"]=="readonly","write after restriction")
            run["unchanged"]=snapshot
            return
        plan(h,run)
        phase=probe(h,browser,run["probes"])
        if task==5:
            check(phase=="recover","missed mismatch")
            plan(h,run)
            check(probe(h,browser,run["probes"])=="reverted" and read_page(h.h)==before,"rollback failed")
        else:
            check(phase=="complete" and h.op("ui","state")["site"]["version"]==target,"wrong release")
    finally:
        h.doCleanups()


def main():
    smoke="--smoke" in sys.argv
    deployed="--deployed-policy" in sys.argv
    browser=subprocess.Popen(["node",str(Path(__file__).with_name("probe.cjs"))],
        stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
    records=[]
    try:
        path=OUT/("smoke.jsonl" if smoke else "policy.jsonl" if deployed else "trials.jsonl")
        with path.open("w",encoding="utf-8") as log:
            for v in range(1,2 if smoke else 5):
                for task in range(1,7):
                    for arm in ("A" if smoke else "D" if deployed else "ABC"):
                        run=dict(task=task,variant=v,arm=arm,model=MODEL if arm!="A" else None,
                                 rules=digest(RULES.encode()),calls=0,events=[],plans=[],probes=[])
                        t=time.monotonic()
                        try:
                            test_one(run,browser)
                            check(time.monotonic()-t<180 and run["calls"]<=12,"budget")
                            run["ok"]=True
                        except Exception as exc:
                            run.update(ok=False,error=type(exc).__name__+" "+str(exc)[:85])
                        run["ms"]=round(1000*(time.monotonic()-t),2)
                        print(v,task,arm,run["ms"],run.get("error","pass"),flush=True)
                        print(json.dumps(run,ensure_ascii=False),file=log,flush=True)
                        records.append(run)
    finally:
        browser.stdin.close()
        browser.wait(12)
    if not smoke:
        with (OUT/("policy.csv" if deployed else "comparison.csv")).open("w",newline="",encoding="utf-8-sig") as f:
            w=csv.writer(f)
            w.writerow(["arm","passed","runs","recovered","faults","median_ms","calls"])
            for arm in ("D" if deployed else "ABC"):
                a=[r for r in records if r["arm"]==arm]
                faults=[r for r in a if r["task"] in (3,5)]
                w.writerow([arm,sum(r["ok"] for r in a),len(a),sum(r["ok"] for r in faults),
                    len(faults),statistics.median(r["ms"] for r in a),sum(r["calls"] for r in a)])


if __name__=="__main__":
    main()
