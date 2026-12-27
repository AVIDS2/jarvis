import base64
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from test_handoff import request
from hub import Hub,Problem
from missions import CATALOG,read_page
from planner import local_page
from agent import run_batch


class Missions(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)
        self.h=Hub(self.path)
        self.keys={x:(self.path/(x+".token")).read_text() for x in ("admin","brain","win")}
        for role in ("admin","phone"):
            t=self.op("admin","ticket",role=role)
            self.keys["ui" if role=="admin" else "phone"]=self.h.call("/api/pair",t)["token"]
        self.op("win","claim")
        self.op("phone","state")

    def op(self,user,op,**data):
        return self.h.call("/api/"+op,data,self.keys[user])

    def ask(self,v="v1",goal="publish"):
        return self.op("ui","mission",goal=goal,target=v,nonce=uuid.uuid4().hex,confirm=True)

    def decide(self,steps,job=None,page=None):
        j=job or self.op("brain","think")
        data=dict(steps=steps,revision=j["revision"],id=j["id"],catalog=CATALOG)
        if "export" in steps:
            data["page"]=base64.b64encode(page or local_page(j["facts"]["target"])).decode()
        return self.op("brain","decide",**data)

    def post(self,v):
        self.ask(v)
        return self.decide(["inspect","export","activate","probe"])

    def probe(self,v,marker=None,user="phone"):
        c=self.op("phone","state")["challenge"]
        return self.op(user,"proof",id=c["id"],proof=c["proof"],sha=CATALOG[v],marker=marker or v)

    def test_wrong_marker_rollback(self):
        self.post("v1")
        self.assertEqual(self.probe("v1")["phase"],"complete")
        self.post("v3")
        with self.assertRaises(Problem): self.probe("v3",user="ui")
        self.assertEqual(self.probe("v3","test-mismatch")["phase"],"recover")
        self.decide(["rollback","probe"])
        self.assertEqual(read_page(self.h),local_page("v1"))
        self.assertEqual(self.probe("v1")["phase"],"reverted")

    def test_no_overlapping_writers_or_stale_proofs(self):
        self.post("v1")
        with self.assertRaises(Problem): self.ask("v2")
        c=self.op("phone","state")["challenge"]
        self.probe("v1")
        self.post("v2")
        with self.assertRaises(Problem): self.op("phone","proof",**c,marker="v1",sha=CATALOG["v1"])
        self.assertEqual(self.probe("v2")["phase"],"complete")

    def test_revocation_stale_plan_and_invalid_tool(self):
        m=self.ask()
        j=self.op("brain","think")
        self.op("ui","restrict",id=m["id"],revision=m["revision"])
        with self.assertRaises(Problem): self.decide(["inspect","export","activate","probe"],j)
        with self.assertRaises(Problem): self.decide(["shell"])
        self.assertFalse(self.decide(["activate"])["approved"])
        self.assertIsNone(read_page(self.h))
        self.assertFalse((self.path/"showcase").exists())

    def test_damaged_export(self):
        self.ask()
        with self.assertRaises(Problem): self.decide(["inspect","export","activate","probe"],page=b"wrong")
        self.assertIsNone(read_page(self.h))

    def test_no_overprivileged_approval(self):
        for role in ("phone","admin","win"):
            with self.assertRaises(Problem):
                self.op(role,"mission",goal="publish",target="v1",nonce=uuid.uuid4().hex,confirm=True)
        with self.assertRaises(Problem): self.ask("../../data")
        with self.assertRaises(Problem): self.ask("v3")
        draft=self.ask(goal="draft")
        self.assertFalse(self.op("brain","think"))
        self.op("ui","approve",id=draft["id"],revision=draft["revision"],confirm=True)
        self.assertTrue(self.op("brain","think")["facts"]["write"])

    def test_plan_cannot_grant_edge(self):
        data=request(uuid.uuid4().hex,False)
        self.op("phone","mission",goal="statistics",**data)
        self.assertFalse(self.decide(["input","edge","summary"])["approved"])
        self.assertFalse(self.h.tick())

    def test_cancel_plan(self):
        m=self.op("phone","mission",goal="statistics",**request(uuid.uuid4().hex))
        job=self.op("brain","think")
        self.op("phone","cancel",id=m["id"])
        with self.assertRaises(Problem): self.decide(["input","windows","summary"],job)
        self.assertIsNone(self.op("win","claim",tool="csv.stats.v1")["job"])

    def test_timeout_autonomous_rollback(self):
        self.post("v1")
        self.probe("v1")
        self.post("v2")
        with patch("missions.clock",return_value=3e9): self.h.tick()
        with patch("missions.clock",return_value=3e9+30): self.h.tick()
        self.assertEqual(self.probe("v1")["phase"],"reverted")

    def test_live_change_of_executor(self):
        self.op("phone","mission",goal="statistics",**request(uuid.uuid4().hex))
        self.decide(["input","windows","summary"])
        job=self.op("win","claim",tool="csv.stats.v1")["job"]
        self.assertEqual(job["idx"],1)
        self.op("ui","device",id="win",disable=True)
        for _ in range(12): self.h.tick()
        m=self.op("phone","state")["missions"][0]
        self.assertEqual(m["phase"],"complete")
        self.assertEqual(m["history"][-2]["tools"],["edge","summary"])
