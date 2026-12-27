"""Time-bounded read-only CDC adapter. Accept validated 20-byte triggers as liveness only."""
import argparse
import json
import os
import secrets
import select
import struct
import time
from pathlib import Path
from agent import Client

def crc(data):
    v=65535
    for byte in data:
        v^=byte
        for _ in range(8):
            v=(v>>1)^0xa001 if v&1 else v>>1
    return v

class Stream:
    def __init__(self):
        self.buf=bytearray()
        self.errors=self.frames=self.gaps=0
        self.last=None

    def feed(self,data):
        self.buf.extend(data)
        while len(self.buf)>=20:
            if self.buf[:3]!=b'\xaa\x55\x01':
                del self.buf[0]
                continue
            if crc(self.buf[:18])!=int.from_bytes(self.buf[18:20],'little'):
                self.errors+=1
                del self.buf[0]
                continue
            lane,seq=struct.unpack_from('<BI',self.buf,3)
            del self.buf[:20]
            if not 1<=lane<=8: continue
            if self.last is not None:
                delta=(seq-self.last)&0xffffffff
                if not 0<delta<0x80000000: continue
                self.gaps+=delta-1
            self.last=seq
            self.frames+=1
            yield seq

def run(port,seconds,hub):
    import fcntl,termios,tty
    fp=os.open(port,os.O_RDONLY|os.O_NONBLOCK|os.O_NOCTTY)
    try:
        fcntl.flock(fp,fcntl.LOCK_EX|fcntl.LOCK_NB)
        old=termios.tcgetattr(fp)
        try:
            tty.setraw(fp)
            reader=Stream()
            until=time.monotonic()+seconds
            last=0
            boot=secrets.token_hex(4)
            beats=0
            while time.monotonic()<until:
                if not select.select([fp],[],[],.25)[0]: continue
                chunk=os.read(fp,512)
                if not chunk: raise OSError('serial unplugged')
                for seq in reader.feed(chunk):
                    now=time.monotonic()
                    if hub and now-last>2:
                        hub.call('sensor',boot=boot,seq=reader.frames,kind='beat',motion=False)
                        last=now
                        beats+=1
            return dict(frames=reader.frames,crc_errors=reader.errors,gaps=reader.gaps,last=reader.last,beats=beats)
        finally:
            termios.tcsetattr(fp,termios.TCSANOW,old)
    finally:
        os.close(fp)

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--port',required=True)
    p.add_argument('--seconds',type=int,choices=range(1,301),default=20,metavar='1..300')
    p.add_argument('--publish',action='store_true')
    args=p.parse_args()
    hub=None
    if args.publish:
        state=Path.home()/'.jarvis-week1/state'
        hub=Client(19443,state/'hub.pem',(state/'admin.token').read_text().strip())
    result=run(args.port,args.seconds,hub)
    print(json.dumps(result))
    if not result['frames'] or result['crc_errors'] or result['gaps']: raise SystemExit(1)
