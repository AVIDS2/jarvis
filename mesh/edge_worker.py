"""Outbound-only X3 worker. No shell, LAN listener, camera, GPIO or serial access."""
import datetime as dt
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import socket
import sqlite3
import ssl
import time
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
import fleet
import pi_worker

ZONE=dt.timezone(dt.timedelta(hours=8))
LABEL={'progresslog':'进展','blocker':'阻碍','planlog':'计划','clip':'资料','expense':'支出'}
def money(cents):
    return f'{cents//100}.{cents%100:02d} 元'

def resources():
    temp=int(Path('/sys/class/thermal/thermal_zone0/temp').read_text())/1000
    free=int(re.search(r'MemAvailable:\s+(\d+)',Path('/proc/meminfo').read_text())[1])//1024
    return f'芯片 {temp:.1f} °C · 可用内存 {free} MiB · 负载 {os.getloadavg()[0]:.2f}'

class Vault:
    def __init__(self,path):
        self.db=sqlite3.connect(path)
        self.db.row_factory=sqlite3.Row
        self.db.executescript("""
          PRAGMA secure_delete=ON;
          CREATE TABLE IF NOT EXISTS items(
            scope TEXT, id TEXT, stamp INTEGER, kind TEXT, body TEXT, cents INTEGER,
            PRIMARY KEY(scope,id));
          CREATE TABLE IF NOT EXISTS receipts(scope TEXT,id TEXT,reply TEXT,stamp INTEGER,
            PRIMARY KEY(scope,id));
        """)

    def reconcile(self,keep):
        # A complete, authenticated list. Forget revoked notebooks even after reconnects.
        if type(keep)!=list or any(not re.fullmatch('[0-9a-f]{64}',k) for k in keep):raise ValueError()
        with self.db:
            for table in ('items','receipts'):
                for row in self.db.execute('SELECT DISTINCT scope FROM '+table).fetchall():
                    if row[0] not in keep:
                        self.db.execute('DELETE FROM '+table+' WHERE scope=?',(row[0],))

    def execute(self,task):
        key,uid,kind=task['scope'],task['id'],task['kind']
        if not re.fullmatch('[0-9a-f]{64}',key) or not re.fullmatch('[0-9a-f]{20}',uid):raise ValueError()
        if kind in ('health','x3'):return resources()
        arg=task.get('arg','').strip()
        if not arg.isprintable() or len(arg)>180:raise ValueError()
        stamp=int(task['stamp'])
        with self.db:
            row=self.db.execute('SELECT reply FROM receipts WHERE scope=? AND id=?',(key,uid)).fetchone()
            if row:return row[0]
            if kind in LABEL:
                if not arg:raise ValueError()
                cents=0
                if kind=='expense':
                    amount,arg=arg.split(maxsplit=1)
                    if not re.fullmatch(r'[0-9]{1,6}(?:\.[0-9]{1,2})?',amount):raise ValueError()
                    whole,_,part=amount.partition('.')
                    cents=int(whole)*100+int(part.ljust(2,'0'))
                    if not cents:raise ValueError()
                if self.db.execute('SELECT COUNT(*) FROM items WHERE scope=?',(key,)).fetchone()[0]>=2000:
                    raise OverflowError()
                self.db.execute('INSERT INTO items VALUES(?,?,?,?,?,?)',(key,uid,stamp,kind,arg,cents))
                reply=f'已记录{LABEL[kind]} · '+(money(cents)+' · ' if cents else '')+arg+f' · 编号 {uid[:10]}'
            elif kind=='erase':
                if not re.fullmatch('[0-9a-f]{10}',arg):raise ValueError()
                if self.db.execute('DELETE FROM items WHERE scope=? AND substr(id,1,10)=?',(key,arg)).rowcount!=1:
                    raise ValueError()
                self.db.execute('DELETE FROM receipts WHERE scope=? AND substr(id,1,10)=?',(key,arg))
                reply='已从 X3 删除记录 '+arg
            else:
                return self.read(key,kind,arg,stamp)
            self.db.execute('DELETE FROM receipts WHERE stamp<?',(stamp-7*86400,))
            self.db.execute('INSERT INTO receipts VALUES(?,?,?,?)',(key,uid,reply,stamp))
            return reply

    def read(self,key,kind,arg,stamp):
        now=dt.datetime.fromtimestamp(stamp,ZONE)
        start=now.replace(hour=0,minute=0,second=0,microsecond=0)
        if kind=='ledger':start=start.replace(day=1)
        else:start-=dt.timedelta(days=6)
        since=0 if kind=='lookup' else int(start.timestamp())
        rows=self.db.execute('SELECT * FROM items WHERE scope=? AND stamp>=? ORDER BY stamp DESC,rowid DESC',
                             (key,since)).fetchall()
        def line(r):
            date=dt.datetime.fromtimestamp(r['stamp'],ZONE).strftime('%m/%d')
            return f"{date} "+(money(r['cents'])+' ' if r['cents'] else '')+r['body']
        if kind=='lookup':
            if not arg:raise ValueError()
            matches=[r for r in rows if arg.casefold() in r['body'].casefold()]
            return ('\n'.join(f"{LABEL[r['kind']]} · {line(r)} · {r['id'][:10]}" for r in matches[:6])
                    or '没有匹配的记录')[:1550]
        costs=[r for r in rows if r['kind']=='expense']
        total=sum(r['cents'] for r in costs)
        if kind=='ledger':
            cats={}
            for r in costs:
                c=r['body'].split()[0]
                cats[c]=cats.get(c,0)+r['cents']
            return '\n'.join([f'{now:%Y年%m月} · 支出 {money(total)} · {len(costs)} 笔']+
                [f'{c}  {money(n)}' for c,n in sorted(cats.items(),key=lambda x:-x[1])[:8]]+
                ['最近明细']+[line(r) for r in costs[:6]])[:1550]
        if kind not in ('weekly','handoff'):raise ValueError()
        parts=[f'项目周报  {start:%m/%d} – {now:%m/%d}']
        for group in ('progresslog','blocker','planlog','clip'):
            selected=[r for r in rows if r['kind']==group]
            parts.append(f'【{LABEL[group]} · {len(selected)}】')
            for r in selected[:3]:parts.append('• '+line(r)[:104])
            if len(selected)>3:parts.append(f'另有 {len(selected)-3} 条，可在资料库检索')
        parts.append(f'本周支出 {money(total)} · {len(costs)} 笔')
        return '\n'.join(parts)

