import asyncio
import io
import secrets
import sys
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import fleet
from standby import Store, Broker, digest


class Fleet(unittest.TestCase):
    def setUp(self):
        store=Store(':memory:')
        self.addCleanup(store.db.close)
        self.k=store.kernel
        self.b=Broker(store,'',None)
        self.key=digest('test')
        self.scope=digest('vault:'+self.key)
        store.manage(dict(op='allow',key=self.key,fleet=True,share=True))
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.k.edge_seen=time.monotonic()

    def act(self,op,**args):
        return self.k.act(self.key,dict(op=op,nonce=secrets.token_hex(10),**args),'phone')

    def job(self,kind,arg=''):
        return self.act('run',kind=kind,arg=arg)

    def do(self,site):
        task=self.k.work(self.key,site)
        self.assertIsNotNone(task)
        reply=fleet.execute(task,self.root/site,site)
        self.k.work(self.key,site,reply)
        return reply

    def test_dispatch(self):
        self.act('toggle',kind='phone',enabled=True)
        j=self.job('dispatch')
        for s in ('pc','x3','vps'):self.assertIsNone(self.k.work(self.key,s))
        self.act('approve',id=j['id'])
        self.do('pc')
        self.assertIsNone(self.k.work(self.key,'pc'))
        self.do('x3')
        self.do('vps')
        task=self.k.work(self.key,'phone')
        self.assertEqual(task['kind'],'health')
        self.k.work(self.key,'phone',dict(ticket=task['ticket'],ok=True,text='电量 8% · 剩余空间 3 GiB'))
        self.do('pc')
        report=next((self.root/'pc'/self.scope).glob('Report-*.txt')).read_text('utf8')
        self.assertIn('4/4',report)
        self.assertIn('手机电量低',report)
        self.assertIn('done',self.job('audit')['result'])

    def test_partial(self):
        j=self.job('fusion')
        self.do('vps')
        with patch('kernel.time.time',return_value=time.time()+30):
            job=self.k.snapshot(self.key)['jobs'][0]
            self.assertEqual(job['state'],'partial')
            self.assertIn('1/3',job['result'])

    def test_transfer(self):
        src=fleet.folder(self.root/'pc',self.scope)
        raw=secrets.token_bytes(2*fleet.BLOCK+777)
        (src/'报告.zip').write_bytes(raw)
        j=self.job('transfer','pc|x3|报告.zip')
        self.act('approve',id=j['id'])
        self.assertIsNone(self.k.work(self.key,'x3'))
        for _ in range(3):
            self.do('pc')
            self.assertNotIn('blob',str(self.k.snapshot(self.key)))
            self.do('x3')
        self.assertEqual((self.root/'x3'/self.scope/'报告.zip').read_bytes(),raw)
        self.assertEqual(self.k.jobs(self.key)[0]['state'],'done')
        (src/'报告.zip').write_bytes(b'different')
        self.act('approve',id=self.job('transfer',j['arg'])['id'])
        self.do('pc')
        self.assertFalse(self.do('x3')['ok'])
        self.assertEqual((self.root/'x3'/self.scope/'报告.zip').read_bytes(),raw)

    def test_retransmission(self):
        data=secrets.token_bytes(fleet.BLOCK+500)
        t=dict(id='c'*20,offset=0,blob=fleet.encode(data,0))
        self.assertFalse(fleet.receive(t,self.root,'a.txt'))
        self.assertFalse(fleet.receive(t,self.root,'a.txt'))
        t.update(offset=fleet.BLOCK,blob=fleet.encode(data,fleet.BLOCK))
        self.assertTrue(fleet.receive(t,self.root,'a.txt'))
        self.assertTrue(fleet.receive(t,self.root,'a.txt'))
        self.assertEqual((self.root/'a.txt').read_bytes(),data)

    def test_cancel(self):
        self.act('approve',id=self.job('transfer','pc|x3|doc.txt')['id'])
        self.act('toggle',kind='x3',enabled=False)
        self.assertIsNone(self.k.work(self.key,'pc'))
        self.assertEqual(self.k.jobs(self.key)[0]['state'],'cancelled')

    def test_correlation_requires_opt_in(self):
        life=self.b.store.life
        life.event(self.key,'phone','notice','毕业设计 报告交付 通知')
        life.event(self.key,'desktop','file','毕业设计 报告交付 文档')
        self.assertNotIn('context',self.job('fusion'))
        self.k.db.execute('INSERT INTO life_settings VALUES(?,0,1)',(self.key,))
        ctx=self.job('fusion')['context']
        self.assertIn('关键词重合',ctx)
        self.assertNotIn('毕业设计',ctx)
        self.assertIn('手机通知',ctx)
        self.assertIn('电脑文件',ctx)
        self.act('toggle',kind='context',enabled=False)
        self.k.tick(self.key)
        self.assertNotIn('context',self.k.jobs(self.key)[0])

    def test_policy(self):
        for kind,arg in [('transfer','pc|x3|../passwd.txt'),('transfer','pc|pc|a.txt'),
                         ('service','x3|restart|xfh.service'),('service','x3|reboot|demo'),
                         ('release','vps|'+'a'*20),('diagnose','vps|ros'),('inference','foo.py')]:
            with self.assertRaises(ValueError):self.job(kind,arg)
        self.act('approve',id=self.job('service','x3|stop|other')['id'])
        with patch('fleet.policy',return_value={}),patch('fleet.operate') as op:
            self.assertFalse(self.do('x3')['ok'])
            op.assert_not_called()

    def test_phone_library(self):
        self.b.store.library.save(self.key,'a.txt',b'hello','phone',[])
        j=self.job('transfer','library|x3|a.txt')
        self.act('approve',id=j['id'])
        asyncio.run(self.b.local_step(self.key))
        self.do('x3')
        self.assertEqual((self.root/'x3'/self.scope/'a.txt').read_bytes(),b'hello')

    def test_monitor(self):
        j=self.job('service','x3|start|monitor')
        self.act('approve',id=j['id'])
        self.do('x3')
        self.assertEqual(self.k.snapshot(self.key)['watches'],[j['arg']])
        self.k.db.execute('UPDATE watches SET due=0')
        self.assertIn('核实',self.do('x3')['text'])
        self.act('toggle',kind='service',enabled=False)
        self.assertEqual(self.k.snapshot(self.key)['watches'],[])

    def test_recovery(self):
        j=self.job('service','vps|watch|demo')
        self.act('approve',id=j['id'])
        with patch('fleet.policy',return_value={'demo':'qilo-app-demo.service'}),patch('fleet.state',return_value='failed'),patch('fleet.operate',return_value='active') as op:
            self.do('vps')
            op.assert_not_called()
            for _ in range(3):
                self.k.db.execute('UPDATE watches SET due=0')
                self.do('vps')
            op.assert_called_once_with('qilo-app-demo.service','restart')
        self.act('approve',id=self.job('service','vps|unwatch|demo')['id'])
        self.assertEqual(self.k.snapshot(self.key)['watches'],[])

    def test_versions(self):
        for n in 'ab':
            with zipfile.ZipFile(self.root/(n*20+'.zip'),'w') as z:z.writestr('a.py','print(1)')
            fleet.activate(self.root,n*20)
        fleet.activate(self.root,'a'*20)
        self.assertEqual((self.root/'.versions').read_text().split(),['a'*20,'b'*20])
        with zipfile.ZipFile(self.root/('c'*20+'.zip'),'w') as z:z.writestr('../bad.py','print(1)')
        with self.assertRaises(ValueError):fleet.activate(self.root,'c'*20)

    def test_bound_project_release_and_rollback(self):
        import code_agent as agent
        project=self.root/'project'
        project.mkdir()
        agent.git(project,'init','-b','main')
        (project/'main.py').write_text('price=3\n')
        agent.git(project,'add','.')
        agent.git(project,'-c','user.name=Test','-c','user.email=test@localhost','commit','-m','init')
        ids=[]
        with patch.object(agent,'AREA',self.root/'jobs'):
            agent.bind(self.key,project,'syntax')
            for price in (4,5):
                self.act('approve',id=self.job('code','fix price')['id'])
                task=self.k.work(self.key,'pc')
                plan=[dict(files=['main.py'],plan='fix'),dict(edits=[dict(file='main.py',old='price=3',new=f'price={price}')])]
                with patch.object(agent,'ask',side_effect=plan):
                    out=agent.execute(task,self.key,lambda:True)
                self.k.work(self.key,'pc',dict(ticket=task['ticket'],ok=True,text=out))
                j=self.job('release','vps|'+task['id'])
                ids.append(j['id'])
                self.act('approve',id=j['id'])
                send=self.k.work(self.key,'pc')
                send['owner']=self.key
                reply=fleet.execute(send,self.root/'pc','pc')
                self.assertTrue(reply['ok'],reply['text'])
                self.k.work(self.key,'pc',reply)
                self.assertTrue(self.do('vps')['ok'])
            self.act('approve',id=self.job('rollback','vps')['id'])
            self.assertIn(ids[0],self.do('vps')['text'])
            agent.bind(self.key,'','syntax')
            self.assertFalse(fleet.execute(send,self.root/'pc','pc')['ok'])
        self.assertEqual((project/'main.py').read_text(),'price=3\n')
