"""Transport for the bundled Pi runtime. Only fixed local code is evaluated."""
import json
from pathlib import Path
import shutil
import subprocess
import sys

BASE=Path(__file__).resolve().parent
BUNDLE=BASE/'native-pi.js'
vm=None
node=None


def available():
    if not BUNDLE.is_file():return False
    if sys.platform=='win32':return bool(binary())
    return (BASE/'_quickjs.abi3.so').is_file()


def binary():
    local=BASE.parent/'runtime/tools/node/node.exe'
    return str(local) if local.is_file() else shutil.which('node')


def step(frame):
    global vm,node
    if sys.platform=='win32':
        if not node or node.poll() is not None:
            node=subprocess.Popen([binary(),str(BASE/'pi-host.cjs')],cwd=BASE,
                stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW)
        node.stdin.write(json.dumps(frame).encode()+b'\n')
        node.stdin.flush()
        return json.loads(node.stdout.readline(65536))
    if not vm:
        import _quickjs
        engine=_quickjs.Context()
        engine.set_memory_limit(20*1024*1024)
        engine.eval(BUNDLE.read_text('utf8'))
        engine.eval("""globalThis.handle=input=>{
          globalThis.answer=null;
          qiloStep(JSON.parse(input)).then(r=>{globalThis.answer=JSON.stringify(r)})
        }""")
        vm=engine
    vm.get('handle')(json.dumps(frame))
    for _ in range(2048):
        if not vm.execute_pending_job():break
    return json.loads(vm.get('answer'))


def process(task):
    global vm
    try:
        result=step(task['frame'])
    except Exception:
        vm=None
        result={'type':'failed'}
    return dict(ticket=task['ticket'],pi=True,result=result)
