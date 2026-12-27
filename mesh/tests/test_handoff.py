from contextlib import closing
import base64
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from corpus import BATCH,ROOT,oracle
sys.path.insert(0,str(ROOT.parent))
from agent import batch_result,run_batch
from hub import Hub,Problem
from stats import digest
from handoff import TOOL,signed


def request(nonce,allow=True):
    files=[]
    for path in sorted(BATCH.glob("*.csv")):
        raw=path.read_bytes()
        files.append(dict(name=path.name,sha=digest(raw),raw=base64.b64encode(raw).decode()))
    return dict(files=files,bound=50,version="v2",allow_edge=allow,nonce=nonce)


class Drop(Exception):
    pass


class Handoff(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)
        self.h=Hub(self.path)
        self.admin=(self.path/"admin.token").read_text()
        self.worker=(self.path/"win.token").read_text()
        self.now=1000
        fake=patch("hub.time.time",side_effect=lambda:self.now)
        fake.start()
        self.addCleanup(fake.stop)

    def api(self,op,**params):
        return self.h.call("/api/"+op,params,self.admin)

    def call(self,op,**params):
        return self.h.call("/api/"+op,params,self.worker)

    def claim(self):
        return self.call("claim",tool=TOOL)["job"]

    def drop(self,phase,allow=True):
        self.req=request("test-handoff-01",allow)
        self.tid=self.api("batch",**self.req)["id"]
        self.assertEqual(self.tid,self.api("batch",**self.req)["id"])
        def interrupt(step,meta,result,sig):
            if step==phase and meta["idx"]==7:
                self.stale=dict(meta,result=result,signature=sig)
                raise Drop()
        with self.assertRaises(Drop):
            run_batch(self,self.claim(),interrupt)
        self.assertFalse(self.h.tick())
        self.now+=13

    def detail(self):
        return self.api("detail",id=self.tid)

    def finish(self,from_idx):
        for _ in range(10):
            if not self.h.tick():
                break
        info=self.detail()
        self.assertEqual(info["state"],"done")
        self.assertEqual([p["idx"] for p in info["parts"] if p["source"]=="hub"],
                         list(range(from_idx,11)))
        self.assertEqual(sum(p["checked"] for p in info["parts"]),10)
        self.assertEqual(digest(self.api("download",id=self.tid)),info["checksum"])
        for _ in range(2):
            with self.assertRaises(Problem) as error:
                self.call("stage",**self.stale)
            self.assertEqual(error.exception.code,409)
        after=self.detail()
        self.assertEqual(info["checksum"],after["checksum"])
        self.assertEqual(1,sum(e["action"].startswith("rejected:") for e in after["events"]))
        with closing(self.h.connect()) as db, db:
            self.assertEqual(0,db.execute("SELECT count(*) FROM parts WHERE raw IS NOT NULL").fetchone()[0])
            rows=json.loads(db.execute("SELECT result FROM tasks").fetchone()[0])
            for part in rows:
                self.assertEqual(part["result"],oracle(BATCH/part["name"])["result"])

    def test_saved_no_ack_restart(self):
        self.drop("stage")
        self.h=Hub(self.path)
        self.finish(8)
        self.assertIn("reused:7",[e["action"] for e in self.detail()["events"]])

    def test_only_progress(self):
        self.drop("progress")
        self.finish(7)

    def test_corrupt_artifact(self):
        self.drop("stage")
        with closing(self.h.connect()) as db, db:
            db.execute("UPDATE parts SET signature='corrupt' WHERE idx=7")
        self.finish(7)

    def test_privacy(self):
        with patch("handoff.analyze",side_effect=AssertionError):
            self.drop("progress",False)
            self.assertFalse(self.h.tick())
            self.assertEqual("waiting",self.detail()["state"])
            self.assertEqual(sum(p["checked"] for p in self.detail()["parts"]),6)
            run_batch(self,self.claim())
            self.assertTrue(all(p["source"]=="win" for p in self.detail()["parts"]))

    def test_cancel_takeover(self):
        self.drop("progress")
        self.h.tick()
        self.api("cancel",id=self.tid)
        self.assertFalse(self.h.tick())
        with self.assertRaises(Problem):
            self.call("stage",**self.stale)
        self.assertEqual("cancelled",self.detail()["state"])

    def test_versions_and_deduplication(self):
        data=request("demo-version-001")
        self.tid=self.api("batch",**data)["id"]
        with self.assertRaises(Problem):
            self.api("batch",**dict(data,allow_edge=False))
        job=self.claim()
        meta,result,sig=batch_result(job)
        for field,value in [("tool","csv.stats.v0"),("version","v1"),
                            ("sha",digest((ROOT/"sensor-07-old.csv").read_bytes())),
                            ("idx",8),("manifest","wrong"),("generation",42)]:
            bad=dict(meta,**{field:value})
            with self.assertRaises(Problem):
                self.call("stage",**bad,result=result,signature=signed(bad,result))
        invalid=[dict(item,mean=0) for item in result]
        with self.assertRaises(Problem):
            self.call("stage",**meta,result=invalid,signature=signed(meta,invalid))
        for op,extra in [("progress",{}),("stage",dict(result=result,signature=sig)),
                         ("commit",dict(signature=sig))]:
            for _ in range(2):
                self.call(op,**meta,**extra)
        info=self.detail()
        self.assertEqual(1,sum(p["checked"] for p in info["parts"]))
        self.assertEqual(1,sum(e["action"]=="checked:1" for e in info["events"]))
