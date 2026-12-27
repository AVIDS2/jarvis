"""A Windows-only model client. Only allowlisted facts leave the local network."""
import base64
import json
import os
import time
import urllib.request
import urllib.error
from pathlib import Path

from launch import direct
from missions import CATALOG,TOOLS
from stats import digest

ROOT=Path(__file__).resolve().parent
MODEL="deepseek-v4-flash"
RULES="""You plan tool calls, never execute. Respond with a JSON object {"steps":["..."]}.
Inputs are trusted typed facts. Select the shortest safe ordered plan from the supplied tool set.
inspect queries the installed version and Windows project catalog without writes; use it alone for inspection.
For a release require write permission, live Windows worker and foreground phone, otherwise wait alone.
First inspect. If target is not current, export its approved static page from Windows then activate it.
Always finish release by probe (real browser validation). A failed marker, digest or timeout with a previous
verified version overrides initial goal: rollback then probe, do not re-export. For statistics: input gets
the manifest, windows (prefer if live) or edge (requires allow_edge) executes, summary verifies. If no permitted
executor is available wait alone. Never include arguments, prose, user identifiers or URLs."""


def propose(facts):
    # Rebuild the tool inventory after a failed verification. The original
    # deployment authorization does not authorize a second deployment.
    if facts["reason"] in ("marker_mismatch","digest_mismatch","timeout"):
        facts=dict(facts,goal="recover",tools=["probe","rollback"])
    elif facts["goal"]=="inspect":
        facts=dict(facts,tools=["inspect"])
    elif facts["goal"]=="statistics":
        facts=dict(facts,tools=["input","summary","wait"]+
                   (["edge"] if facts["allow_edge"] else [])+
                   (["windows"] if facts["windows"] else []))
    else:
        facts=dict(facts,tools=["inspect","export","activate","probe","wait"])
    return model_steps(facts,facts["tools"])


def model_steps(facts,tools):
    body={"model":MODEL,"thinking":{"type":"disabled"},"temperature":0,"max_tokens":160,
          "response_format":{"type":"json_object"},
          "messages":[{"role":"system","content":RULES},{"role":"user","content":json.dumps(facts)}]}
    req=urllib.request.Request("https://api.deepseek.com/chat/completions",json.dumps(body).encode(),
        {"Authorization":"Bearer "+os.environ["DEEPSEEK_API_KEY"],"Content-Type":"application/json"})
    with urllib.request.urlopen(req,timeout=14) as r:
        content=json.load(r)["choices"][0]["message"]["content"]
    steps=json.loads(content)["steps"]
    if not isinstance(steps,list) or len(steps)>6 or not all(s in tools and s in TOOLS for s in steps):
        raise ValueError("Invalid plan")
    return steps


def local_page(v):
    if v not in CATALOG:
        raise ValueError("Not approved")
    return (ROOT/"showcase"/(v+".html")).read_bytes().replace(b"\r\n",b"\n")


def prepare(job):
    f=job["facts"]
    response=dict(id=job["id"],revision=job["revision"],steps=[])
    try:
        steps=propose(f)
        response["steps"]=steps
        if "inspect" in steps:
            response["catalog"]={v:digest(local_page(v)) for v in CATALOG}
        if "export" in steps and f["write"] and f["goal"]=="publish" and f["windows"] and f["phone"]:
            response["page"]=base64.b64encode(local_page(f["target"])).decode()
    except (OSError,ValueError,KeyError,TypeError,IndexError) as e:
        response.update(steps=[],error=type(e).__name__+str(getattr(e,"code","")))
    return response


def run():
    client=direct("brain")
    while True:
        try:
            job=client.call("think")
            if not job:
                time.sleep(2)
                continue
            answer=prepare(job)
            try:
                status=client.call("decide",**answer)
            except urllib.error.HTTPError as exc:
                if exc.code!=422:
                    raise
                status=client.call("decide",id=job["id"],revision=job["revision"],steps=[],error="invalid_artifact")
            print(job["id"],answer["steps"],answer.get("error",""),status["phase"],flush=True)
        except (OSError,ValueError) as e:
            print("paused",type(e).__name__,getattr(e,"code",""),flush=True)
            time.sleep(4)


if __name__=="__main__":
    run()
