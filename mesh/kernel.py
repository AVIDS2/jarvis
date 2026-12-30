"""Single owner (VPS event loop) of per-pair capabilities, plans and receipts."""
import datetime as dt
from collections import Counter
import json
import math
import os
import re
import secrets
import shutil
import statistics
import time
from zoneinfo import ZoneInfo

# name, label, execution sites, short input contract. No client-provided executable code.
import life
import fleet
CATALOG = {
    'app': ('手机应用操作','phone','手机核对后执行。open|应用名，search|应用名|关键词，browse|应用名|首页/发现/收藏/动态/我的/推荐/订阅/书架/历史/视频/音乐/全部/不切换|下翻页数0-3，web|关键词，map|地点，timer|秒数|标题，calendar|标题，draft|待分享文字。应用名用真实名称，栏目只能选一项。草稿不发送。'),
    'routine': ('定时和条件计划','vps',life.FORMAT),
    'context': ('检索多端情境，结果仅作证据','vps','关键词或 最近'),
    'weekly': ('生成近七天项目周报','x3',''),
    'progresslog': ('记录项目进展','x3','本次完成的工作或实验结果'),
    'blocker': ('记录项目阻碍','x3','遇到的问题和需要的帮助'),
    'planlog': ('记录下周计划','x3','下一步要做什么'),
    'clip': ('收藏资料到 X3','x3','标题、文字或网址'),
    'lookup': ('检索 X3 资料库','x3','输入记录内容中的关键词'),
    'erase': ('删除 X3 记录','x3','检索结果中的 10 位编号'),
    'expense': ('记一笔支出','x3','金额 分类 说明，如 39.90 硬件 传感器，金额不含元'),
    'ledger': ('本月支出与分类汇总','x3',''),
    'handoff': ('周报送到电脑（可离线）','x3 pc',''),
    'autoweek': ('每周自动送周报到电脑','vps','周几和北京时间，如 7 20:00 代表周日晚上八点'),
    'library': ('文件与知识库','vps','资料中的关键词'),
    'proactive': ('主动助手','vps',''),
    'code': ('编程代理 · 独立分支','pc','描述修改和验收目标，需在电脑授权项目'),
    'health': ('多端体检','vps pc x3 phone',''),
    'pc': ('电脑资源','pc',''),
    'x3': ('开发板温度与负载','x3',''),
    'phone': ('手机电量与空间','phone',''),
    'vps': ('服务器负载','vps',''),
    'inbox': ('发送到电脑收件箱','pc','发给电脑的纯文本，最多 180 字'),
    'workspace': ('工作区统计','pc',''),
    'briefing': ('今日简报','vps',''),
    'clock': ('世界时钟','vps',''),
    'date': ('日期倒数','vps','日期，如 2027-01-01'),
    'stats': ('数据分析','vps','用空格分隔数字，如 8 12 15'),
    'convert': ('单位换算','vps','如 32 C F、10 km mi、256 MB GB'),
    'reminders': ('待办清单','vps',''),
    'search': ('查找记忆','vps','输入要查找的文字'),
    'note': ('随手记','vps','要保存的内容'),
    'timer': ('计时提醒','vps','分钟数和内容，如 25 起身走动'),
    'focus': ('专注 25 分钟','vps',''),
}
ARCHIVE={'autoweek','weekly','progresslog','blocker','planlog','clip','lookup','erase','expense','ledger','handoff'}
PRIVATE=ARCHIVE|{'app','routine','context','library','proactive','note','timer','focus','search','reminders'}
WRITE={'app','routine','code','autoweek','progresslog','blocker','planlog','clip','erase','expense','handoff','note','timer','focus','inbox'}
REMOTE=ARCHIVE|{'code','pc','workspace','x3','inbox'}
ACTIVE=('queued','running','confirm')
TERMINALS={'pc':'电脑','x3':'开发板','phone':'手机','vps':'服务器'}
CATALOG.update(fleet.CATALOG)
WRITE.update(fleet.WRITE)
PRIVATE.update(fleet.CATALOG)
REMOTE.update(fleet.CATALOG)

def correlate(events,now):
    """Summarize cross-device overlap without copying private event bodies into reports."""
    labels={'phone':'手机','desktop':'电脑','edge':'X3','service':'随身服务'}
    kinds={'notice':'通知','calendar':'日历','file':'文件','build':'构建','window':'窗口',
           'upload':'上传','task':'任务','button':'按键','motion':'移动','browser':'浏览器','share':'分享'}
    recent=[e for e in events if now-3600<=e['stamp']<=now and e['origin'] in labels][:60]
    counts=Counter(e['origin'] for e in recent)
    lines=['、'.join(labels[k]+f' {n} 条' for k,n in counts.items())] if recent else []
    words=[life.terms(e['body']) for e in recent]
    best=None
    for i,a in enumerate(recent):
        for n in range(i+1,len(recent)):
            b=recent[n]
            if a['origin']==b['origin'] or abs(a['stamp']-b['stamp'])>600:continue
            shared=len(words[i]&words[n])
            if shared<2:continue
            overlap=shared/max(1,len(words[i]|words[n]))
            if overlap>=.25 and (not best or overlap>best[0]):best=(overlap,a,b)
    if best:
        pair='与'.join(labels[e['origin']]+kinds.get(e['source'],'事件') for e in best[1:])
        lines.append(pair+'相隔不超过 10 分钟且关键词重合，可能涉及同一件事，可在工作台核对')
    return '近一小时'+'。'.join(lines) if lines else ''

def local_time():
    return dt.datetime.now(dt.timezone(dt.timedelta(hours=8)))

