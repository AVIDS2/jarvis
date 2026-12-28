"""Per-owner event ledger and bounded automations. No shell, URLs or tool calls in rules."""
import datetime as dt
import hashlib
import json
import math
import re
import secrets
import time
from collections import Counter

ZONE=dt.timezone(dt.timedelta(hours=8))
SOURCES={
    'phone':{'notice','calendar','contact','location','app','share','screen'},
    'desktop':{'button','motion','window','file','clipboard','browser','screen','mail','github','weather','rss','paper','share','return','build'},
    'edge':{'person','motion','temperature','humidity','button'},
    'service':{'upload','task','progress','expense','note'}
}
ALL=set.union(*SOURCES.values())
FORMAT='北京时间。每天 D HH:MM，周 W 1-7 HH:MM，月 M 1-31 HH:MM，单次 A YYYY-MM-DD HH:MM，事件 E 来源=关键词，可用 & 连接。后接 |提醒内容 或 |摘要 标题。例 W 1 08:00|摘要 周一安排。来源 notice/calendar/file/window/browser/return/build/task/person/mail/github/rss/weather/paper。'
SENSITIVE=re.compile(r'(?i:\b[a-f0-9]{32,}\b)|验证码|动态口令|一次性密码|密码重置|(?i:\b(?:otp|passcode|password|authorization|bearer)\b|sk-[a-z0-9_-]{10,}|gh[pousr]_[a-z0-9]{12,})')

def clean(text,limit=240):
    if not isinstance(text,str):raise ValueError('需要文字')
    text=' '.join(text.split())
    if not text or SENSITIVE.search(text):raise ValueError('空白或敏感内容已跳过')
    return text[:limit]

def terms(text):
    words=re.findall(r'[a-z0-9_]{2,}|[\u3400-\u9fff]+',text.casefold())
    return {p for w in words for p in ([w] if w.isascii() or len(w)<2 else [w[i:i+2] for i in range(len(w)-1)])}

def vector(words):
    v=Counter()
    for w in words:
        n=int.from_bytes(hashlib.blake2s(w.encode(),digest_size=4).digest(),'big')
        v[n%2048]+=1 if n&2048 else -1
    return v

def similarity(a,b):
    return sum(v*b.get(k,0) for k,v in a.items())/max(1,math.sqrt(sum(x*x for x in a.values())*sum(y*y for y in b.values())))

def next_due(expr,stamp):
    now=dt.datetime.fromtimestamp(stamp,ZONE)
    if expr.startswith('E '):
        filters=expr[2:].split('&')
        if not 1<=len(filters)<=4:raise ValueError('最多四个条件')
        for f in filters:
            key,eq,value=f.partition('=')
            if key not in ALL or eq and not value or len(value)>48:raise ValueError('请检查事件来源或关键词')
        return 0
    if re.fullmatch(r'A \d{4}-\d\d-\d\d \d\d:\d\d',expr):
        t=dt.datetime.strptime(expr,'A %Y-%m-%d %H:%M').replace(tzinfo=ZONE)
        if t<=now:raise ValueError('请选择未来时间')
        return int(t.timestamp())
    m=re.fullmatch(r'(D|W [1-7]|M (?:[1-9]|[12]\d|3[01])) ([01]\d|2[0-3]):([0-5]\d)',expr)
    if not m:raise ValueError('请检查周期和时间')
    kind,h,minute=m.groups()
    today=now.replace(hour=int(h),minute=int(minute),second=0,microsecond=0)
    for i in range(64):
        t=today+dt.timedelta(days=i)
        if t>now and kind in ('D',f'W {t.isoweekday()}',f'M {t.day}'):return int(t.timestamp())
    raise ValueError('无有效日期')

def parse(spec,stamp):
    if not isinstance(spec,str) or len(spec)>180 or not spec.isprintable():raise ValueError('计划最长 180 字')
    expr,sep,text=spec.partition('|')
    if not sep:raise ValueError('缺少任务内容')
    return expr.strip(),clean(text),next_due(expr.strip(),stamp)

def public(row):return dict(row) if row else {}