def connect(config):
    # This board has no reliable RTC. Require an exact, provisioned DER pin before sending credentials.
    address=str(ipaddress.IPv4Address(config['address']))
    ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname=False
    ctx.verify_mode=ssl.CERT_NONE
    ctx.minimum_version=ssl.TLSVersion.TLSv1_2
    with socket.create_connection((address,28445),timeout=42) as raw:
        raw.setsockopt(socket.IPPROTO_TCP,socket.TCP_NODELAY,1)
        tls=ctx.wrap_socket(raw)
        if not secrets.compare_digest(hashlib.sha256(tls.getpeercert(True)).hexdigest(),config['pin']):
            tls.close()
            raise ssl.SSLError('Server identity mismatch')
        return tls

class Sensing:
    def __init__(self):
        self.last={}
    def read(self,file):
        try:
            if file.stat().st_size>1024:return []
            packet=json.loads(file.read_text())
            if not 0<=time.monotonic()-packet['stamp']<20:return []
            values=packet['values']
            if not isinstance(values,dict):return []
        except (OSError,TypeError,ValueError,KeyError):return []
        items=[]
        for k,labels in {'person':('未检测到人','检测到人形'),'motion':('画面静止','画面变化'),'button':('按键释放','按键按下'),'temperature':(-50,85),'humidity':(0,100)}.items():
            value=values.get(k)
            if k in ('temperature','humidity'):
                if type(value) not in (int,float) or not labels[0]<=value<=labels[1]:continue
                value=round(value,1)
                body=f'温度 {value} ℃' if k=='temperature' else f'湿度 {value}%'
            elif type(value) is bool:body=labels[value]
            else:continue
            if self.last.get(k)==value:continue
            self.last[k]=value
            items.append(dict(source=k,body=body))
        return items

def run():
    sensor=Sensing()
    config=json.loads((Path(os.environ['CREDENTIALS_DIRECTORY'])/'config').read_text())
    vault=Vault('vault.db')
    pause=1
    while True:
        try:
            with connect(config) as sock, sock.makefile('rb') as stream:
                sock.sendall(json.dumps({'edge':config['key'],'compact':True,'node':pi_worker.available()}).encode()+b'\n')
                keep=None
                while True:
                    msg=json.loads(stream.readline(65536))
                    if msg.get('type')!='dispatch':raise ValueError()
                    if msg['keep']!=keep:
                        vault.reconcile(msg['keep'])
                        keep=msg['keep']
                    if os.getenv('RUNTIME_DIRECTORY'):
                        clock=Path(os.environ['RUNTIME_DIRECTORY'])/'epoch'
                        if not clock.exists():
                            tmp=clock.with_suffix('.tmp')
                            tmp.write_text(f"{int(msg['epoch'])} {int(time.monotonic())}\n")
                            tmp.chmod(0o644)
                            tmp.replace(clock)
                    pause=1
                    reply={}
                    task=msg.get('task')
                    if task:
                        if task['scope'] not in keep:raise ValueError()
                        try:
                            if task['kind']=='pi':reply=pi_worker.process(task)
                            elif task['kind'] in fleet.CATALOG:reply=fleet.execute(task,Path('exchange'),'x3')
                            else:reply=dict(ticket=task['ticket'],text=vault.execute(task),ok=True)
                        except (ValueError,KeyError,OverflowError,sqlite3.Error,OSError):
                            reply=dict(ticket=task['ticket'],text='请检查输入格式、记录编号或资料库容量',ok=False)
                    if msg.get('sense'):
                        sampled=sensor.read(Path('/opt/jarvis-edge/sensing.json'))
                        if sampled:reply['events']=sampled
                    else:sensor.last.clear()
                    sock.sendall(json.dumps(reply,ensure_ascii=False).encode()+b'\n')
        except (OSError,ValueError,KeyError,sqlite3.Error):
            time.sleep(pause)
            pause=min(30,pause*2)

if __name__=='__main__':run()
