"""Bounded fleet operations. No shell commands, paths or service names from model output."""
import ast
import base64
import hashlib
import io
import json
import math
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import time
import zipfile
import zlib

CATALOG={
    'workdir':('浏览、检索、读取和清理预览','pc x3 vps','设备|操作|可选参数。例 pc|list、x3|find|文件名关键词、vps|read|报告.txt、pc|scan。scan 只预览本配对交换区过期文件，不删除。'),
    'cleanup':('按预览清理交换区','pc x3 vps','设备|scan 返回的20位任务编号。确认后仅删除本配对交换区中预览过且未变更的过期临时文件。'),
    'diagnose':('Linux 诊断','x3 vps','目标|项目，如 x3|ros。目标 x3 或 vps，项目 overview、disk、process、network、services、logs、ros、bpu、files、releases'),
    'fusion':('联合分析设备与近期事件','vps pc x3 phone',''),
    'dispatch':('联合诊断并送报告到电脑','vps x3 pc phone',''),
    'transfer':('跨端传文件','vps pc x3','来源|目标|文件名，来源和目标可选 pc、x3、vps、library（手机随身文件库），只在专属交换目录内传输'),
    'service':('管理已授权服务','vps x3','目标|操作|别名，例如 x3|restart|metrics。操作 start、stop、restart、watch、unwatch。metrics 是系统资源采样服务，accelerator 是 X3 图片分类与 ROS 自检入口，monitor 是每分钟巡检。其他别名须先查 services'),
    'release':('发布已验证分支到设备','pc x3 vps','目标|编程任务的20位编号。目标 x3 或 vps；需原编程任务已通过。在目标机创建版本快照，不运行模型生成的程序'),
    'rollback':('回退上次发布','x3 vps','x3 或 vps。仅切换栖络专属项目快照'),
    'inference':('X3 图片分类','x3','交换区内的 JPG 或 PNG 文件名，如 sample.jpg，确认后用板载 MobileNet 分类'),
    'audit':('查看协同操作记录','vps',''),
}
WRITE={'cleanup','inference','service','dispatch','rollback','release','transfer'}
BLOCK=8192
# Wire cap leaves space for base64, task headers and sensing events on the 64 KiB link.
WIRE=32768
EXPANDED=262144
LIMIT=8*1024*1024
FINAL={'done','failed','cancelled','partial'}
SAFE_EXT={'.txt','.log','.csv','.md','.json','.pdf','.docx','.pptx','.xlsx','.zip','.webp','.png','.jpeg','.jpg','.mp4','.mp3','.wav'}
UNITS={'x3':'jarvis-edge.service','vps':'jarvis-continuity.service'}

def filename(name):
    if (not re.fullmatch(r'[\w][\w .()-]{0,87}',name) or '..' in name or
            Path(name).suffix.lower() not in SAFE_EXT or
            name.split('.')[0].upper() in {'AUX','PRN','NUL','CON',*['COM'+str(i) for i in range(10)],*['LPT'+str(i) for i in range(10)]}):
        raise ValueError('仅允许交换目录内的普通文档')
    return name

