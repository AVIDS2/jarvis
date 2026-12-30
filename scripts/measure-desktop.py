"""Isolated Windows test. Requires Tauri --features smoke, a compiled UI and psutil.
The loopback speech server returns synthetic PCM and a fixture transcript.
No microphone, real provider credentials or personal conversations are used.
"""
import json, os, shutil, subprocess, sys, threading, time, urllib.request
from pathlib import Path
import psutil

HOME = Path(__file__).resolve().parents[1]
APP = HOME.parent / "whispera/electron-app"
QA = HOME.parent / "output/qa-low-memory"
QA.mkdir(exist_ok=True,parents=True)
sys.path.insert(0,str(APP.parent))
from realtime.test_custom_speech import Handler, ThreadingHTTPServer

MiB=1048576
def system():
    m=psutil.virtual_memory()
    return round((m.total-m.available)/MiB)
def sample(roots):
    seen={}
    for proc in roots:
        parent=psutil.Process(proc.pid)
        for p in [parent,*parent.children(recursive=True)]:
            try:
                if p.create_time()<parent.create_time(): continue
                m=p.memory_full_info()
                seen[p.pid]=(p.name(),m.uss,m.private)
            except psutil.NoSuchProcess:
                continue
    return dict(uss=round(sum(m[1] for m in seen.values())/MiB),
                private=round(sum(m[2] for m in seen.values())/MiB),system=system(),
                tree=[(n,round(a/MiB)) for n,a,_ in seen.values()])

def run():
    if any(p.info['name']=='qilo-desktop.exe' for p in psutil.process_iter(['name'])):
        raise RuntimeError('Close the desktop first')
    profile=QA/'wv2'
    profile.mkdir(exist_ok=True)
    node=shutil.which('node')
    env={**os.environ, "DEEPSEEK_API_KEY":"local-fixture-only",
         "JARVIS_DATA_ROOT":str(QA/("measure-"+str(os.getpid()))),
         "JARVIS_MEMORY_PREWARM":"1","JARVIS_MOBILE_SYNC":"0",
         "JARVIS_MESH_DISABLED":"1","JARVIS_VOICE_PROFILE":"streaming",
         "JARVIS_RENDERER":"react","JARVIS_STREAMING_TTS":"melo","JARVIS_PORT":"39337",
         "MINIMIND_JARVIS_BRIDGE_URL":"http://127.0.0.1:39337",
         "MINIMIND_JARVIS_BRIDGE_MODEL":"deepseek-flash",
         "MINIMIND_BACKEND_HTTP_BASE":"http://127.0.0.1:39338",
         "MINIMIND_BACKEND_WS_URL":"ws://127.0.0.1:39338/ws/realtime",
         "MINIMIND_ASR_MODE":"cloud","MINIMIND_TTS_MODE":"cloud","MINIMIND_MEMORY_ENABLED":"0",
         "MINIMIND_PYTHON":sys.executable,"QILO_TEST_PROFILE":str(profile),"QILO_NODE":node}
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    def health(port):
        with opener.open("http://127.0.0.1:%d/health"%port,timeout=3) as res:
            return json.load(res)
    def launch(args,cwd):
        return subprocess.Popen(args,cwd=cwd,env=env,creationflags=subprocess.CREATE_NO_WINDOW)
    import socket
    for port in [39337,39338]:
        with socket.socket() as check: check.bind(("127.0.0.1",port))
    api=ThreadingHTTPServer(("127.0.0.1",39336),Handler)
    api.calls=[]
    threading.Thread(target=api.serve_forever,daemon=True).start()
    rows=[]
    print("System before",system(),flush=True)
    bridge=launch([node,"bridge.mjs"],HOME/'agent-bridge')
    try:
        for _ in range(30):
            try:
                if health(39337)['ok']: break
            except OSError: time.sleep(.4)
        else: raise RuntimeError("No isolated bridge")
        for mode in (sys.argv[1:] or ["cloud","balanced","local"]):
            if mode not in ("cloud","balanced","local"):raise ValueError(mode)
            (profile/"voice-profile.json").write_text(json.dumps(dict(profile=mode)))
            status=profile/"smoke.json"
            status.write_text("[{}]")
            exe=APP/"src-tauri/target/release/qilo-desktop.exe"
            if b"smoke.json" not in exe.read_bytes():raise RuntimeError("Build the smoke feature first")
            desk=launch([exe],APP)
            start=time.monotonic()
            while desk.poll() is None:
                if time.monotonic()-start>100:
                    desk.terminate()
                    desk.wait(timeout=10)
                    raise TimeoutError(mode)
                time.sleep(.55)
                try:
                    phase=json.loads(status.read_text(encoding="utf-8"))[0].get("stage")
                    if phase not in ("idle","hold","continuous","parked"): continue
                    row=sample((desk,bridge))
                    if phase in ("hold","continuous"):
                        h=health(39338)
                        if not h["connections"]:continue
                        row.update({k:h[k] for k in ("profile","turn_ready","local_asr_loaded","local_tts_loaded")})
                        assert row["profile"]==mode
                    row.update(phase=phase,mode=mode,seconds=round(time.monotonic()-start,1))
                    rows.append(row)
                    (QA/"desktop-memory.json").write_text(json.dumps(rows,indent=2))
                except (json.JSONDecodeError,psutil.NoSuchProcess,OSError):
                    continue
            result=json.loads(status.read_text(encoding="utf-8"))[0]
            print(json.dumps(result),flush=True)
            (QA/(mode+"-smoke.json")).write_text(json.dumps(result,indent=2))
            for phase in ["idle","hold","continuous"]:
                samples=[r for r in rows if r["mode"]==mode and r["phase"]==phase]
                if samples:print(mode,phase,"last",samples[-1]["uss"],"peak",max(r["uss"] for r in samples),flush=True)
                assert samples, (mode,phase)
            assert result.get("continuous") and result.get("hold") and result.get("scene") and not result.get("error"), result
            assert result.get("choices")==3 and result.get("island") and result.get("ready") and result.get("switchOK")
            if mode!="local": assert result.get("asr") and result.get("tts")
            if mode=="cloud": assert result.get("reopened")
            assert samples[-1]["turn_ready"] == (mode!="cloud")
            if mode!="local": assert not any(r["local_asr_loaded"] or r["local_tts_loaded"] for r in samples)
            time.sleep(1)
    finally:
        api.shutdown()
        api.server_close()
        if bridge.poll() is None: bridge.terminate()
        bridge.wait(timeout=10)

if __name__=="__main__":run()
