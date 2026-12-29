"""Qilo local health sampler. One bounded snapshot, no network or subprocesses."""
import json
import os
from pathlib import Path
import shutil
import socket
import time

def notify(msg):
    target=os.environ['NOTIFY_SOCKET']
    with socket.socket(socket.AF_UNIX,socket.SOCK_DGRAM) as sock:
        sock.sendto(msg.encode(),'\0'+target[1:] if target.startswith('@') else target)

def run():
    folder=Path(os.environ['RUNTIME_DIRECTORY'])
    samples=[]
    while True:
        mem=Path('/proc/meminfo').read_text().split('MemAvailable:')[1].split()[0]
        samples.append(dict(load=round(os.getloadavg()[0],2),mem_mb=int(mem)//1024,
                            free_gb=round(shutil.disk_usage('/var/lib').free/2**30,2)))
        samples=samples[-12:]
        tmp=folder/'health.new'
        tmp.write_text(json.dumps(dict(stamp=time.monotonic(),samples=samples)))
        tmp.replace(folder/'health.json')
        notify('READY=1\nWATCHDOG=1')
        time.sleep(5)

if __name__=='__main__':run()
