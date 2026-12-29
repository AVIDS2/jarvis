"""Provision and manage the optional independent phone service over a physical route."""
import hashlib
import json
import os
import secrets
import socket
import ssl
import subprocess
import time
from pathlib import Path
from launch import STATE, archive, vps_args, physical_sources
from relay import host
from standby import PORT

ADMIN = STATE/'continuity.admin'
EDGE = STATE/'edge.credential'
CERT = STATE/'continuity.crt'
UNIT = """[Unit]
Description=Jarvis continuity gateway
After=network.target

[Service]
ExecStart=/usr/bin/python3 -B /opt/jarvis-continuity/standby.py
DynamicUser=yes
StateDirectory=jarvis-continuity
WorkingDirectory=/var/lib/jarvis-continuity
UMask=0077
LoadCredential=edge:/opt/jarvis-continuity/edge
LoadCredential=provider:/opt/jarvis-continuity/provider
LoadCredential=admin:/opt/jarvis-continuity/admin
LoadCredential=tls:/opt/jarvis-continuity/server.pem
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
PrivateDevices=yes
MemoryMax=420M
TasksMax=32
Restart=on-failure
RestartSec=3
[Install]
WantedBy=multi-user.target
"""

def deploy():
    provider=os.getenv('DEEPSEEK_API_KEY','').strip()
    if not provider:
        raise SystemExit('Set DEEPSEEK_API_KEY before deployment')
    STATE.mkdir(exist_ok=True,parents=True)
    if not ADMIN.exists():
        with ADMIN.open('x') as f:
            f.write(secrets.token_urlsafe(36))
    if not EDGE.exists():
        with EDGE.open('x') as f:f.write(secrets.token_urlsafe(48))
    target=host()
    cmd="""set -eu
umask 077
d=/opt/jarvis-continuity
unit=/etc/systemd/system/jarvis-continuity.service
if test -e "$d"; then test -f "$d/.jarvis" || exit 20
else
  test -z "$(ss -H -lnt '( sport = :28445 )')" || exit 21
  mkdir -m 755 "$d"; touch "$d/.jarvis"
fi
if test -e "$unit"; then grep -qx 'Description=Jarvis continuity gateway' "$unit" || exit 22; fi
cd "$d"
temp=$(mktemp -d)
trap 'rm -f "$temp/life.py" "$temp/fleet.py" "$temp/library_store.py" "$temp/pypdf.whl" "$temp/edge" "$temp/admin" "$temp/provider" "$temp/standby.py" "$temp/kernel.py" "$temp/unit" "$temp/model-hub.mjs" "$temp/portable-tools.mjs"; rmdir "$temp"' EXIT
tar --no-same-owner -xf - -C "$temp"
if test -e admin; then cmp -s admin "$temp/admin" || exit 23; fi
if ! test -x sdk/bin/node; then
  test "$(uname -m)" = x86_64
  mkdir -p sdk
  (cd sdk
   umask 022
   v=node-v24.11.0-linux-x64
   curl --fail -sS --max-time 110 https://nodejs.org/dist/v24.11.0/$v.tar.xz -o node.tar.xz
   curl --fail -sS --max-time 15 https://nodejs.org/dist/v24.11.0/SHASUMS256.txt | awk -v name=$v.tar.xz '$2 == name {print $1," node.tar.xz"}' | sha256sum -c - >&2
   tar -xJf node.tar.xz --strip-components 1
   rm node.tar.xz
  )
fi
if ! grep -Eq '"version": *"1[.]12[.]0"' sdk/node_modules/@earendil-works/pi-ai/package.json; then
  (cd sdk
   umask 022
   PATH=$PWD/bin:$PATH npm install --no-fund --no-audit --ignore-scripts --save-exact @earendil-works/pi-ai@1.12.0 >&2)
fi
chmod 755 sdk
if test -e edge; then cmp -s edge "$temp/edge" || exit 24; fi
install -m 600 "$temp/edge" edge
install -m 600 "$temp/admin" admin
install -m 600 "$temp/provider" provider
install -m 644 "$temp/fleet.py" fleet.py
install -m 644 "$temp/kernel.py" kernel.py
install -m 644 "$temp/life.py" life.py
install -m 644 "$temp/library_store.py" library_store.py
install -m 644 "$temp/pypdf.whl" pypdf.whl
install -m 644 "$temp/standby.py" standby.py
install -m 644 "$temp/portable-tools.mjs" sdk/portable-tools.mjs
install -m 644 "$temp/model-hub.mjs" sdk/model-hub.mjs
install -m 644 "$temp/unit" "$unit"
if ! test -s server.pem; then
 openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -nodes -days 1095 -subj /CN=Mobile -keyout private -out public
 cat public private > server.pem
 rm -f private public
fi
systemctl daemon-reload
systemctl enable jarvis-continuity.service
systemctl restart jarvis-continuity.service
sleep 1
systemctl is-active --quiet jarvis-continuity.service
openssl x509 -in server.pem -outform PEM
"""
    import sys
    wheel=STATE/'pypdf-7.4.2-py3-none-any.whl'
    if not wheel.exists():
        subprocess.run([sys.executable,'-m','pip','download','--only-binary=:all:','--no-deps','pypdf==7.4.2','-d',str(STATE)],check=True)
    if hashlib.sha256(wheel.read_bytes()).hexdigest()!='50c057d2928b337757944aff50d9da4f72666381f9f94f3684f490f1380bd3f7':
        raise RuntimeError('Unexpected PDF dependency')
    files={'life.py':Path(__file__).with_name('life.py').read_bytes(),'library_store.py':Path(__file__).with_name('library_store.py').read_bytes(),
           'pypdf.whl':wheel.read_bytes(),'fleet.py':Path(__file__).with_name('fleet.py').read_bytes(),
           'kernel.py':Path(__file__).with_name('kernel.py').read_bytes(),
           'portable-tools.mjs':(Path(__file__).resolve().parents[1]/'agent-bridge/portable-tools.mjs').read_bytes(),
           'model-hub.mjs':(Path(__file__).resolve().parents[1]/'agent-bridge/model-hub.mjs').read_bytes(),
           'edge':EDGE.read_bytes(),'admin':ADMIN.read_bytes(),'provider':provider.encode(),'unit':UNIT.encode(),
           'standby.py':Path(__file__).with_name('standby.py').read_bytes()}
    data=subprocess.run(vps_args(physical_sources(target)[0])+[target,cmd],input=archive(files),
                        stdout=subprocess.PIPE,check=True,timeout=260).stdout
    ssl.PEM_cert_to_DER_cert(data.decode())
    if CERT.exists() and CERT.read_bytes()!=data:
        raise RuntimeError('Unexpected VPS certificate change')
    CERT.write_bytes(data)

