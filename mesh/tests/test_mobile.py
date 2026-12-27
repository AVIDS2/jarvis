import sys
import asyncio
import json
import tempfile
import time
import unittest
import socket
import threading
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from edge_load import Forecast
from edge import Stream
import mobile
import sensor_wifi

class EdgeTests(unittest.TestCase):
    def test_protocol(self):
        f=bytes.fromhex("aa550101f60000005a1e00008606000017a7d217")
        stream=Stream()
        self.assertFalse(list(stream.feed(b"noise"+f[:-1]+b"\x00"+f[:8])))
        self.assertEqual(list(stream.feed(f[8:]+f)),[246])
        self.assertEqual(stream.errors,1)
    def test_missing(self):
        model=Forecast()
        for t in (0,10,20,30):
            result=model.observe(t,dict(soc_c=65+t/4,free_mb=1200))
        self.assertEqual(result["trend"],"pressure")
        self.assertIsNone(model.observe(100,dict(soc_c=41,free_mb=None))["free_30s"])

    def test_wireless_gate(self):
        events=[]
        def accept(path,**data):
            events.append(data)
            return dict(ok=True)
        for key in (b'bad',b'correct'):
            a,b=socket.socketpair()
            with a,b:
                t=threading.Thread(target=sensor_wifi.session,args=(a,b'correct',accept))
                t.start()
                b.sendall(key+b'\nJ4 0123abcd 1 beat 0\n')
                b.shutdown(socket.SHUT_WR)
                t.join(3)
                self.assertFalse(t.is_alive())
                if key==b'correct': self.assertEqual(b.recv(1),b'+')
        self.assertEqual(len(events),1)

class Access(unittest.TestCase):
    def test_expiry(self):
        with patch.object(mobile,'host',return_value='admin@192.0.2.2'):
            code=mobile.invite(True).split('|')[-1]
            with patch.object(mobile.time,'monotonic',return_value=time.monotonic()+301):
                with self.assertRaises(PermissionError): mobile.pair(code)
            with self.assertRaises(PermissionError):mobile.pair(code)
    def test_voice_opt_in(self):
        with tempfile.TemporaryDirectory() as d, patch.object(mobile,'GRANTS',Path(d)/'db'),patch.object(mobile,'host',return_value='admin@192.0.2.1'),patch.object(mobile,'direct') as admin:
            admin.return_value.call.side_effect=[dict(code='12345678'),dict(role='phone',id='ui-0',token='device')]
            code=mobile.invite().split('|')[-1]
            mobile.pair(code)
            self.assertFalse(next(iter(mobile.grants().values()))['voice'])
            with self.assertRaises(PermissionError):mobile.pair(code)
    def test_audio(self):
        async def events():
            yield json.dumps(dict(type='assistant.audio.chunk',data='AAAAPwAAAL8=',sample_rate=24000))
        output=[]
        async def send(item):output.append(item)
        asyncio.run(mobile.voice_events(events(),send))
        self.assertEqual(mobile.base64.b64decode(output[0]['data']),b'\0@\0\xc0')
