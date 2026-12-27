"""MicroPython application logic, also exercised on the host."""
class Controller:
    def __init__(self, boot, diff, send):
        self.boot = boot
        self.diff = diff
        self.send = send
        self.seq = 0
        self.last_ack = None
        self.last_beat = None
        self.press = None
        self.button = self.raw_button = self.motion = self.raw_motion = False
        self.b_time = self.m_time = 0

    def emit(self, kind):
        self.seq += 1
        self.send("J4 %s %d %s %d" % (self.boot,self.seq,kind,self.motion))

    def poll(self, now, held, presence, ack):
        if ack:
            self.last_ack = now
        connected = self.last_ack is not None and 0 <= self.diff(now,self.last_ack) < 10000
        if not connected:
            self.press = None
            self.last_ack = None
        if held != self.raw_button:
            self.raw_button, self.b_time = held, now
        if held != self.button and self.diff(now,self.b_time) >= 40:
            self.button = held
            if held:
                self.press = now if connected else None
            elif self.press is not None:
                self.emit("stop" if self.diff(now,self.press) >= 900 else "resume")
                self.press = None
        if presence != self.raw_motion:
            self.raw_motion, self.m_time = presence, now
        if presence != self.motion and self.diff(now,self.m_time) >= 150:
            self.motion = presence
            self.emit("sense")
        if self.last_beat is None or self.diff(now,self.last_beat) >= 3000:
            self.emit("beat")
            self.last_beat = now
        return connected or now % 1500 < 90
