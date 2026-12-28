"""An opaque TCP hop. Keys, the public port's TLS endpoint and grants stay on Windows."""
import argparse
import json
import subprocess as sp
import threading
from launch import STATE, physical_sources, vps_args

SOCKET = """[Unit]
Description=Jarvis mobile TLS passthrough
[Socket]
ListenStream=0.0.0.0:28443
MaxConnections=32
TriggerLimitIntervalSec=60
TriggerLimitBurst=40
[Install]
WantedBy=sockets.target
"""
SERVICE = """[Unit]
Description=Jarvis mobile TLS passthrough
[Service]
ExecStart=/lib/systemd/systemd-socket-proxyd --connections-max=32 127.0.0.1:28444
DynamicUser=yes
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
MemoryMax=48M
CPUQuota=20%
"""
def host():
    return json.loads((STATE/"endpoints.json").read_text("utf-8-sig"))["vps"]

def deploy(target, remove=False):
    args=vps_args(physical_sources(target)[0])+[target]
    cmd="""set -eu
cd /etc/systemd/system
for f in jarvis-mobile.socket jarvis-mobile.service; do
 if test -e "$f"; then grep -qx 'Description=Jarvis mobile TLS passthrough' "$f" || exit 19; fi
done
"""
    if remove:
        cmd+="""systemctl disable --now jarvis-mobile.socket
systemctl stop jarvis-mobile.service
rm -f jarvis-mobile.socket jarvis-mobile.service
systemctl daemon-reload
"""
    else:
        cmd+="""test -x /lib/systemd/systemd-socket-proxyd
if ! test -e jarvis-mobile.socket; then
 test -z "$(ss -H -lnt '( sport = :28443 or sport = :28444 )')" || exit 18
fi
"""
        for ext,data in (("socket",SOCKET),("service",SERVICE)):
            cmd+=f"cat >jarvis-mobile.{ext} <<'UNIT'\n{data}UNIT\n"
        cmd+="systemctl daemon-reload; systemctl enable --now jarvis-mobile.socket; systemctl is-active jarvis-mobile.socket"
    sp.run(args+[cmd],check=True,timeout=40)

def supervise(stop,log):
    fails=0
    target=host()
    while not stop.is_set():
        try:
            routes=physical_sources(target)
            if not routes: raise OSError("No physical route")
            source=routes[fails%len(routes)]
            cmd=vps_args(source)+["-N","-R","127.0.0.1:28444:127.0.0.1:19445",target]
            with sp.Popen(cmd,stdin=sp.DEVNULL,stderr=log,creationflags=getattr(sp,"CREATE_NO_WINDOW",0)) as p:
                while p.poll() is None and not stop.wait(2): pass
                if p.poll() is None: p.terminate()
        except (OSError,ValueError,sp.SubprocessError): pass
        fails+=1
        stop.wait(min(16,2**min(4,fails)))

if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("action",choices=["install","remove"])
    deploy(host(),ap.parse_args().action=="remove")
