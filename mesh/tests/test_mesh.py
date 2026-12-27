import base64
import json
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from hub import Hub, Problem
from stats import analyze, digest, report


class Contracts(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.h = Hub(self.path)
        self.admin, self.win, self.vps = [(self.path / (k+".token")).read_text()
                                         for k in ("admin","win","vps")]
        self.user = self.pair()
        self.phone = self.user["token"]
        raw = b"x,y\n1,0\n3,-2\n"
        self.job = dict(name="input.csv", nonce="phone-test-run", sha=digest(raw),
                        raw=base64.b64encode(raw).decode(), bound=1)
        self.rows = analyze(raw, 1)

    def call(self, auth, method, **data):
        return self.h.call("/api/"+method, data, auth)

    def pair(self):
        code = self.call(self.admin, "ticket")["code"]
        return self.call("", "pair", code=code, name="Device")

    def reject(self, status, *args, **kwargs):
        with self.assertRaises(Problem) as cm:
            self.call(*args, **kwargs)
        self.assertEqual(cm.exception.code, status)

    def submit(self):
        return self.call(self.phone, "submit", **self.job)["id"]

    def take(self):
        job = self.call(self.win, "claim")["job"]
        return dict(id=job["id"], generation=job["generation"], sha=job["sha"], result=self.rows)

    def test_known_csv_and_strict_threshold(self):
        self.assertEqual(self.rows, [
            dict(column="x", rows=2, mean=2, min=1, max=3, above=1),
            dict(column="y", rows=2, mean=-1, min=-2, max=0, above=0)])

    def test_bad_input(self):
        for raw in (b"", b"a\n", b"a,a\n1,2", b"name\nNaN", b"a\ninf", b"x\n\xff",
                    b"x,y\n1", b"=SUM(1)\n1", b"x\n1\n"*175000,b"x\n"+b"1\n"*10001):
            with self.assertRaises(ValueError):
                analyze(raw, 0)
        self.reject(422, self.phone, "submit", **dict(self.job, sha="bad"))

    def test_pairing_random_one_use_and_expiry(self):
        code = self.call(self.admin, "ticket")["code"]
        self.call("", "pair", code=code)
        self.reject(401, "", "pair", code=code)
        with patch("hub.time.time", return_value=10):
            code = self.call(self.admin, "ticket")["code"]
        self.reject(401, "", "pair", code=code)

    def test_revoke(self):
        tid = self.submit()
        taken = self.take()
        self.call(self.admin, "device", id=self.user["id"], disable=True)
        self.reject(401, self.phone, "state")
        self.reject(409, self.win, "finish", **taken)
        self.assertEqual("cancelled", self.call(self.admin, "detail", id=tid)["state"])

    def test_isolation(self):
        tid = self.submit()
        other = self.pair()["token"]
        for op in ("detail","download","cancel"):
            self.reject(403, other, op, id=tid)
        self.assertEqual([], self.call(other, "state")["tasks"])
        self.reject(401, "", "state")
        self.reject(403, self.phone, "claim")
        self.reject(403, self.phone, "ticket", role="admin")
        self.reject(403, self.phone, "device", id="win", disable=True)
        self.reject(403, self.vps, "state")
        self.reject(403, self.win, "pending")
        self.reject(403, self.vps, "claim")

    def test_restart(self):
        tid = self.submit()
        self.h = Hub(self.path)
        self.assertEqual(tid, self.submit())
        self.assertEqual(tid, self.take()["id"])

    def test_duplicate_and_conflicting_nonce(self):
        self.assertEqual(self.submit(), self.submit())
        self.reject(409, self.phone, "submit", **dict(self.job, bound=2))

    def test_atomic_concurrent_receipt(self):
        with ThreadPoolExecutor(max_workers=6) as workers:
            self.assertEqual(1,len(set(workers.map(lambda _: self.submit(), range(12)))))
            jobs = list(workers.map(lambda _: self.call(self.win,"claim")["job"],range(12)))
        self.assertEqual(1, sum(j is not None for j in jobs))

    def test_cancel_late(self):
        tid = self.submit()
        data = self.take()
        for _ in range(2):
            self.call(self.phone,"cancel",id=tid)
        self.reject(409,self.win,"finish",**data)
        self.assertIsNone(self.call(self.win,"claim")["job"])

    def test_expired_lease(self):
        tid = self.submit()
        with patch("hub.time.time",return_value=20):
            stale = self.take()
        self.assertEqual("waiting",self.call(self.phone,"detail",id=tid)["state"])
        fresh = self.take()
        self.assertEqual(stale["generation"]+1,fresh["generation"])
        self.reject(409,self.win,"finish",**stale)
        self.call(self.win,"finish",**fresh)

    def test_replay_and_hash(self):
        tid = self.submit()
        d = self.take()
        self.reject(422,self.win,"finish",**dict(d,result=[]))
        self.reject(409,self.win,"finish",**dict(d,sha="different"))
        self.assertEqual(self.call(self.win,"finish",**d), self.call(self.win,"finish",**d))
        receipt = self.call(self.vps, "pending")["receipt"]
        self.assertEqual({"id","checksum"}, set(receipt))
        self.reject(409,self.vps,"ack",id=tid,checksum="other")
        for _ in range(2):
            self.call(self.vps,"ack",**receipt)
        self.assertIsNone(self.call(self.vps,"pending")["receipt"])
        download = self.call(self.phone, "download", id=tid)
        self.assertEqual(receipt["checksum"],digest(download))
        info = self.call(self.phone,"detail",id=tid)
        self.assertEqual(5,len(info["events"]))

    def test_device_age(self):
        with patch("hub.time.time",return_value=10):
            self.call(self.win,"claim")
            self.assertTrue(self.call(self.admin,"state")["devices"][1]["online"])
        self.assertFalse(self.call(self.admin,"state")["devices"][1]["online"])
