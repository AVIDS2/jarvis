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
        for site in ('x3','vps'):
            units={'metrics':'qilo-app-metrics.service','demo':'qilo-app-demo.service','other':'qilo-app-other.service'}
            self.k.inventory(self.key,site,units)
            for alias,unit in units.items():
                self.act('permission',site=site,alias=alias,unit=unit,level=2,previous=0)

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

    def test_explicit_permission_and_lock(self):
        unit='qilo-app-demo.service'
        args=dict(site='vps',alias='demo',unit=unit,level=1,previous=0)
        self.k.inventory(self.key,'vps',{})
        self.k.inventory(self.key,'vps',{'demo':unit})
        with self.assertRaises(ValueError):self.job('service','vps|start|demo')
        with self.assertRaises(ValueError):self.k.act(self.key,dict(op='permission',**args),'agent')
        with self.assertRaises(ValueError):self.act('permission',**{**args,'unit':'qilo-app-other.service'})
        self.act('permission',**args)
        with self.assertRaises(ValueError):self.act('permission',**args)
        with self.assertRaises(ValueError):self.job('service','vps|watch|demo')
        j=self.job('service','vps|restart|demo')
        self.act('approve',id=j['id'])
        self.k.act(self.key,dict(op='permission',**{**args,'previous':1,'level':0,'locked':True}),'desktop')
        self.assertIsNone(self.k.work(self.key,'vps'))
        with self.assertRaises(ValueError):self.act('permission',**args)
        self.k.db.execute('UPDATE permissions SET seen=0')
        with self.assertRaises(ValueError):self.k.act(self.key,dict(op='permission',**args),'desktop')
        self.assertEqual(self.k.access(self.key,'x3|start|demo'),unit)

    def test_revoke_watch_and_pending(self):
        j=self.job('service','vps|watch|demo')
        self.act('approve',id=j['id'])
        with patch('fleet.policy',return_value={'demo':'qilo-app-demo.service'}),patch('fleet.state',return_value='active'):
            self.do('vps')
        self.assertTrue(self.k.snapshot(self.key)['watches'])
        j=self.job('service','vps|restart|demo')
        self.k.inventory(self.key,'vps',{'demo':'qilo-app-another.service'})
        self.assertFalse(self.k.snapshot(self.key)['watches'])
        with self.assertRaises(ValueError):self.act('approve',id=j['id'])
        with self.assertRaises(ValueError):self.job('service','vps|restart|demo')

    def test_cleanup_review(self):
        import os
        root=fleet.folder(self.root/'pc',self.scope)
        doc=root/'资料.txt'
        doc.write_text('safe')
        part=root/('.part-'+'0'*20)
        part.write_bytes(b'old')
        fresh=root/('.part-'+'1'*20)
        fresh.write_bytes(b'new')
        os.utime(part,(1,1))
        scan=self.job('workdir','pc|scan')
        self.do('pc')
        self.assertTrue(self.k.snapshot(self.key)['jobs'][0]['canClean'])
        with self.assertRaises(ValueError):self.job('cleanup','x3|'+scan['id'])
        j=self.job('cleanup','pc|'+scan['id'])
        self.assertEqual(j['state'],'confirm')
        self.assertIsNone(self.k.work(self.key,'pc'))
        part.write_bytes(b'changed')
        os.utime(part,(2,2))
        self.act('approve',id=j['id'])
        self.assertFalse(self.do('pc')['ok'])
        self.assertTrue(part.exists())
        scan=self.job('workdir','pc|scan')
        self.do('pc')
        self.act('approve',id=self.job('cleanup','pc|'+scan['id'])['id'])
        self.assertTrue(self.do('pc')['ok'])
        self.assertFalse(part.exists())
        self.assertEqual(doc.read_text(),'safe')
        self.assertTrue(fresh.exists())

    def test_terminal_drops_removed_pair_only(self):
        import terminal
        from unittest.mock import Mock
        stop=Mock()
        stop.is_set.side_effect=lambda:stop.wait.call_count>=3
        grants={'bound':{'cloud':self.key,'fleet':True}}
        with patch.object(terminal,'devices',side_effect=[grants,grants,{}]), \
             patch.object(terminal.continuity,'WorkLink') as link, \
             patch.object(terminal,'poll',return_value=False) as poll:
            terminal.serve(stop)
        link.assert_called_once_with(self.key)
        link.return_value.close.assert_called_once()
        self.assertEqual(poll.call_count,2)
        self.assertEqual(stop.wait.call_count,3)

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

    def test_live_receipt_before_all_devices_finish(self):
        self.job('fusion')
        task=self.k.work(self.key,'pc')
        with patch.object(self.b.flow,'changed') as changed:
            self.k.work(self.key,'pc',dict(ticket=task['ticket'],ok=True,text='ok',metrics={'free_gb':31.5,'private':1}))
            changed.assert_called_with(self.key)
        view=self.k.snapshot(self.key)['jobs'][0]
        pc=next(s for s in view['steps'] if s['site']=='pc')
        self.assertEqual(pc['metrics'],{'free_gb':31.5})
        self.assertLess(abs(time.time()-pc['stamp']),3)
        self.assertNotIn('ticket',pc)
        self.assertNotEqual(view['state'],'done')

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
        for index in range(3):
            self.do('pc')
            view=self.k.snapshot(self.key)['jobs'][0]
            self.assertNotIn('blob',str(view))
            self.assertNotIn('sha',view)
            self.assertEqual(view['transfer'],dict(size=len(raw),verified=index*fleet.BLOCK))
            self.do('x3')
        self.assertEqual(self.k.snapshot(self.key)['jobs'][0]['transfer']['verified'],len(raw))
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
            op.assert_called_once_with('qilo-app-demo.service','recover')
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

    def test_codec_limits(self):
        import base64,zlib
        raw=b'0123456789'*80000
        blob=fleet.encode(raw,0,fleet.WIRE)
        self.assertEqual(blob['codec'],'zlib')
        self.assertEqual(fleet.decode(blob,0),raw[:fleet.EXPANDED])
        binary=secrets.token_bytes(80000)
        self.assertEqual(fleet.decode(fleet.encode(binary,0,fleet.WIRE),0),binary[:fleet.WIRE])
        self.assertEqual(fleet.decode(fleet.encode(binary,0),0),binary[:fleet.BLOCK])
        for invalid in (dict(length=0),dict(length=True),dict(length=fleet.EXPANDED+1),
                        dict(codec='unknown'),dict(data='abcd'),
                        dict(data=base64.b64encode(zlib.compress(raw)).decode())):
            with self.assertRaises(ValueError):fleet.decode(dict(blob,**invalid),0)

    def test_transfer_disconnect_and_stale_ticket(self):
        self.k.compact_edge=True
        self.k.compact_pc.add(self.key)
        self.act('approve',id=self.job('transfer','pc|x3|a.txt')['id'])
        src=fleet.folder(self.root/'pc',self.scope)/'a.txt'
        src.write_bytes(b'a'*300000)
        self.do('pc')
        first=self.k.work(self.key,'x3')
        self.assertEqual(first['blob']['codec'],'zlib')
        reply=fleet.execute(first,self.root/'x3','x3')
        self.k.disconnected(self.key,first)
        retry=self.k.work(self.key,'x3')
        self.assertNotEqual(first['ticket'],retry['ticket'])
        self.k.work(self.key,'x3',reply)
        self.assertEqual(self.k.jobs(self.key)[0]['steps'][1]['state'],'running')
        self.k.work(self.key,'x3',fleet.execute(retry,self.root/'x3','x3'))
        self.assertEqual(self.k.jobs(self.key)[0]['offset'],fleet.EXPANDED)
        while self.k.jobs(self.key)[0]['state'] not in fleet.FINAL:
            self.do('pc')
            self.do('x3')
        self.assertEqual((self.root/'x3'/self.scope/'a.txt').read_bytes(),src.read_bytes())

    def test_disconnect_cannot_replay_service(self):
        self.act('approve',id=self.job('service','x3|restart|metrics')['id'])
        task=self.k.work(self.key,'x3')
        self.k.disconnected(self.key,task)
        self.assertIsNone(self.k.work(self.key,'x3'))
        with patch('kernel.time.time',return_value=time.time()+60):
            self.assertEqual(self.k.snapshot(self.key)['jobs'][0]['state'],'failed')

    def test_fast_requests_still_require_confirmation(self):
        from standby import service_intent
        action=service_intent('请帮我重启 X3 上的资源采样服务。')
        self.assertEqual(action,dict(kind='service',arg='x3|restart|metrics'))
        self.assertEqual(self.job(**action)['state'],'confirm')
        self.assertIsNone(self.k.work(self.key,'x3'))
        self.assertEqual(service_intent('看看服务器的服务状态')['arg'],'vps|services')
        for text in ['不要重启 X3 的资源采样服务','启动 X3 的其他服务','启动VPS accelerator','重启x3 metrics 再重启vps','如何重启VPS metrics？']:
            self.assertIsNone(service_intent(text))

    def test_interactive_precedes_transfer(self):
        self.act('approve',id=self.job('transfer','x3|pc|data.png')['id'])
        self.job('diagnose','x3|services')
        self.assertEqual(self.k.work(self.key,'x3')['kind'],'diagnose')

    def test_service_authority(self):
        import system_ops as ops
        unit=ops.METRICS
        with patch.object(ops,'allowed',return_value={unit}),patch.object(ops,'call') as call:
            for name,verb in [('sshd.service','stop'),('qilo-app-foreign.service','start'),
                               ('jarvis-edge.service','restart'),(unit,'enable'),(unit,'restart;reboot')]:
                with self.assertRaises((PermissionError,ValueError)):
                    ops.handle('x3',dict(unit=name,verb=verb))
            call.assert_not_called()
            with patch.object(ops,'status',return_value=dict(ActiveState='inactive')):
                with self.assertRaises(ValueError):ops.handle('x3',dict(unit=unit,verb='recover'))
                call.assert_not_called()
            with patch.object(ops,'status',side_effect=[dict(ActiveState='active',InvocationID='a'),dict(ActiveState='active',InvocationID='b')]):
                row=ops.handle('x3',dict(unit=unit,verb='restart'))
                self.assertEqual(row['InvocationID'],'b')
                call.assert_called_once_with('/usr/bin/systemctl','--no-ask-password','restart',unit)

    def test_active_service_watch_does_not_restart_manual_stop(self):
        j=self.job('service','x3|watch|metrics')
        self.act('approve',id=j['id'])
        with patch('fleet.policy',return_value={'metrics':'qilo-app-metrics.service'}),patch('fleet.state',return_value='inactive'),patch('fleet.operate') as op:
            for _ in range(3):
                self.k.db.execute('UPDATE watches SET due=0')
                self.assertIn('已停止',self.do('x3')['text'])
            op.assert_not_called()

    def test_receiver_detects_same_size_source_edit(self):
        self.act('approve',id=self.job('transfer','pc|x3|edit.txt')['id'])
        src=fleet.folder(self.root/'pc',self.scope)/'edit.txt'
        src.write_bytes(b'a'*(fleet.BLOCK+2))
        self.do('pc')
        self.do('x3')
        src.write_bytes(b'b'*(fleet.BLOCK+2))
        self.do('pc')
        self.assertFalse(self.do('x3')['ok'])
        self.assertFalse((self.root/'x3'/self.scope/'edit.txt').exists())

    def test_handshake_route_refresh_without_replaying_actions(self):
        import continuity as link
        from unittest.mock import MagicMock
        import ssl
        ctx=MagicMock()
        ctx.wrap_socket.return_value.getpeercert.return_value=b'fixture'
        with patch.object(link,'_cached',None),patch.object(link,'host',return_value='192.0.2.1'), \
             patch.object(link,'physical_sources',return_value=['192.0.2.10','192.0.2.11']), \
             patch.object(link,'fingerprint',return_value=fleet.sha(b'fixture')), \
             patch.object(link.ssl,'create_default_context',return_value=ctx), \
             patch.object(link.socket,'create_connection',side_effect=[TimeoutError(),MagicMock()]) as connect:
            self.assertIs(link.dial(),ctx.wrap_socket.return_value)
            self.assertEqual([c.kwargs['source_address'][0] for c in connect.call_args_list],['192.0.2.10','192.0.2.11'])
            connect.reset_mock()
            connect.side_effect=ssl.SSLError('certificate')
            with self.assertRaises(ssl.SSLError):link.dial()
            connect.assert_called_once()
