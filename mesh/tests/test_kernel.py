import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from standby import Store, digest
from kernel import compute, CATALOG
import fleet


class Tasks(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db=Path(tmp.name)/'tasks.sqlite'
        self.open_store()
        self.a,self.b=digest('owner'),digest('guest')
        self.s.manage(dict(op='allow',key=self.a,share=True,fleet=True))
        self.s.manage(dict(op='allow',key=self.b))

    def open_store(self):
        self.s=Store(self.db)
        self.k=self.s.kernel
        self.addCleanup(self.s.db.close)

    def submit(self,kind,arg='',nonce='test-request'):
        return self.k.act(self.a,dict(op='run',kind=kind,arg=arg,nonce=nonce),'agent')

    def act(self,op,**kwargs):
        return self.k.act(self.a,dict(op=op,**kwargs),'phone')

    def test_app_requires_local_review_and_one_lease(self):
        arg='browse|阅读|书架|2'
        j=self.submit('app',arg)
        self.assertEqual(j['state'],'confirm')
        self.assertIsNone(self.k.work(self.a,'phone'))
        with self.assertRaises(ValueError):self.k.act(self.a,dict(op='approve',id=j['id'],review=arg),'desktop')
        with self.assertRaises(ValueError):self.act('approve',id=j['id'],review='open|阅读')
        self.act('approve',id=j['id'],review=arg)
        self.assertIsNone(self.k.work(self.a,'pc'))
        t=self.k.work(self.a,'phone')
        self.assertEqual(t['arg'],arg)
        self.assertEqual(t['id'],j['id'])
        with patch('kernel.time.time',return_value=j['created']+25):
            self.assertIsNone(self.k.work(self.a,'phone'))
            self.assertEqual(self.k.jobs(self.a)[0]['state'],'failed')

    def test_app_plan_scope(self):
        self.assertNotIn('app',self.k.allowed(self.b))
        for v in ['shell|date','browse|网页|授权|1','timer|99999|ok','draft|验证码123456','search|应用|a|b','browse|应用|首页|100']:
            with self.assertRaises(ValueError):self.submit('app',v)
        for i,v in enumerate(['open|相册','web|人工智能','timer|90|开会','draft|来开会','search|浏览器|天气','map|北京']):
            self.assertEqual(self.submit('app',v,'phone-qa-'+str(i))['state'],'confirm')

    def test_untrusted_pair(self):
        from kernel import ARCHIVE
        hidden=ARCHIVE|{key for key,(_,sites,_) in CATALOG.items() if sites=='x3'}
        self.assertEqual({p['key'] for p in self.k.catalog(self.b)},set(CATALOG)-hidden)
        for name in fleet.CATALOG:
            self.assertNotIn(name,self.k.allowed(self.b))
            with self.assertRaises(ValueError):self.k.act(self.b,dict(op='toggle',kind=name,enabled=True),'phone')
        for kind in ('pc','workspace','x3','inbox','timer','search','reminders'):
            self.assertNotIn(kind,self.k.allowed(self.b))
            with self.assertRaises(ValueError):
                self.k.act(self.b,dict(op='toggle',kind=kind,enabled=True),'phone')
        with self.assertRaises(ValueError):self.k.work(self.b,'pc')
        with self.assertRaises(ValueError):
            self.k.act(self.a,dict(op='toggle',kind='phone',enabled=True),'desktop')
        j=self.k.act(self.b,dict(op='run',kind='health',nonce='guest-request'),'phone')
        self.assertEqual([s['site'] for s in j['steps']],['vps'])

    def test_optional_board(self):
        view=self.k.snapshot(self.a)
        self.assertEqual(set(view['terminals']),{'pc','phone','vps'})
        self.assertNotIn('x3',str(view['plugins']).lower())
        for kind in ('health','fusion','dispatch'):
            self.assertNotIn('x3',[s['site'] for s in self.submit(kind,nonce='no-board-'+kind)['steps']])
        with self.assertRaises(ValueError):self.submit('diagnose','x3|overview')
        with self.assertRaises(ValueError):self.act('toggle',kind='x3',enabled=True)
        self.k.register_edge()
        self.assertIn('x3',self.k.allowed(self.a))
        self.assertNotIn('x3',self.k.terminals(self.b))
        self.s.db.close()
        self.open_store()
        self.assertIn('x3',self.k.terminals(self.a))
        self.assertNotIn('x3',self.k.snapshot(self.a)['online'])

    def test_four_sites_and_ticket_isolation(self):
        self.s.manage(dict(op='work',key=self.a,board=True))
        self.act('toggle',kind='phone',enabled=True)
        self.submit('health')
        for worker,site in [('phone','phone'),('pc','pc'),('pc','x3')]:
            t=self.k.work(self.a,worker)
            self.assertEqual(t['site'],site)
            r=dict(ticket=t['ticket'],text='ok',ok=True)
            self.k.work(self.b,'phone',r)
            self.assertNotIn(t['ticket'],str(self.k.snapshot(self.a)))
            self.k.work(self.a,worker,r)
        view=self.k.snapshot(self.a)
        self.assertEqual(view['jobs'][0]['state'],'done')
        self.assertEqual(set(view['online']),{'vps','x3','pc','phone'})
        self.assertEqual(self.k.jobs(self.b),[])

    def test_approval_is_atomic_and_forget_clears_history(self):
        job=self.submit('timer','3 喝水')
        self.assertFalse(self.s.state(self.a)['notes'])
        with self.assertRaises(ValueError):self.k.act(self.b,dict(op='approve',id=job['id']),'phone')
        with patch.object(self.k,'save',side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):self.act('approve',id=job['id'])
        self.assertFalse(self.s.state(self.a)['notes'])
        self.act('approve',id=job['id'])
        with self.assertRaises(ValueError):self.act('approve',id=job['id'])
        self.assertEqual(self.submit('timer','3 喝水')['id'],job['id'])
        with self.assertRaises(ValueError):self.submit('timer','4 喝水')
        notes=self.s.state(self.a)['notes']
        self.assertEqual(len(notes),1)
        self.s.edit(self.a,dict(type='forget',id=notes[0]['id']))
        self.assertFalse(self.k.jobs(self.a))

    def test_inbox_confirmation_and_cancel(self):
        j=self.submit('inbox','你好')
        self.assertIsNone(self.k.work(self.a,'pc'))
        self.act('approve',id=j['id'])
        t=self.k.work(self.a,'pc')
        self.assertEqual(t['content'],'你好')
        self.act('toggle',kind='inbox',enabled=False)
        self.k.work(self.a,'pc',dict(ticket=t['ticket'],ok=True,text='ok'))
        self.assertEqual(self.k.jobs(self.a)[0]['state'],'cancelled')
        self.act('toggle',kind='inbox',enabled=True)
        self.assertEqual(self.act('retry',id=j['id'],nonce='retry-123')['state'],'confirm')

    def test_recovery_expiry_and_revoke(self):
        j=self.submit('pc')
        stale=self.k.work(self.a,'pc')
        self.s.db.close()
        self.open_store()
        with patch('kernel.time.time',return_value=j['created']+20):
            fresh=self.k.work(self.a,'pc')
            self.assertNotEqual(stale['ticket'],fresh['ticket'])
            self.k.work(self.a,'pc',dict(ticket=stale['ticket'],text='late',ok=True))
            self.assertEqual(self.k.jobs(self.a)[0]['state'],'running')
        with patch('kernel.time.time',return_value=j['created']+305):
            self.assertEqual(self.k.snapshot(self.a)['jobs'][0]['state'],'failed')
        self.s.manage(dict(op='revoke',key=self.a))
        self.assertFalse(self.k.jobs(self.a))
        with self.assertRaises(PermissionError):self.k.work(self.a,'pc')

    def test_partial_and_deactivation(self):
        self.k.register_edge()
        j=self.submit('health')
        with patch('kernel.time.time',return_value=j['created']+30):
            self.assertEqual(self.k.snapshot(self.a)['jobs'][0]['state'],'partial')
        self.submit('health',nonce='test-again')
        self.act('toggle',kind='x3',enabled=False)
        self.assertEqual(self.k.jobs(self.a)[0]['state'],'cancelled')
        self.assertNotIn('x3',[s['site'] for s in self.submit('health',nonce='test-third')['steps']])

    def test_inputs(self):
        for kind,arg in [('stats','nan'),('convert','1 kg km'),('timer','0 出发'),('note','\n'),('date','2027-15-01')]:
            with self.assertRaises(ValueError):self.submit(kind,arg)
        self.assertIn('平均 3',compute('stats','2，4',[]))
        self.assertIn('32 f',compute('convert','0 C F',[]))

    def test_legacy_grant_is_restricted(self):
        self.s.db.execute('DELETE FROM controls WHERE k=?',(self.a,))
        self.assertNotIn('x3',self.k.allowed(self.a))
        self.assertNotIn('phone',self.k.allowed(self.a))
        self.act('toggle',kind='clock',enabled=False)
        self.assertNotIn('clock',self.k.allowed(self.a))
        self.assertNotIn('pc',self.k.allowed(self.a))
