"""Provision only Jarvis services. Requires the pinned SSH host and an existing mobile VPS."""
import ipaddress
import json
import os
import re
import subprocess
from pathlib import Path
from continuity import EDGE, fingerprint, host
from launch import DIRECT_SSH, STATE, archive

UNIT="""[Unit]
Description=Jarvis isolated outbound worker
After=network.target
[Service]
DynamicUser=yes
StateDirectory=jarvis-edge
StateDirectoryMode=0700
RuntimeDirectory=jarvis-edge
RuntimeDirectoryMode=0755
WorkingDirectory=/var/lib/jarvis-edge
LoadCredential=config:/opt/jarvis-edge/config
ExecStart=/usr/bin/python3 -IB /opt/jarvis-edge/edge_worker.py
Restart=always
RestartSec=5
UMask=0077
Nice=17
IOSchedulingClass=idle
CPUQuota=12%
MemoryMax=80M
TasksMax=8
NoNewPrivileges=yes
ProtectHome=yes
ProtectSystem=strict
PrivateTmp=yes
PrivateDevices=yes
RestrictAddressFamilies=AF_INET AF_UNIX
[Install]
WantedBy=multi-user.target
"""

HUB="""[Unit]
Description=Jarvis local hub boot
Wants=jarvis-edge.service
After=jarvis-edge.service network.target
[Service]
User=BOARDUSER
Type=oneshot
RemainAfterExit=yes
ExecStart=/bin/sh /opt/jarvis-edge/hub-boot.sh
Restart=on-failure
RestartSec=20
TimeoutStartSec=45
Nice=17
IOSchedulingClass=idle
CPUQuota=20%
MemoryMax=128M
TasksMax=40
NoNewPrivileges=yes
PrivateDevices=yes
PrivateTmp=yes
[Install]
WantedBy=multi-user.target
"""

BOOT="""set -eu
cd "$HOME/.jarvis-week1"
release=$(cat state/release)
test -n "$release"
case "$release" in *[!a-f0-9]*) exit 2;; esac
read -r lan board <state/ip
# The legacy LAN hub needs its wired address. The independent worker never waits for it.
ip -o -4 addr show | grep -Fq " $board/" || exit 3
# Never change the clock of a shared development board.
read -r epoch mono </run/jarvis-edge/epoch
now=$(python3 -IB -c 'import time;print(int(time.monotonic()))')
sh "releases/$release/x3.sh" "$release" "$lan" "$board" "$((epoch + now - mono))"
"""

INSTALL="""set -eu
umask 077
d=/opt/jarvis-edge
if sudo -n test -e "$d"; then sudo -n test -f "$d/.jarvis-edge" || exit 41; fi
for name in jarvis-edge jarvis-hub-boot; do
 f=/etc/systemd/system/$name.service
 if test -e "$f"; then grep -q '^Description=Jarvis ' "$f" || exit 42; fi
done
test -r "$HOME/.jarvis-week1/state/release"
tmp=$(mktemp -d)
trap 'rm -f "$tmp/pi_worker.py" "$tmp/native-pi.js" "$tmp/_quickjs.abi3.so" "$tmp/QuickJS-LICENSE" "$tmp/install_ops.sh" "$tmp/system_ops.py" "$tmp/system_metrics.py" "$tmp/x3_accel.py" "$tmp/qilo-x3.socket" "$tmp/qilo-x3@.service" "$tmp/config" "$tmp/fleet.py" "$tmp/edge_worker.py" "$tmp/unit" "$tmp/hub" "$tmp/boot"; rmdir "$tmp"' EXIT
tar --no-same-owner -xf - -C "$tmp"
sudo -n install -d -m755 "$d"
sudo -n touch "$d/.jarvis-edge"
sudo -n install -m600 "$tmp/config" "$d/config"
if test -f /opt/ros/humble/setup.bash && test -c /dev/bpu; then
 for name in qilo-x3.socket qilo-x3@.service; do
  f=/etc/systemd/system/$name
  if test -e "$f"; then grep -q '^Description=Qilo ' "$f" || exit 42; fi
  sudo -n install -m644 "$tmp/$name" "$f"
 done
 sudo -n install -m644 "$tmp/x3_accel.py" "$d/x3_accel.py"
fi
sudo -n install -m644 "$tmp/fleet.py" "$d/fleet.py"
for p in _quickjs.abi3.so QuickJS-LICENSE pi_worker.py native-pi.js; do sudo -n install -m644 "$tmp/$p" "$d/$p"; done
sudo -n install -m644 "$tmp/edge_worker.py" "$d/edge_worker.py"
sudo -n install -m644 "$tmp/boot" "$d/hub-boot.sh"
sudo -n install -m644 "$tmp/unit" /etc/systemd/system/jarvis-edge.service
sudo -n install -m644 "$tmp/hub" /etc/systemd/system/jarvis-hub-boot.service
sudo -n systemctl daemon-reload
sudo -n systemctl enable jarvis-edge jarvis-hub-boot
sudo -n systemctl restart jarvis-edge
sudo -n sh "$tmp/install_ops.sh" x3
if test -f /etc/systemd/system/qilo-x3.socket; then sudo -n systemctl enable --now qilo-x3.socket; fi
for i in $(seq 1 20);do test ! -s /run/jarvis-edge/epoch || break; sleep 1; done
test -s /run/jarvis-edge/epoch || exit 43
sudo -n systemctl start jarvis-hub-boot
systemctl is-active jarvis-edge jarvis-hub-boot
systemctl is-enabled jarvis-edge jarvis-hub-boot
"""

