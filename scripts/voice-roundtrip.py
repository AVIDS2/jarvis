"""Paid synthetic voice acceptance with an isolated bridge and real-time PCM pacing."""
import asyncio
import base64
import json
import os
from pathlib import Path
import socket
import statistics
import subprocess
import sys
import tempfile
import time
import wave

import numpy as np
import requests
import websockets

root = Path(__file__).resolve().parents[1]
voice = root.parent / "whispera"
sys.path.insert(0, str(voice))
from realtime.streaming_voice import LocalSpeech

sentences = [
    "你好，请只回答测试成功。",
    "一加二等于几？只说答案。",
    "再加五等于几？只说答案。",
    "苹果的英文怎么说？",
    "天空通常是什么颜色？",
    "一周有几天？只说答案。",
    "三乘以四等于几？",
    "请用一句话形容春天。",
    "刚才我们说的是什么季节？",
]
conversation = [
    "我今天考试没考好，用一句话安慰我吧。",
    "请用一句话描述冬天的早晨。",
    "能用两句话解释天为什么是蓝色的吗？",
    "请用一句话提醒我喝水，语气温柔一点。",
    "讲一个三句话的睡前故事。",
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
    replies = []
    async with websockets.connect(f"ws://127.0.0.1:{port}/ws/realtime", proxy=None) as ws:
        print("detector", json.loads(await ws.recv()).get("turn_detector"))
        await ws.send(json.dumps({"type":"session.start", "session_id":"voice-qa","playback_feedback":True}))
        for pcm in samples:
            t0 = time.monotonic()
            end = t0 + (len(pcm) - 22000) / 16000

            async def feed():
                for i in range(0, len(pcm), 512):
                    await asyncio.sleep(max(0, t0 + (i + 512) / 16000 - time.monotonic()))
                    await ws.send(pcm[i:i+512].tobytes())

            feeder = asyncio.create_task(feed())
            heard = None
            chunks = []
            text = ""
            try:
                while True:
                    msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=35))
                    kind = msg["type"]
                    if kind=="speech.fallback":
                        raise RuntimeError("Unexpected speech fallback from " + str(msg.get("provider")))
                    if kind.endswith("error"):
                        raise RuntimeError((kind, msg.get("code")))
                    if kind == "asr.completed":
                        text = msg["text"]
                    if kind == "assistant.audio.chunk":
                        chunk = np.frombuffer(base64.b64decode(msg["data"]), dtype="<f4")
                        rate = msg["sample_rate"]
                        chunks.append(chunk)
                        if heard is not None:
                            continue
                        indexes = np.flatnonzero(np.abs(chunk) > .012)
                        if len(indexes):
                            heard = (time.monotonic() - end + indexes[0] / msg["sample_rate"]) * 1000
                            await ws.send(json.dumps({"type":"playback.state", "active":True}))
                    if kind == "assistant.completed":
                        if msg.get("interrupted") or not text or heard is None:
                            raise RuntimeError("No complete exchange: " + text)
                        times.append(round(heard))
                        replies.append((np.concatenate(chunks),rate))
                        await ws.send(json.dumps({"type":"playback.state", "active":False}))
                        print(text, "->", msg["text"][:50], times[-1], "ms", flush=True)
                        break
                await feeder
            finally:
                feeder.cancel()
                await asyncio.gather(feeder, return_exceptions=True)
    print("synthetic end to first voiced PCM, median ms", statistics.median(times), "under 1s", sum(t < 1000 for t in times))
    return replies


def main():
    tts = LocalSpeech()
    samples = [fixture(tts, text) for text in (conversation if "--conversation" in sys.argv else sentences)]
    del tts
    data = Path(tempfile.mkdtemp(prefix="accept-", dir=root / "runtime"))
    print(data.name, flush=True)
    agent, port = free_port(), free_port()
    while agent == port:
        port = free_port()
    url = f"http://127.0.0.1:{agent}"
    base = f"http://127.0.0.1:{port}"
    env = dict(os.environ, JARVIS_PORT=str(agent), JARVIS_DATA_ROOT=str(data), JARVIS_VOICE_PROFILE="streaming",
               JARVIS_STREAMING_TTS="melo", JARVIS_MEMORY_MODE="local", JARVIS_MEMORY_DISABLED="0",
               MINIMIND_BACKEND_HTTP_BASE=base, MINIMIND_TIMING_LOG_PATH=str(data/"metrics.jsonl"), PYTHONUTF8="1")
    if len(sys.argv)>1:
        engine = sys.argv[1]
        if engine not in ("moss","melo","m5","pocket"):
            raise ValueError("Expected a local engine")
        pref = data/"speech.json"
        pref.write_text(json.dumps({"engine":engine,"mode":"auto"}),encoding="utf-8")
        env["JARVIS_SPEECH_SETTINGS"]=str(pref)
    env["JARVIS_ALLOW_CLOUD_TTS"]="0"
    services = []
    try:
        for cwd, name, cmd in [
            (root,"bridge",["node","agent-bridge/bridge.mjs"]),
            (voice,"voice",[sys.executable,"-m","realtime.app","--port",str(port),"--llm-base-url",url,
                            "--llm-model","deepseek-v4-flash","--asr-mode","cloud","--tts-mode","cloud",
                            "--enable-tts","--disable-memory","--disable-wake-word"]),
        ]:
            with (data/(name+".log")).open("wb") as log:
                services.append(subprocess.Popen(cmd,cwd=cwd,env=env,stdout=log,stderr=subprocess.STDOUT,
                                                 creationflags=subprocess.CREATE_NO_WINDOW))
        ready(services[0], url)
        ready(services[1], base)
        requests.post(base+"/warmup",json={},timeout=90).raise_for_status()
        replies = asyncio.run(run(port, samples))
        for _ in range(60):
            info = requests.get(url+"/health",timeout=3).json()
            if not info["memorySave"]["pending"]:
                break
            time.sleep(1)
        print("memory",info["memoryRecall"],"dropped",info["memorySave"]["dropped"])
        timings = [json.loads(line) for line in (data/"metrics.jsonl").read_text().splitlines()]
        if len(sys.argv)>1:
            providers = [r.get("speech_provider") for r in timings if r.get("total_to_first_audio_ms")]
            allowed = {"moss","LocalSpeech"} if engine=="moss" else {"LocalSpeech" if engine=="melo" else engine}
            print("speech engines",providers)
            assert len(providers)==len(samples) and set(providers)<=allowed, providers
            print("voiced stream before text end",sum(r.get("text_complete_at_first_audio") is False for r in timings))
        print("backend first packet median ms",statistics.median(r["total_to_first_audio_ms"] for r in timings
                                                                 if r.get("total_to_first_audio_ms")))
    finally:
        for proc in reversed(services):
            proc.terminate()
            proc.wait(10)
    if len(sys.argv)>1:
        from realtime.streaming_voice import StreamingRecognizer
        check = StreamingRecognizer()
        for i,(audio,rate) in enumerate(replies):
            pcm = np.interp(np.arange(0,len(audio),rate/16000),np.arange(len(audio)),audio).astype("f")
            with wave.open(str(data/f"reply-{i+1}.wav"),"wb") as f:
                f.setparams((1,2,16000,0,"NONE","NONE"))
                f.writeframes((pcm.clip(-1,1)*32767).astype("<i2").tobytes())
            print("reply ASR",i+1,round(len(audio)/rate,2),check.turn().finish([np.pad(pcm,(4000,8000))]))


if __name__ == "__main__":
    main()
