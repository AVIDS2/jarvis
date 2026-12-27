import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import test_handoff as setup
from hub import Hub, Problem
from c3_gateway import Stream


class Environment(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.path=Path(d.name)
        self.t=12000
        now=patch("ambient.clock",side_effect=lambda:self.t)
        now.start()
        self.addCleanup(now.stop)
        self.h=Hub(self.path)
        self.key=(self.path/"admin.token").read_text()
        ticket=self.admin("ticket",role="phone")
        self.phone=self.h.call("/api/pair",ticket)["token"]
        self.pid=self.mobile("state")["id"]

    def admin(self,name,**data):
        return self.h.call("/api/"+name,data,self.key)

    def mobile(self,name,**data):
        return self.h.call("/api/"+name,data,self.phone)

    def share(self,on=True):
        self.admin("notebook",op="share",id=self.pid,enabled=on)

    def test_shared_memory_persistence_revision_and_forget(self):
        nid=self.admin("notebook",op="save",text="tea",voice=True)["id"]
        self.assertEqual([],self.mobile("state")["ambient"]["notes"])
        with self.assertRaises(Problem): self.mobile("notebook",op="save",text="hi")
        self.share()
        self.h=Hub(self.path)
        self.assertEqual("tea",self.mobile("state")["ambient"]["notes"][0]["text"])
        with self.assertRaises(Problem): self.mobile("notebook",op="forget",id=nid,revision=1)
        self.admin("notebook",op="save",id=nid,text="coffee",revision=1)
        with self.assertRaises(Problem): self.admin("notebook",op="forget",id=nid,revision=1)
        self.admin("notebook",op="forget",id=nid,revision=2)
        self.assertFalse(self.mobile("state")["ambient"]["notes"])

    def test_permissions(self):
        self.share()
        with self.assertRaises(Problem): self.mobile("notebook",op="save",text="hi",voice=True)
        with self.assertRaises(Problem): self.mobile("sensor",kind="resume")
        with self.assertRaises(Problem): self.mobile("notebook",op="prefs",quiet=True,route="auto")
        self.mobile("notebook",op="save",text="kept")
        self.share(False)
        self.assertFalse(self.mobile("state")["ambient"]["shared"])
        self.assertTrue(self.admin("state")["ambient"]["notes"])

    def test_routing_and_quiet(self):
        self.share()
        nid=self.mobile("notebook",op="save",text="check",minutes=1)["id"]
        self.assertFalse(self.admin("state")["ambient"]["alerts"])
        self.t+=61
        self.mobile("state",visible=True)
        a=self.admin("state",island=True)["ambient"]
        self.assertFalse(a["prompt"])
        self.assertEqual("phone",a["destination"])
        self.assertEqual("check",self.mobile("state")["ambient"]["alerts"][0]["text"])
        self.admin("sensor",boot="abcdef01",seq=1,kind="beat",motion=True)
        self.assertTrue(self.admin("state",island=True)["ambient"]["prompt"])
        self.admin("notebook",op="prefs",route="auto",quiet=True)
        self.assertFalse(self.admin("state",island=True)["ambient"]["prompt"])
        self.mobile("notebook",op="ack",id=nid)
        self.assertFalse(self.admin("state")["ambient"]["alerts"])

    def test_100_presses_duplicates_and_restart(self):
        s=Stream()
        self.assertFalse(s.ingest(b"bad\n",self.admin))
        self.assertTrue(s.ingest(b"J4 01020304 1 beat 0\n",self.admin))
        observed=[]
        for n in range(2,102):
            kind="stop" if n%2 else "resume"
            msg=f"J4 01020304 {n} {kind} 0\r\n".encode()
            self.assertTrue(s.ingest(msg,self.admin))
            self.assertFalse(s.ingest(msg,self.admin))
            self.assertNotIn("command",self.mobile("state")["ambient"])
            a=self.admin("state",island=True)["ambient"]
            self.assertEqual(kind,a["command"]["kind"])
            observed.append(a["command"]["id"])
            self.assertNotIn("command",self.admin("state",island=True)["ambient"])
        self.assertEqual(100,len(set(observed)))
        self.assertTrue(s.ingest(b"J4 55555555 1 beat 0\n",self.admin))
        self.assertFalse(s.ingest(b"J4 01020304 150 stop 0\n",self.admin))
        self.assertFalse(s.ingest(b"J4 01020304 151 beat 0\n",self.admin))
        self.t+=12
        self.assertFalse(self.admin("state")["ambient"]["c3"])
        with self.assertRaises(Problem): s.ingest(b"J4 55555555 2 stop 0\n",self.admin)

    def test_sensor_expiry_and_motion(self):
        self.admin("batch",**setup.request("ambient-check-1"))
        self.admin("sensor",boot="00000001",seq=1,kind="beat",motion=True)
        self.admin("sensor",boot="00000001",seq=2,kind="stop",motion=True)
        self.t+=6
        a=self.admin("state",island=True)["ambient"]
        self.assertNotIn("command",a)
        self.assertEqual("return",a["alerts"][0]["kind"])
        self.assertTrue(a["activity"])
        self.t+=6
        self.assertFalse(self.admin("state")["ambient"]["activity"])

    def test_alert_suppression_and_missing_sensor(self):
        with patch("ambient.board",return_value=dict(soc_c=80,free_mb=100)):
            for _ in range(6):
                self.h.tick()
                self.t+=11
            a=self.admin("state")["ambient"]
            self.assertEqual({"heat","pressure"},{x["kind"] for x in a["alerts"]})
            self.assertEqual(2,len(a["alerts"]))
        with patch("ambient.board",return_value=dict(soc_c=None,free_mb=None)):
            self.h.tick()
            self.assertIsNone(self.admin("state")["ambient"]["soc_c"])

    def test_firmware_button_bounce_and_motion(self):
        import sys
        sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"c3"/"micropython"))
        from controller import Controller
        packets=[]
        device=Controller("1234abcd",lambda a,b:a-b,packets.append)
        device.poll(0,False,False,False)
        for tick in range(5,120001,5):
            n=(tick-5)//1200
            offset=(tick-5)%1200
            pressed=offset<(1000 if n%2 else 120) and offset not in (5,15)
            device.poll(tick,pressed,500<=tick<=800,tick%1000==0 or tick==5)
        self.assertEqual([x.split()[3] for x in packets if x.split()[3] in ("resume","stop")],["resume","stop"]*50)
        self.assertEqual([x.split()[4] for x in packets if "sense" in x],["1","0"])
        self.assertEqual([int(x.split()[2]) for x in packets],list(range(1,len(packets)+1)))
        device.poll(132000,True,False,False)
        device.poll(132100,True,False,False)
        device.poll(132200,False,False,True)
        device.poll(132300,False,False,True)
        self.assertEqual(packets[-1].split()[3],"beat")

    def test_active_desktop_and_lock(self):
        self.share()
        self.mobile("state",visible=True)
        a=self.admin("state",island=True,idle="active")["ambient"]
        self.assertEqual(a["destination"],"desktop")
        a=self.admin("state",island=True,idle="locked")["ambient"]
        self.assertEqual(a["destination"],"phone")
        self.assertFalse(a["prompt"])
        self.t+=15
        self.assertEqual("unknown",self.admin("state")["ambient"]["desktop_state"])
