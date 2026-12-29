"""Trusted endpoint adapter. Never interpolate task data into a command or path."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

import continuity
import hashlib
import threading
import code_agent
import fleet
import pi_worker
from launch import STATE, DIRECT_SSH, direct

ROOT=Path(__file__).resolve().parents[1]
# Optional session-only credential. Only hand it to the designated board's SSH child.
BOARD_LOGIN=os.environ.pop('JARVIS_BOARD_LOGIN',None)
BOARD_PASSWORD=os.environ.pop('JARVIS_BOARD_PASSWORD',None)
def devices():
    p=STATE/'mobile-grants.json'
    grants=json.loads(p.read_text()) if p.exists() else {}
    return {d['id']:d for d in grants.values() if d.get('cloud') and not d.get('retired')}

def board():
    # Prefer the existing authenticated X3 hub. If it was not started, read
    # only the kernel's resource counters via a pinned SSH connection.
    try:
        a=direct().call('state')['ambient']
        return f"芯片 {float(a['soc_c']):.1f} °C · 可用内存 {int(a['free_mb'])} MiB"
    except (OSError,KeyError,TypeError,ValueError):pass
    target=json.loads((STATE/'endpoints.json').read_text('utf-8-sig')).get('x3','')
    if not re.fullmatch(r'[a-z_][a-z0-9_-]*@[0-9.]+',target):raise ValueError()
    cmd="cat /sys/class/thermal/thermal_zone0/temp; awk '/MemAvailable/{print $2}' /proc/meminfo; cut -d ' ' -f1 /proc/loadavg"
    env=os.environ.copy()
    allow=BOARD_LOGIN==target and BOARD_PASSWORD and os.name=='nt'
    if allow:
        env.update(SSH_ASKPASS_REQUIRE='force',SSH_ASKPASS=str(ROOT/'mesh/board-prompt.cmd'),
                   MESH_X3_PASS=BOARD_PASSWORD,DISPLAY=':0')
    args=DIRECT_SSH+['-o','NumberOfPasswordPrompts=1']
    if not allow:args+=['-o','BatchMode=yes']
    result=subprocess.run(args+[target,cmd],env=env,capture_output=True,stdin=subprocess.DEVNULL,
                          timeout=8,check=True,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    temp,free,load=map(float,result.stdout.split())
    return f'芯片 {temp/1000:.1f} °C · 可用内存 {free/1024:.0f} MiB · 负载 {load:.2f}'

def execute(task):
    site,kind=task['site'],task['kind']
    if site=='x3' and kind in ('x3','health'):return board()
    if site!='pc':raise ValueError()
    if kind in ('pc','health'):
        total,_,free=shutil.disk_usage(ROOT)
        return f'逻辑处理器 {os.cpu_count()} · 工作盘剩余 {free/2**30:.1f} / {total/2**30:.1f} GiB'
    if kind=='workspace':
        roots=[ROOT/'packages',ROOT/'mesh',ROOT/'agent-bridge']
        files=[]
        for root in roots:
            for folder,dirs,names in os.walk(root):
                dirs[:]=[d for d in dirs if d not in {'node_modules','build','.git'}]
                files.extend(Path(folder)/n for n in names if Path(n).suffix in {'.py','.mjs','.java','.ts'})
        return f'核心源码 {len(files)} 个文件 · 共 {sum(f.stat().st_size for f in files)/1024:.0f} KiB'
    if kind in ('inbox','handoff') and re.fullmatch('[0-9a-f]{20}',task['id']):
        directory=Path.home()/'Documents'/'Jarvis Inbox'
        directory.mkdir(exist_ok=True,parents=True)
        name=directory/(('Weekly-' if kind=='handoff' else '')+task['id']+'.txt')
        data=task['content']
        if kind=='handoff':
            if not data.replace('\n',' ').isprintable() or not 0<len(data)<=1600:raise ValueError()
        elif not data.isprintable() or not 0<len(data)<=180:raise ValueError()
        try:
            with name.open('x',encoding='utf-8') as f:f.write(data)
        except FileExistsError:
            if name.read_text('utf-8')!=data:raise
        return '已存入文档 / Jarvis Inbox / '+name.name
    raise ValueError()

coding=threading.BoundedSemaphore(1)
def run_code(k,task):
    def active():
        jobs=continuity.manage('center',k,action=dict(op='list'))['kernel']['jobs']
        return any(j['id']==task['id'] and j['state']=='running' for j in jobs)
    try:
        try:reply=dict(ok=True,text=code_agent.execute(task,k,active))
        except code_agent.ProjectError as e:reply=dict(ok=False,text=str(e))
        except Exception:reply=dict(ok=False,text='电脑未能完成编程任务，请检查项目和模型')
        continuity.manage('work',k,receipt=dict(reply,ticket=task['ticket']))
    except (OSError,ValueError,subprocess.SubprocessError):pass
    finally:coding.release()

def drive(k,action):
    file=action.pop('file',None)
    action.pop('op',None)
    packet={i:action[i] for i in ('action','id','daily','events','query','request') if i in action}
    raw=b''
    if packet['action']=='upload':
        f=Path(file)
        if not 0<f.stat().st_size<=8388608:return dict(error='文件需在 8 MB 以内')
        raw=f.read_bytes()
        packet.update(size=len(raw),name=f.name,sha=hashlib.sha256(raw).hexdigest())
    with continuity.dial() as sock:
        sock.settimeout(85)
        sock.sendall(json.dumps(dict(packet,admin=continuity.ADMIN.read_text().strip(),key=k,type='drive')).encode()+b'\n'+raw)
        with sock.makefile('rb') as stream:
            reply=json.loads(stream.readline(131072))
            if reply.get('error'):return reply
            if reply.get('type')!='drive':return dict(error='配对失效，请检查授权')
            if packet['action']=='download':
                if not 0<reply['size']<=8388608:raise ValueError()
                raw=stream.read(reply['size'])
                if hashlib.sha256(raw).hexdigest()!=reply['sha']:raise ValueError()
                try:
                    with Path(file).open('xb') as out:out.write(raw)
                except FileExistsError:return dict(error='文件名已存在，请选用新名称')
            return reply

def poll(d,link,wait=False):
    if not d.get('fleet'):return False
    k=d['cloud']
    if link.key!=k:raise ValueError()
    task=link.work(wait=wait)
    if not task:return False
    if task['kind']=='pi':
        if task.get('scope')!=fleet.sha(('vault:'+k).encode()):raise ValueError()
        link.work(pi_worker.process(task))
        return True
    if task['kind'] in fleet.CATALOG:
        if task.get('scope')!=fleet.sha(('vault:'+k).encode()):raise ValueError()
        if task['kind']=='release':task['owner']=k
        receipt=fleet.execute(task,Path.home()/'Documents'/'Qilo Exchange','pc')
        link.work(receipt)
        return True
    if task['kind']=='code':
        if coding.acquire(blocking=False):
            threading.Thread(target=run_code,args=(k,task),daemon=True).start()
        else:continuity.manage('work',k,receipt=dict(ticket=task['ticket'],ok=False,text='编程代理正在处理另一项请求'))
        return True
    try:
        result=execute(task)
        receipt=dict(ticket=task['ticket'],ok=True,text=result)
    except (OSError,ValueError,KeyError,subprocess.SubprocessError):
        receipt=dict(ticket=task['ticket'],ok=False,text='开发板离线或 SSH 未授权' if task.get('site')=='x3' else '电脑任务执行失败')
    link.work(receipt)
    return True

def serve(stop):
    links={}
    try:
        while not stop.is_set():
            active=False
            delay=2
            try:
                grants={d['cloud']:d for d in devices().values() if d.get('fleet')}
                for key in set(links)-grants.keys():links.pop(key).close()
                for key,d in grants.items():
                    if stop.is_set():break
                    if key not in links:links[key]=continuity.WorkLink(key)
                    try:
                        active=poll(d,links[key],wait=len(grants)==1) or active
                        delay=.06 if len(grants)==1 else .6
                    except (OSError,ValueError,subprocess.SubprocessError,IndexError):pass
            except (OSError,ValueError):pass
            stop.wait(.01 if active else delay)
    finally:
        for link in links.values():link.close()

def routes(directory):
    return {d['id']:continuity.thread_id(d['cloud'])
            for d in directory.values() if d.get('share') and d.get('voice')}

def converse(action):
    import secrets
    directory=devices()
    label=next(label for label,sid in routes(directory).items() if sid==action['session'].removesuffix('-phone'))
    nonce=secrets.token_hex(16)
    with continuity.dial() as sock:
        sock.settimeout(340)
        body=dict(op='converse',phone=action['session'].endswith('-phone'),key=directory[label]['cloud'],nonce=nonce,
                  text=action['text'],admin=continuity.ADMIN.read_text().strip())
        sock.sendall(json.dumps(body,ensure_ascii=False).encode()+b'\n')
        with sock.makefile('rb') as stream:
            while True:
                event=json.loads(stream.readline(131072))
                if event.get('turn')!=nonce:raise ValueError()
                print(json.dumps(event,ensure_ascii=False),flush=True)
                if event['type'] in ('assistant.completed','assistant.interrupted','error'):return

def request(action):
    directory=devices()
    if action.get('op')=='routes':return dict(routes=routes(directory))
    labels=list(directory)
    if not labels:return dict(type='ok',devices=[])
    label=action.pop('device','')
    if not label and (action.get('op')=='list' or len(labels)==1):label=labels[0]
    if label not in directory:raise ValueError()
    k=directory[label]['cloud']
    if action.get('op')=='drive':return drive(k,action)
    if action.get('op')=='bind':
        if not directory[label].get('fleet'):return dict(error='需要跨端插件授权')
        return dict(project=code_agent.bind(k,action.get('file'),action.get('tests')))
    response=continuity.manage('center',k,action=action)
    response.update(project=code_agent.project(k))
    return dict(response,devices=labels,device=label)

def follow(label):
    # Read-only stream, scoped to a locally registered pairing. No bearer reaches the renderer.
    key=devices()[label]['cloud']
    with continuity.dial() as sock:
        sock.settimeout(24)
        sock.sendall(json.dumps(dict(admin=continuity.ADMIN.read_text().strip(),op='follow',key=key)).encode()+b'\n')
        with sock.makefile('rb') as f:
            while True:
                raw=f.readline(524288)
                if not raw:return
                event=json.loads(raw)
                if event.get('type')=='revoked':return
                if 'kernel' in event:
                    print(json.dumps(event['kernel'],ensure_ascii=False,separators=(',',':')),flush=True)

if __name__=='__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    try:
        if len(sys.argv)>1 and sys.argv[1]=='converse':
            converse(json.loads(sys.stdin.buffer.readline(65536)))
            sys.exit(0)
        if len(sys.argv)>1 and sys.argv[1]=='follow':
            follow(json.loads(sys.stdin.buffer.readline(1024)))
            sys.exit(0)
        if len(sys.argv)>1 and sys.argv[1]=='agent':
            import secrets
            kind=sys.argv[2]
            if len(devices())!=1:raise ValueError()
            if kind=='progress':
                result=request(dict(op='list')).get('kernel',{}).get('jobs',[])[:4]
            else:
                result=request(dict(op='run',kind=kind,arg=sys.argv[3],nonce=secrets.token_hex(12))).get('job')
                if not result:raise ValueError()
                for _ in range(3):
                    if result['state'] not in ('queued','running'):break
                    time.sleep(1.2)
                    result=next(j for j in request(dict(op='list'))['kernel']['jobs'] if j['id']==result['id'])
        else:
            result=request(json.loads(sys.stdin.buffer.readline(65536)))
        print(json.dumps(result,ensure_ascii=False))
    except code_agent.ProjectError as exc:
        print(json.dumps(dict(error=str(exc))))
    except Exception:
        print(json.dumps({'error':'请检查配对、终端授权、插件开关或输入格式'}))