def plan(kind,arg,allowed):
    if kind=='audit':return ['vps']
    if kind in ('fusion','dispatch'):
        sites=[s for s in ('vps','pc','x3','phone') if s in allowed]
        if not sites or kind=='dispatch' and 'pc' not in sites:raise ValueError()
        return sites+(['pc'] if kind=='dispatch' else [])
    if kind=='inference':
        if 'x3' not in allowed or Path(filename(arg)).suffix.lower() not in ('.jpg','.jpeg','.png'):raise ValueError()
        return ['x3']
    a=arg.split('|')
    if kind in ('workdir','cleanup'):
        if a[0] not in allowed&{'vps','x3','pc'}:raise ValueError()
        if kind=='cleanup':
            if 'workdir' not in allowed or len(a)!=2 or not re.fullmatch('[a-f0-9]{20}',a[1]):raise ValueError()
        elif len(a)==3 and a[1]=='read':
            if Path(filename(a[2])).suffix.lower() not in ('.md','.txt','.log','.csv','.json'):raise ValueError()
        elif len(a)==3 and a[1]=='find' and 0<len(a[2])<=60:pass
        elif len(a)!=2 or a[1] not in ('list','scan'):raise ValueError()
        return [a[0]]
    if kind=='transfer':
        src,dst,name=a
        filename(name)
        if src==dst or not {src,dst}<=allowed&{'vps','pc','x3','library'}:raise ValueError()
        return ['vps' if i=='library' else i for i in (src,dst)]
    site=a[0]
    if site not in UNITS or site not in allowed:raise ValueError()
    if kind=='diagnose':
        if len(a)!=2 or a[1] not in 'overview disk process network services logs ros bpu files releases'.split():raise ValueError()
        if a[1] in ('ros','bpu') and site!='x3':raise ValueError()
    elif kind=='service':
        if len(a)!=3 or a[1] not in ('start','stop','restart','watch','unwatch') or not re.fullmatch('[a-z][a-z0-9-]{0,30}',a[2]):raise ValueError()
    elif kind=='release':
        if not {'pc','code'}<=allowed or len(a)!=2 or not re.fullmatch('[a-f0-9]{20}',a[1]):raise ValueError()
        return ['pc',site]
    elif kind!='rollback' or len(a)!=1:raise ValueError()
    return [site]

def text(path):
    try:return Path(path).read_text()[:4096].strip()
    except OSError:return ''

def measure(root):
    usage=shutil.disk_usage(root)
    result={'cpu':os.cpu_count() or 1,'free_gb':round(usage.free/2**30,2),'disk_pct':round(100*usage.free/usage.total,1)}
    if hasattr(os,'getloadavg'):result['load']=round(os.getloadavg()[0],2)
    mem=re.search(r'MemAvailable:\s+(\d+)',text('/proc/meminfo'))
    if mem:result['mem_mb']=int(mem[1])//1024
    temp=text('/sys/class/thermal/thermal_zone0/temp')
    if temp.isdigit() and 0<int(temp)<150000:result['temp']=round(int(temp)/1000,1)
    return result

def describe(v):
    return ' · '.join(fmt.format(v[key]) for key,fmt in [
        ('cpu','{} 核'),('load','负载 {}'),('mem_mb','可用 {} MiB'),('free_gb','剩余 {} GiB'),('temp','{} ℃')] if key in v)

def analyze(steps,prior=None,context=''):
    good=[s for s in steps if s['state']=='done']
    notes=[]
    for s in good:
        m=s.get('metrics',{})
        alerts=[]
        if m.get('disk_pct',100)<10:alerts.append('磁盘剩余低于 10%')
        if m.get('mem_mb',9999)<256:alerts.append('可用内存不足 256 MiB')
        if m.get('battery',100)<20:alerts.append('手机电量低，长任务建议交给在线电脑或服务器')
        if m.get('temp',0)>=80:alerts.append('高温，建议暂停新增负载并检查散热')
        if m.get('load',0)>m.get('cpu',1):alerts.append('负载超过逻辑核数')
        old=(prior or {}).get(s['site'],{})
        if m.get('temp',0)-old.get('temp',150)>=8:alerts.append('比上次升温至少 8 ℃')
        if old.get('mem_mb',0)-m.get('mem_mb',999999)>=512:alerts.append('可用内存较上次减少至少 512 MiB')
        if alerts:notes.append(s['site']+' '+ '，'.join(alerts))
    disks=[(s['metrics']['free_gb'],s['site']) for s in good if 'free_gb' in s.get('metrics',{})]
    if len(disks)>1:notes.append('可用空间最多的是 '+max(disks)[1]+'，适合优先存放大文件')
    missing=[s['site'] for s in steps if s['state']!='done']
    if missing:notes.append('缺少 '+'、'.join(missing)+' 的有效回执，未作推断')
    if context:notes.append('近期授权事件，仅供对照\n'+context[:360])
    return f'已核实 {len(good)}/{len(steps)} 端。'+'；'.join(notes)

