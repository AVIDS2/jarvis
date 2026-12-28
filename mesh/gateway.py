"""Single per-user supervisor. Never terminate or take over an unrelated listener."""
import contextlib
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from launch import STATE

ENTRY = Path(__file__).with_name('mobile.py').resolve()


@contextlib.contextmanager
def exclusive(directory):
    directory.mkdir(exist_ok=True, parents=True)
    with (directory/'gateway.lock').open('a+b') as handle:
        handle.seek(0)
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            yield False
        else:
            yield True


def occupied():
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(('127.0.0.1', 19446)) == 0


def status(directory, phase, count):
    try:
        temp = directory/'gateway.tmp'
        temp.write_text(json.dumps(dict(state=phase, failures=count, time=int(time.time()))))
        temp.replace(directory/'gateway.json')
    except OSError:
        pass


def watch(directory=STATE, spawn=subprocess.Popen, sleep=time.sleep, ready=occupied):
    with exclusive(directory) as owner:
        if not owner or ready():
            return
        failures = 0
        signal = directory/'mobile.stop'
        while not signal.exists():
            if ready():
                status(directory, 'in-use', failures)
                return
            start = time.monotonic()
            status(directory, 'starting', failures)
            try:
                proc = spawn([sys.executable, '-B', str(ENTRY), '--supervised'],
                             cwd=ENTRY.parent, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
                code = proc.wait()
            except OSError:
                code = 1
            # A clean exit is intentional. Code 75 is an authenticated maintenance request.
            if code == 0 or signal.exists():
                break
            if code == 75:
                sleep(1)
                failures = 0
                continue
            failures = 1 if time.monotonic() - start > 60 else failures + 1
            status(directory, 'retrying', failures)
            for _ in range(min(30, 2 ** min(5, failures - 1))):
                sleep(1)
                if signal.exists():
                    break
        signal.unlink(missing_ok=True)
        status(directory, 'stopped', failures)


if __name__ == '__main__':
    watch()
