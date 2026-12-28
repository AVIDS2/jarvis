"""Optional trusted-LAN listener. The dedicated C3 dials a pinned server after provisioning."""
import argparse
import hmac
import ipaddress
import socket
import ssl
import secrets
import json
import base64
from pathlib import Path
from getpass import getpass
import mobile
from launch import STATE,direct
from c3_gateway import Stream,timeline_sink

def session(sock,secret,accept):
    sock.settimeout(12)
    with sock.makefile("rb") as reader:
        if not hmac.compare_digest(reader.readline(80).strip(),secret): return
        stream=Stream()
        while True:
            row=reader.readline(96)
            if not row or not stream.ingest(row,accept): return
            sock.sendall(b'+')

def main():
    p=argparse.ArgumentParser()
    p.add_argument('address',type=ipaddress.IPv4Address)
    p.add_argument('--provision',action='store_true')
    p.add_argument('--timeline',action='store_true')
    args=p.parse_args()
    ip=args.address
    if not ip.is_private or ip.is_loopback or ip.is_unspecified:
        p.error("Choose a physical private LAN interface.")
    STATE.mkdir(exist_ok=True,parents=True)
    ctx=mobile.identity()
    secret=STATE/'wifi.token'
    if args.provision:
        ssid=input("Wi-Fi SSID: ")
        password=getpass("Wi-Fi password: ")
        if not ssid or not password: raise SystemExit("Missing network details")
        key=secrets.token_hex(32)
        data=dict(ssid=ssid,password=password,server=str(ip),pin=mobile.pin,key=key)
        (STATE/'wifi.local.json').write_text(json.dumps(data,ensure_ascii=False),encoding='utf-8')
        secret.write_text(key)
        print("Copy wifi.local.json from the local JarvisMesh profile only to your dedicated C3. Keep this file private.")
        return
    key=secret.read_bytes()
    addr=(str(ip),19447)
    with socket.create_server(addr) as server:
        print("Waiting for dedicated C3",addr,flush=True)
        while True:
            client,_=server.accept()
            with client:
                try:
                    client.settimeout(4)
                    with ctx.wrap_socket(client,server_side=True) as s:
                        send=direct().call
                        session(s,key,timeline_sink(send) if args.timeline else send)
                except (OSError,ValueError): pass
if __name__=='__main__': main()
