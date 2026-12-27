"""Windows CSV worker and minimal receipt client for a remote Linux endpoint."""
import argparse
import base64
import json
import os
import sqlite3
import ssl
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from stats import analyze, digest, report


class Client:
    def __init__(self, port, certificate, secret, host="127.0.0.1"):
        self.secret = secret
        ctx = ssl.create_default_context(cafile=str(certificate))
        self.base = f"https://{host}:{port}/api/"
        self.open = urllib.request.build_opener(
            urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=ctx)).open

    def call(self, method, **body):
        req = urllib.request.Request(self.base + method, json.dumps(body).encode(),
                                     {"Authorization": "Bearer " + self.secret,
                                      "Content-Type": "application/json"})
        with self.open(req, timeout=8) as r:
            return json.load(r)


def batch_result(job):
    raw = base64.b64decode(job["raw"], validate=True)
    if digest(raw) != job["sha"] or job["tool"] != "csv.stats.v1":
        raise ValueError("Input or tool mismatch")
    meta = {k:v for k,v in job.items() if k not in ("raw","bound")}
    result = analyze(raw,job["bound"])
    packed = json.dumps([meta,result],sort_keys=True,separators=(",",":"),allow_nan=False)
    return meta,result,digest(packed.encode())


def run_batch(client, job, interrupt=None):
    while job:
        meta,result,sig = batch_result(job)
        client.call("progress",**meta)
        if interrupt:
            interrupt("progress",meta,result,sig)
        client.call("stage",**meta,result=result,signature=sig)
        if interrupt:
            interrupt("stage",meta,result,sig)
        job = client.call("commit",**meta,signature=sig)["next"]
        print("checkpoint",meta["id"],meta["idx"],flush=True)


def compute(client):
    job = client.call("claim",tool="csv.stats.v1")["job"]
    if not job:
        return False
    if "manifest" in job:
        run_batch(client,job)
        return True
    raw = base64.b64decode(job["raw"], validate=True)
    if digest(raw) != job["sha"]:
        raise ValueError("Input hash mismatch")
    started = time.perf_counter()
    rows = analyze(raw, job["bound"])
    compute_ms = (time.perf_counter() - started) * 1000
    receipt = client.call("finish", id=job["id"], generation=job["generation"],
                          sha=job["sha"], result=rows)
    if receipt["checksum"] != digest(report(rows, job["bound"])):
        raise ValueError("Result hash mismatch")
    print("verified", job["id"], receipt["checksum"][:12], f"{compute_ms:.4f}", flush=True)
    return True


def witness(client, db):
    item = client.call("pending")["receipt"]
    if not item:
        return False
    with db:
        db.execute("INSERT OR IGNORE INTO receipts VALUES (?,?,?)",
                   (item["id"], item["checksum"], time.time()))
        row = db.execute("SELECT checksum FROM receipts WHERE id=?", (item["id"],)).fetchone()
        if row[0] != item["checksum"]:
            raise ValueError("Conflicting receipt")
    client.call("ack", **item)
    print("recorded", item["id"], item["checksum"][:12], flush=True)
    return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("role", choices=("win", "vps"))
    parser.add_argument("--port", type=int, default=19443)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--stdin-token", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    secret = (sys.stdin.readline() if args.stdin_token else
              (args.state / (args.role + ".token")).read_text()).strip()
    client = Client(args.port, args.state / "hub.pem", secret)
    if args.role == "vps":
        db = sqlite3.connect(args.state / "receipts.sqlite")
        db.execute("CREATE TABLE IF NOT EXISTS receipts(id TEXT PRIMARY KEY, checksum TEXT, seen REAL)")
    retry = 1
    failures = 0
    while True:
        try:
            worked = compute(client) if args.role == "win" else witness(client, db)
            if failures:
                print("reconnected", flush=True)
            retry, failures = 1, 0
            time.sleep(0.1 if worked else (2 if args.role == "win" else 4))
        except (OSError, ValueError, sqlite3.Error) as exc:
            failures += 1
            if failures == 1 or failures % 20 == 0:
                print("retry", type(exc).__name__, getattr(exc, "code", ""), flush=True)
            # A detached SSH session must not leave a remote process retrying forever.
            if failures >= 10 and args.role == "vps":
                sys.exit(1)
            time.sleep(retry)
            retry = min(10, retry*2)