def fingerprint():
    return hashlib.sha256(ssl.PEM_cert_to_DER_cert(CERT.read_text())).hexdigest()

_cached = None
def dial():
    global _cached
    target=host()
    if not _cached or _cached[0]!=target or time.monotonic()-_cached[1]>120:
        _cached=(target,time.monotonic(),physical_sources(target)[0])
    ctx=ssl.create_default_context(cafile=str(CERT))
    ctx.check_hostname=False
    try:
        sock=socket.create_connection((target.split('@')[-1],PORT),timeout=6,source_address=(_cached[2],0))
        tls=ctx.wrap_socket(sock)
        if hashlib.sha256(tls.getpeercert(binary_form=True)).hexdigest()!=fingerprint():
            tls.close()
            raise ssl.SSLError('Invalid pin')
        return tls
    except OSError:
        _cached=None
        raise

def manage(op,key,**data):
    with dial() as tls:
        tls.sendall(json.dumps(dict(admin=ADMIN.read_text().strip(),op=op,key=key,**data),ensure_ascii=False).encode()+b'\n')
        line=tls.makefile('rb').readline(131072)
        if line and json.loads(line).get('type')=='invalid':raise ValueError('invalid request')
        if line and json.loads(line).get('type')=='revoked': raise PermissionError()
        if not line or (result:=json.loads(line)).get('type') not in ('ok','cloud'):
            raise OSError('Continuity operation failed')
        return result

if __name__=='__main__':
    deploy()
    with dial():
        print('VPS ready, pinned TLS verified')
