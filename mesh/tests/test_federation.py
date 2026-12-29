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
        self.assertEqual(len(self.f.view(self.k)['turns']),9)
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

    async def test_history_paging_compaction_and_forget(self):
        for i in range(54):self.s.remember(self.k,str(i),'旧消息 '*180)
        latest=self.f.view(self.k)
        page=self.f.view(self.k,latest['before'])
        self.assertEqual(page['turns'][-1]['seq']+1,latest['turns'][0]['seq'])
        self.assertFalse(self.f.view(self.other,latest['before'])['turns'])
        self.assertEqual(len(self.s.messages(self.k,'check')),110)
        async def request(k,m,*args):
            if m['type']=='compact':
                self.assertEqual(len(m['messages']),108)
                return dict(through=m['messages'][49]['seq'],text='最早代号白鹭')
            self.assertTrue(any('白鹭' in item['content'] for item in m['messages']))
            self.assertEqual(m['messages'][-3]['content'],'53')
            return dict(answer='ok')
        self.b.pi.request=request
        self.f.submit(self.k,self.req,'pc')
        await self.f.runners[self.k]
        self.assertEqual(self.s.checkpoint(self.k)[0],25)
        self.assertEqual(len(self.f.rows(self.k)),55)
        self.s.clear_turns(self.k)
        self.assertEqual(self.s.checkpoint(self.k)[0],0)
        self.assertEqual(len(self.s.messages(self.k,'next')),2)

    async def test_dashboard_eviction_does_not_erase_dialogue(self):
        kernel=self.s.kernel
        for i in range(18):
            with self.s.db:
                self.s.db.execute("UPDATE jobs SET payload=json_set(payload,'$.created',0) WHERE k=?",(self.k,))
            job=kernel.act(self.k,dict(op='run',kind='briefing',arg='',nonce='receipt-'+str(i)),'desktop')
            self.s.remember(self.k,'question '+str(i),'done',[job['id']])
        self.assertEqual(len(self.f.view(self.k)['turns']),18)
        self.assertEqual(self.s.messages(self.k,'next')[1]['content'],'question 0')
        self.assertTrue(self.s.db.execute('SELECT 1 FROM archived_receipts').fetchone())
        self.s.clear_turns(self.k)
        self.assertFalse(self.s.db.execute('SELECT 1 FROM archived_receipts').fetchone())

    async def test_paste_long_message(self):
        self.model.pause.set()
        text='跨端测试'*2000
        self.f.submit(self.k,dict(self.req,text=text),'pc')
        await self.f.runners[self.k]
        self.assertEqual(self.model.inputs[0][-1]['content'],text)
        self.assertEqual(self.f.view(self.k)['turns'][0]['question'],text)

    async def test_cancel_while_compacting(self):
        for i in range(20):self.s.remember(self.k,str(i),'test'*300)
        async def request(k,m,*args):
            self.s.clear_turns(k)
            return dict(through=10,text='discard me')
        self.b.pi.request=request
        self.f.submit(self.k,self.req,'pc')
        await self.f.runners[self.k]
        self.assertEqual(self.s.checkpoint(self.k)[0],0)

    async def test_delegate_inherits_permissions(self):
        kernel=self.s.kernel
        async def request(k,m,send,invoke):
            self.assertFalse(any(p['key']=='delegate' for p in m['plugins']))
            await invoke(dict(kind='note',arg='测试'))
            return dict(answer='待确认')
        self.b.pi.request=request
        with self.s.db:
            self.s.db.execute("INSERT INTO turns(k,uid,source,owner,phase,question,answer) VALUES(?,?,'phone','pc','running','test','')",(self.k,'parent-id'))
        await self.f.execute(self.k,dict(uid='parent-id',owner='vps',question='写一条测试笔记'),[])
        job=kernel.jobs(self.k)[0]
        self.assertEqual((job['delegate'],job['state']),('vps','confirm'))
        self.assertFalse(self.s.state(self.k)['notes'])
        approve=dict(op='approve',id=job['id'])
        with self.assertRaises(ValueError):kernel.act(self.k,approve,'agent')
        with self.assertRaises(ValueError):kernel.act(self.other,approve,'desktop')
        kernel.act(self.k,dict(op='toggle',kind='note',enabled=False),'phone')
        with self.assertRaises(ValueError):kernel.act(self.k,approve,'desktop')
        with self.assertRaises(ValueError):kernel.act(self.k,dict(op='retry',id=job['id'],nonce='retry-12345'),'desktop')
        self.assertFalse(self.s.state(self.k)['notes'])

    async def test_converse_stream(self):
        self.model.pause.set()
        async with await asyncio.start_server(self.b.handle,'127.0.0.1',0) as server:
            address=server.sockets[0].getsockname()
            reader,writer=await asyncio.open_connection(*address)
            import json
            writer.write(json.dumps(dict(admin='admin',key=self.k,op='converse',text='desktop',nonce='voice-test')).encode()+b'\n')
            events=[json.loads(await asyncio.wait_for(reader.readline(),3)) for _ in range(3)]
            self.assertEqual([e['type'] for e in events],['assistant.started','assistant.delta','assistant.completed'])
            self.assertEqual(self.f.view(self.k)['turns'][0]['source'],'pc')
            writer.close()
            await writer.wait_closed()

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
