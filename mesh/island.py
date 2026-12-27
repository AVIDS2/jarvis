"""Fixed local desktop commands. Do not accept file paths, URLs or free-form speech."""
import base64
import json
import sys
import time
import uuid
from pathlib import Path

from launch import direct
from stats import digest

LABELS={"draft":"待管理端确认","plan":"正在规划","executing":"执行中","paused":"等待重试",
        "recover":"重新规划中","probe":"等待手机核验","complete":"核验完成",
        "reverted":"已回退并复查","failed":"核验失败","readonly":"只读检查完成","cancelled":"已取消"}
GOALS={"inspect":"版本检查","draft":"发布提议","publish":"演示页发布","statistics":"批量统计"}


def run(action,version=""):
    client=direct()
    state=client.call("state",island=action=="desktop",idle=version if action=="desktop" else "")
    ambient=state.get("ambient",{})
    if action=="recall":
        return {"notes":[n["text"] for n in ambient.get("notes",[]) if n["voice"]][:10]}
    if action not in ("status","desktop"):
        body={"nonce":uuid.uuid4().hex}
        if action=="sample":
            files=[]
            folder=Path(__file__).parent/"fixtures"
            references=json.loads((folder/"reference.json").read_text(encoding="utf-8-sig"))
            for i in range(1,11):
                path=folder/"batch"/f"sensor-{i:02}.csv"
                raw=path.read_bytes()
                if digest(raw)!=references[path.name]["sha"]:
                    raise ValueError("Sample manifest mismatch")
                files.append(dict(name=path.name,raw=base64.b64encode(raw).decode(),sha=digest(raw)))
            body.update(goal="statistics",files=files,allow_edge=False,version="v2",bound=50)
        elif action=="draft" and version in ("v1","v2","v3"):
            body.update(goal="draft",target=version)
        elif action=="inspect":
            body.update(goal="inspect")
        else:
            raise ValueError("Unsupported action")
        if not state["planner"] and action!="draft":
            raise ValueError("Planner offline")
        m=client.call("mission",**body)
        if action=="inspect":
            until=time.monotonic()+6
            while time.monotonic()<until and m["phase"]=="plan":
                time.sleep(.45)
                state=client.call("state")
                m=next((entry for entry in state["missions"] if entry["id"]==m["id"]),m)
    else:
        m=next(iter(state.get("missions",[])),None)
    devices=[d for d in state["devices"] if d["online"]]
    site=state["site"]
    summary={"online":len(devices),"total":len(state["devices"]),
             "roles":[d["role"] for d in devices],"planner":state["planner"],
             "version":site["version"] or "未发布","verified":bool(site["verified"])}
    summary["environment"]={k:ambient.get(k) for k in ("soc_c","free_mb","c3","activity","desktop_state","quiet","destination")}
    if action=="desktop" and ambient:
        summary["command"]=ambient.get("command")
        if ambient["prompt"] and ambient["alerts"]:
            alert=ambient["alerts"][0]
            summary["notice"]="有一条到期提醒" if alert["kind"]=="due" else alert["text"]
    if m:
        summary.update(goal=GOALS[m["goal"]],phase=LABELS[m["phase"]],target=m["target"])
        if m["goal"]=="statistics":
            task=client.call("detail",id=m["id"])
            summary.update(checked=sum(p["checked"] for p in task["parts"]),count=len(task["parts"]))
        for entry in m["history"][::-1]:
            if entry["action"]=="inspect":
                summary["available"]=list(entry["catalog"])
                break
    return summary


if __name__=="__main__":
    try:
        print(json.dumps(run(*sys.argv[1:])))
    except (ValueError,OSError,KeyError):
        sys.exit(2)