def app_plan(arg):
    parts=arg.split('|')
    op=parts[0]
    expected={'open':2,'search':3,'browse':4,'web':2,'map':2,'timer':3,'calendar':2,'draft':2}
    if len(parts)!=expected.get(op) or any(not p.strip() or p.strip()!=p or not p.isprintable() for p in parts):raise ValueError()
    if life.SENSITIVE.search(arg):raise ValueError()
    if op in ('open','search','browse') and len(parts[1])>60:raise ValueError()
    if op=='timer' and not (re.fullmatch('[1-9][0-9]{0,4}',parts[1]) and int(parts[1])<=86400):raise ValueError()
    if op=='browse' and (parts[2] not in '首页 发现 收藏 动态 我的 推荐 订阅 书架 历史 视频 音乐 全部 不切换'.split() or parts[3] not in ('0','1','2','3')):raise ValueError()

def compute(kind,arg,notes):
    now=local_time()
    if kind=='clock':
        return ' · '.join(city+' '+now.astimezone(ZoneInfo(zone)).strftime('%m-%d %H:%M')
            for city,zone in [('北京','Asia/Shanghai'),('东京','Asia/Tokyo'),('伦敦','Europe/London'),
                              ('纽约','America/New_York'),('洛杉矶','America/Los_Angeles')])
    if kind=='date':
        days=(dt.date.fromisoformat(arg)-now.date()).days
        return f'{arg} 已过去 {-days} 天' if days<0 else f'距 {arg} 还有 {days} 天'
    if kind=='stats':
        values=[float(v) for v in re.split(r'[\s,，]+',arg)]
        if not values or any(not math.isfinite(v) or abs(v)>1e15 for v in values):raise ValueError()
        return (f'{len(values)} 项 · 总和 {sum(values):.6g} · 平均 {statistics.mean(values):.6g} · '
                f'中位数 {statistics.median(values):.6g} · 范围 {min(values):.6g} 至 {max(values):.6g}')
    if kind=='convert':
        raw,a,b=arg.lower().split()
        n=float(raw)
        if not math.isfinite(n) or abs(n)>1e15:raise ValueError()
        groups=[dict(m=1,km=1000,mi=1609.344,ft=.3048,cm=.01),dict(g=1,kg=1000,lb=453.59237),
                dict(kb=1,mb=1024,gb=1048576,tb=1073741824)]
        if a=='c' and b=='f':result=n*1.8+32
        elif a=='f' and b=='c':result=(n-32)/1.8
        else:
            group=next((g for g in groups if a in g and b in g),None)
            if not group:raise ValueError()
            result=n*group[a]/group[b]
        return f'{n:g} {a} = {result:.7g} {b}'
    if kind=='search':
        return ' · '.join([n['text'] for n in notes if arg.casefold() in n['text'].casefold()][:4])[:520] or '没有匹配记录'
    if kind in ('reminders','briefing'):
        pending=sorted((n for n in notes if n['due'] and not n['ack']),key=lambda n:n['due'])
        prefix=now.strftime('%Y-%m-%d %H:%M')+f' · {len(pending)} 项待办' if kind=='briefing' else '待办'
        return (prefix+' · '+('；'.join(dt.datetime.fromtimestamp(n['due'],now.tzinfo).strftime('%m-%d %H:%M ')+n['text']
                                       for n in pending[:5]) or '暂无提醒'))[:520]
    if kind in ('health','vps'):
        free=shutil.disk_usage('.').free/2**30
        load=os.getloadavg()[0] if hasattr(os,'getloadavg') else None
        return f'可用空间 {free:.1f} GiB'+(f' · 1 分钟负载 {load:.2f}' if load is not None else '')
    raise ValueError()

