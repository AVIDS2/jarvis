"""Shared protocol errors, events and a process-local timebase for offline boards."""
import time

_epoch = None


def calibrate(epoch):
    global _epoch
    _epoch = epoch - time.monotonic()


def clock():
    return time.time() if _epoch is None else _epoch + time.monotonic()


class Problem(Exception):
    def __init__(self, code, message):
        self.code, self.message = code, message


def require(ok, message="请求参数无效", code=400):
    if not ok:
        raise Problem(code, message)


def event(db, task, actor, action):
    db.execute("INSERT INTO events(task,time,device,action) VALUES (?,?,?,?)",
               (task, clock(), actor, action))
