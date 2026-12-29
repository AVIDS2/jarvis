#!/bin/sh
# Run as root from the trusted mesh bundle after installing the network worker.
set -eu
case "$1" in
  x3) worker=jarvis-edge;;
  vps) worker=jarvis-continuity;;
  *) exit 2;;
esac
site=$1
cd "$(dirname "$0")"
dest=/opt/qilo-ops
units=/etc/systemd/system
policy=/etc/qilo/$site.json
test "$(id -u)" = 0
test ! -L "$dest"
test ! -L /etc/qilo
if test -e "$dest"; then test -f "$dest/.qilo-ops"; fi
if test -d /etc/qilo; then
 test "$(stat -c %u /etc/qilo)" = 0
 test -z "$(find /etc/qilo -maxdepth 0 -perm /022)"
fi
for name in qilo-ops.socket qilo-ops@.service qilo-app-metrics.service; do
 test ! -L "$units/$name"
 if test -e "$units/$name"; then grep -qx '# Managed by Qilo system ops' "$units/$name"; fi
done
test ! -L "$policy"
if test -e "$policy"; then
 test "$(stat -c %u "$policy")" = 0
 test -z "$(find "$policy" -maxdepth 0 -perm /022)"
fi
install -d -m755 "$dest"
touch "$dest/.qilo-ops"
if ! test -d /etc/qilo; then install -d -m755 /etc/qilo; fi
if ! test -e "$policy"; then
 if test "$site" = x3 && grep -qs '^Description=Qilo X3 local inference socket$' "$units/qilo-x3.socket"; then
  printf '%s\n' '{"metrics":"qilo-app-metrics.service","accelerator":"qilo-x3.socket"}' >"$policy"
 else
  printf '%s\n' '{"metrics":"qilo-app-metrics.service"}' >"$policy"
 fi
 chmod 644 "$policy"
fi
install -m644 system_ops.py system_metrics.py "$dest/"
cat >"$units/qilo-ops.socket" <<EOF
# Managed by Qilo system ops
[Unit]
Description=Qilo management socket
After=$worker.service
PartOf=$worker.service
[Socket]
ListenStream=/run/qilo-ops.sock
SocketMode=0600
ExecStartPost=/bin/chown --reference=/var/lib/private/$worker /run/qilo-ops.sock
Accept=yes
RemoveOnStop=yes
MaxConnections=3
[Install]
WantedBy=$worker.service
EOF
cat >"$units/qilo-ops@.service" <<EOF
# Managed by Qilo system ops
[Unit]
Description=Qilo scoped service control
[Service]
StandardInput=socket
StandardOutput=journal
ExecStart=/usr/bin/python3 -IB $dest/system_ops.py $site
NoNewPrivileges=yes
CapabilityBoundingSet=
PrivateNetwork=yes
PrivateTmp=yes
PrivateDevices=yes
ProtectSystem=strict
ProtectHome=yes
ProtectKernelTunables=yes
ProtectControlGroups=yes
RestrictAddressFamilies=AF_UNIX
RuntimeMaxSec=9
MemoryMax=64M
TasksMax=6
EOF
cat >"$units/qilo-app-metrics.service" <<EOF
# Managed by Qilo system ops
[Unit]
Description=Qilo local resource sampler
StartLimitIntervalSec=120
StartLimitBurst=5
[Service]
Type=notify
DynamicUser=yes
RuntimeDirectory=qilo-metrics
RuntimeDirectoryMode=0755
ExecStart=/usr/bin/python3 -IBS $dest/system_metrics.py
Restart=on-failure
RestartSec=3
WatchdogSec=25
WatchdogSignal=SIGKILL
LimitCORE=0
TimeoutStartSec=8
TimeoutStopSec=5
PrivateNetwork=yes
PrivateTmp=yes
PrivateDevices=yes
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
ProtectKernelTunables=yes
ProtectControlGroups=yes
RestrictAddressFamilies=AF_UNIX
MemoryMax=40M
CPUQuota=5%
Nice=18
TasksMax=3
[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable qilo-ops.socket
systemctl restart qilo-ops.socket
if ! test -f "$dest/.installed"; then
 systemctl enable --now qilo-app-metrics.service
 touch "$dest/.installed"
fi
systemctl is-active qilo-ops.socket
