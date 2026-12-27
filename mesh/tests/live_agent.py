"""Opt-in real model acceptance. Run on an idle dedicated mesh, with phone page visible."""
import json
import time
import uuid
from pathlib import Path

from test_handoff import request
from launch import direct,Client,STATE,PORT

OUT=Path("output/week3")
OUT.mkdir(exist_ok=True,parents=True)
root=direct()


def dashboard():
    code=root.call("ticket",role="admin")["code"]
    host=(STATE/"direct.txt").read_text()
    c=Client(PORT,STATE/"hub.pem","",host)
    c.secret=c.call("pair",code=code,name="Week3 QA")["token"]
    return c


def wait(client,m,phases,limit=55):
    until=time.monotonic()+limit
    while time.monotonic()<until:
        now=client.call("state")
        current=next(x for x in now["missions"] if x["id"]==m["id"])
        if current["phase"] in phases:
            return current
        if current["phase"] in ("failed","cancelled","paused"):
            raise AssertionError(current)
        time.sleep(.45)
    raise TimeoutError(m["id"])


def store(name,m):
    (OUT/(name+".json")).write_text(json.dumps(m,ensure_ascii=False,indent=2),encoding="utf-8")
    print(name,m["id"],m["phase"],[(e["source"],e.get("tools"),e.get("approved"))
        for e in m["history"] if "tools" in e],flush=True)


def test_release(c):
    state=c.call("state")
    assert state["site"]=={"version":"v2","verified":1} and state["planner"]
    assert any(d["role"]=="phone" and d["online"] for d in state["devices"])
    m=c.call("mission",goal="publish",target="v3",confirm=True,nonce=uuid.uuid4().hex)
    result=wait(c,m,["reverted"],90)
    store("rollback",result)
    assert any(e["action"]=="replan" and e.get("approved") and e["source"]=="planner"
               for e in result["history"])
    assert [e["ok"] for e in result["history"] if e["action"]=="probe"]==[False,True]
    assert c.call("state")["site"]==state["site"]


def test_readonly(c):
    before=c.call("state")["site"]
    m=c.call("mission",goal="draft",target="v1",nonce=uuid.uuid4().hex)
    c.call("restrict",id=m["id"],revision=m["revision"])
    result=wait(c,m,["readonly"])
    assert all(e["action"] not in ("activate","export","rollback") for e in result["history"])
    assert c.call("state")["site"]==before
    store("readonly",result)


def test_statistics(c):
    assert not any(t["state"] in ("running","waiting","queued","planning") for t in c.call("state")["tasks"])
    assert any(d["id"]=="win" and d["online"] for d in c.call("state")["devices"])
    m=c.call("mission",goal="statistics",**request(uuid.uuid4().hex))
    wait(c,m,["executing"])
    deadline=time.monotonic()+15
    while time.monotonic()<deadline:
        task=c.call("detail",id=m["id"])
        count=sum(p["checked"] for p in task["parts"])
        if count>=1:
            break
        time.sleep(.04)
    assert 1<=count<10
    try:
        root.call("device",id="win",disable=True)
        result=wait(c,m,["complete"])
        task=c.call("detail",id=m["id"])
        result["parts"]=task["parts"]
        assert {p["source"] for p in task["parts"]}=={"win","hub"}
        assert all(p["checked"] for p in task["parts"])
        store("transfer",result)
    finally:
        root.call("device",id="win",disable=False)


if __name__=="__main__":
    import sys
    client=dashboard()
    try:
        {"release":test_release,"readonly":test_readonly,"statistics":test_statistics}[sys.argv[1]](client)
    finally:
        client.call("logout")
