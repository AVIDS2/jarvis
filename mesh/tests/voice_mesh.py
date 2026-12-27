"""Paid synthetic voice acceptance with an isolated bridge and real-time PCM pacing."""
import asyncio
import base64
import json
import os
from pathlib import Path
import socket
import statistics
import shutil
import subprocess
import sys
import tempfile
import time

import numpy as np
import requests
import websockets

root = Path(__file__).resolve().parents[2]
voice = root.parent / "whispera"
sys.path.insert(0, str(voice))
from realtime.streaming_voice import LocalSpeech

sentences = [
    "帮我查一下跨端设备网络，现在有几台设备在线？",
    "帮我检查一下开发板上演示页面的版本，只检查不要修改。",
    "请对全部十个示例文件进行跨端批量统计。",
]


def fixture(tts, text):
    audio = np.concatenate(list(tts.stream_tts(text)))
    pcm = np.interp(np.arange(0, len(audio), tts.sample_rate() / 16000), np.arange(len(audio)), audio)
    last = np.flatnonzero(np.abs(pcm) > .012)[-1]
    return np.pad((pcm[:last+1].clip(-1, .9999) * 32768).astype("<i2"), (3200, 22000))


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def ready(process, url):
    deadline = time.monotonic() + 150
    while process.poll() is None and time.monotonic() < deadline:
        try:
            if requests.get(url + "/health", timeout=.5).ok:
                return
        except requests.RequestException:
            pass
        time.sleep(.3)
    raise RuntimeError("Service unavailable: " + url)


async def run(port, samples):
    times = []
    finished=[]
    called = []
    async with websockets.connect(f"ws://127.0.0.1:{port}/ws/realtime", proxy=None) as ws:
        print("detector", json.loads(await ws.recv()).get("turn_detector"))
        await ws.send(json.dumps({"type":"session.start", "session_id":"voice-qa"}))
        for pcm in samples:
            t0 = time.monotonic()
            end = t0 + (len(pcm) - 22000) / 16000

            async def feed():
                for i in range(0, len(pcm), 512):
                    await asyncio.sleep(max(0, t0 + (i + 512) / 16000 - time.monotonic()))
                    await ws.send(pcm[i:i+512].tobytes())

            feeder = asyncio.create_task(feed())
            heard = None
            text = ""
            states=[]
            try:
                while True:
                    msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=35))
                    kind = msg["type"]
                    if kind=="visual.state" and msg.get("source")=="mesh_agent":
                        states.append(msg["state"])
                    if kind.endswith("error"):
                        raise RuntimeError((kind, msg.get("code")))
                    if kind == "asr.completed":
                        text = msg["text"]
                    if kind == "assistant.audio.chunk" and heard is None:
                        chunk = np.frombuffer(base64.b64decode(msg["data"]), dtype="<f4")
                        indexes = np.flatnonzero(np.abs(chunk) > .012)
                        if len(indexes):
                            heard = (time.monotonic() - end + indexes[0] / msg["sample_rate"]) * 1000
                    if kind == "assistant.completed":
                        if msg.get("interrupted") or not text or heard is None:
                            raise RuntimeError("No complete exchange: " + text)
                        times.append(round(heard))
                        finished.append(round((time.monotonic()-end)*1000))
                        print(text, "->", msg["text"][:130], times[-1], "ms", states, "turn complete ms",round((time.monotonic()-end)*1000),flush=True)
                        called.append("radar" in states and "receiving" in states)
                        break
                await feeder
            finally:
                feeder.cancel()
                await asyncio.gather(feeder, return_exceptions=True)
    assert all(called),called
    print("complete ms",finished,"median",statistics.median(finished))
    print("synthetic end to first voiced PCM, median ms", statistics.median(times), "under 1s", sum(t < 1000 for t in times))


def main():
    tts = LocalSpeech()
    samples = [fixture(tts, text) for text in sentences]
    del tts
    data = Path(tempfile.mkdtemp(prefix="accept-", dir=root / "runtime"))
    print(data.name, flush=True)
    agent, port = free_port(), free_port()
    while agent == port:
        port = free_port()
    url = f"http://127.0.0.1:{agent}"
    base = f"http://127.0.0.1:{port}"
    env = dict(os.environ, JARVIS_QA_ENDPOINTS="1", JARVIS_PORT=str(agent), JARVIS_DATA_ROOT=str(data), JARVIS_VOICE_PROFILE="streaming",
               JARVIS_STREAMING_TTS="melo", JARVIS_MEMORY_MODE="local", JARVIS_MEMORY_DISABLED="1",
               MINIMIND_BACKEND_HTTP_BASE=base, MINIMIND_TIMING_LOG_PATH=str(data/"metrics.jsonl"), PYTHONUTF8="1")
    services = []
    try:
        for cwd, name, cmd in [
            (root/"agent-bridge","bridge",["node","bridge.mjs"]),
            (voice,"voice",[sys.executable,"-m","realtime.app","--port",str(port),"--llm-base-url",url,
                            "--llm-model","deepseek-v4-flash","--asr-mode","cloud","--tts-mode","cloud",
                            "--enable-tts","--disable-memory","--disable-wake-word"]),
        ]:
            with (data/(name+".log")).open("wb") as log:
                services.append(subprocess.Popen(cmd,cwd=cwd,env=env,stdout=log,stderr=subprocess.STDOUT,
                                                 creationflags=subprocess.CREATE_NO_WINDOW))
        ready(services[0], url)
        ready(services[1], base)
        requests.post(base+"/warmup",json={},timeout=35).raise_for_status()
        prep=time.monotonic()
        tools=requests.get(url+"/v1/sessions/voice-qa/tools",timeout=40)
        tools.raise_for_status()
        assert "mesh_agent" in tools.text
        print("Isolated Pi session warmup seconds",round(time.monotonic()-prep,2),flush=True)
        asyncio.run(run(port, samples * int(os.getenv("JARVIS_QA_REPEAT","1"))))
        if os.getenv("JARVIS_QA_METRICS"):
            shutil.copyfile(data/"metrics.jsonl",os.environ["JARVIS_QA_METRICS"])
    finally:
        for proc in reversed(services):
            proc.terminate()
            proc.wait(10)


if __name__ == "__main__":
    main()
