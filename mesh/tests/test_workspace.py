import asyncio
import datetime
import hashlib
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import code_agent as agent
from library_store import parse
from standby import Store,digest


class Workspace(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.s=Store(Path(tmp.name)/'data.sqlite')
        self.addCleanup(self.s.db.close)
        self.a,self.b,self.c=map(digest,('owner','other','guest'))
        for k in (self.a,self.b,self.c):
            self.s.manage(dict(op='allow',key=k,share=k!=self.c,fleet=k!=self.c))
        self.lib=self.s.library

    async def call(self,action,key=None,reader=None,**kw):
        return await self.lib.handle(key or self.a,dict(action=action,**kw),'phone',reader)

    async def test_private_exchange(self):
        raw='验收时间在周三下午'.encode()
        for sha in ('bad',hashlib.sha256(raw).hexdigest()):
            reader=asyncio.StreamReader()
            reader.feed_data(raw)
            upload=self.call('upload',reader=reader,name='安排.md',size=len(raw),sha=sha)
            if sha=='bad':
                with self.assertRaises(ValueError):await upload
            else:listing,_=await upload
        fid=listing['files'][0]['id']
        self.assertEqual(self.lib.search(self.a,'验收时间')[0]['excerpt'],raw.decode())
        self.assertEqual(self.lib.search(self.b,'验收'),[])
        self.assertEqual((await self.call('download',id=fid))[1],raw)
        with self.assertRaises(ValueError):await self.call('download',key=self.b,id=fid)
        with self.assertRaises(ValueError):await self.call('delete',key=self.b,id=fid)
        with self.assertRaises(ValueError):await self.call('list',key=self.c)
        with self.assertRaises(ValueError):self.lib.save(self.a,'../file.txt',raw,'pc',[])
        self.assertEqual(self.lib.save(self.a,'安排.md',raw,'pc',[]),fid)
        await self.call('delete',id=fid)
        self.assertFalse(self.s.db.execute('SELECT 1 FROM passages').fetchall())

    async def test_docx(self):
        f=io.BytesIO()
        with zipfile.ZipFile(f,'w') as z:
            z.writestr('word/document.xml','<w:p xmlns:w="word"><w:t>智能</w:t><w:t>助手</w:t></w:p>')
        self.assertEqual(await parse('name.docx',f.getvalue()),[[1,'智能助手']])
        self.assertEqual(await parse('image.png',b'none'),[])

    async def test_brief_and_ack(self):
        def alerts():return self.s.db.execute('SELECT id FROM notices WHERE k=?',(self.a,)).fetchall()
        day=datetime.datetime(2026,10,1,9)
        self.lib.brief(self.a,day)
        self.assertFalse(alerts())
        await self.call('prefs',events=True,daily=540)
        self.lib.brief(self.a,day.replace(hour=8))
        self.assertFalse(alerts())
        self.lib.brief(self.a,day)
        self.lib.brief(self.a,day)
        self.assertEqual(len(alerts()),1)
        fid=self.lib.save(self.a,'a.txt',b'hello','pc',[])
        self.assertEqual(len(alerts()),2)
        await self.call('delete',id=fid)
        self.assertEqual(len(alerts()),1)
        self.s.edit(self.a,dict(type='ack',id=alerts()[0][0]))
        self.lib.brief(self.a,day)
        self.assertFalse(alerts())
        self.lib.brief(self.a,day+datetime.timedelta(days=1))
        self.assertEqual(len(alerts()),1)
        self.s.kernel.act(self.a,dict(op='toggle',kind='proactive',enabled=False),'phone')
        self.assertFalse(alerts())

    def test_code_approval(self):
        m=dict(kind='code',op='run',arg='fix price',nonce='job-request')
        with self.assertRaises(ValueError):self.s.kernel.act(self.c,m,'phone')
        j=self.s.kernel.act(self.a,m,'agent')
        self.assertEqual(j['state'],'confirm')
        self.assertFalse(self.s.kernel.work(self.a,'pc'))
        self.s.kernel.act(self.a,dict(op='approve',id=j['id']),'phone')
        self.assertEqual(self.s.kernel.work(self.a,'pc')['id'],j['id'])


class Coding(unittest.TestCase):
    def test_retry_branch_and_revocation(self):
        with tempfile.TemporaryDirectory() as d,patch.object(agent,'AREA',Path(d)/'jobs'):
            root=Path(d)/'demo'
            root.mkdir()
            agent.git(root,'init','-b','main')
            (root/'main.py').write_text('price=3\n')
            (root/'secrets.py').write_text('hidden=True\n')
            agent.git(root,'add','.')
            agent.git(root,'-c','user.name=Test','-c','user.email=test@localhost','commit','-m','init')
            key=digest('owner')
            agent.bind(key,root,'syntax')
            task=dict(arg='fix price',id='b'*20)
            with self.assertRaises(agent.ProjectError):agent.execute(task,key,lambda:False)
            replies=[dict(files=['main.py','secrets.py'],plan='fix')]
            replies.extend(dict(edits=[dict(file='main.py',old='price=3',new=s)]) for s in ('price=','price=4'))
            with patch.object(agent,'ask',side_effect=replies) as ask:
                out=agent.execute(task,key,lambda:True)
                self.assertNotIn('secrets.py',str(ask.call_args_list))
                self.assertIn('jarvis/job-',out)
                self.assertEqual(agent.execute(task,key,lambda:True),out)
            self.assertEqual(agent.git(root,'branch','--show-current'),'main')
            self.assertEqual((root/'main.py').read_text(),'price=3\n')
            self.assertEqual(agent.git(root,'show','jarvis/job-'+task['id']+':main.py'),'price=4')
            agent.bind(key,'',None)
            with self.assertRaises(agent.ProjectError):agent.execute(task,key,lambda:True)
