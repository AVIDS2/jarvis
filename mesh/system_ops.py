"""Local systemd socket worker. No network listener or user-supplied command lines."""
import json
import os
from pathlib import Path
import re
import socket
import struct
import subprocess
import sys

OWN={'x3':'jarvis-edge.service','vps':'jarvis-continuity.service'}
ACTIONS={'start','stop','restart','recover'}
STATE_FIELDS=('ActiveState','SubState','NRestarts','Result','InvocationID','LoadState','Id')
METRICS='qilo-app-metrics.service'

def allowed(site):
    path=Path('/etc/qilo')/(site+'.json')
    for item in (path.parent,path):
        if item.is_symlink() or item.stat().st_uid or item.stat().st_mode & 0o022:
            raise PermissionError()
    obj=json.loads(path.read_text('utf8'))
    return {unit for alias,unit in obj.items() if re.fullmatch('[a-z][a-z0-9-]{0,30}',alias)
            and isinstance(unit,str) and ((site=='x3' and unit=='qilo-x3.socket') or re.fullmatch(r'qilo-(?:app|ros|inference)-[a-z0-9-]{1,36}\.service',unit))}

def check_peer(site,client):
    pid,uid,_=struct.unpack('3i',client.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
    worker=OWN[site]
    expected=(Path('/var/lib/private')/worker[:-8]).stat().st_uid
    if uid!=expected or uid==0 or pid<=0:raise PermissionError()
    groups=Path(f'/proc/{pid}/cgroup').read_text().splitlines()
    if not any(row.split(':',2)[-1]=='/system.slice/'+worker for row in groups):raise PermissionError()

def call(*argv):
    reply=subprocess.run(argv,stdin=subprocess.DEVNULL,capture_output=True,timeout=4,check=True,
                         env={'LC_ALL':'C','PATH':'/usr/bin:/bin','SYSTEMD_PAGER':'cat'})
    return reply.stdout.decode('utf8','replace').strip()

def status(unit):
    raw=call('/usr/bin/systemctl','show','--property='+','.join(STATE_FIELDS),unit)
    row=dict(line.split('=',1) for line in raw.splitlines() if '=' in line)
    if row.get('Id')!=unit or row.get('LoadState')!='loaded':raise PermissionError()
    return row

def logs(units):
    # Only counts leave the host. Never return journal lines, environment or command arguments.
    filters=[s for name in sorted(units) for s in ('-u',name)]
    log=call('/usr/bin/journalctl','-b','--quiet','--no-pager',*filters,'-n','100','-o','cat')
    return '本次开机 · 专属服务最近 100 条以内 · '+'，'.join(label+' '+str(len(re.findall(pattern,log,re.I)))
        for label,pattern in [('超时',r'timeout|timed out'),('内存',r'out of memory|\boom\b'),
            ('连接中断','connection reset|refused'),('异常','failed|error|exception|traceback')])

def handle(site,req):
    if type(req)!=dict or set(req)!={'verb','unit'}:raise ValueError()
    verb,unit=req['verb'],req['unit']
    manageable=allowed(site)
    if verb=='logs' and unit==OWN[site]:return dict(text=logs(manageable|{unit}))
    if unit not in manageable and not (verb=='state' and unit==OWN[site]):raise PermissionError()
    if verb not in ACTIONS|{'state'}:raise ValueError()
    before=status(unit)
    if verb=='state':return before
    if verb=='recover' and before['ActiveState']!='failed':raise ValueError()
    op='restart' if verb=='recover' else verb
    call('/usr/bin/systemctl','--no-ask-password',op,unit)
    after=status(unit)
    if after['ActiveState']!=('inactive' if op=='stop' else 'active'):raise ValueError()
    if op=='restart' and before.get('InvocationID')==after.get('InvocationID'):raise ValueError()
    print('managed',unit,verb,after['ActiveState'],flush=True)
    return after

def serve(site):
    with socket.socket(fileno=0) as client:
        client.settimeout(2)
        try:
            check_peer(site,client)
            raw=client.makefile('rb').readline(256)
            if not raw.endswith(b'\n'):raise ValueError()
            result=dict(ok=True,data=handle(site,json.loads(raw)))
        except (ValueError,TypeError,KeyError,OSError,subprocess.SubprocessError) as exc:
            print('denied or unavailable',type(exc).__name__,flush=True)
            result=dict(ok=False)
        client.sendall(json.dumps(result).encode()+b'\n')

if __name__=='__main__':serve(sys.argv[1])
