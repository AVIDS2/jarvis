"""Local supervisor. OpenSSH forwards only this application's TLS port."""
import argparse
import getpass
import hashlib
import io
import ipaddress
import json
import os
import re
import secrets
import socket
import subprocess as sp
import sys
import tarfile
import threading
import time
from pathlib import Path

from agent import Client

ROOT = Path(__file__).resolve().parent
STATE = Path(os.getenv("LOCALAPPDATA", Path.home())) / "JarvisMesh"
PORT = 19443
XFILES = ["edge_load.py","hub.py", "ambient.py", "stats.py", "protocol.py", "handoff.py", "missions.py", "x3.sh", "web/index.html", "web/ui.css", "web/ui.js", "web/mark.svg"]
DIRECT_SSH = ["ssh", "-T", "-o", "StrictHostKeyChecking=yes", "-o", "ConnectTimeout=7",
              "-o", "ExitOnForwardFailure=yes", "-o", "ProxyCommand=none", "-o", "ProxyJump=none"]
SSH = DIRECT_SSH + ["-o", "ServerAliveInterval=10", "-o", "ServerAliveCountMax=3"]


def archive(files):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tar:
        for name, content in files.items():
            entry = tarfile.TarInfo(name)
            entry.mode = 0o644
            entry.size = len(content)
            tar.addfile(entry, io.BytesIO(content))
    return buf.getvalue()


def x3_env():
    env = os.environ.copy()
    if os.name == "nt" and not env.get("SSH_ASKPASS"):
        password = getpass.getpass("X3 password (empty for key login): ")
        if password:
            helper = STATE / "prompt.cmd"
            helper.write_text('@echo off\npowershell.exe -NoProfile -Command "[Console]::WriteLine($env:MESH_X3_PASS)"\n',
                              encoding="ascii")
            env.update(SSH_ASKPASS_REQUIRE="force", SSH_ASKPASS=str(helper),
                       MESH_X3_PASS=password, DISPLAY=":0")
    return env


def desktop():
    return Client(PORT, STATE / "hub.pem", (STATE / "admin.token").read_text().strip())


def direct(role="admin"):
    server = (STATE / "direct.txt").read_text().strip()
    return Client(PORT, STATE / "hub.pem", (STATE / (role+".token")).read_text().strip(), server)


def pairing(role):
    try:
        data = desktop().call("ticket", role=role)
    except OSError:
        data = direct().call("ticket",role=role)
    if (STATE/"direct.txt").exists():
        print("Direct X3:", "https://"+(STATE/"direct.txt").read_text()+":19443/")
    print("Pairing", role, "  5 min code:", data["code"], flush=True)


def start_hub(host, address, env):
    board = ipaddress.IPv4Address(host.split("@")[-1])
    if not board.is_private or board.is_unspecified or board.is_loopback or board.is_link_local:
        raise ValueError("Use the board's private LAN IPv4 address")
    files = {p: (ROOT / p).read_bytes().replace(b"\r\n", b"\n") for p in XFILES}
    payload = archive(files)
    release = hashlib.sha256(payload).hexdigest()[:16]
    cmd = f"""set -eu; umask 077
mkdir -p "$HOME/.jarvis-week1/releases/{release}"
cd "$HOME/.jarvis-week1"
tar -xf - -C releases/{release}
sh releases/{release}/x3.sh {release} {address} {board} {int(time.time())}
tar -cf - -C state hub.pem admin.token win.token vps.token brain.token"""
    data = sp.run(SSH + [host, cmd], input=payload, stdout=sp.PIPE, check=True, env=env).stdout
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        for key in ("hub.pem", "admin.token", "win.token", "vps.token", "brain.token"):
            (STATE / key).write_bytes(tar.extractfile(key).read())
    (STATE / "direct.txt").write_text(str(board),encoding="ascii")
    for attempt in range(20):
        try:
            direct().call("state")
            break
        except OSError:
            if attempt==19:
                raise
            time.sleep(.4)
    print("Direct board URL:", f"https://{board}:{PORT}/",flush=True)
    print("X3 hub release", release, "TLS fingerprint (SHA-256)", fingerprint(), flush=True)


def fingerprint():
    import ssl
    return hashlib.sha256(ssl.PEM_cert_to_DER_cert((STATE / "hub.pem").read_text())).hexdigest()


