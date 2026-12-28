"""Per-pair exchange and a source-attributed notebook. No uploads enter the executable tree."""
import asyncio
import base64
import hashlib
import io
import json
import os
import re
import secrets
import sqlite3
import sys
import time
import zipfile
from pathlib import Path

LIMIT=8*1024*1024
QUOTA=64*1024*1024
TEXT={'.md','.txt','.csv','.json','.log','.rst'}
TYPES=TEXT|{'.pdf','.docx','.png','.jpg','.jpeg','.webp','.wav','.mp3','.mp4','.xlsx','.pptx','.zip'}
def extract(name,raw):
    ext=Path(name).suffix.lower()
    if ext=='.pdf':
        from pypdf import PdfReader
        reader=PdfReader(io.BytesIO(raw),strict=False)
        for i,page in enumerate(reader.pages):
            if i>=120:break
            yield i+1,page.extract_text() or ''
    elif ext=='.docx':
        from xml.etree import ElementTree as ET
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            if z.getinfo('word/document.xml').file_size>LIMIT:raise ValueError()
            data=z.read('word/document.xml')
            if b'<!DOCTYPE' in data.upper():raise ValueError()
            yield 1,'\n'.join(''.join(p.itertext()) for p in ET.fromstring(data).iter() if p.tag.endswith('}p'))
    elif ext in TEXT:
        try:text=raw.decode('utf-8-sig')
        except UnicodeDecodeError:text=raw.decode('gb18030')
        yield 1,text

def pages(name,data):
    chunks=[]
    for page,text in extract(name,data):
        text=' '.join(text.split())
        for i in range(0,len(text),380):
            chunks.append((page,text[i:i+460]))
            if len(chunks)>=400:return chunks
    return chunks

async def parse(name,data):
    if Path(name).suffix.lower() not in TEXT|{'.pdf','.docx'}:return []
    proc=await asyncio.create_subprocess_exec(sys.executable,'-IB',str(Path(__file__).resolve()),name,
        stdin=asyncio.subprocess.PIPE,stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.DEVNULL)
    try:
        out,_=await asyncio.wait_for(proc.communicate(data),15)
        return json.loads(out) if proc.returncode==0 else []
    except (ValueError,TimeoutError):return []
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()

def terms(text):
    words=re.findall(r'[a-z0-9_]+|[\u3400-\u9fff]+',text.casefold())
    return {t for word in words for t in ([word] if word.isascii() or len(word)<2 else
        [word[i:i+2] for i in range(len(word)-1)]) if t}

