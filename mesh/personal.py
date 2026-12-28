"""Local desktop scope. Data never crosses to a paired scope unless the user opts in."""
from pathlib import Path
import datetime as dt
import hashlib
import json
import os
import sqlite3
import sys
import time
from life import Life, clean, FORMAT

ROOT=Path(__file__).resolve().parents[1]
STATE=Path(os.getenv('LOCALAPPDATA',Path.home()))/'JarvisMesh'
OWNER='local'

def database(folder=STATE):
    folder.mkdir(parents=True,exist_ok=True)
    db=sqlite3.connect(folder/'personal.sqlite',timeout=6)
    db.row_factory=sqlite3.Row
    db.executescript("""
    PRAGMA secure_delete=ON;
    PRAGMA foreign_keys=ON;
    CREATE TABLE IF NOT EXISTS phones(k TEXT PRIMARY KEY);
    INSERT OR IGNORE INTO phones VALUES('local');
    CREATE TABLE IF NOT EXISTS p_settings(key TEXT PRIMARY KEY,value TEXT);
    CREATE TABLE IF NOT EXISTS p_outbox(id TEXT PRIMARY KEY,body TEXT,until INTEGER);
    CREATE TABLE IF NOT EXISTS p_alerts(id TEXT PRIMARY KEY,body TEXT,stamp INTEGER,seen INTEGER);
    CREATE TABLE IF NOT EXISTS documents(id TEXT PRIMARY KEY,name TEXT,stamp INTEGER);
    CREATE TABLE IF NOT EXISTS segments(doc TEXT REFERENCES documents ON DELETE CASCADE,page INTEGER,body TEXT,vec BLOB);
    CREATE INDEX IF NOT EXISTS segment_by_doc ON segments(doc);
    """)
    return db

def option(db,key,default=None):
    row=db.execute("SELECT value FROM p_settings WHERE key=?",(key,)).fetchone()
    return json.loads(row[0]) if row else default

def put(db,key,value):
    db.execute("INSERT OR REPLACE INTO p_settings VALUES(?,?)",(key,json.dumps(value)))

def record(life,source,text,now,uid=''):
    db=life.db
    if not life.event(OWNER,'desktop',source,text,uid,now):return
    cloud=option(db,'cloud')
    if cloud:
        row=db.execute('SELECT uid,source,body FROM life_events ORDER BY id DESC LIMIT 1').fetchone()
        db.execute('INSERT OR IGNORE INTO p_outbox VALUES(?,?,?)',(row[0],json.dumps(dict(row)),now+86400))
        db.execute('DELETE FROM p_outbox WHERE rowid NOT IN (SELECT rowid FROM p_outbox ORDER BY rowid DESC LIMIT 100)')

def flush(db):
    import terminal
    cloud=option(db,'cloud')
    if not cloud:return
    if cloud not in [d['cloud'] for d in terminal.devices().values() if d.get('share')]:
        with db:
            put(db,'cloud',None)
            db.execute('DELETE FROM p_outbox')
        return
    with db:db.execute('DELETE FROM p_outbox WHERE until<?',(time.time(),))
    for uid,body in db.execute('SELECT id,body FROM p_outbox ORDER BY rowid LIMIT 5').fetchall():
        if option(db,'cloud')!=cloud or not db.execute('SELECT 1 FROM p_outbox WHERE id=?',(uid,)).fetchone():return
        r=terminal.drive(cloud,dict(action='life',request=dict(op='event',**json.loads(body))))
        if r.get('error'):raise ValueError('配对端未允许共享')
        with db:db.execute('DELETE FROM p_outbox WHERE id=?',(uid,))

def deliver(db,row):
    db.execute('INSERT OR IGNORE INTO p_alerts VALUES(?,?,?,0)',(row['id'],row['body'],row['stamp']))

def reminders(db,now,path=None):
    p=path or Path(os.getenv('JARVIS_REMINDERS_PATH') or ROOT/'runtime/desktop-tools/reminders.json')
    if not p.exists() or p.stat().st_size>4194304:return
    try:rows=json.loads(p.read_text('utf8'))
    except (OSError,ValueError):return
    if not isinstance(rows,list):return
    for item in rows:
        try:
            stamp=dt.datetime.fromisoformat(item['due_at'].replace('Z','+00:00')).timestamp()
            if not item.get('completed_at') and now-86400<=stamp<=now:
                deliver(db,dict(id='rem-'+item['id'],body=str(item.get('title') or item.get('text') or '提醒到期')[:200],stamp=int(stamp)))
        except (ValueError,KeyError,TypeError,AttributeError):continue