def fixed(cmd):
    proc=subprocess.run(cmd,capture_output=True,timeout=2,stdin=subprocess.DEVNULL,
                        env={'PATH':'/usr/sbin:/usr/bin:/sbin:/bin','LC_ALL':'C','SYSTEMD_PAGER':'cat'})
    if proc.returncode:raise ValueError('设备未授予权限或组件不可用')
    return proc.stdout.decode('utf8','replace').strip()

def policy(site):
    path=Path('/etc/qilo')/(site+'.json')
    if not path.is_file():return {}
    if path.is_symlink() or path.stat().st_uid!=0 or path.stat().st_mode&0o022:raise ValueError()
    obj=json.loads(text(path))
    return {key:name for key,name in obj.items() if valid_unit(site,key,name)}

def valid_unit(site,key,name):
    return (isinstance(key,str) and key!='monitor' and re.fullmatch('[a-z][a-z0-9-]{0,30}',key)
            and isinstance(name,str) and ((site=='x3' and name=='qilo-x3.socket') or
            re.fullmatch(r'qilo-(?:app|ros|inference)-[a-z0-9-]{1,36}\.service',name)))

OPS=Path('/run/qilo-ops.sock')

def control(verb,unit):
    try:
        with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as client:
            client.settimeout(8)
            client.connect(str(OPS))
            client.sendall(json.dumps(dict(unit=unit,verb=verb)).encode()+b'\n')
            result=json.loads(client.makefile('rb').readline(4096))
        if result.get('ok'):return result['data']
    except (OSError,ValueError):pass
    raise ValueError('系统服务未授权或操作未完成，请先查询状态')

def state(unit):
    if OPS.is_socket():return control('state',unit)['ActiveState']
    return fixed(['systemctl','show','--property=ActiveState','--value',unit]) or 'unknown'

def operate(unit,verb):
    if verb not in ('start','stop','restart','recover'):raise ValueError()
    if OPS.is_socket():
        row=control(verb,unit)
        return unit+' · '+row['ActiveState']+' · 实例 '+(row.get('InvocationID') or '无')[:8]
    if verb=='recover':
        if state(unit)!='failed':raise ValueError('服务状态已变化，不重启')
        verb='restart'
    fixed(['systemctl','--no-ask-password',verb,unit])
    after=state(unit)
    if after!=('inactive' if verb=='stop' else 'active'):raise ValueError('服务未达到目标状态')
    return unit+' · '+after

def accelerator(data):
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as client:
        client.settimeout(6)
        try:
            client.connect('/run/qilo-x3.sock')
            client.sendall(data)
            client.shutdown(socket.SHUT_WR)
            msg=json.loads(client.makefile('rb').readline(2048))
        except (OSError,ValueError):raise ValueError('板端未启用加速器，或任务繁忙')
    if not msg.get('ok'):raise ValueError('BPU 正忙或无法读取图像')
    return msg['text']

