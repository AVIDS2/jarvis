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
    target=json.loads((STATE/'endpoints.json').read_text('utf-8-sig'))['x3']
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

def poll(d):
    k=d['cloud']
    task=continuity.manage('work',k)['task']
    if not task:return False
    if not d.get('fleet'):return False
    try:
        result=execute(task)
        receipt=dict(ticket=task['ticket'],ok=True,text=result)
    except (OSError,ValueError,KeyError,subprocess.SubprocessError):
        receipt=dict(ticket=task['ticket'],ok=False,text='开发板离线或 SSH 未授权' if task.get('site')=='x3' else '电脑任务执行失败')
    continuity.manage('work',k,receipt=receipt)
    return True

def serve(stop):
    while not stop.is_set():
        active=False
        try:
            for d in devices().values():
                if d.get('fleet') and not stop.is_set():
                    try:active=poll(d) or active
                    except (OSError,ValueError,subprocess.SubprocessError,IndexError):pass
        except (OSError,ValueError):pass
        stop.wait(.15 if active else 3)

def request(action):
    directory=devices()
    labels=list(directory)
    if not labels:return dict(type='ok',devices=[])
    label=action.pop('device','')
    if not label and (action.get('op')=='list' or len(labels)==1):label=labels[0]
    if label not in directory:raise ValueError()
    response=continuity.manage('center',directory[label]['cloud'],action=action)
    return dict(response,devices=labels,device=label)

if __name__=='__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    try:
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
            result=request(json.loads(sys.stdin.buffer.readline(4096)))
        print(json.dumps(result,ensure_ascii=False))
    except Exception:
        print(json.dumps({'error':'请检查配对、终端授权、插件开关或输入格式'}))