class Kernel:
    def __init__(self,store):
        self.store=store
        self.db=store.db
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS controls(
          k TEXT PRIMARY KEY REFERENCES phones ON DELETE CASCADE,fleet INTEGER,disabled TEXT);
        CREATE TABLE IF NOT EXISTS routines(
          k TEXT PRIMARY KEY REFERENCES phones ON DELETE CASCADE, due INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS watches(
          k TEXT REFERENCES phones ON DELETE CASCADE,arg TEXT,due INTEGER,failed INTEGER,last INTEGER,PRIMARY KEY(k,arg));
        CREATE TABLE IF NOT EXISTS permissions(
          k TEXT REFERENCES phones ON DELETE CASCADE,site TEXT,alias TEXT,unit TEXT,level INTEGER,
          locked INTEGER,seen INTEGER,PRIMARY KEY(k,site,alias));
        CREATE TABLE IF NOT EXISTS operations(
          k TEXT REFERENCES phones ON DELETE CASCADE,stamp INTEGER,action TEXT);
        CREATE TABLE IF NOT EXISTS jobs(
          k TEXT REFERENCES phones ON DELETE CASCADE,id TEXT,nonce TEXT,payload TEXT,
          PRIMARY KEY(k,id),UNIQUE(k,nonce));
        """)
        if 'restarts' not in {row[1] for row in self.db.execute('PRAGMA table_info(watches)')}:
            self.db.execute('ALTER TABLE watches ADD COLUMN restarts INTEGER DEFAULT 0')
        self.online={}
        # An authenticated edge worker is optional. Keep enrollment separate
        # from liveness so an outage cannot silently reroute a queued job.
        self.db.execute('CREATE TABLE IF NOT EXISTS enrolled_workers(site TEXT PRIMARY KEY)')
        self.edge_seen=-100.0 if self.db.execute("SELECT 1 FROM enrolled_workers WHERE site='x3'").fetchone() else 0
        self.wake=None
        self.compact_edge=False
        self.compact_pc=set()
        self.bridged=set()

    def register_edge(self):
        if not self.edge_seen:
            with self.db:
                self.db.execute("INSERT OR IGNORE INTO enrolled_workers VALUES('x3')")
            self.edge_seen=-100.0

    def terminals(self,k):
        # A portable pairing is issued by a desktop to a handset on this service.
        row=self.db.execute('SELECT fleet FROM controls WHERE k=?',(k,)).fetchone()
        return ['phone','pc','vps']+(['x3'] if (self.edge_seen or k in self.bridged) and row and row[0] else [])

    def configure(self,k,fleet):
        self.db.execute('INSERT OR IGNORE INTO controls VALUES(?,?,?)',(k,int(fleet is True),'["phone"]'))

    def catalog(self,k):
        g=self.store.grant(k)
        row=self.db.execute('SELECT * FROM controls WHERE k=?',(k,)).fetchone()
        disabled=json.loads(row['disabled']) if row else ['phone']
        items=[]
        edge='x3' in self.terminals(k)
        for key,(name,sites,hint) in CATALOG.items():
            if not edge:
                if key in ARCHIVE or sites=='x3':continue
                sites=' '.join(s for s in sites.split() if s!='x3')
                hint=hint.replace('x3|find|文件名关键词','pc|find|文件名关键词').replace('x3|ros','vps|disk').replace('x3 或 vps','vps').replace('、x3、','、').replace('x3|restart','vps|restart').replace('、ros、bpu','').replace('accelerator 是 X3 图片分类与 ROS 自检入口，','')
            locked=(key in REMOTE and not (row and row['fleet'])) or (key in PRIVATE and not g['shared'])
            if key in ('context','routine') and 'proactive' in disabled:locked=True
            if key=='autoweek' and 'handoff' in disabled:locked=True
            items.append(dict(key=key,name=name,sites=sites,hint=hint,enabled=not locked and key not in disabled,
                              locked=locked,confirm=key in WRITE))
        return items

    def allowed(self,k):
        return {i['key'] for i in self.catalog(k) if i['enabled']}

    def jobs(self,k):
        return [json.loads(r[0]) for r in self.db.execute(
            'SELECT payload FROM jobs WHERE k=? ORDER BY rowid DESC LIMIT 32',(k,))]

    def log(self,k,j):
        if not j.get('delegate') and (j['kind'] not in fleet.CATALOG or j['kind']=='audit'):return
        action=' · '.join([j['origin']+(' → '+j['delegate'] if j.get('delegate') else ''),j['name'],j['arg'] if j['kind']=='service' else '/'.join(s['site'] for s in j['steps']),j['state'],j['id'][:8]])
        self.db.execute('INSERT INTO operations VALUES(?,?,?)',(k,int(time.time()),action))
        self.db.execute('DELETE FROM operations WHERE k=? AND rowid NOT IN (SELECT rowid FROM operations WHERE k=? ORDER BY rowid DESC LIMIT 120)',(k,k))

    def save(self,k,job):
        # Individual devices and transfer blocks complete while the job stays running.
        # Federation coalesces bursts of updates before notifying subscribers.
        if self.store.flow and (job.get('logged')!=job['state'] or job['kind'] in ('fusion','dispatch','transfer')):
            self.store.flow.changed(k)
        if job['state'] in fleet.FINAL:
            job.pop('blob',None)
            job.pop('prior',None)
        if job.get('logged')!=job['state']:
            self.log(k,job)
            job['logged']=job['state']
        self.db.execute('UPDATE jobs SET payload=? WHERE k=? AND id=?',
                        (json.dumps(job,ensure_ascii=False),k,job['id']))

    def view(self,job):
        return {'delegate':job.get('delegate'),'canClean':job['kind']=='workdir' and bool(job.get('manifest')) and time.time()-job['created']<600,**{n:job[n] for n in ('id','kind','name','state','created','arg','result','origin')},
                'steps':[{n:s[n] for n in ('site','state','text','attempt','stamp','metrics') if n in s} for s in job['steps']],
                **({'transfer':dict(size=job['size'],verified=job['size'] if job['state']=='done' else job.get('offset',0))}
                   if job['kind']=='transfer' and 'size' in job else {})}

    def can_delegate(self,k,site,kind):
        # A node inherits this pairing's live policy. Never accept an origin from the model.
        allowed=self.allowed(k)
        return kind in allowed and (site=='phone' or site in allowed)

    def permissions(self,k):
        if 'service' not in self.allowed(k):return []
        return [dict(r) for r in self.db.execute(
            'SELECT site,alias,unit,level,locked,seen FROM permissions WHERE k=? ORDER BY site,alias',(k,)) if r['site'] in self.terminals(k)]

    def access(self,k,arg):
        site,verb,alias=arg.split('|')
        if alias=='monitor' or verb=='unwatch':return ''
        row=self.db.execute('SELECT unit,level FROM permissions WHERE k=? AND site=? AND alias=?',(k,site,alias)).fetchone()
        if not row or row['level']<(2 if verb=='watch' else 1):
            raise ValueError('请在任务页的服务权限中授权')
        return row['unit']

    def withdraw(self,k,site,alias,level):
        if level<2:self.db.execute('DELETE FROM watches WHERE k=? AND arg=?',(k,site+'|watch|'+alias))
        for j in self.jobs(k):
            if j['kind']!='service' or j['state'] not in ACTIVE:continue
            target,verb,name=j['arg'].split('|')
            if (target,name)==(site,alias) and (level<1 or level<2 and verb=='watch'):
                self.cancel(j,'授权已变更，已停止后续调度')
                self.save(k,j)

    def inventory(self,k,site,items):
        # Only the site worker can report the locally authorized candidate list.
        if site not in fleet.UNITS or not isinstance(items,dict) or len(items)>32:raise ValueError()
        for alias,unit in items.items():
            if not fleet.valid_unit(site,alias,unit):raise ValueError()
        rows=self.db.execute('SELECT alias,unit FROM permissions WHERE k=? AND site=?',(k,site)).fetchall()
        for alias,unit in rows:
            if items.get(alias)!=unit:
                self.withdraw(k,site,alias,0)
                self.db.execute('DELETE FROM permissions WHERE k=? AND site=? AND alias=?',(k,site,alias))
        for alias,unit in items.items():
            self.db.execute("""INSERT INTO permissions VALUES(?,?,?,?,0,0,?)
                ON CONFLICT(k,site,alias) DO UPDATE SET seen=excluded.seen""",(k,site,alias,unit,int(time.time())))

    def change_permission(self,k,m,origin):
        site,alias,level=m['site'],m['alias'],m['level']
        if origin not in ('desktop','phone') or type(level)!=int or level not in (0,1,2):raise ValueError()
        row=next((r for r in self.permissions(k) if r['site']==site and r['alias']==alias),None)
        if not row or row['unit']!=m.get('unit') or row['level']!=m.get('previous'):raise ValueError()
        if origin=='phone' and (row['locked'] or 'locked' in m):raise ValueError()
        locked=m.get('locked',bool(row['locked']))
        if type(locked)!=bool or (level>row['level'] and time.time()-row['seen']>600):raise ValueError()
        self.db.execute('UPDATE permissions SET level=?,locked=? WHERE k=? AND site=? AND alias=?',
                        (level,int(locked),k,site,alias))
        if level<row['level']:self.withdraw(k,site,alias,level)
        self.log(k,dict(kind='service',arg=site+'|'+alias,origin=origin,name='权限变更',
                  state=['仅查看','允许启停','允许故障恢复'][level]+(' · 电脑锁定' if locked else ''),id=secrets.token_hex(4)))

    def snapshot(self,k):
        self.tick(k)
        now=time.time()
        edge=self.connected() and 'x3' in self.terminals(k)
        schedule=self.db.execute('SELECT due FROM routines WHERE k=?',(k,)).fetchone()
        watches=[row[0] for row in self.db.execute('SELECT arg FROM watches WHERE k=?',(k,))]
        return dict(terminals=self.terminals(k),initiative=self.store.initiative.view(k) if getattr(self.store,'initiative',None) else None,flow=self.store.flow.view(k) if self.store.flow else None,permissions=self.permissions(k),watches=watches,nextWeekly=schedule[0] if schedule else None,edge=edge,plugins=self.catalog(k),jobs=[self.view(j) for j in sorted(self.jobs(k),key=lambda j:j['state'] not in ACTIVE)[:16]],
                    online=['vps']+[s for s in ('pc','phone','x3') if s in self.terminals(k) and (edge if s=='x3' and self.edge_seen else now-self.online.get((k,s),0)<(14 if s=='pc' else 35))])

    def submit(self,k,m,origin,delegate=None):
        if delegate and not self.can_delegate(k,delegate,m["kind"]):raise ValueError()
        kind=m['kind']
        allowed=self.allowed(k)
        if kind not in allowed:raise ValueError()
        arg=m.get('arg','').strip()
        name,sites,hint=CATALOG[kind]
        if len(arg)>180 or not arg.isprintable() or bool(arg)!=bool(hint):raise ValueError()
        nonce=m['nonce']
        if not re.fullmatch('[a-zA-Z0-9_-]{8,72}',nonce):raise ValueError()
        prior=self.db.execute('SELECT payload FROM jobs WHERE k=? AND nonce=?',(k,nonce)).fetchone()
        if prior:
            job=json.loads(prior[0])
            if (kind,arg,delegate)!=(job['kind'],job['arg'],job.get('delegate')):raise ValueError()
            return job
        now=int(time.time())
        jobs=self.jobs(k)
        if sum(j['state'] in ACTIVE for j in jobs)>=6 or sum(now-j['created']<60 for j in jobs)>=15:
            raise ValueError()
        if kind=='app':app_plan(arg)
        if kind=='routine':life.parse(arg,now)
        if kind=='autoweek':self.next_week(arg)
        if kind=='expense':
            amount,body=arg.split(maxsplit=1)
            if not re.fullmatch(r'[0-9]{1,6}(?:\.[0-9]{1,2})?',amount) or float(amount)<=0:raise ValueError()
        if kind=='erase' and not re.fullmatch('[0-9a-f]{10}',arg):raise ValueError()
        if kind=='timer':
            mins,body=arg.split(maxsplit=1)
            if not mins.isdecimal() or not 1<=int(mins)<=525600 or not body.strip():raise ValueError()
        selected=[v for v in sites.split() if kind!='health' or v in allowed]
        if kind in fleet.CATALOG:selected=fleet.plan(kind,arg,allowed)
        if not selected:raise ValueError()
        job=dict(delegate=delegate,id=secrets.token_hex(10),kind=kind,name=name,arg=arg,created=now,origin=origin,
                 state='confirm' if kind in WRITE else 'queued',result='',steps=[])
        if kind=='cleanup':
            site,uid=arg.split('|')
            scan=next((x for x in jobs if x['id']==uid and x['state']=='done' and x['kind']=='workdir' and
                       x['arg']==site+'|scan' and x.get('manifest') and now-x['created']<=600),None)
            if not scan:raise ValueError('请先扫描可清理的文件')
            job.update(manifest=scan['manifest'],name='清理 '+TERMINALS[site]+' · '+scan['result'])
        if kind=='service':job['unit']=self.access(k,arg)
        if kind=='release':
            prev=next((v for v in jobs if v['kind']=='code' and v['state']=='done' and v['id']==arg.split('|')[1]),None)
            if not prev:raise ValueError()
            commit=prev['result'].split(' · ')[1:2]
            if not commit or not re.fullmatch('[a-f0-9]{4,64}',commit[0]):raise ValueError()
            job['commit']=commit[0]
        if kind in ('fusion','dispatch'):
            job['prior']={}
            for v in jobs:
                if v['kind'] in ('fusion','dispatch') and v['state'] in ('partial','done') and now-v['created']<86400:
                    for step in v['steps']:
                        if step.get('metrics'):job['prior'].setdefault(step['site'],step['metrics'])
            if 'context' in allowed and self.store.life.prefs(k)['model']:
                job['context']=correlate(self.store.life.events(k,now),now)
        for site in selected:
            s=dict(site=site,state='queued',text='',attempt=0)
            if kind=='audit':
                rows=self.db.execute("SELECT strftime('%m-%d %H:%M',stamp,'unixepoch','+8 hours'),action FROM operations WHERE k=? ORDER BY rowid DESC LIMIT 12",(k,))
                s.update(state='done',attempt=1,text='\n'.join(' '.join(row) for row in rows) or '暂无操作')
            elif site=='vps' and kind not in WRITE and kind not in fleet.CATALOG:
                notes=self.store.state(k)['notes'] if kind in ('briefing','search','reminders') else []
                if kind=='context':
                    if not self.store.life.prefs(k)['model']:raise ValueError('先在工作台允许模型检索情境')
                    reply=self.store.life.context(k,'' if arg=='最近' else arg)
                elif kind=='library':
                    hits=self.store.library.search(k,arg)
                    reply='\n'.join(f"《{r['name']}》第{r['page']}页 · {r['excerpt']}" for r in hits) or '没有找到匹配的原文'
                elif kind=='proactive':
                    prefs=self.store.library.prefs(k)
                    reply=('每日简报已开启' if prefs['daily']>=0 else '每日简报已关闭')+(' · 事件提醒已开启' if prefs['events'] else ' · 事件提醒已关闭')
                else:reply=compute(kind,arg,notes)
                s.update(state='done',attempt=1,text=reply)
            job['steps'].append(s)
        self.finish(job)
        self.log(k,job)
        job['logged']=job['state']
        if self.wake and ('x3' in selected or 'vps' in selected):self.wake()
        self.db.execute('INSERT INTO jobs VALUES(?,?,?,?)',(k,job['id'],nonce,json.dumps(job,ensure_ascii=False)))
        if self.store.flow:self.store.flow.changed(k)
        for old in [j for j in jobs if j['state'] not in ACTIVE][15:]:
            # Keep the receipt linked to the conversation even after the job leaves the dashboard.
            if self.db.execute("SELECT 1 FROM turns WHERE k=? AND instr(trace,?) LIMIT 1",(k,old['id'])).fetchone():
                receipt={key:old[key] for key in ('id','kind','name','arg','state','result')}
                self.db.execute('INSERT OR REPLACE INTO archived_receipts VALUES(?,?,?)',
                    (k,old['id'],json.dumps(receipt,ensure_ascii=False)))
            self.db.execute('DELETE FROM jobs WHERE k=? AND id=?',(k,old['id']))
        return job

    def finish(self,j):
        if j['kind'] in ('release','transfer') and j['steps'][0]['state']=='failed':
            j['steps'][1].update(state='failed',text='来源失败，取消交付')
        if j['state']!='confirm' and all(s['state'] in ('done','failed') for s in j['steps']):
            good=[s for s in j['steps'] if s['state']=='done']
            j['state']='done' if len(good)==len(j['steps']) else 'partial' if good else 'failed'
            j['result']='；'.join((TERMINALS[s['site']]+' · ' if len(j['steps'])>1 else '')+s['text'] for s in j['steps'])

            if j['kind'] in ('fusion','dispatch'):
                j['result']=fleet.summary(j)
                if j['kind']=='dispatch':j['result']+='\n'+j['steps'][-1]['text']
            if j['kind'] in ('transfer','release') and len(good)!=2:j['state']='failed'

    @staticmethod
    def next_week(arg):
        m=re.fullmatch(r'([1-7]) ([01]?[0-9]|2[0-3]):([0-5][0-9])',arg)
        if not m:raise ValueError()
        day,hour,minute=map(int,m.groups())
        now=local_time()
        due=now.replace(hour=hour,minute=minute,second=0,microsecond=0)+dt.timedelta(days=(day-now.isoweekday())%7)
        if due<=now:due+=dt.timedelta(days=7)
        return int(due.timestamp())

    def schedule(self,k):
        now=int(time.time())
        for arg,failed,last,restarts in self.db.execute('SELECT arg,failed,last,restarts FROM watches WHERE k=? AND due<=?',(k,now)).fetchall():
            if not {'service',arg.split('|')[0]}<=self.allowed(k):
                self.db.execute('DELETE FROM watches WHERE k=? AND arg=?',(k,arg))
                continue
            try:self.access(k,arg)
            except ValueError:
                self.db.execute('DELETE FROM watches WHERE k=? AND arg=?',(k,arg))
                continue
            if any(j['arg']==arg and j['state'] in ACTIVE for j in self.jobs(k)):continue
            try:j=self.submit(k,dict(kind='service',arg=arg,nonce=secrets.token_hex(20)),'routine')
            except ValueError:continue
            j.update(state='queued',watch=dict(failed=failed,last=last,restarts=restarts),name='授权服务巡检')
            self.save(k,j)
            self.db.execute('UPDATE watches SET due=? WHERE k=? AND arg=?',(now+60,k,arg))
        row=self.db.execute('SELECT due FROM routines WHERE k=? AND due<=?' ,(k,now)).fetchone()
        if not row:return
        if not {'autoweek','handoff'}<=self.allowed(k):
            self.db.execute('DELETE FROM routines WHERE k=?',(k,))
            return
        period=7*86400
        due=row[0]+((now-row[0])//period)*period
        if now-due<86400:
            # Approval for this recurring delivery is stored in the routine itself.
            try:j=self.submit(k,dict(kind='handoff',nonce=secrets.token_hex(20)),'routine')
            except ValueError:return  # try again after capacity becomes available
            j.update(state='queued',name='定时周报 · 送到电脑',created=due)
            self.save(k,j)
        self.db.execute('UPDATE routines SET due=? WHERE k=?',(due+period,k))

    def tick(self,k):
        with self.db:
            self.schedule(k)
            for j in self.jobs(k):
                if j['state'] not in ACTIVE:continue
                prior=[s['state'] for s in j['steps']]
                age=time.time()-j['created']
                if j.get('context') and ('context' not in self.allowed(k) or not self.store.life.prefs(k)['model']):
                    j.pop('context')
                    self.save(k,j)
                if j['state']=='confirm':
                    if age>600:self.cancel(j,'确认已过期')
                else:
                    for s in j['steps']:
                        if s['state'] not in ACTIVE:continue
                        sample=j['kind']=='fusion' or j['kind']=='dispatch' and s is not j['steps'][-1]
                        if age>(86400 if j['kind'] in ('handoff','inbox','code','dispatch','transfer') else 300) or (j['kind']=='health' and age>28) or (sample and age>20):
                            s.update(state='failed',text='终端未及时响应')
                        elif s['state']=='running' and time.time()>s['until']:
                            if j['kind']=='transfer' and s['site'] in ('pc','x3') and s.get('retries',0)<3:
                                s.update(state='queued',retries=s.get('retries',0)+1,text='连接中断，重发当前分块')
                            elif j['kind'] in fleet.WRITE:s.update(state='failed',text='回执超时，请先核对目标设备，未自动重试')
                            elif j['kind']=='app':s.update(state='failed',text='未收到应用回执，请先核对手机，不自动重试')
                            elif s['attempt']>=3:s.update(state='failed',text='超时，请重试')
                            else:s.update(state='queued')
                    self.finish(j)
                if prior!=[s['state'] for s in j['steps']]:self.save(k,j)

    @staticmethod
    def cancel(j,why):
        j.update(state='cancelled',result=why)
        for s in j['steps']:
            if s['state'] in ACTIVE:s.update(state='cancelled')

    def act(self,k,m,origin):
        self.tick(k)
        with self.db:
            op=m['op']
            if op=='list':return None
            if op=='run':return self.submit(k,m,origin)
            if op=='initiative':return self.store.initiative.command(k,m,origin)
            if op=='permission':return self.change_permission(k,m,origin)
            if op=='toggle':
                key=m['kind']
                if key=='app' and origin!='phone':raise ValueError()
                if type(m['enabled']) is not bool:raise ValueError()
                plugin=next((i for i in self.catalog(k) if i['key']==key),None)
                if not plugin or plugin['locked'] or key=='phone' and origin!='phone':raise ValueError()
                self.configure(k,False)
                disabled=set(json.loads(self.db.execute('SELECT disabled FROM controls WHERE k=?',(k,)).fetchone()[0]))
                if m['enabled']:disabled.discard(key)
                else:
                    disabled.add(key)
                    if key in ('proactive','context','fusion') and self.store.initiative and self.store.initiative.goal(k):self.store.initiative.forget(k)
                    self.db.execute('DELETE FROM summaries WHERE k=?',(k,))
                    self.db.execute("INSERT INTO history_generation VALUES(?,1) ON CONFLICT(k) DO UPDATE SET rev=rev+1",(k,))
                    if key in ('service','vps','x3'):
                        self.db.execute('DELETE FROM watches WHERE k=? AND (?=\'service\' OR arg LIKE ?)',(k,key,key+'|%'))
                    if key in ('proactive','context'):
                        self.db.execute("INSERT INTO history_generation VALUES(?,1) ON CONFLICT(k) DO UPDATE SET rev=rev+1",(k,))
                        self.db.execute('DELETE FROM turns WHERE k=?',(k,))
                        self.db.execute("UPDATE life_settings SET model=0 WHERE k=?",(k,))
                        self.db.execute("DELETE FROM jobs WHERE k=? AND json_extract(payload,'$.kind')='context'",(k,))
                    if key=='proactive':
                        self.db.execute('DELETE FROM life_edge WHERE k=?',(k,))
                        self.db.execute('DELETE FROM assistant_prefs WHERE k=?',(k,))
                        self.db.execute('DELETE FROM notices WHERE k=?',(k,))
                    if key in ('handoff','autoweek'):
                        self.db.execute('DELETE FROM routines WHERE k=?',(k,))
                        for old in self.jobs(k):
                            if old['state'] in ACTIVE and (old['origin']=='routine' or old['kind']=='autoweek'):
                                self.cancel(old,'自动交付已关闭')
                                self.save(k,old)
                    for j in self.jobs(k):
                        depends=j['kind'] in fleet.CATALOG and (any(s['site']==key for s in j['steps']) or
                            key=='library' and j['kind']=='transfer' and 'library' in j['arg'].split('|')[:2] or key=='code' and j['kind']=='release' or key=='workdir' and j['kind']=='cleanup')
                        if j['state'] in ACTIVE and (j.get('delegate')==key or depends or j['kind']==key or (j['kind']=='health' and any(s['site']==key for s in j['steps']))):
                            self.cancel(j,'插件已停用')
                            self.save(k,j)
                self.db.execute('UPDATE controls SET disabled=? WHERE k=?',(json.dumps(sorted(disabled)),k))
                return None
            j=next((j for j in self.jobs(k) if j['id']==m['id']),None)
            if not j:raise ValueError()
            if op in ('approve','cancel') and origin in ('desktop','phone') and j['origin']=='initiative' and j['state']=='confirm':
                self.store.initiative.learn(k,op)
            if op in ('approve','retry'):
                if origin not in ('desktop','phone'):raise ValueError()
                if j.get('delegate') and not self.can_delegate(k,j['delegate'],j['kind']):raise ValueError()
            if j['kind']=='service' and op=='approve' and self.access(k,j['arg'])!=j.get('unit'):raise ValueError()
            if j['kind']=='app' and op=='approve':
                if origin!='phone' or m.get('review')!=j['arg'] or j['state']!='confirm' or 'app' not in self.allowed(k):raise ValueError()
                j.update(state='queued',created=int(time.time()))
                self.save(k,j)
                return j
            if op=='retry' and j['state'] in ('cancelled','failed','partial'):
                return self.submit(k,dict(kind=j['kind'],arg=j['arg'],nonce=m['nonce']),origin,j.get('delegate'))
            if op=='cancel' and j['state'] in ACTIVE:self.cancel(j,'已取消')
            elif op=='approve' and j['state']=='confirm' and j['kind']=='routine' and j['kind'] in self.allowed(k):
                self.store.life.add(k,j['arg'])
                j.update(state='done',result='计划已启用，请在工作台查看')
                j['steps'][0].update(state='done',text=j['result'],attempt=1)
            elif op=='approve' and j['state']=='confirm' and j['kind']=='autoweek' and j['kind'] in self.allowed(k):
                due=self.next_week(j['arg'])
                self.db.execute('INSERT OR REPLACE INTO routines VALUES(?,?)',(k,due))
                j.update(state='done',result='已启用每周交付，关闭自动周报插件即可取消')
                j['steps'][0].update(state='done',text=j['result'],attempt=1)
            elif op=='approve' and j['state']=='confirm' and j['kind'] in ARCHIVE|fleet.WRITE|{'inbox','code'} and j['kind'] in self.allowed(k):
                j.update(state='queued',created=int(time.time()))
                if j['kind']=='service' and '|unwatch|' in j['arg']:
                    arg=j['arg'].replace('|unwatch|','|watch|')
                    self.db.execute('DELETE FROM watches WHERE k=? AND arg=?',(k,arg))
                    for old in self.jobs(k):
                        if old['state'] in ACTIVE and old['arg']==arg:
                            self.cancel(old,'巡检已停止')
                            self.save(k,old)
                    j.update(state='done',result='巡检已停止')
                    j['steps'][0].update(state='done',text=j['result'])
                if self.wake:self.wake()
            elif op=='approve' and j['state']=='confirm' and j['kind'] in self.allowed(k):
                minutes,text=0,j['arg']
                if j['kind']=='timer':minutes,text=text.split(maxsplit=1)
                if j['kind']=='focus':minutes,text=25,'专注时间结束，休息一下'
                self.store.edit(k,dict(type='save',minutes=int(minutes),text=text),commit=False)
                j.update(state='done',result=f'已设定 {minutes} 分钟提醒' if minutes else '已保存笔记')
                j['steps'][0].update(state='done',text=j['result'],attempt=1)
            else:raise ValueError()
            self.save(k,j)
            return j

    def disconnected(self,k,task):
        # Requeue only the exact, replay-safe file block owned by this socket.
        if not task or task['kind']!='transfer':return
        with self.db:
            for j in self.jobs(k):
                if j['id']!=task['id'] or j['state']!='running':continue
                for s in j['steps']:
                    if s['state']!='running' or s.get('ticket')!=task['ticket']:continue
                    s['until']=0
                    self.save(k,j)
                    if self.wake:self.wake()
                    return

    def connected(self):
        return bool(self.edge_seen and time.monotonic()-self.edge_seen<16)

    def work(self,k,worker,receipt=None):
        self.store.grant(k)
        if worker not in ('pc','phone','x3','vps'):raise ValueError()
        if worker in ('pc','x3') and not self.db.execute('SELECT 1 FROM controls WHERE k=? AND fleet=1',(k,)).fetchone():raise ValueError()
        self.online[k,worker]=time.time()
        self.tick(k)
        observer=getattr(self.store,'initiative',None)
        if observer and receipt:observer.telemetry(k,worker,receipt)
        sites=('pc','x3') if worker=='pc' and k in self.bridged and not self.edge_seen else (worker,)
        with self.db:
            # A large transfer must yield between blocks to interactive checks and commands.
            for j in sorted(reversed(self.jobs(k)),key=lambda job:job['kind']=='transfer'):
                if j['state'] not in ('queued','running'):continue
                if j.get('delegate') and not self.can_delegate(k,j['delegate'],j['kind']):
                    self.cancel(j,'委派授权已撤销')
                    self.save(k,j)
                    continue
                managed=j['kind'] in fleet.CATALOG
                if j['kind']=='service':
                    try:authorized=self.access(k,j['arg'])==j.get('unit')
                    except ValueError:authorized=False
                    if not authorized:
                        self.cancel(j,'服务未授权')
                        self.save(k,j)
                        continue
                if managed and j['kind'] not in self.allowed(k):continue
                for s in j['steps']:
                    if s['site'] not in sites:continue
                    if managed and (worker!=s['site'] or not fleet.ready(j,s)):continue
                    if j['kind'] in ARCHIVE and worker!=s['site']:continue
                    if j['kind']=='handoff' and worker=='pc' and j['steps'][0]['state']!='done':continue
                    if receipt and s['state']=='running' and receipt.get('ticket')==s['ticket']:
                        text=receipt['text']
                        limit=1600 if managed or worker=='x3' or j['kind']=='code' else 180
                        if not isinstance(text,str) or not text.replace('\n',' ').isprintable() or not 0<len(text)<=limit:raise ValueError()
                        if not managed and worker!='x3' and '\n' in text:raise ValueError()
                        ok=receipt.get('ok') is True
                        s.update(text=text,stamp=int(time.time()),state='done' if ok else 'failed')
                        if managed and ok:
                            if j['kind']=='workdir' and j['arg']==worker+'|scan' and re.fullmatch('[a-f0-9]{64}',receipt.get('manifest','')):
                                j['manifest']=receipt['manifest']
                            if j['kind']=='diagnose' and j['arg']==worker+'|services' and 'units' in receipt:
                                self.inventory(k,worker,receipt['units'])
                            if j['kind']=='transfer':
                                if s.get('retries'):j['slow']=2
                                elif j.get('slow') and s is j['steps'][-1]:j['slow']-=1
                                s.pop('retries',None)
                            try:fleet.accept(j,s,receipt)
                            except (TypeError,KeyError,ValueError):
                                s.update(state='failed',text='回执不完整或文件校验失败')
                            if j['kind']=='service' and j['arg'].endswith('|monitor') and not j.get('watch'):
                                key=worker+'|start|monitor'
                                self.db.execute('DELETE FROM watches WHERE k=? AND arg=?',(k,key))
                                if '|stop|' not in j['arg']:
                                    self.db.execute('INSERT INTO watches(k,arg,due,failed,last) VALUES(?,?,?,?,?)',(k,key,int(time.time())+60,0,0))
                            if j['kind']=='service' and '|watch|' in j['arg']:
                                last=int(time.time()) if receipt.get('recovered') else j.get('watch',{}).get('last',0)
                                self.db.execute('INSERT OR REPLACE INTO watches(k,arg,due,failed,last,restarts) VALUES(?,?,?,?,?,?)',
                                    (k,j['arg'],int(time.time())+60,int(receipt.get('failed') is True),last,int(receipt.get('restarts',0))))
                        if j['kind']=='handoff' and worker=='x3':
                            if ok:j.update(state='queued')
                            else:j['steps'][1].update(state='failed',text='没有取得周报')
                        if j['kind']=='erase' and ok:
                            for prior in self.jobs(k):
                                if prior['kind'] in ARCHIVE and prior['state'] not in ACTIVE:
                                    self.db.execute('DELETE FROM jobs WHERE k=? AND id=?',(k,prior['id']))
                            self.store.clear_turns(k)
                        if ok:self.online[k,s['site']]=time.time()
                        self.finish(j)
                        self.save(k,j)
                        if self.wake and managed and j['state'] in ACTIVE:self.wake()
                        notify=j['kind'] in ('code','inbox','handoff','fusion','dispatch','release','rollback','transfer') or (
                            j['kind']=='service' and (not ok or receipt.get('alert') or receipt.get('failed') or receipt.get('recovered') or receipt.get('native')))
                        if j['state'] in ('done','failed','partial') and notify:
                            self.store.library.notify(k,'result',j['id'],j['name']+' · '+('已完成' if j['state']=='done' else '需要检查')+' · '+j['result'][:120])
                        return
                    if not receipt and s['state']=='queued':
                        s.update(ticket=secrets.token_hex(16),until=time.time()+(360 if j['kind']=='code' else 42 if managed and worker=='x3' else 18),attempt=s['attempt']+1,state='running')
                        j['state']='running'
                        self.save(k,j)
                        task=dict(ticket=s['ticket'],site=s['site'],kind=j['kind'])
                        if managed:
                            task=fleet.packet(j,s,task,k)
                            if j['kind']=='transfer' and task['index']==0:
                                endpoints={p['site'] for p in j['steps']}
                                if ('pc' not in endpoints or k in self.compact_pc) and ('x3' not in endpoints or self.compact_edge):
                                    if not j.get('slow') and not s.get('retries'):
                                        task['budget']=2*fleet.BLOCK if 'x3' in endpoints and not j.get('offset') else fleet.WIRE
                            return task
                        if j['kind'] in ('app','code'):task.update(id=j['id'],arg=j['arg'])
                        if worker=='x3':task.update(id=j['id'],arg=j['arg'],stamp=j['created'])
                        if worker=='pc' and j['kind']=='handoff':
                            task.update(content=j['steps'][0]['text'],id=j['id'])
                        if j['kind']=='inbox':task.update(content=j['arg'],id=j['id'])
                        return task
        if observer and not receipt:return observer.telemetry(k,worker)
        return None