def inspect(site,kind,root):
    if kind=='overview':
        info=describe(measure(root))
        try:
            latest=json.loads(text('/run/qilo-metrics/health.json'))
            if 0<=time.monotonic()-latest['stamp']<15:
                series=latest['samples']
                info+=f" · 最近 {len(series)*5} 秒最低可用内存 {min(v['mem_mb'] for v in series)} MiB"
        except (ValueError,KeyError,TypeError):pass
        return info
    if kind=='disk':
        u=shutil.disk_usage(root)
        return f'工作盘总计 {u.total/2**30:.1f} GiB，已用 {u.used/2**30:.1f} GiB，剩余 {u.free/2**30:.1f} GiB'
    if kind=='network':
        interfaces=[f'{p.name} {text(p/"operstate")}' for p in Path('/sys/class/net').iterdir() if p.name!='lo']
        return ' · '.join(interfaces[:8]) or '无非回环接口'
    if kind=='process':
        rows=[]
        for p in Path('/proc').glob('[0-9]*'):
            size=re.search(r'VmRSS:\s+(\d+)',text(p/'status'))
            if size:rows.append((int(size[1]),text(p/'comm')[:22]))
        return '内存占用前五 · '+'，'.join(f'{name} {size//1024} MiB' for size,name in sorted(rows,reverse=True)[:5])
    if kind=='services':
        pairs=policy(site)
        if OPS.is_socket():
            items=[UNITS[site]+' '+state(UNITS[site])]
            for key,v in list(pairs.items())[:8]:
                try:
                    row=control('state',v)
                    items.append(key+' '+row['ActiveState']+' · 自动重启 '+row.get('NRestarts','0')+' 次 · 实例 '+(row.get('InvocationID') or '无')[:8])
                except ValueError:items.append(key+' 不可用')
            return '；'.join(items)
        try:own=state(UNITS[site])
        except (OSError,ValueError,subprocess.SubprocessError):own='进程在线 · systemd 状态未授权'
        return UNITS[site]+' '+own+' · monitor 可用'+' · 授权服务 '+('，'.join(k+':'+state(v) for k,v in list(pairs.items())[:4]) or '无')
    if kind=='logs':
        if OPS.is_socket():return control('logs',UNITS[site])['text']
        try:log=fixed(['journalctl','--quiet','--no-pager','-u',UNITS[site],'-n','100','-o','cat'])
        except (OSError,ValueError,subprocess.SubprocessError):log=''
        if not log or log=='-- No entries --':
            rows=text(root/'.events').splitlines()
            return '系统日志未授权 · 本配对最近操作 '+('，'.join(rows[-8:]) or '无')
        return '最近日志分类 · '+'，'.join(key+' '+str(len(re.findall(pattern,log,re.I))) for key,pattern in [
            ('超时','timeout|timed out'),('内存','out of memory|oom'),('连接异常','connection reset|refused'),
            ('异常','error|exception|traceback')])
    if kind=='bpu':
        rows=[]
        for n in range(2):
            for path in (f'/sys/class/bpu/bpu{n}/ratio',f'/sys/devices/system/bpu/bpu{n}/ratio',f'/sys/devices/platform/soc/bpu/bpu{n}/ratio'):
                val=text(path)
                if re.fullmatch(r'\d{1,3}(?:\.\d+)?%?',val):
                    rows.append(f'BPU{n} 占用 {val.rstrip("%")}%');break
        if not rows:raise ValueError('系统未导出可读的 BPU 占用计数器')
        return ' · '.join(rows)
    if kind=='ros':
        if Path('/run/qilo-x3.sock').is_socket():
            try:return accelerator(b'ros')
            except ValueError:pass
        names=[text(p/'comm') for p in Path('/proc').glob('[0-9]*')]
        found=sorted({n for n in names if re.search('ros2|rosout|component_cont|robot_state|rclcpp|rviz',n)})
        return ('ROS 2 Humble '+('已安装' if Path('/opt/ros/humble').is_dir() else '未检测到')+
            ' · 相关进程 '+('、'.join(found[:8]) or '未发现')+' · 仅观察进程，未加入 DDS 网络')
    if kind=='files':
        return '交换区 · '+('、'.join(sorted(f.name for f in root.iterdir() if f.is_file() and not f.name.startswith('.'))[:16]) or '空')
    if kind=='releases':return '当前版本 / 可回退 · '+(text(root/'.versions') or '无')
    raise ValueError()


def sha(data):
    return hashlib.sha256(data).hexdigest()

def folder(base,scope):
    if not re.fullmatch('[a-f0-9]{64}',scope):raise ValueError()
    root=base.resolve()/scope
    root.mkdir(parents=True,exist_ok=True,mode=0o700)
    if base.is_symlink() or root.resolve()!=root.absolute() or root.is_symlink():raise ValueError()
    return root