class Library:
    def __init__(self,store):
        self.store=store
        self.db=store.db
        self.active=0
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS files(
          id TEXT PRIMARY KEY,k TEXT REFERENCES phones ON DELETE CASCADE,name TEXT,stamp INTEGER,
          origin TEXT,sha TEXT,data BLOB,UNIQUE(k,sha,name));
        CREATE TABLE IF NOT EXISTS passages(
          file TEXT REFERENCES files ON DELETE CASCADE,page INTEGER,body TEXT);
        CREATE INDEX IF NOT EXISTS by_file ON passages(file);
        CREATE TABLE IF NOT EXISTS assistant_prefs(
          k TEXT PRIMARY KEY REFERENCES phones ON DELETE CASCADE,daily INTEGER,events INTEGER,seen TEXT);
        """)

    def check(self,k):
        if not self.store.grant(k)['shared']:raise ValueError('配对时需要开启共享记忆')
        if 'library' not in self.store.kernel.allowed(k):raise ValueError('请先开启文件与知识库插件')

    def search(self,k,q):
        self.check(k)
        if not isinstance(q,str) or not 0<len(q.strip())<=180:raise ValueError()
        query=q.strip().casefold()
        tokens=sorted(terms(query))[:24]
        hits=[]
        for fid,name,page,body in self.db.execute("""SELECT f.id,f.name,p.page,p.body FROM files f
                JOIN passages p ON p.file=f.id WHERE f.k=? ORDER BY f.stamp DESC""",(k,)):
            content=body.casefold()
            score=10*(query in content)+sum(t in content for t in tokens)
            if score:
                center=content.find(query)
                if center<0:center=next((content.find(t) for t in sorted(tokens) if t in content),0)
                start=max(0,center-70)
                hits.append((score,dict(id=fid,name=name,page=page,excerpt=body[start:start+230])))
        return [row for _,row in sorted(hits,key=lambda v:-v[0])[:5]]

    def listing(self,k):
        self.check(k)
        files=[dict(r) for r in self.db.execute("""SELECT id,name,stamp,origin,sha,length(data) AS size,
              (SELECT count(*) FROM passages WHERE file=files.id) AS chunks FROM files
              WHERE k=? ORDER BY stamp DESC,rowid DESC""",(k,))]
        return dict(files=files,prefs=self.prefs(k),used=sum(f['size'] for f in files),quota=QUOTA)

    def save(self,k,name,raw,origin,chunks):
        self.check(k)
        if (not isinstance(name,str) or not 1<=len(name)<=110 or not name.isprintable()
            or re.search(r'[\\/:*?"<>|]',name) or name[0] in '. ' or name[-1] in '. '
            or Path(name).suffix.lower() not in TYPES or not 0<len(raw)<=LIMIT):
            raise ValueError('请选择 8 MB 以内的文档、图片、音视频或 ZIP 文件')
        sha=hashlib.sha256(raw).hexdigest()
        with self.db:
            row=self.db.execute('SELECT id FROM files WHERE k=? AND name=? AND sha=?',(k,name,sha)).fetchone()
            if row:return row[0]
            count,used=self.db.execute('SELECT count(*),coalesce(sum(length(data)),0) FROM files WHERE k=?',(k,)).fetchone()
            if count>=48 or used+len(raw)>QUOTA:raise ValueError('资料库已满，请先清理文件')
            fid=secrets.token_hex(12)
            self.db.execute('INSERT INTO files VALUES(?,?,?,?,?,?,?)',(fid,k,name,int(time.time()),origin,sha,raw))
            self.db.executemany('INSERT INTO passages VALUES(?,?,?)',[(fid,p,b) for p,b in chunks])
        self.notify(k,'file',fid,origin+' 新文件 · '+name)
        return fid

    def prefs(self,k):
        row=self.db.execute('SELECT daily,events FROM assistant_prefs WHERE k=?',(k,)).fetchone()
        return dict(row) if row else dict(daily=-1,events=0)

    def notify(self,k,kind,uid,text):
        if 'proactive' not in self.store.kernel.allowed(k):return
        if kind!='daily' and not self.prefs(k)['events']:return
        nid='a'+hashlib.sha256((kind+uid).encode()).hexdigest()[:24]
        with self.db:
            if kind in ('file','result') and hasattr(self.store,'life'):
                try:self.store.life.event(k,'service','upload' if kind=='file' else 'task',text,kind+uid)
                except ValueError:return
            self.db.execute('INSERT OR IGNORE INTO notices VALUES(?,?,?,?)',(k,nid,text[:225],int(time.time())))
            self.db.execute('DELETE FROM notices WHERE k=? AND rowid NOT IN (SELECT rowid FROM notices WHERE k=? ORDER BY rowid DESC LIMIT 12)',(k,k))

    def brief(self,k,now):
        row=self.db.execute('SELECT daily,seen FROM assistant_prefs WHERE k=?',(k,)).fetchone()
        if not row or row[0]<0 or now.hour*60+now.minute<row[0] or row[1]==str(now.date()):return
        if 'proactive' not in self.store.kernel.allowed(k):return
        midnight=int(now.replace(hour=0,minute=0,second=0,microsecond=0).timestamp())
        todo=[r[0] for r in self.db.execute('SELECT text FROM notes WHERE k=? AND ack=0 AND due>0 AND due<? ORDER BY due',(k,midnight+86400))]
        files=self.db.execute('SELECT count(*) FROM files WHERE k=? AND stamp>=?',(k,midnight-86400)).fetchone()[0]
        pending=sum(j['state']=='confirm' for j in self.store.kernel.jobs(k))
        body=f'{now:%m/%d} 日程 · {len(todo)} 项到期或逾期 · {pending} 项待确认 · 昨日至今新增 {files} 份资料'
        if todo:body+='。优先处理 '+todo[0][:72]
        self.notify(k,'daily',str(now.date()),body)
        with self.db:self.db.execute('UPDATE assistant_prefs SET seen=? WHERE k=?',(str(now.date()),k))

    async def handle(self,k,m,origin,reader):
        self.check(k)
        action=m['action']
        raw=b''
        if action=='upload':
            n=m['size']
            if type(n)!=int or not 0<n<=LIMIT or self.active>=2:raise ValueError('文件过大或服务繁忙')
            self.active+=1
            try:
                raw=await asyncio.wait_for(reader.readexactly(n),65)
                if hashlib.sha256(raw).hexdigest()!=m['sha']:raise ValueError('上传校验失败')
                name=m['name']
                if not isinstance(name,str) or len(name)>110 or not name.isprintable():raise ValueError()
                chunks=await parse(name,raw)
                self.save(k,name,raw,origin,chunks)
                raw=b''
            finally:self.active-=1
        elif action=='download':
            f=self.db.execute('SELECT name,sha,data FROM files WHERE id=? AND k=?',(m['id'],k)).fetchone()
            if not f:raise ValueError('文件不存在')
            return dict(name=f[0],sha=f[1],size=len(f[2])),f[2]
        elif action=='delete':
            with self.db:
                if not self.db.execute('DELETE FROM files WHERE k=? AND id=?',(k,m['id'])).rowcount:raise ValueError('文件不存在')
                if hasattr(self.store,'life'):
                    self.db.execute("DELETE FROM life_events WHERE k=? AND origin='service' AND uid=?",(k,'file'+m['id']))
                nid='a'+hashlib.sha256(('file'+m['id']).encode()).hexdigest()[:24]
                self.db.execute('DELETE FROM notices WHERE k=? AND id=?',(k,nid))
                self.db.execute("DELETE FROM jobs WHERE k=? AND json_extract(payload,'$.kind')='library'",(k,))
                self.db.execute('DELETE FROM turns WHERE k=?',(k,))
        elif action=='search':return dict(hits=self.search(k,m['query'])),b''
        elif action=='prefs':
            if 'proactive' not in self.store.kernel.allowed(k):raise ValueError('请先启用主动助手插件')
            if type(m['daily'])!=int or not -1<=m['daily']<=1439 or type(m['events'])!=bool:raise ValueError()
            with self.db:
                self.db.execute('''INSERT INTO assistant_prefs VALUES(?,?,?,NULL)
                    ON CONFLICT(k) DO UPDATE SET daily=excluded.daily,events=excluded.events''',(k,m['daily'],m['events']))
        elif action!='list':raise ValueError()
        return self.listing(k),raw

if __name__=='__main__':
    if sys.platform=='linux':
        import resource
        resource.setrlimit(resource.RLIMIT_AS,(170*1024**2,)*2)
        resource.setrlimit(resource.RLIMIT_CPU,(10,10))
    sys.path.insert(0,str(Path(__file__).with_name('pypdf.whl')))
    sys.stdout.buffer.write(json.dumps(pages(sys.argv[1],sys.stdin.buffer.read(LIMIT)),ensure_ascii=False).encode('utf8'))
