import asyncio
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from standby import Broker,Store,digest

class Scenario(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.s=Store(Path(self.tmp.name)/'test.sqlite')
        self.addCleanup(self.s.db.close)
        self.k=digest('pair-1')
        self.other=digest('pair-2')
        self.b=Broker(self.s,'admin',self)
        self.a=self.b.initiative
        self.seen=[]
        self.responses=[]
        self.now=int(time.time())
        for k in (self.k,self.other):
            self.s.manage(dict(op='allow',key=k,voice=True,share=True,fleet=True))
        self.start=dict(action='start',interval=0,quietFrom=0,quietTo=0,goal='根据设备分析任务',learn=True,preference='仅需简报')
    def cmd(self,**m):
        return self.s.kernel.act(self.k,dict(op='initiative',**m),'desktop')
    async def request(self,k,m,emit,invoke):
        self.assertEqual(k,self.k)
        self.seen.append(m['messages'][-1]['content'])
        for tool,arg in self.responses.pop(0):
            await invoke(dict(kind=tool,arg=arg))
        return dict(answer='评估完成')
    async def tick(self,seconds=15):
        self.a.step(self.k,self.now+seconds)
        if self.k in self.b.flow.runners:await self.b.flow.runners[self.k]
        return self.a.view(self.k)
    async def test_four_sources_and_event(self):
        self.s.kernel.register_edge()
        self.assertIsNone(self.s.kernel.work(self.k,'pc'))
        self.s.kernel.act(self.k,dict(op='toggle',kind='phone',enabled=True),'phone')
        self.cmd(**self.start)
        self.s.life_api(self.k,dict(op='settings',model=True,muted=False),'desktop')
        for site in ('phone','pc','x3'):
            task=self.s.kernel.work(self.k,site)
            self.assertEqual(task['site'],site)
            receipt=dict(ticket=task['ticket'],ok=True,metrics=dict(free_gb=12),text='电量 85%')
            self.s.kernel.work(self.other,site,receipt)
            self.assertFalse(self.a.samples(self.other,self.now))
            self.s.kernel.work(self.k,site,receipt)
        self.responses=[[('outcome','quiet|无需通知')],[('outcome','notify|综合提示')]]
        view=await self.tick()
        self.assertEqual(view['samples']['phone']['metrics']['battery'],85)
        self.assertTrue(all(x in self.seen[0] for x in ('phone','pc','x3','vps')))
        self.assertFalse(self.b.flow.view(self.k)['turns'])
        for src,kind in [('phone','notice'),('desktop','file'),('edge','motion')]:
            self.s.life.event(self.k,src,kind,'试验材料变更',stamp=self.now+17)
        await self.tick(24)
        self.assertTrue(all(x in self.seen[-1] for x in ('notice','file','motion')))
        self.assertEqual(len(self.s.state(self.k)['alerts']),1)
        await self.tick(27)
        self.assertEqual(len(self.seen),2)
        self.assertEqual(self.b.flow.view(self.k)['turns'][0]['answer'],'综合提示')
    async def test_confirmation_then_verify_once(self):
        self.cmd(**self.start)
        self.responses=[[('note','仅作演示'),('outcome','notify|请确认')],[('outcome','notify|已核实')]]
        view=await self.tick()
        job=view['runs'][0]['jobs'][0]
        self.assertEqual(job['state'],'confirm')
        self.assertFalse(self.s.state(self.k)['notes'])
        await self.tick(22)
        self.assertEqual(len(self.seen),1)
        self.s.kernel.act(self.k,dict(op='approve',id=job['id']),'phone')
        await self.tick(25)
        self.assertIn('已保存笔记',self.seen[-1])
        await self.tick(35)
        self.assertEqual(len(self.seen),2)
        self.assertEqual(len(self.s.state(self.k)['notes']),1)
        self.assertIn('确认执行',str(self.a.memory(self.k)))
    async def test_stop_cancels_and_forgets(self):
        self.cmd(**self.start)
        self.responses=[[('note','需要确认'),('outcome','quiet|不提醒')]]
        view=await self.tick()
        self.cmd(action='feedback',vote='less',uid=view['runs'][0]['uid'])
        self.assertTrue(self.a.memory(self.k))
        self.cmd(action='stop')
        self.assertFalse(self.a.memory(self.k))
        self.assertIsNone(self.a.view(self.k))
        self.assertEqual(self.s.kernel.jobs(self.k)[0]['state'],'cancelled')
        self.assertEqual(len(self.s.state(self.k)['alerts']),0)
    async def test_mute_handoff_and_no_event_consent(self):
        self.cmd(**self.start)
        self.s.life_api(self.k,dict(op='settings',model=False,muted=True),'desktop')
        self.s.life.event(self.k,'phone','notice','不应读取',stamp=self.now)
        self.responses=[[('outcome','notify|延后通知')],[('outcome','quiet|复查完毕')]]
        await self.tick()
        self.assertNotIn('不应读取',self.seen[0])
        self.assertFalse(self.s.state(self.k)['alerts'])
        self.s.life_api(self.k,dict(op='settings',model=False,muted=False),'desktop')
        self.b.flow.packet(self.k,'pc')
        self.cmd(action='handoff',site='pc')
        self.b.flow.ready.clear()
        await self.tick(20)
        self.assertIn('离线',self.seen[-1])
        self.assertIn('延后通知',self.seen[-1])
        self.assertEqual(len(self.s.state(self.k)['alerts']),1)
    async def test_revoke_and_pair_isolation(self):
        self.cmd(**self.start)
        self.assertIsNone(self.a.view(self.other))
        self.s.manage(dict(op='revoke',key=self.k))
        self.assertFalse(self.a.goal(self.k))
        self.assertFalse(self.a.memory(self.k))

    async def test_new_event_and_revocation(self):
        self.cmd(**self.start)
        self.s.life_api(self.k,dict(op='settings',model=True,muted=False),'desktop')
        self.responses=[[('outcome','quiet|等新信息')],[('outcome','notify|已核实')]]
        await self.tick()
        self.s.life.event(self.k,'service','note','内部写入',stamp=self.now)
        await self.tick(20)
        self.assertEqual(len(self.seen),1)
        self.s.life.event(self.k,'service','upload','新文档',stamp=self.now)
        await self.tick(25)
        self.assertIn('新文档',self.seen[-1])
        self.s.life_api(self.k,dict(op='settings',model=False,muted=False),'desktop')
        self.assertIsNone(self.a.view(self.k))

    async def test_delayed_check_excludes_stale_samples(self):
        self.cmd(**self.start)
        self.a.sample(self.k,'pc',{'free_gb':42},self.now)
        self.responses=[[('outcome','later|2|等两分钟')],[('outcome','quiet|已核实')]]
        await self.tick()
        due=self.a.goal(self.k)['due']-self.now
        await self.tick(due-1)
        self.assertEqual(len(self.seen),1)
        v=await self.tick(due)
        self.assertEqual(len(self.seen),2)
        self.assertFalse(self.a.samples(self.k,self.now+due)['pc']['fresh'])
        self.assertNotIn('电脑',v['runs'][0]['evidence'])
        self.assertIn('按 Pi 建议复查',self.seen[-1])
