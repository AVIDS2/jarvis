import sys
import asyncio
import json
import unittest
from pathlib import Path
from unittest.mock import patch,AsyncMock

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from standby import Store,Broker,digest,LIMIT


class Grants(unittest.TestCase):
    def setUp(self):
        self.store=Store(':memory:')
        self.addCleanup(self.store.db.close)
        self.key=digest('one')
        self.other=digest('two')
        self.store.manage(dict(op='allow',key=self.key,voice=True,share=True))
        self.store.manage(dict(op='allow',key=self.other,voice=False,share=False))

    def test_denied(self):
        with self.assertRaises(PermissionError):
            self.store.state(digest('missing'))
        with self.assertRaises(ValueError):
            self.store.edit(self.other,dict(type='save',text='bad'))
        with self.assertRaises(ValueError):
            self.store.messages(self.other,'no')

    def test_private_and_revoke(self):
        self.store.edit(self.key,dict(type='save',text='note'))
        self.store.remember(self.key,'q','a')
        self.assertFalse(self.store.state(self.other)['notes'])
        self.store.manage(dict(op='revoke',key=self.key))
        with self.assertRaises(PermissionError):
            self.store.messages(self.key,'test')
        for table in ('notes','turns'):
            self.assertEqual(0,self.store.db.execute('SELECT COUNT(*) FROM '+table).fetchone()[0])

    def test_deadline_and_isolation(self):
        with patch('standby.time.time',return_value=40):
            self.store.edit(self.key,dict(type='save',text='test',minutes=1))
            self.assertFalse(self.store.state(self.key)['alerts'])
        with patch('standby.time.time',return_value=100):
            n=self.store.state(self.key)['alerts'][0]
            self.store.edit(self.key,dict(type='ack',id=n['id']))
            self.assertFalse(self.store.state(self.key)['alerts'])
            self.store.edit(self.key,dict(type='forget',id=n['id']))
            self.assertFalse(self.store.state(self.key)['notes'])

    def test_mirror(self):
        fact=dict(id='m'+'7'*32,text='喝茶')
        def sync(key):
            return self.store.manage(dict(op='sync',key=key,facts=[fact]))['notes']
        with self.assertRaises(ValueError): sync(self.other)
        self.assertEqual(sync(self.key)[0]['source'],'mem0')
        self.assertEqual(len(sync(self.key)),1)
        self.assertFalse(self.store.state(self.other)['notes'])
        self.store.edit(self.key,dict(type='forget',id=fact['id']))
        self.assertEqual(sync(self.key),[])
        self.store.manage(dict(op='revoke',key=self.key))
        self.assertEqual(self.store.db.execute('SELECT COUNT(*) FROM mirrors').fetchone()[0],0)

    def test_rate(self):
        with patch('standby.time.time',return_value=60):
            for _ in range(LIMIT):
                self.store.messages(self.key,'ok')
            with self.assertRaises(ValueError):
                self.store.messages(self.key,'excess')
        with patch('standby.time.time',return_value=121):
            self.store.messages(self.key,'again')

    def test_no_memory(self):
        key=digest('three')
        self.store.manage(dict(op='allow',key=key,voice=True,share=False))
        self.store.remember(key,'test','private')
        self.assertEqual(len(self.store.messages(key,'next')),2)

    def test_desktop_to_phone(self):
        self.store.manage(dict(op="save",key=self.key,text="from PC"))
        self.assertEqual(self.store.state(self.key)["notes"][0]["text"],"from PC")
        with self.assertRaises(ValueError):
            self.store.manage(dict(op="save",key=self.other,text="not authorized"))
        self.store.manage(dict(op="check",key=self.key))
        self.store.manage(dict(op="revoke",key=self.key))
        with self.assertRaises(PermissionError):
            self.store.manage(dict(op="check",key=self.key))

    def test_retire_while_board_offline(self):
        import tempfile
        import mobile
        with tempfile.TemporaryDirectory() as folder, patch.object(mobile,"GRANTS",Path(folder)/"phones"), \
             patch.object(mobile,"board_online",False), patch.object(mobile,"direct") as direct:
            mobile.update(self.key,dict(board="phone-id",id="label",cloud="grant",board_token="private"))
            mobile.retire(self.key)
            self.assertEqual(mobile.grants()[self.key],dict(id="phone-id",retired=True))
            direct.assert_not_called()
            with self.assertRaises(PermissionError):
                mobile.enrol_board(self.key,{})
            mobile.cleanup_board(self.key,"phone-id")
            direct.return_value.call.assert_called_once_with("device",id="phone-id",disable=True)
            self.assertFalse(mobile.grants())

    def test_protocol(self):
        async def check():
            pi=AsyncMock()
            pi.request.return_value={'answer':'ok'}
            broker=Broker(self.store,'secret',pi)
            async with await asyncio.start_server(broker.handle,'127.0.0.1',0) as server:
                r,w=await asyncio.open_connection('127.0.0.1',server.sockets[0].getsockname()[1])
                async def send(**m):
                    w.write(json.dumps(m).encode()+b'\n')
                    return json.loads(await r.readline())['type']
                self.assertEqual(await send(token='one'),'cloud')
                self.assertEqual(await send(type='chat',messages=[]),'error')
                self.assertEqual(await send(type='text',text='hello'),'assistant.started')
                self.assertEqual(json.loads(await r.readline())['type'],'assistant.completed')
                self.assertEqual(await send(type='logout'),'revoked')
                w.close()
                await w.wait_closed()
        asyncio.run(check())
