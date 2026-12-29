import sys
import time
import unittest
import secrets
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from edge_worker import Vault
from standby import Store, digest


class Edge(unittest.TestCase):
    def setUp(self):
        self.vault=Vault(':memory:')
        self.addCleanup(self.vault.db.close)
        self.store=Store(':memory:')
        self.addCleanup(self.store.db.close)
        self.k=self.store.kernel
        self.owner=digest('owner')
        self.scope=digest('vault:'+self.owner)
        self.store.manage(dict(op='allow',key=self.owner,fleet=True,share=True))
        self.k.edge_seen=time.monotonic()

    def run_job(self,kind,arg=''):
        return self.k.act(self.owner,dict(op='run',kind=kind,arg=arg,nonce=secrets.token_hex(12)),'phone')

    def approve(self,j):
        self.k.act(self.owner,dict(op='approve',id=j['id']),'phone')

    def dispatch(self):
        task=self.k.work(self.owner,'x3')
        self.assertEqual(task['site'],'x3')
        task.update(scope=self.scope)
        result=self.vault.execute(task)
        self.assertEqual(self.vault.execute(task),result)
        self.k.work(self.owner,'x3',dict(ticket=task['ticket'],ok=True,text=result))
        return result

    def test_archive_and_revoke(self):
        for kind,arg in [('progresslog','完成开发'),('blocker','缺少传感器'),('planlog','联调'),('clip','会议记录')]:
            j=self.run_job(kind,arg)
            self.assertIsNone(self.k.work(self.owner,'x3'))
            self.approve(j)
            self.dispatch()
        self.assertEqual(self.vault.db.execute('SELECT COUNT(*) FROM items').fetchone()[0],4)
        self.run_job('lookup','记录')
        found=self.dispatch()
        self.assertIn('会议记录',found)
        self.approve(self.run_job('erase',found[-10:]))
        self.dispatch()
        self.run_job('weekly')
        report=self.dispatch()
        self.assertNotIn('会议记录',report)
        self.assertIn('联调',report)
        self.assertIn('缺少传感器',report)
        self.assertNotIn('联调',self.vault.read(digest('guest'),'weekly','',time.time()))
        self.vault.reconcile([])
        for table in ('items','receipts'):
            self.assertEqual(self.vault.db.execute('SELECT COUNT(*) FROM '+table).fetchone()[0],0)

    def test_expenses(self):
        for cost in ('12.30 硬件 线材','0.05 硬件 接口','9.99 交通 公交'):
            self.approve(self.run_job('expense',cost))
            self.dispatch()
        self.run_job('ledger')
        result=self.dispatch()
        self.assertIn('硬件  12.35 元',result)
        self.assertIn('22.34 元',result)
        for bad in ('-3 餐饮','0.002 舍入','nan 错误'):
            with self.assertRaises(ValueError):self.run_job('expense',bad)

    def test_replay_structured_receipts(self):
        self.store.db.execute('UPDATE phones SET voice=1')
        j=self.run_job('expense','5.40 交通')
        self.store.remember(self.owner,'记一笔交通支出','请确认',[j['id']])
        self.approve(j)
        self.dispatch()
        reply=self.store.messages(self.owner,'接下来记进展')[-2]
        self.assertEqual(reply['content'],'请确认')
        self.assertEqual(reply['calls'],[dict(id=j['id'],kind='expense',arg='5.40 交通',state='done',result=self.k.jobs(self.owner)[0]['result'])])
        self.k.act(self.owner,dict(op='toggle',kind='expense',enabled=False),'phone')
        self.assertNotIn('交通',str(self.store.messages(self.owner,'你好')))

    def test_delivery_order(self):
        self.approve(self.run_job('handoff'))
        self.assertIsNone(self.k.work(self.owner,'pc'))
        report=self.dispatch()
        with patch('kernel.time.time',return_value=time.time()+3600):
            task=self.k.work(self.owner,'pc')
            self.assertEqual(task['content'],report)
            self.k.work(self.owner,'pc',dict(ticket=task['ticket'],text='received',ok=True))
        self.assertEqual(self.k.jobs(self.owner)[0]['state'],'done')

    def test_automatic_weekly(self):
        with self.assertRaises(ValueError):self.run_job('autoweek','7 24:10')
        j=self.run_job('autoweek','7 18:30')
        self.assertIsNone(self.k.snapshot(self.owner)['nextWeekly'])
        self.approve(j)
        due=self.k.snapshot(self.owner)['nextWeekly']
        with patch('kernel.time.time',return_value=due+1):
            self.assertEqual(self.k.snapshot(self.owner)['nextWeekly'],due+604800)
            self.dispatch()
            self.k.tick(self.owner)
            self.assertEqual(sum(j['origin']=='routine' for j in self.k.jobs(self.owner)),1)
            self.k.act(self.owner,dict(op='toggle',kind='handoff',enabled=False),'phone')
            self.assertIsNone(self.k.snapshot(self.owner)['nextWeekly'])
            self.assertIsNone(self.k.work(self.owner,'pc'))
            with self.assertRaises(ValueError):self.run_job('autoweek','7 18:30')

    def test_pc_cannot_claim_direct_task(self):
        self.run_job('x3')
        self.assertIsNone(self.k.work(self.owner,'pc'))
        self.assertEqual(self.k.work(self.owner,'x3')['kind'],'x3')
        for fleet,share in [(True,False),(False,True)]:
            key=secrets.token_hex(32)
            self.store.manage(dict(op='allow',key=key,fleet=fleet,share=share))
            self.assertNotIn('lookup',self.k.allowed(key))
            self.assertNotIn('weekly',self.k.allowed(key))
            self.assertNotIn('expense',self.k.allowed(key))
