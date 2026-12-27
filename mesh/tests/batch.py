"""Run synthetic jobs over the deployed TLS link and print stage timings (ms)."""
import base64
import csv
import json
import sys
import time
import uuid
from pathlib import Path

from corpus import ROOT, BATCH, oracle
sys.path.insert(0, str(ROOT.parent))
from launch import desktop, STATE


def run():
    client = desktop()
    refs = json.loads((ROOT / "reference.json").read_text(encoding="utf-8"))
    out = csv.writer(sys.stdout, lineterminator="\n")
    out.writerow("file,id,upload_rtt_ms,queue_ms,claim_to_return_ms,compute_ms,verify_ms,to_verified_ms,receipt_lag_ms".split(","))
    for path in sorted(BATCH.glob("*.csv")):
        ref = refs[path.name]
        assert oracle(path) == ref
        data = dict(name=path.name, nonce=uuid.uuid4().hex, sha=ref["sha"],
                    raw=base64.b64encode(path.read_bytes()).decode("ascii"), bound=ref["bound"])
        start = time.monotonic()
        tid = client.call("submit", **data)["id"]
        upload = time.monotonic() - start
        assert client.call("submit", **data)["id"] == tid
        while time.monotonic()-start < 40:
            task = client.call("detail", id=tid)
            if task["witnessed"]:
                break
            time.sleep(.55)
        assert task["witnessed"] and task["state"] == "done", task
        assert task["result"] == ref["result"] and task["sha"] == ref["sha"]
        events = task["events"]
        t = {e["action"]: e["time"] for e in events}
        assert len(t) == len(events) == 5
        compute = next(line.split()[-1] for line in (STATE/"windows.log").read_text().splitlines()
                       if line.startswith("verified "+tid+" "))
        intervals = [upload, t["claimed"]-t["submitted"], t["computed"]-t["claimed"],
                     float(compute)/1000, t["verified"]-t["computed"],
                     t["verified"]-t["submitted"], t["witnessed"]-t["verified"]]
        out.writerow([path.name, tid, *(round(x*1000, 4) for x in intervals)])
        sys.stdout.flush()


if __name__ == "__main__":
    run()