def summary(j):
    steps=j['steps'][:-1] if j['kind']=='dispatch' else j['steps']
    return analyze(steps,j.get('prior'),j.get('context',''))+'\n'+'\n'.join(s['site']+' · '+s['text'] for s in steps)

def ready(j,s):
    if j['kind']=='dispatch' and s is j['steps'][-1]:
        return all(t['state'] in FINAL for t in j['steps'][:-1])
    if j['kind'] in ('transfer','release') and s is j['steps'][1]:
        return j['steps'][0]['state']=='done'
    return True

def packet(j,s,task,k):
    if s['site']=='phone':
        task['kind']='health'
        return task
    task.update(id=j['id'],scope=sha(('vault:'+k).encode()),arg=j['arg'])
    if j['kind']=='dispatch' and s is j['steps'][-1]:task['content']=summary(j)
    if j['kind'] in ('transfer','release'):
        idx=0 if s is j['steps'][0] else 1
        task.update(index=idx,offset=j.get('offset',0))
        if idx:task['blob']=j['blob']
        elif j.get('offset'):task.update(digest=j['sha'],size=j['size'])
        if j['kind']=='release':task['commit']=j['commit']
        elif j['arg'].split('|')[idx]=='library':task['library']=True
    if j['kind']=='cleanup':task['manifest']=j['manifest']
    if j['kind']=='service':task['unit']=j.get('unit','')
    if j['kind']=='service' and j.get('watch'):
        task['watch']=dict(j['watch'],cooled=time.time()-j['watch'].get('last',0)>=600)
    return task

def pack(data,size,digest,budget):
    if budget not in (BLOCK,2*BLOCK,WIRE):raise ValueError()
    blob=dict(size=size,sha=digest)
    if budget>BLOCK:
        # Highly redundant documents need far fewer round trips. Never expand untrusted sizes.
        compressed=zlib.compress(data,1)
        if len(compressed)<=budget and len(compressed)+64<len(data):
            blob.update(codec='zlib',length=len(data))
            data=compressed
        else:
            data=data[:budget]
            blob['length']=len(data)
    else:data=data[:BLOCK]
    return dict(blob,data=base64.b64encode(data).decode('ascii'))

def encode(raw,offset,budget=BLOCK):
    if not 0<=offset<len(raw)<=LIMIT:raise ValueError('空文件或大小超过 8 MiB')
    return pack(raw[offset:offset+EXPANDED],len(raw),sha(raw),budget)

def file_block(path,t):
    offset=t['offset']
    budget=t.get('budget',BLOCK)
    if not offset or not t.get('digest'):return encode(readfile(path),offset,budget)
    if path.is_symlink() or not path.is_file():raise ValueError()
    with path.open('rb') as stream:
        info=os.fstat(stream.fileno())
        if info.st_nlink!=1 or not 0<offset<info.st_size<=LIMIT or info.st_size!=t['size']:raise ValueError()
        stream.seek(offset)
        data=stream.read(EXPANDED if budget>BLOCK else BLOCK)
    # The receiver checks the whole file before publication even after a reconnect.
    return pack(data,info.st_size,t['digest'],budget)

def decode(blob,offset):
    size=blob['size']
    if type(size)!=int or not 0<=offset<size<=LIMIT or not re.fullmatch('[0-9a-f]{64}',blob['sha']):raise ValueError()
    count=blob.get('length',min(size-offset,BLOCK))
    if type(count)!=int or not min(size-offset,BLOCK)<=count<=min(size-offset,EXPANDED):raise ValueError()
    part=base64.b64decode(blob['data'],validate=True)
    if len(part)>WIRE:raise ValueError()
    if blob.get('codec')=='zlib':
        try:
            decoder=zlib.decompressobj()
            part=decoder.decompress(part,count+1)
            if not decoder.eof or decoder.unused_data:raise ValueError()
        except zlib.error as exc:raise ValueError() from exc
    elif 'codec' in blob:raise ValueError()
    if len(part)!=count:raise ValueError()
    return part