def physical_sources(host):
    target = str(ipaddress.IPv4Address(host.split("@")[-1]))
    result = sp.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-File",
                     str(ROOT / "physical-routes.ps1"), target],
                    capture_output=True, check=True, timeout=20,
                    creationflags=getattr(sp, "CREATE_NO_WINDOW", 0))
    routes = sorted(json.loads(result.stdout), key=lambda row: row["Cost"])
    sources = []
    for row in routes:
        addr = ipaddress.IPv4Address(row["Source"])
        if (addr.is_loopback or addr.is_link_local or addr.is_unspecified or addr.is_multicast
                or addr in ipaddress.IPv4Network("198.18.0.0/15")):
            continue
        if str(addr) not in sources:
            sources.append(str(addr))
    return sources


def vps_args(source):
    # Require a numeric, explicitly bound source even on retry. Never use the TUN default.
    return DIRECT_SSH + ["-4", "-b", str(ipaddress.IPv4Address(source)),
                         "-o", "BatchMode=yes", "-o", "ControlPath=none",
                         "-o", "ServerAliveInterval=5", "-o", "ServerAliveCountMax=2"]


def install_vps(host, source, log):
    files = {p: (ROOT / p).read_bytes() for p in ("agent.py", "stats.py")}
    files["hub.pem"] = (STATE / "hub.pem").read_bytes()
    # Only public certificate and code. The bearer arrives via the SSH pipe at runtime.
    cmd = """set -eu; umask 022
if [ -e /opt/jarvis-week1 ] && [ ! -f /opt/jarvis-week1/.mesh ]; then exit 21; fi
mkdir -p /opt/jarvis-week1
cd /opt/jarvis-week1
touch .mesh
tar --no-same-owner -xf -"""
    sp.run(vps_args(source) + [host, cmd], input=archive(files), check=True,
           timeout=25, stdout=log, stderr=log)


def spawn_planner():
    with open(STATE/"planner.log","ab") as log:
        return sp.Popen([sys.executable,"-B",str(ROOT/"planner.py")],stdin=sp.DEVNULL,
                        stdout=log,stderr=log)


def spawn_worker():
    log = open(STATE / "windows.log", "ab")
    try:
        return sp.Popen([sys.executable, "-B", str(ROOT / "agent.py"), "win",
                         "--state", str(STATE)], stdout=log, stderr=log, stdin=sp.DEVNULL)
    finally:
        log.close()


def spawn_vps(host, source, log):
    # A half-open SSH connection can still occupy the previous loopback listener.
    remote = 49152 + secrets.randbelow(16384)
    forward = ["-R", f"127.0.0.1:{remote}:127.0.0.1:{PORT}"]
    cmd = ("if systemctl is-active --quiet jarvis-week1-receipts.service; then "
           "systemctl stop jarvis-week1-receipts.service || exit 1; fi; "
           "exec systemd-run --unit=jarvis-week1-receipts --quiet --pipe --wait --collect "
           "-p DynamicUser=yes -p NoNewPrivileges=yes -p MemoryMax=96M "
           "-p CPUQuota=10% -p StateDirectory=jarvis-week1-receipts "
           "-p WorkingDirectory=/opt/jarvis-week1 "
           "/bin/sh -ec 'cp hub.pem /var/lib/jarvis-week1-receipts/hub.pem; "
           f"exec /usr/bin/python3 -B -u agent.py vps --port {remote} "
           "--state /var/lib/jarvis-week1-receipts --stdin-token'")
    token = (STATE / "vps.token").read_bytes().strip()
    p = sp.Popen(vps_args(source) + forward + [host, cmd], stdin=sp.PIPE,
                 stdout=log, stderr=log)
    try:
        with p.stdin:
            p.stdin.write(token + b"\n")
    except OSError:
        p.kill()
        p.wait()
        raise
    return p


def maintain_vps(host, stopped):
    # Discovery and installation must not hold up the local worker or X3 relay.
    installed = False
    failures = 0
    with open(STATE / "vps.log", "ab", buffering=0) as log:
        def note(message):
            log.write((time.strftime("%Y-%m-%d %H:%M:%S ") + message + "\n").encode())

        while not stopped.is_set():
            try:
                sources = physical_sources(host)
                if not sources:
                    raise ConnectionError("No physical route")
                source = sources[failures % len(sources)]
                if stopped.is_set():
                    break
                if not installed:
                    install_vps(host, source, log)
                    installed = True
                if stopped.is_set():
                    break
                note(f"Connecting via physical IPv4 {source}")
                start = time.monotonic()
                proc = spawn_vps(host, source, log)
                try:
                    while proc.poll() is None and not stopped.wait(2):
                        # DHCP changes can invalidate the binding before keepalives time out.
                        with socket.socket() as probe:
                            probe.bind((source, 0))
                        if time.monotonic() - start >= 20:
                            failures = 0
                    if stopped.is_set() and proc.poll() is None:
                        sp.run(vps_args(source) + [host, "systemctl stop jarvis-week1-receipts.service"],
                               timeout=10, stdout=log, stderr=log)
                    elif proc.returncode not in (None, 255):
                        installed = False
                finally:
                    if proc.poll() is None:
                        proc.kill()
                    proc.wait()
            except (OSError, ValueError, sp.SubprocessError) as exc:
                note(f"Direct link unavailable ({type(exc).__name__})")
            delay = 2 ** min(failures + 1, 4)
            failures += 1
            if not stopped.is_set():
                note(f"Retry in {delay}s")
                stopped.wait(delay)