def foreground(allow):
    if not allow or os.name!='nt':return ''
    import ctypes as c
    from ctypes import wintypes as w
    ui,kernel=c.windll.user32,c.windll.kernel32
    ui.GetForegroundWindow.restype=w.HWND
    pid=w.DWORD()
    hwnd=ui.GetForegroundWindow()
    if not hwnd:return ''
    ui.GetWindowThreadProcessId(w.HWND(hwnd),c.byref(pid))
    kernel.OpenProcess.restype=w.HANDLE
    proc=kernel.OpenProcess(0x1000,False,pid.value)
    if not proc:return ''
    try:
        size=w.DWORD(2048)
        path=c.create_unicode_buffer(size.value)
        if kernel.QueryFullProcessImageNameW(w.HANDLE(proc),0,path,c.byref(size)):
            name=Path(path.value).name.lower()
            if name in {a.strip().lower() for a in allow.split(',')}:return name
    finally:kernel.CloseHandle(w.HANDLE(proc))
    return ''

def execute(db,m):
    life=Life(db)
    now=int(time.time())
    op=m.get('op','list')
    with db:
        db.execute("BEGIN IMMEDIATE")
        if op=='relay':
            import terminal
            key=None
            if m.get('enabled') is True:
                grant=terminal.devices().get(m.get('device',''))
                if not grant or not grant.get('share'):raise ValueError('选择一个已授权共享的配对设备')
                key=grant['cloud']
            put(db,'cloud',key)
            db.execute('DELETE FROM p_outbox')
            op='list'
        if op=='tick':
            current=foreground(m.get('apps',''))
            previous=option(db,'current','')
            if current!=previous:
                put(db,'current',current)
                if current:record(life,'window',current,now)
        if op in ('capture','tick'):
            for event in m.get('events',[])[:24]:
                if event.get('source')=='clipboard' and (op!='tick' or not current):continue
                try:record(life,event['source'],event['body'],now,event.get('uid',''))
                except (KeyError,ValueError):continue
            if op=='capture':return {}
        if op=='event':
            record(life,m['source'],m['body'],now)
            op='list'
        if op=='removeDoc':
            db.execute('DELETE FROM documents WHERE id=?',(m['id'],))
            op='list'
        if op=='proposal':
            uid=life.add(OWNER,m['spec'],now,approved=False)
            return dict(id=uid,status=db.execute('SELECT state FROM life_plans WHERE id=?',(uid,)).fetchone()[0])
        if op=='lookup':
            if not life.prefs(OWNER)['model']:raise ValueError('请在本机工作台授权模型查询情境')
            return dict(evidence=life.context(OWNER,m.get('q','')),untrusted=True)
        if op=='tick':
            reminders(db,now)
            life.tick(OWNER,lambda r:deliver(db,r),now)
            db.execute('DELETE FROM p_alerts WHERE stamp<?',(now-7*86400,))
            items=[] if life.prefs(OWNER)['muted'] else life.rows("SELECT * FROM p_alerts WHERE seen=0 ORDER BY stamp LIMIT 6")
            pending=life.rows("SELECT id,created FROM life_plans WHERE state='confirm' LIMIT 8")
            return dict(proposals=pending,alerts=items,queue=db.execute('SELECT count(*) FROM p_outbox').fetchone()[0])
        if op=='ack':
            db.executemany('UPDATE p_alerts SET seen=1 WHERE id=?',[(k,) for k in m['ids']])
            return {}
        if op=='clear':
            db.execute("DELETE FROM p_settings WHERE key='current'")
            db.execute('DELETE FROM p_outbox')
            db.execute("UPDATE p_alerts SET body='',seen=1")
            db.execute('DELETE FROM documents')
        result=life.handle(OWNER,{**m,'op':op},'desktop',now)
        result.update(relay=bool(option(db,'cloud')),documents=life.rows('SELECT * FROM documents ORDER BY stamp DESC LIMIT 30'),
                      alerts=life.rows('SELECT * FROM p_alerts WHERE length(body)>0 ORDER BY stamp DESC LIMIT 6'))
        return result

def main():
    m=json.loads(sys.stdin.buffer.readline(131072))
    db=database()
    try:
        if m.get('op')=='activity':
            import terminal
            labels=list(terminal.devices())
            if len(labels)!=1:return dict(jobs=[])
            jobs=terminal.request(dict(op='list',device=labels[0])).get('kernel',{}).get('jobs',[])
            return dict(jobs=[dict(id=j['id'],name=j['name'],state=j['state'],created=j['created'],steps=[dict(state=s['state']) for s in j['steps']]) for j in jobs])
        if m.get('op')=='flush':
            flush(db)
            return {}
        if m.get('op')=='feeds':
            from sources import collect
            events,errors=collect(m['options'])
            execute(db,dict(op='capture',events=events))
            return dict(count=len(events),errors=errors)
        return execute(db,m)
    finally:db.close()

if __name__=='__main__':
    sys.stdout.reconfigure(encoding='utf8')
    try:print(json.dumps(main(),ensure_ascii=False))
    except Exception as e:print(json.dumps(dict(error=str(e) if type(e)==ValueError and not str(e).isascii() else '本机操作失败，请检查输入和环境')))