def accept(j,s,reply):
    if j['kind'] in ('fusion','dispatch'):
        m=reply.get('metrics',{})
        if not isinstance(m,dict):raise ValueError()
        if s['site']=='phone':
            match=re.search(r'电量 (\d+)%',s['text'])
            if match:m['battery']=int(match[1])
        s['metrics']={k:v for k,v in m.items() if k in ('cpu','load','disk_pct','free_gb','temp','mem_mb','battery')
                      and type(v) in (float,int) and 0<=v<=1e8 and math.isfinite(v)}
    if j['kind'] in ('transfer','release'):
        offset=j.get('offset',0)
        if s is j['steps'][0]:
            blob=reply['blob']
            count=len(decode(blob,offset))
            if offset and (j['sha'],j['size'])!=(blob['sha'],blob['size']):raise ValueError('传输期间文件发生变化')
            j.update(blob=blob,sha=blob['sha'],size=blob['size'],count=count)
        else:
            j.pop('blob')
            if reply.get('sha')!=j['sha']:raise ValueError('目标文件校验失败')
            end=offset+j.get('count',BLOCK)
            if end<j['size']:
                j['offset']=end
                for step in j['steps']:step.update(state='queued',text=f"进度 {j['offset']*100//j['size']}%")


def readfile(path):
    if not path.is_file() or path.is_symlink() or path.stat().st_nlink!=1 or path.stat().st_size>LIMIT:
        raise ValueError('文件不存在、是链接或超过 8 MiB')
    with path.open('rb') as f:return f.read(LIMIT+1)

def receive(t,root,name):
    part=root/('.part-'+t['id'])
    blob,offset=t['blob'],t['offset']
    data=decode(blob,offset)
    dest=root/name
    if dest.exists() or dest.is_symlink():
        if sha(readfile(dest))==blob['sha']:return True
        raise ValueError('目标已有同名文件，未覆盖')
    if part.exists() and not part.is_symlink() and part.is_file() and part.stat().st_size==offset+len(data):
        if part.stat().st_nlink!=1:raise ValueError()
        with part.open('rb') as check:
            check.seek(offset)
            if check.read(len(data))!=data:raise ValueError('重发分块内容不一致')
    elif offset==0:
        if sum(p.stat().st_size for p in root.iterdir() if p.is_file() and not p.is_symlink())+blob['size']>64*1024*1024:
            raise ValueError('交换区 64 MiB 配额已满')
        with part.open('xb') as f:f.write(data)
    else:
        if part.is_symlink() or not part.is_file() or part.stat().st_nlink!=1 or part.stat().st_size!=offset:raise ValueError()
        with part.open('ab') as f:f.write(data)
    if offset+len(data)<blob['size']:return False
    if sha(readfile(part))!=blob['sha']:
        part.unlink()
        raise ValueError('文件校验失败')
    os.link(part,dest)
    part.unlink()
    return True

def bundle(t):
    import code_agent as ca
    uid=t['arg'].split('|')[1]
    owner=t['owner']
    if sha(('vault:'+owner).encode())!=t['scope']:raise ValueError()
    profile=ca.profile(owner)
    if not profile.exists():raise ValueError('项目已取消授权')
    project=Path(json.loads(profile.read_text('utf8'))['path']).resolve()
    work=(ca.AREA/uid).resolve()
    if work.parent!=ca.AREA.resolve() or ca.git(work,'branch','--show-current')!='jarvis/job-'+uid:raise ValueError()
    if ca.git(project,'rev-parse','--path-format=absolute','--git-common-dir')!=ca.git(work,'rev-parse','--path-format=absolute','--git-common-dir'):
        raise ValueError('项目授权已变更')
    if ca.git(work,'rev-parse','--short','HEAD')!=t['commit'] or ca.git(work,'status','--porcelain'):raise ValueError('验证后代码发生变化')
    sources=ca.sources(work)
    names=ca.git(work,'diff','--name-only','-z','HEAD^','HEAD').strip('\0').split('\0')
    if not 1<=len(names)<=12 or not set(names)<=sources.keys():raise ValueError()
    out=io.BytesIO()
    with zipfile.ZipFile(out,'w') as z:
        for name in names:z.writestr(zipfile.ZipInfo(name),sources[name])
    return out.getvalue()

