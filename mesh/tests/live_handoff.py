"""Use only with the regular Windows worker stopped. No SSH relay required.
Run from project root. A dedicated child exits at the selected protocol boundary.
"""
import csv
import io
import json
import subprocess
import sys
import time
import uuid
import urllib.error
import urllib.request
from pathlib import Path

from test_handoff import request
from corpus import BATCH,oracle
from launch import direct, STATE
from handoff import TOOL
from agent import run_batch
from stats import digest


def worker(tid,phase):
    win=direct("win")
    job=win.call("claim",tool=TOOL)["job"]
    assert job and job["id"]==tid
    def stop(step,meta,result,sig):
        if phase==step and meta["idx"]==7:
            print(json.dumps(dict(meta,signature=sig,result=result)),flush=True)
            sys.exit(77)
    run_batch(win,job,stop)


def test(phase,allow,out):
    admin=direct()
    info=admin.call("state")
    assert not any(x["state"] in ("running","queued","waiting") for x in info["tasks"])
    data=request(uuid.uuid4().hex,allow)
    tid=admin.call("batch",**data)["id"]
    print(phase,allow,tid,flush=True)
    proc=subprocess.run([sys.executable,"-B",__file__,tid,phase],capture_output=True,text=True)
    assert proc.returncode==77,proc.stderr
    stale=json.loads(proc.stdout.splitlines()[-1])
    def detail():
        return admin.call("detail",id=tid)
    before=detail()
    assert before["manifest"]["reported"]==7 and sum(p["checked"] for p in before["parts"])==6
    assert bool(before["parts"][6]["signature"])==(phase=="stage")
    print("child exited, reported=7 checked=6",flush=True)
    deadline=time.monotonic()+45
    while time.monotonic()<deadline:
        info=detail()
        if info["state"]==("done" if allow else "waiting"):
            break
        time.sleep(.7)
    if not allow:
        time.sleep(3)
        info=detail()
        assert info["state"]=="waiting" and sum(p["checked"] for p in info["parts"])==6
        assert not any(p["source"]=="hub" for p in info["parts"])
        print("PASS waiting at 6/10, Windows resumes",flush=True)
        worker(tid,"resume")
    result=detail()
    assert result["state"]=="done"
    for _ in range(2):
        try:
            direct("win").call("stage",**stale)
        except urllib.error.HTTPError as error:
            assert error.code==409
        else:
            raise AssertionError("old lease accepted")
    after=detail()
    assert after["checksum"]==result["checksum"] and after["parts"]==result["parts"]
    assert sum(e["action"].startswith("rejected:") for e in after["events"])==1
    actual=[p["idx"] for p in after["parts"] if p["source"]=="hub"]
    assert actual==(list(range(8 if phase=="stage" else 7,11)) if allow else [])
    req=urllib.request.Request(admin.base+"download",json.dumps({"id":tid}).encode(),
            {"Content-Type":"application/json","Authorization":"Bearer "+admin.secret})
    with admin.open(req,timeout=10) as resp:
        raw=resp.read()
    assert digest(raw)==after["checksum"]
    rows=list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
    assert len(rows)==30 and len({(r["index"],r["column"]) for r in rows})==30
    for i,path in enumerate(sorted(BATCH.glob("*.csv")),1):
        ref=oracle(path)
        for j,r in enumerate(ref["result"]):
            entry=rows[(i-1)*3+j]
            assert entry["file"]==path.name and entry["input_sha256"]==ref["sha"]
            assert all(str(v)==entry[k] for k,v in r.items())
    name=phase if allow else "denied"
    (out/(name+".csv")).write_bytes(raw)
    (out/(name+".json")).write_text(json.dumps(dict(before=before,decision=info,after=after),
                                       ensure_ascii=False,indent=2),encoding="utf-8")
    print("PASS verified=10/10 edge=",actual,"stale=409 twice, audit=1",flush=True)


if __name__=="__main__":
    if len(sys.argv)==3:
        worker(*sys.argv[1:])
    else:
        out=Path("output/week2")
        out.mkdir(exist_ok=True,parents=True)
        for phase,allow in [("stage",True),("progress",True),("progress",False)]:
            test(phase,allow,out)