def js_runtime():
    """Keep the ARM64 VM private to the isolated Qilo installation."""
    import hashlib,zipfile,io,urllib.request
    name='quickjs_ng-0.18.0.2-cp310-abi3-manylinux2014_aarch64.manylinux_2_17_aarch64.manylinux_2_28_aarch64.whl'
    cached=Path(os.environ.get('QILO_WHEEL_CACHE',str(STATE)))/name
    if cached.is_file():raw=cached.read_bytes()
    else:
        with urllib.request.urlopen('https://pypi.org/pypi/quickjs-ng/0.18.0.2/json',timeout=18) as r:
            url=next(u['url'] for u in json.load(r)['urls'] if u['filename']==name)
        if not url.startswith('https://files.pythonhosted.org/'):raise ValueError()
        with urllib.request.urlopen(url,timeout=40) as r:raw=r.read(4000000)
    if hashlib.sha256(raw).hexdigest()!='a81c102d6f59e715b6119c76b41a0bd26f9d506b9438e19c5f96125cd28beacf':raise ValueError()
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        return {'_quickjs.abi3.so':z.read('_quickjs.abi3.so'),
                'QuickJS-LICENSE':b'\n'.join(z.read(p) for p in z.namelist() if '/licenses/' in p)}

def main():
    target=json.loads((STATE/'endpoints.json').read_text('utf-8-sig'))['x3']
    if not re.fullmatch('[a-z_][a-z0-9_-]*@[0-9.]+',target):raise ValueError()
    address=str(ipaddress.IPv4Address(host().split('@')[-1]))
    config=dict(address=address,pin=fingerprint(),key=EDGE.read_text().strip())
    if len(config['key'])<48:raise ValueError()
    data=archive({**js_runtime(),**{name:Path(__file__).with_name(name).read_bytes().replace(b'\r\n',b'\n') for name in ('install_ops.sh','system_ops.py','system_metrics.py')},
                  'config':json.dumps(config).encode(),'unit':UNIT.encode(),
                  'boot':BOOT.encode(),'hub':HUB.replace('BOARDUSER',target.split('@')[0]).encode(),
                  **{name:Path(__file__).with_name(name).read_bytes() for name in ('pi_worker.py','native-pi.js','fleet.py','qilo-x3.socket','qilo-x3@.service','x3_accel.py')},
                  'edge_worker.py':Path(__file__).with_name('edge_worker.py').read_bytes()})
    if os.getenv('JARVIS_BOARD_LOGIN',target)!=target:raise ValueError()
    subprocess.run(DIRECT_SSH+['-o','NumberOfPasswordPrompts=1',target,INSTALL],
                   input=data,check=True,timeout=48)

if __name__=='__main__':main()
