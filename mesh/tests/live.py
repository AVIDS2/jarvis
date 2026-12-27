"""Use only in a test window. Temporarily pauses this mesh's worker and witness."""
import base64
import json
import sys
import time
import uuid
import urllib.error
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from launch import Client, desktop, STATE, PORT
from stats import digest

admin=desktop()
assert all(d["online"] for d in admin.call("state")["devices"] if d["role"] in ("worker","witness"))
ticket=admin.call("ticket", role="phone")
unauth=Client(PORT,STATE/"hub.pem","")
phone=unauth.call("pair",code=ticket["code"],name="验收设备")
client=Client(PORT,STATE/"hub.pem",phone["token"])

def denied(status,fn,*args,**kwargs):
    try:
        fn(*args,**kwargs)
    except urllib.error.HTTPError as e:
        if e.code==status: return
        raise
    raise AssertionError("unexpectedly allowed")

def wait(tid, check, timeout=42):
    start=time.monotonic()
    while time.monotonic()-start<timeout:
        info=client.call("detail",id=tid)
        if check(info): return info
        time.sleep(.75)
    raise TimeoutError(tid)

try:
    denied(401,unauth.call,"state")
    denied(401,unauth.call,"pair",code=ticket["code"])
    denied(403,client.call,"device",id="win",disable=True)
    print("PASS no auth / code replay / role limits",flush=True)
    admin.call("device",id=phone["id"],name="独立测试端")
    assert any(d["name"]=="独立测试端" for d in client.call("state")["devices"])
    raw=b"a,b\n9,-2\n10,3\n11,11\n"
    data=dict(name="acceptance.csv",raw=base64.b64encode(raw).decode(),sha=digest(raw),
              bound=10,nonce=uuid.uuid4().hex)
    denied(422,client.call,"submit",**dict(data,sha="damaged"))
    print("PASS rename and damaged upload",flush=True)
    for d in ["win","vps"]:
        admin.call("device",id=d,disable=True)
    tid=client.call("submit",**data)["id"]
    assert tid==client.call("submit",**data)["id"]
    cancelled=client.call("submit",**dict(data,nonce=uuid.uuid4().hex))["id"]
    client.call("cancel",id=cancelled)
    time.sleep(5)
    assert client.call("detail",id=tid)["state"]=="queued"
    print("PASS queue when worker disabled; retry same id; cancel second task",flush=True)
    admin.call("device",id="win",disable=False)
    info=wait(tid,lambda item:item["state"]=="done")
    assert not info["witnessed"]
    assert [(x["mean"],x["above"]) for x in info["result"]]==[(10,1),(4,1)]
    print("PASS Windows return, verified by X3, VPS unavailable",tid,flush=True)
    admin.call("device",id="vps",disable=False)
    info=wait(tid,lambda item:bool(item["witnessed"]))
    assert len(info["events"])==5
    assert client.call("detail",id=cancelled)["state"]=="cancelled"
    print("PASS VPS caught up, cancelled task stayed cancelled",info["checksum"][:12],flush=True)
finally:
    for d in ["win","vps"]:
        admin.call("device",id=d,disable=False)
    admin.call("device",id=phone["id"],disable=True)
denied(401,client.call,"state")
print("PASS revoked client denied",flush=True)