def activate(root,uid):
    with zipfile.ZipFile(root/(uid+'.zip')) as z:
        if not 1<=len(z.infolist())<=12:raise ValueError()
        for item in z.infolist():
            if item.file_size>160000 or item.compress_type or not re.fullmatch(r'[\w/-][\w/ .-]{0,159}',item.filename) or any(
                not p or p.startswith('.') for p in item.filename.split('/')):raise ValueError()
            source=z.read(item).decode()
            if item.filename.endswith('.py'):ast.parse(source)
    path=root/'.versions'
    prev=text(path).split()
    if prev and prev[0]==uid:return '版本已生效 '+uid
    temp=root/'.versions-new'
    with temp.open('x') as f:f.write(' '.join([uid]+prev[:1]))
    temp.replace(path)
    return '当前代码快照 '+uid+' · 未执行代码'

def service(t):
    site,verb,alias=t['arg'].split('|')
    if alias=='monitor':
        if verb in ('start','restart','stop'):
            return dict(text='资源监测已'+{'start':'开启','restart':'重新启动','stop':'关闭'}[verb])
        raise ValueError('资源监测请使用 start 或 stop')
    unit=policy(site).get(alias)
    if not unit or unit!=t.get('unit'):raise ValueError('服务未授权或映射已变化，请刷新权限')
    if verb=='unwatch':return dict(text='自动恢复已关闭')
    if verb!='watch':return dict(text=operate(unit,verb))
    m=t.get('watch',{})
    row=control('state',unit) if OPS.is_socket() else {'ActiveState':state(unit)}
    status=row['ActiveState']
    count=int(row.get('NRestarts',0))
    if status=='failed' and m.get('failed') and m.get('cooled'):
        return dict(text='连续两次故障，执行恢复 · '+operate(unit,'recover'),recovered=True,restarts=0)
    recovered=status=='active' and count>m.get('restarts',count)
    note='系统已自动恢复' if recovered else {'failed':'故障，等待复查','inactive':'已停止，不触发恢复'}.get(status,status)
    return dict(text='已监测 · '+unit+' · '+note,failed=status=='failed',restarts=count,native=recovered)

def stale(root):
    # Temporary files only, never the final copies, reports, code or model files.
    result=[]
    for f in root.iterdir():
        if not re.fullmatch(r'\.(?:lib|part)-[a-f0-9]{20}',f.name):continue
        if f.is_symlink() or not f.is_file():continue
        info=f.stat()
        if info.st_nlink==1 and time.time()-info.st_mtime>86400:
            result.append([f.name,info.st_size,info.st_mtime_ns,info.st_ino])
        if len(result)>=128:break
    return sorted(result)

def workspace(t,root):
    args=t['arg'].split('|')
    if t['kind']=='cleanup':
        rows=stale(root)
        if not rows or sha(json.dumps(rows).encode())!=t['manifest']:raise ValueError('待清理文件已变化，请重新扫描')
        total=0
        for name,size,stamp,ino in rows:
            path=root/name
            info=path.lstat()
            if path.is_symlink() or (info.st_size,info.st_mtime_ns,info.st_ino,info.st_nlink)!=(size,stamp,ino,1):
                raise ValueError('文件已变化，已停止清理')
            path.unlink()
            total+=size
        return dict(text=f'已删除 {len(rows)} 个过期传输临时文件，共 {total:,} 字节')
    if args[1]=='scan':
        rows=stale(root)
        size=sum(row[1] for row in rows)
        return dict(text=f'本配对交换区 · 超过 24 小时的传输临时文件 {len(rows)} 个，共 {size:,} 字节。保留所有正式文件。'
                    +('' if rows else '暂无可清理内容。'),manifest=sha(json.dumps(rows).encode()) if rows else '')
    if args[1]=='read':
        data=readfile(root/filename(args[2]))
        return dict(text='文件摘录，仅供参考 · '+(' '.join(data[:8192].decode('utf8','replace').split())[:1200] or '空文件'))
    items=[]
    for p in root.iterdir():
        if p.name.startswith('.') or p.is_symlink() or not p.is_file():continue
        if args[1]=='find' and args[2].casefold() not in p.name.casefold():continue
        items.append((p.stat().st_size,p.name))
    return dict(text='交换区 · '+('；'.join(f'{name} {size:,} 字节' for size,name in sorted(items,reverse=True)[:20])[:1420] or '没有匹配文件'))

