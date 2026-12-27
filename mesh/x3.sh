#!/bin/sh
set -eu
umask 077
cd "$HOME/.jarvis-week1"
mkdir -p state
exec 9>state/deploy.lock
flock -n 9 || exit 11
if [ -s state/pid ]; then
  pid=$(cat state/pid)
  if [ -r "/proc/$pid/cmdline" ] && tr '\000' ' ' < "/proc/$pid/cmdline" | grep -Fq 'hub.py --state state'; then
    if [ "$(readlink "/proc/$pid/cwd")" != "$PWD" ]; then exit 12; fi
    if [ "$1" = stop ]; then
      kill -TERM "$pid"
      exit 0
    fi
    if [ "$1" != "$(cat state/release)" ]; then
      echo "Existing hub has another version; stop this hub before updating" >&2
      exit 13
    fi
    if [ "$(cat state/ip)" != "$2 $3" ]; then
      echo "LAN address changed; stop the hub before reissuing its certificate" >&2
      exit 14
    fi
    exit 0
  fi
fi
[ "$1" != stop ] || exit 0
# The shared board may have rebooted without an RTC. Never set its clock.
delta=$(( $4 - $(date +%s) ))
[ "$delta" -ge -5 ] || { echo "Board time is ahead of client" >&2; exit 16; }
days=$(( 90 + (delta + 86399) / 86400 ))
if [ ! -f state/hub.pem ] || [ "$(cat state/ip)" != "$2 $3" ] || ! openssl x509 -checkend "$((delta + 86400))" -noout -in state/hub.pem >/dev/null; then
  openssl req -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -nodes -x509 -days "$days" -sha256 -keyout state/hub.key -out state/hub.pem -subj /CN=JarvisMesh -addext "subjectAltName=DNS:localhost,IP:127.0.0.1,IP:$2,IP:$3" -addext 'basicConstraints=critical,CA:FALSE' -addext 'extendedKeyUsage=serverAuth'
  echo "$2 $3" >state/ip
fi
echo "$1" >state/release
# Isolate the hub from unrelated ROS, camera, serial and BPU processes.
ulimit -s 1024
ulimit -v 262144
nohup nice -n 17 ionice -c 3 python3 -B -u "releases/$1/hub.py" --state state --epoch "$4" --direct "$3" 9>&- </dev/null >state/hub.log 2>&1 &
pid=$!
echo "$pid" >state/pid
sleep 1
kill -0 "$pid" || { tail -5 state/hub.log >&2; exit 15; }
