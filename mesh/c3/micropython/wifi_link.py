"""Optional Wi-Fi transport, single dedicated board. Never send a token before pin verification."""
import network, socket, ssl, json, time, hashlib, binascii

class Link:
    def __init__(self):
        with open('wifi.local.json') as f:
            self.cfg=json.load(f)
        self.net=network.WLAN(network.STA_IF)
        self.net.active(True)
        self.sock=None
        self.ack=False
        self.retry=None

    def send(self,line):
        try:
            if not self.sock:
                if ' beat ' not in line:return
                now=time.ticks_ms()
                if self.retry is not None and time.ticks_diff(now,self.retry)<0:return
                self.retry=time.ticks_add(now,6000)
                cfg=self.cfg
                if not self.net.isconnected():
                    self.net.connect(cfg['ssid'],cfg['password'])
                    return
                sock=socket.socket()
                sock.settimeout(4)
                self.sock=sock
                sock.connect((cfg['server'],19447))
                self.sock=ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT).wrap_socket(sock,server_hostname='jarvis')
                cert=self.sock.getpeercert(True)
                if binascii.hexlify(hashlib.sha256(cert).digest()).decode()!=cfg['pin']:
                    raise ValueError('identity mismatch')
                self.sock.write((cfg['key']+'\n').encode())
            self.sock.write((line+'\n').encode())
            if self.sock.read(1)!=b'+':raise OSError()
            self.ack=True
        except (OSError,ValueError,AttributeError):
            if self.sock:
                try:self.sock.close()
                except OSError:pass
            self.sock=None

    def poll(self):
        ack=self.ack
        self.ack=False
        return ack
