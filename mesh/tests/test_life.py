import datetime as dt
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from life import Life,ZONE,next_due,parse
from standby import Store,digest
import personal,sources

def ts(d):
    return int(dt.datetime.fromisoformat(d).replace(tzinfo=ZONE).timestamp())

class Timelines(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir=Path(tmp.name)
        self.s=Store(self.dir/'life.db')
        self.addCleanup(self.s.db.close)
        self.k=digest('test-owner')
        self.other=digest('test-guest')
        self.s.manage(dict(op='allow',key=self.k,share=True,voice=True,fleet=True))
        self.s.manage(dict(op='allow',key=self.other))
        self.l=self.s.life
        self.n=ts("2026-01-01 09:00")

    def test_c3_opt_in(self):
        from c3_gateway import Stream,timeline_sink
        original=personal.database
        with patch.object(personal,"database",side_effect=lambda:original(self.dir)):
            link=Stream()
            send=timeline_sink(lambda *a,**kw:dict(ok=True))
            self.assertTrue(link.ingest(b"J4 acdb1234 1 beat 0\n",send))
            self.assertTrue(link.ingest(b"J4 acdb1234 2 sense 1\n",send))
            self.assertFalse(link.ingest(b"J4 acdb1234 2 sense 1\n",send))
            self.assertTrue(link.ingest(b"J4 acdb1234 3 stop 1\n",send))
            db=original(self.dir)
            self.addCleanup(db.close)
            self.assertEqual([e['source'] for e in personal.execute(db,{})['events']],['button','motion'])

    def test_edge(self):
        from edge_worker import Sensing
        from time import monotonic
        sensor=Sensing()
        f=self.dir/'sensor.json'
        self.assertFalse(sensor.read(f))
        f.write_text(json.dumps(dict(stamp=monotonic(),values=dict(person=True,temperature=28,humidity=-12,motion='raw',button=True))))
        events=sensor.read(f)
        self.assertEqual(len(events),3)
        self.assertFalse(sensor.read(f))
        self.s.edge_events([self.k],events)
        self.assertFalse(self.l.handle(self.k,{},'phone')['events'])
        self.s.life_api(self.k,dict(op='edge',enabled=True),'phone')
        self.s.edge_events([self.k],events)
        self.assertEqual(len(self.l.handle(self.k,{},'phone')['events']),3)
        self.assertFalse(self.l.handle(self.other,{},'phone')['events'])
        self.s.life_api(self.k,dict(op='edge',enabled=False),'phone')
        self.s.edge_events([self.k],[dict(source='motion',body='new')])
        self.assertEqual(len(self.l.handle(self.k,{},'phone')['events']),3)

    def test_calendars(self):
        for exp,expected in [('D 08:00','2026-01-02 08:00'),('W 1 08:30','2026-01-05 08:30'),
                             ('M 31 08:00','2026-01-31 08:00'),('A 2027-12-31 23:59','2027-12-31 23:59')]:
            self.assertEqual(next_due(exp,self.n),ts(expected))
        self.assertEqual(next_due('M 31 08:00',ts('2026-01-31 10:00')),ts('2026-03-31 08:00'))
        for exp in ['D 24:00|x','E mystery|x','M 32 08:00|x','A 2020-01-01 08:00|x','W 0 10:00|x','D 10:00']:
            with self.assertRaises(ValueError):parse(exp,self.n)

    def test_delivery_retry(self):
        self.l.add(self.k,'D 09:01|晨间提醒',self.n)
        now=self.n+86400*4+60
        out=[]
        def fail(row):raise OSError()
        self.l.tick(self.k,fail,now)
        self.l.tick(self.k,out.append,now+10)
        self.assertEqual(out,[])
        self.l.tick(self.k,out.append,now+31)
        self.l.tick(self.k,out.append,now+32)
        self.assertEqual(len(out),1)
        self.assertEqual(self.l.handle(self.k,{},'phone',now+35)['history'][0]['attempt'],2)

    def test_scope_and_purge(self):
        with self.assertRaises(ValueError):self.s.life_api(self.other,{},'phone')
        with self.assertRaises(ValueError):self.l.event(self.k,'phone','window','test')
        with self.assertRaises(ValueError):self.l.event(self.k,'phone','notice','验证码 123456')
        m=dict(op='event',source='notice',body='导师通知：天琴项目需要周报')
        self.s.life_api(self.k,m,'phone')
        self.s.life_api(self.k,m,'phone')
        self.s.life_api(self.k,dict(op='event',source='file',body='天琴项目周报.docx'),'desktop')
        self.assertEqual(len(self.s.life_api(self.k,{},'phone')['events']),2)
        self.assertTrue(self.s.life_api(self.k,{},'phone')['links'])
        def lookup():return self.s.kernel.act(self.k,dict(op='run',kind='context',arg='天琴',nonce='fixture-123'),'agent')
        with self.assertRaises(ValueError):lookup()
        self.s.life_api(self.k,dict(op='settings',muted=False,model=True),'phone')
        self.assertIn('天琴',lookup()['result'])
        self.s.life_api(self.k,dict(op='settings',muted=False,model=False),'phone')
        self.assertNotIn('天琴',str(self.s.kernel.snapshot(self.k)))
        with self.assertRaises(ValueError):lookup()
        self.s.manage(dict(op='revoke',key=self.k))
        self.assertEqual(self.l.events(self.k,2**31),[])
        self.assertFalse(self.s.db.execute('SELECT 1 FROM life_events').fetchone())

    def test_privacy_and_delivery_independent(self):
        self.s.life_api(self.k,dict(op='settings',model=True,muted=False),'phone')
        self.l.add(self.k,'E notice=组会&file=实验|计时')
        self.l.event(self.k,'phone','notice','实验组会延期')
        self.l.event(self.k,'desktop','file','实验计划')
        self.s.dispatch_life()
        self.assertEqual(len(self.s.state(self.k)['alerts']),1)
        self.s.life_api(self.k,dict(op='settings',model=False,muted=False),'phone')
        self.assertEqual(len(self.s.state(self.k)['alerts']),1)
        self.s.remember(self.k,'a','b')
        self.s.life_api(self.k,dict(op='settings',model=False,muted=True),'phone')
        self.assertTrue(self.s.db.execute("SELECT 1 FROM turns WHERE k=?",(self.k,)).fetchone())
        self.s.life_api(self.k,dict(op='clear'),'phone')
        self.assertFalse(self.s.state(self.k)['alerts'])

    def test_combine_rearm_cancel(self):
        uid=self.l.add(self.k,'E notice=导师&return|继续论文',self.n)
        out=[]
        def act(op):self.l.handle(self.k,dict(op=op,id=uid),'phone',self.n+22)
        self.l.event(self.k,'phone','notice','导师说有修改',stamp=self.n+2)
        self.l.tick(self.k,out.append,self.n+3)
        self.assertFalse(out)
        self.l.event(self.k,'desktop','return','回到电脑',stamp=self.n+8)
        self.l.tick(self.k,out.append,self.n+9)
        self.l.tick(self.k,out.append,self.n+10)
        self.assertEqual(len(out),1)
        act('pause')
        self.l.event(self.k,'phone','notice','导师说有新修改',stamp=self.n+13)
        self.l.event(self.k,'desktop','return','再次回到电脑',stamp=self.n+14)
        self.l.tick(self.k,out.append,self.n+17)
        act('resume')
        self.l.tick(self.k,out.append,self.n+25)
        self.assertEqual(len(out),1)
        act('cancel')
        self.assertFalse(self.l.handle(self.k,{},'phone')['plans'])

    def test_proposal_to_alert(self):
        j=self.s.kernel.act(self.k,dict(op='run',kind='routine',arg='E notice=导师|处理反馈',nonce='fixture-234'),'agent')
        self.assertEqual(j['state'],'confirm')
        self.assertFalse(self.s.life_api(self.k,{},'phone')['plans'])
        self.s.kernel.act(self.k,dict(op='approve',id=j['id']),'phone')
        self.s.life_api(self.k,dict(op='event',source='notice',body='导师消息'),'phone')
        self.s.dispatch_life()
        self.s.dispatch_life()
        alerts=self.s.state(self.k)['alerts']
        self.assertEqual(len(alerts),1)
        self.s.edit(self.k,dict(type='ack',id=alerts[0]['id']))
        self.s.dispatch_life()
        self.assertFalse(self.s.state(self.k)['alerts'])

    def test_local_alert_survives_reopen(self):
        db=personal.database(self.dir)
        item=dict(title='过期测试',id='abc',due_at='2026-01-01T08:59:00+08:00')
        p=self.dir/'test-reminders.json'
        p.write_text(json.dumps([item]))
        with patch.dict('os.environ',{'JARVIS_REMINDERS_PATH':str(p)}),patch('personal.time.time',return_value=self.n):
            notice=personal.execute(db,dict(op='tick'))['alerts'][0]
            self.assertEqual(notice['body'],item['title'])
            personal.execute(db,dict(op='ack',ids=[notice['id']]))
            db.close()
            db=personal.database(self.dir)
            self.assertFalse(personal.execute(db,dict(op='tick'))['alerts'])
            personal.execute(db,dict(op='capture',events=[dict(source='file',body='报告.txt')]))
            result=personal.execute(db,dict(op='list'))
            self.assertFalse(result['relay'])
            self.assertEqual(len(result['events']),1)
            personal.execute(db,dict(op='clear'))
            self.assertFalse(personal.execute(db,dict(op='list'))['events'])
            db.close()

    def test_feeds(self):
        with patch.object(sources,'download',return_value=b'<rss><item><title>One</title></item></rss>'):
            self.assertEqual(sources.collect({'rss':'https://example.org'})[0][0]['body'],'One')
        with patch.object(sources.socket,'getaddrinfo',return_value=[(0,0,0,'',('198.18.0.33',443))]):
            sources.public_host('github.com')
            with self.assertRaises(ValueError):sources.public_host('github.com.local')
        with patch.object(sources.socket,'getaddrinfo',return_value=[(0,0,0,'',('127.0.0.1',443))]):
            with self.assertRaises(ValueError):sources.public_host('github.com')
        with self.assertRaises(ValueError):sources.download('http://localhost')
        with self.assertRaises(ValueError):sources.download('https://127.0.0.1')