def perform(t,base,site):
    kind,arg=t['kind'],t['arg']
    if site!=t['site'] or not re.fullmatch('[a-f0-9]{20}',t['id']):raise ValueError()
    sites=plan(kind,arg,{'pc','x3','vps','library','code','phone','workdir'})
    if site not in sites:raise ValueError()
    root=folder(base,t['scope'])
    if kind in ('workdir','cleanup'):return workspace(t,root)
    if kind=='inference':
        raw=readfile(root/filename(arg))
        if len(raw)>2*1024*1024:raise ValueError('请使用 2 MiB 以内的图片')
        return dict(text=accelerator(raw))
    if kind=='diagnose':
        name=arg.split('|')[1]
        result=dict(text=inspect(site,name,root))
        if name=='services':result['units']=policy(site)
        return result
    if kind=='service':
        if t.get('watch') and arg.endswith('|monitor'):
            v=measure(root)
            info=analyze([dict(site=site,state='done',metrics=v)])
            return dict(text=info+' '+describe(v),alert=info!='已核实 1/1 端。')
        return service(t)
    if kind=='rollback':
        pair=text(root/'.versions').split()
        if len(pair)!=2 or not re.fullmatch('[a-f0-9]{20}',pair[1]):raise ValueError('没有可回退的快照')
        return dict(text=activate(root,pair[1]))
    if kind in ('fusion','dispatch'):
        if 'content' in t and site=='pc':
            path=root/('Report-'+t['id']+'.txt')
            with path.open('x',encoding='utf8') as f:f.write(t['content'][:8000])
            return dict(text='已送到电脑 · '+path.name)
        metrics=measure(root)
        return dict(text=describe(metrics),metrics=metrics)
    if kind in ('transfer','release'):
        if sites[t['index']]!=site:raise ValueError()
        name=filename(arg.split('|')[-1]) if kind=='transfer' else t['id']+'.zip'
        if t['index']==0:
            blob=file_block(root/name,t) if kind=='transfer' else encode(bundle(t),t['offset'])
            return dict(text=f"已读取 {blob['size']} 字节",blob=blob)
        done=receive(t,root,name)
        result='已校验 '+name if done else '传输中'
        if done and kind=='release':result=activate(root,t['id'])
        return dict(text=result,sha=t['blob']['sha'])
    raise ValueError()

def _execute(task,base,site):
    try:
        result=perform(task,base,site)
        return dict(ticket=task['ticket'],ok=True,**result)
    except Exception as exc:
        reason=str(exc) if type(exc)==ValueError and re.match('[一-龥]',str(exc)) else '执行失败，请检查设备权限、文件和组件'
        return dict(ticket=task['ticket'],ok=False,text=reason[:160])


def execute(task,base,site):
    reply=_execute(task,base,site)
    if site in UNITS and (not task.get('offset') or not reply['ok']):
        try:
            path=folder(base,task['scope'])/'.events'
            if not path.is_symlink() and (not path.exists() or path.stat().st_nlink==1):
                rows=text(path).splitlines()[-31:]
                rows.append(task['kind']+(' 成功' if reply['ok'] else ' 失败'))
                path.write_text('\n'.join(rows),encoding='utf8')
        except (OSError,KeyError,ValueError):pass
    return reply