def wait_ready(proc):
    for _ in range(25):
        if proc.poll() is not None:
            break
        try:
            desktop().call("state")
            return
        except OSError:
            time.sleep(.4)
    raise RuntimeError("Cannot reach X3 via SSH")


def run(args):
    env = x3_env()
    if args.op == "stop-hub":
        cmd = ('cd "$HOME/.jarvis-week1" && '
               'sh "releases/$(cat state/release)/x3.sh" stop')
        sp.run(SSH + [args.x3, cmd], env=env, check=True)
        return
    with socket.socket() as probe:
        if probe.connect_ex(("127.0.0.1", PORT)) == 0:
            raise SystemExit("Local port already in use. For a running hub use: python launch.py admin")
    if args.op == "start":
        start_hub(args.x3, args.wlan, env)
    forwards = ["-L", f"127.0.0.1:{PORT}:127.0.0.1:{PORT}"]
    if args.lan:
        forwards += ["-L", f"{args.wlan}:{PORT}:127.0.0.1:{PORT}"]
    def tunnel():
        return sp.Popen(SSH + forwards + ["-N", args.x3], env=env, stdin=sp.DEVNULL)

    stop = STATE / "stop"
    stop.unlink(missing_ok=True)
    procs = {"tunnel": tunnel()}
    stopped = threading.Event()
    vps = None
    try:
        wait_ready(procs["tunnel"])
        procs["worker"] = spawn_worker()
        if os.environ.get("DEEPSEEK_API_KEY"):
            procs["planner"] = spawn_planner()
        if not args.no_vps:
            vps = threading.Thread(target=maintain_vps, args=(args.vps, stopped))
            vps.start()
        if not args.quiet:
            print("Dashboard https://127.0.0.1:19443/", flush=True)
            pairing("admin")
        if args.lan:
            print(f"LAN URL: https://{args.wlan}:{PORT}/", flush=True)
        print("Ready. Ctrl+C stops this relay and local worker.", flush=True)
        while not stop.exists():
            for name, make in (("tunnel", tunnel), ("worker", spawn_worker), ("planner", spawn_planner)):
                if name in procs and procs[name].poll() is not None:
                    time.sleep(3)
                    procs[name] = make()
            time.sleep(1)
    finally:
        stopped.set()
        if vps:
            vps.join()
        for p in reversed(list(procs.values())):
            if p.poll() is None:
                p.terminate()
                p.wait(timeout=5)


def main():
    os.umask(0o077)
    STATE.mkdir(exist_ok=True, parents=True)
    p = argparse.ArgumentParser()
    p.add_argument("op", choices=("start", "resume", "admin", "phone", "stop", "stop-hub", "status"))
    p.add_argument("--x3")
    p.add_argument("--vps")
    p.add_argument("--wlan", type=ipaddress.IPv4Address)
    p.add_argument("--lan", action="store_true")
    p.add_argument("--quiet", action="store_true")
    p.add_argument("--no-vps", action="store_true")
    args = p.parse_args()
    if args.op in ("admin", "phone"):
        return pairing(args.op)
    if args.op == "stop":
        (STATE / "stop").touch()
        return
    if args.op == "status":
        print("TLS SHA-256:", fingerprint())
        try:
            info = desktop().call("state")
        except OSError:
            info = direct().call("state")
            print("X3 direct, local relay unavailable")
        for d in info["devices"]:
            print(d["id"], d["role"], "online" if d["online"] else "offline")
        return
    if not args.x3 or (args.op != "stop-hub" and
                       (not args.wlan or not (args.vps or args.no_vps))):
        p.error("provide --x3 USER@IP --wlan DIRECT_IP and --vps USER@IP or --no-vps")
    for host in (args.x3, args.vps):
        if host and not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.@-]*", host):
            p.error("invalid SSH host")
    args.wlan = str(args.wlan)
    run(args)


if __name__ == "__main__":
    main()
