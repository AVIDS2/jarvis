import asyncio
import sys
import unittest
import tempfile
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from standby import Broker,Store,digest


class Model:
    def __init__(self):
        self.inputs=[]
        self.pause=asyncio.Event()
    async def request(self,k,m,send,invoke):
        self.inputs.append(m['messages'])
        await send(dict(text='答复'))
        if len(self.inputs)==1:await self.pause.wait()
        return dict(answer='答复')


class FlowTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/'flow.db'
        self.s=Store(self.path)
        self.addCleanup(self.s.db.close)
        self.model=Model()
        self.b=Broker(self.s,'admin',self.model)
        self.f=self.b.flow
        self.k=digest('one')
        self.other=digest('two')
        for k in (self.k,self.other):
            self.s.manage(dict(op='allow',key=k,voice=True,share=True,fleet=True))
        self.req=dict(owner='vps',nonce='first-row',text='first')
    async def test_concurrent_retry_and_context(self):
        self.assertTrue(self.f.submit(self.k,self.req,'phone'))
        self.assertFalse(self.f.submit(self.k,self.req,'pc'))
        self.f.submit(self.k,dict(self.req,nonce='second-row',text='second'),'pc')
        await asyncio.sleep(.02)
        rows=self.f.view(self.k)['turns']
        self.assertEqual([t['phase'] for t in rows],['running','queued'])
        self.assertEqual(rows[0]['answer'],'答复')
        self.assertFalse(self.f.view(self.other)['turns'])
        self.model.pause.set()
        await self.f.runners[self.k]
        self.assertEqual(len(self.model.inputs),2)
        self.assertEqual([t['content'] for t in self.model.inputs[1][-3:]],['first','答复','second'])
        self.assertEqual([t['source'] for t in self.f.view(self.k)['turns']],['phone','pc'])
        self.assertFalse(self.f.submit(self.k,self.req,'phone'))
    async def test_cancel_and_delete(self):
        self.f.submit(self.k,self.req,'pc')
        await asyncio.sleep(.02)
        self.f.cancel(self.k,'first-row')
        await self.f.runners[self.k]
        self.assertEqual(self.f.view(self.k)['turns'][0]['phase'],'interrupted')
        self.assertFalse(self.b.busy)
        self.s.clear_turns(self.k)
        self.assertFalse(self.f.view(self.k)['turns'])
        self.s.manage(dict(op='revoke',key=self.k))
        with self.assertRaises(PermissionError):self.f.submit(self.k,self.req,'pc')
        self.assertEqual(self.s.db.execute('SELECT COUNT(*) FROM submissions').fetchone()[0],0)
    async def test_receipt_bound_to_site_pair_and_ticket(self):
        self.f.submit(self.k,self.req,'pc')
        await asyncio.sleep(.02)
        q=asyncio.create_task(self.f.exchange(self.k,'pc','first-row',dict(op='start')))
        await asyncio.sleep(.02)
        p=self.f.packet(self.k,'pc')
        r=dict(ticket=p['ticket'],result=dict(type='infer'))
        self.f.packet(self.k,'x3',r)
        self.f.packet(self.other,'pc',r)
        self.f.packet(self.k,'pc',dict(r,ticket='stale'))
        self.assertFalse(q.done())
        self.f.packet(self.k,'pc',r)
        self.assertEqual(await q,r['result'])
        self.model.pause.set()
        await self.f.runners[self.k]
    async def test_no_shared_history_no_submission(self):
        k=digest('private')
        self.s.manage(dict(op='allow',key=k,voice=True,share=False,fleet=True))
        self.assertIsNone(self.f.view(k))
        with self.assertRaises(ValueError):self.f.submit(k,self.req,'pc')
        with self.assertRaises(ValueError):self.f.submit(self.k,dict(self.req,owner='x3'),'pc')
    async def test_process_restart_never_replays_active_actions(self):
        self.f.submit(self.k,self.req,'phone')
        await asyncio.sleep(.02)
        reopened=Store(self.path)
        self.addCleanup(reopened.db.close)
        b=Broker(reopened,'admin',Model())
        self.assertEqual(b.flow.view(self.k)['turns'][0]['phase'],'interrupted')
        self.assertFalse(b.flow.submit(self.k,self.req,'pc'))
        self.model.pause.set()
        await self.f.runners[self.k]
    async def test_old_rows_and_clear_during_generation(self):
        for i in range(8):self.s.remember(self.k,str(i),'yes')
        self.f.submit(self.k,self.req,'phone')
        await asyncio.sleep(.02)
        self.assertEqual(len(self.f.view(self.k)['turns']),8)
        self.s.clear_turns(self.k)
        self.model.pause.set()
        await self.f.runners[self.k]
        self.assertEqual(self.f.view(self.k)['turns'],[])

    async def test_revoke_while_running(self):
        self.f.submit(self.k,self.req,'phone')
        self.f.submit(self.k,dict(self.req,nonce='other-turn'),'pc')
        await asyncio.sleep(.02)
        runner=self.f.runners[self.k]
        self.s.manage(dict(op='revoke',key=self.k))
        await asyncio.wait_for(runner,1)
        self.assertEqual(self.f.rows(self.k),[])
        self.assertNotIn(self.k,self.f.runners)
        self.assertEqual(len(self.model.inputs),1)

    async def test_follow_is_read_only_and_replays_current_snapshot(self):
        async with await asyncio.start_server(self.b.handle,'127.0.0.1',0) as server:
            address=server.sockets[0].getsockname()
            async def connect():
                import json
                r,w=await asyncio.open_connection(*address)
                w.write(json.dumps(dict(op='follow',admin='admin',key=self.k)).encode()+b'\n')
                await w.drain()
                return r,w
            async def view(r):
                import json
                data=json.loads(await asyncio.wait_for(r.readline(),2))
                return data['kernel']['flow']['turns']
            r,w=await connect()
            self.assertFalse(await view(r))
            self.f.submit(self.k,self.req,'phone')
            self.assertEqual((await view(r))[0]['phase'],'queued')
            w.close()
            await w.wait_closed()
            self.model.pause.set()
            await self.f.runners[self.k]
            r,w=await connect()
            self.assertEqual((await view(r))[0]['answer'],'答复')
            w.write(b'{"op":"revoke"}\n')
            await w.drain()
            await asyncio.wait_for(r.read(),2)
            self.assertTrue(self.s.grant(self.k)['voice'])
            w.close()
            await w.wait_closed()
