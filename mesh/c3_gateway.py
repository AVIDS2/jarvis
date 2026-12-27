"""Explicit, dedicated USB port only. Never enumerate or open other UARTs."""
import argparse
import re
import time

from launch import direct


class Stream:
    def __init__(self):
        self.boot=None
        self.seq=0
        self.retired=set()

    def ingest(self,line,send):
        m=re.fullmatch(rb"J4 ([0-9a-f]{8}) ([1-9][0-9]{0,9}) (beat|sense|stop|resume) ([01])\r?\n",line)
        if not m: return False
        boot,seq,kind,motion=(x.decode() for x in m.groups())
        seq=int(seq)
        if seq>4294967295 or boot in self.retired: return False
        if boot!=self.boot:
            if kind!="beat": return False
            if self.boot: self.retired.add(self.boot)
            self.boot,self.seq=boot,0
        if seq<=self.seq: return False
        self.seq=seq
        return send("sensor",boot=boot,seq=seq,kind=kind,motion=motion=="1").get("ok") is True


def main():
    import serial
    p=argparse.ArgumentParser()
    p.add_argument("--port",required=True)
    args=p.parse_args()
    if not re.fullmatch(r"COM[1-9][0-9]*",args.port):
        p.error("Select a dedicated local COM port")
    reader=Stream()
    while True:
        try:
            client=direct()
            with serial.Serial(args.port,115200,timeout=1,write_timeout=.5) as port:
                port.reset_input_buffer()
                reader.boot=None
                while True:
                    if reader.ingest(port.read_until(b"\n",64),client.call):
                        port.write(b"+")
        except (OSError,ValueError,serial.SerialException):
            time.sleep(2)


if __name__=="__main__":
    main()