class Life:
    def __init__(self,db):
        self.db=db
        db.executescript("""
        CREATE TABLE IF NOT EXISTS life_events(
          id INTEGER PRIMARY KEY AUTOINCREMENT,k TEXT REFERENCES phones ON DELETE CASCADE,
          origin TEXT,source TEXT,body TEXT,stamp INTEGER,uid TEXT,UNIQUE(k,origin,uid));
        CREATE INDEX IF NOT EXISTS life_idx ON life_events(k,stamp DESC);
        CREATE TABLE IF NOT EXISTS life_plans(
          id TEXT PRIMARY KEY,k TEXT REFERENCES phones ON DELETE CASCADE,expr TEXT,body TEXT,
          due INTEGER,state TEXT,cursor INTEGER,created INTEGER);
        CREATE TABLE IF NOT EXISTS life_runs(
          id TEXT PRIMARY KEY,k TEXT REFERENCES phones ON DELETE CASCADE,plan TEXT,body TEXT,stamp INTEGER,
          status TEXT,attempt INTEGER,retry INTEGER);
        CREATE TABLE IF NOT EXISTS life_edge(k TEXT PRIMARY KEY REFERENCES phones ON DELETE CASCADE);
        CREATE TABLE IF NOT EXISTS life_settings(
          k TEXT PRIMARY KEY REFERENCES phones ON DELETE CASCADE,muted INTEGER,model INTEGER);
        """)
    def rows(self,query,args=()):
        return [dict(x) for x in self.db.execute(query,args)]
    def prefs(self,k):
        row=public(self.db.execute('SELECT muted,model FROM life_settings WHERE k=?',(k,)).fetchone()) or {'muted':0,'model':0}
        return dict(row,edge=bool(self.db.execute('SELECT 1 FROM life_edge WHERE k=?',(k,)).fetchone()))
    def event(self,k,origin,source,body,uid='',stamp=None):
        if source not in SOURCES[origin]:raise ValueError('不支持的来源')
        now=int(time.time()) if stamp is None else int(stamp)
        body=clean(body,420)
        if uid:
            if not isinstance(uid,str) or not re.fullmatch(r'[a-zA-Z0-9._:-]{4,96}',uid):raise ValueError()
        else:uid=hashlib.sha256(f'{source}:{body}:{now//90}'.encode()).hexdigest()
        old=self.db.execute('SELECT 1 FROM life_events WHERE k=? AND origin=? AND source=? AND body=? AND stamp>?',(k,origin,source,body,now-60)).fetchone()
        if old:return False
        new=self.db.execute('INSERT OR IGNORE INTO life_events(k,origin,source,body,stamp,uid) VALUES(?,?,?,?,?,?)',(k,origin,source,body,now,uid)).rowcount
        self.trim(k,now)
        return bool(new)
    def trim(self,k,now):
        for table,cap in [('life_events',300),('life_runs',80)]:
            self.db.execute(f'DELETE FROM {table} WHERE k=? AND (stamp<? OR rowid IN (SELECT rowid FROM {table} WHERE k=? ORDER BY rowid DESC LIMIT -1 OFFSET ?))',(k,now-7*86400,k,cap))
    def add(self,k,spec,stamp=None,approved=True):
        now=int(time.time()) if stamp is None else int(stamp)
        expr,text,due=parse(spec,now)
        row=self.db.execute("SELECT id FROM life_plans WHERE k=? AND expr=? AND body=? AND state!='done'",(k,expr,text)).fetchone()
        if row:return row[0]
        if self.db.execute("SELECT count(*) FROM life_plans WHERE k=? AND state!='done'",(k,)).fetchone()[0]>=32:raise ValueError('最多 32 条计划')
        self.db.execute("DELETE FROM life_plans WHERE k=? AND state='done' AND created<?",(k,now-86400))
        cursor=self.db.execute('SELECT coalesce(max(id),0) FROM life_events WHERE k=?',(k,)).fetchone()[0]
        uid=secrets.token_hex(10)
        self.db.execute('INSERT INTO life_plans VALUES(?,?,?,?,?,?,?,?)',(uid,k,expr,text,due,'on' if approved else 'confirm',cursor,now))
        return uid
    def events(self,k,stamp):
        return self.rows('SELECT id,origin,source,body,stamp FROM life_events WHERE k=? AND stamp BETWEEN ? AND ? ORDER BY id DESC LIMIT 300',(k,stamp-7*86400,stamp))
    def context(self,k,q='',stamp=None):
        now=int(time.time()) if stamp is None else stamp
        events=self.events(k,now)
        needle=terms(q)
        if not needle and events:needle=terms(events[0]['body'])
        v=vector(needle)
        hits=[]
        for e in events:
            score=similarity(v,vector(terms(e['body'])))
            if q and q.casefold() not in e['body'].casefold() and score<.12:continue
            score+=.22/(1+(now-e['stamp'])/14400)
            if q and q.casefold() in e['body'].casefold():score+=1
            hits.append((score,e))
        ranked=[e for _,e in sorted(hits,key=lambda p:-p[0])]
        selected=[]
        for e in ranked:
            if not any(x['source']==e['source'] for x in selected):selected.append(e)
        selected.extend(e for e in ranked if e not in selected)
        return '\n'.join(f"[{e['origin']}/{e['source']} {dt.datetime.fromtimestamp(e['stamp'],ZONE):%m-%d %H:%M}] {e['body'][:140]}" for e in selected[:6]) or '暂无可用记录'
    def graph(self,events):
        # Only link different sources with actual common words. No identity inference.
        tokens=[terms(e['body']) for e in events]
        pairs=[]
        for i,a in enumerate(events):
            for j,b in enumerate(events[i+1:],i+1):
                if a['source']==b['source']:continue
                shared=sorted(tokens[i]&tokens[j])
                if len(shared)>=2 or any(len(w)>=4 for w in shared):
                    pairs.append(dict(a=a['id'],b=b['id'],words=shared[:4]))
        return sorted(pairs,key=lambda e:-len(e['words']))[:12]
    def tick(self,k,deliver,stamp=None):
        now=int(time.time()) if stamp is None else int(stamp)
        self.trim(k,now)
        events=None
        for p in self.rows("SELECT * FROM life_plans WHERE k=? AND state='on' AND due<=?",(k,now)):
            expr=p['expr']
            cursor=p['cursor']
            due=p['due']
            detail=''
            if expr.startswith('E '):
                if events is None:events=self.events(k,now)
                matches=[]
                for f in expr[2:].split('&'):
                    src,_,arg=f.partition('=')
                    hit=next((e for e in events if e['id']>cursor and e['source']==src and now-e['stamp']<3600 and arg.casefold() in e['body'].casefold()),None)
                    if not hit:break
                    matches.append(hit)
                else:
                    cursor=max(x['id'] for x in matches)
                    detail=' · '+' / '.join(x['body'][:55] for x in matches)
                if not detail:continue
            elif not expr.startswith('A '):due=next_due(expr,now)
            body=p['body']+detail
            if p['body'].startswith('摘要 '):body+=' · '+self.context(k,stamp=now).replace('\n',' / ')[:550]
            uid=p['id']+'-'+str(cursor if not p['due'] else p['due'])
            self.db.execute('INSERT OR IGNORE INTO life_runs VALUES(?,?,?,?,?,?,?,?)',(uid,k,p['id'],body,now,'pending',0,now))
            self.db.execute('UPDATE life_plans SET cursor=?,due=?,state=? WHERE id=?',(cursor,due,'done' if expr.startswith('A ') else 'on',p['id']))
        if self.prefs(k)['muted']:return
        for r in self.rows("SELECT * FROM life_runs WHERE k=? AND status='pending' AND retry<=? ORDER BY rowid LIMIT 8",(k,now)):
            attempt=r['attempt']+1
            try:
                deliver(r)
                status='sent'
            except (OSError,TimeoutError,ValueError):
                status='failed' if attempt>=5 else 'pending'
            self.db.execute('UPDATE life_runs SET status=?,attempt=?,retry=? WHERE id=?',(status,attempt,now+15*2**attempt,r['id']))
    def handle(self,k,m,origin,now=None):
        now=int(time.time()) if now is None else int(now)
        op=m.get('op','list')
        if op=='event':
            self.event(k,origin,m['source'],m['body'],m.get('uid',''),now)
        elif op=='add':self.add(k,m['spec'],now)
        elif op=='edge':
            if type(m.get('enabled'))!=bool:raise ValueError()
            self.db.execute('INSERT OR IGNORE INTO life_edge VALUES(?)' if m['enabled'] else 'DELETE FROM life_edge WHERE k=?',(k,))
        elif op=='settings':
            if type(m['muted'])!=bool or type(m['model'])!=bool:raise ValueError()
            self.db.execute('INSERT OR REPLACE INTO life_settings VALUES(?,?,?)',(k,m['muted'],m['model']))
        elif op in ('pause','resume','cancel'):
            uid=m['id']
            row=self.db.execute('SELECT * FROM life_plans WHERE k=? AND id=?',(k,uid)).fetchone()
            if not row:raise ValueError('计划不存在')
            if op=='cancel':
                self.db.execute('DELETE FROM life_plans WHERE id=?',(uid,))
            elif op=='pause':
                if row['state']!='on':raise ValueError()
                self.db.execute("UPDATE life_plans SET state='paused' WHERE id=?",(uid,))
            else:
                if row['state'] not in ('confirm','paused'):raise ValueError()
                due=next_due(row['expr'],now)
                self.db.execute("UPDATE life_plans SET state='on',due=?,cursor=(SELECT coalesce(max(id),0) FROM life_events WHERE k=?) WHERE id=?",(due,k,uid))
            if op!='resume':self.db.execute("DELETE FROM life_runs WHERE k=? AND plan=? AND status='pending'",(k,uid))
        elif op=='clear':
            for table in ('life_events','life_runs'):self.db.execute(f'DELETE FROM {table} WHERE k=?',(k,))
        elif op!='list':raise ValueError()
        self.trim(k,now)
        events=self.events(k,now)[:20]
        return dict(events=events,links=self.graph(events),prefs=self.prefs(k),
                    plans=self.rows('SELECT id,expr,body,state,due,created FROM life_plans WHERE k=? ORDER BY rowid DESC LIMIT 32',(k,)),
                    history=self.rows('SELECT id,body,stamp,status,attempt FROM life_runs WHERE k=? ORDER BY rowid DESC LIMIT 12',(k,)))
