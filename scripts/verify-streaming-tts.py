"""Offline acceptance. The synthetic LLM cannot finish until voiced PCM arrives."""
import asyncio
import base64
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import time

import numpy as np
import websockets

helpers = runpy.run_path(str(Path(__file__).with_name("voice-roundtrip.py")))
TAIL = "要不要一起去散步？"


async def exercise(port, release, prefix, *, interrupt, expect_fallback=False):
    async with websockets.connect(f"ws://127.0.0.1:{port}/ws/realtime", proxy=None) as ws:
        await ws.recv()
        await ws.send(json.dumps({"type": "text.input", "text": "语音测试"}))
        first_text = voiced = None
        text = ""
        ack = False
        fallback = False
        while True:
            msg = json.loads(await asyncio.wait_for(ws.recv(), 30))
            event = msg["type"]
            if event == "speech.fallback":
                fallback = True
            if event.endswith("error"):
                raise RuntimeError((event, msg.get("code")))
            if event == "assistant.delta":
                first_text = first_text or time.monotonic()
                text += msg["text"]
            if event == "assistant.audio.chunk":
                assert not ack, "Old audio arrived after interrupt acknowledgement"
                pcm = np.frombuffer(base64.b64decode(msg["data"]), dtype="<f4")
                if voiced is None and np.any(np.abs(pcm) > .012):
                    voiced = time.monotonic()
                    assert text == prefix and not release.is_set()
                    print("first text to voiced PCM", round(1000*(voiced-first_text)), "ms", flush=True)
                    if interrupt:
                        await ws.send(json.dumps({"type": "interrupt"}))
                    else:
                        release.set()
            if event == "interrupt.ack":
                ack = True
                release.set()
            if event == "assistant.completed":
                assert voiced and bool(msg["interrupted"]) == interrupt
                assert fallback == expect_fallback, "unexpected fallback behavior"
                assert ack if interrupt else text == prefix + TAIL
                print("PASS", "interrupt" if interrupt else "audio before remainder")
                return


async def main():
    release = asyncio.Event()

    async def model(reader, writer):
        try:
            headers = await reader.readuntil(b"\r\n\r\n")
            if b"/chat/completions " not in headers:
                writer.write(b'HTTP/1.0 200 OK\r\nContent-Type: application/json\r\n\r\n{"data":[]}')
                await writer.drain()
                return
            writer.write(b"HTTP/1.0 200 OK\r\nContent-Type: text/event-stream\r\n\r\n")
            for part in (prefix, TAIL):
                message = {"choices": [{"delta": {"content": part}}]}
                writer.write(("data: " + json.dumps(message) + "\n\n").encode())
                await writer.drain()
                if part == prefix:
                    await asyncio.wait_for(release.wait(), 32)
            writer.write(b"data: [DONE]\n\n")
            await writer.drain()
        finally:
            writer.close()

    received = []

    async def provider(ws):
        task = json.loads(await ws.recv())
        sid = task["header"]["task_id"]
        async def notify(name):
            await ws.send(json.dumps({"header":{"event":name,"task_id":sid}}))
        await notify("task-started")
        async for raw in ws:
            message = json.loads(raw)
            if message["header"]["action"] == "finish-task":
                received.append(None)
                await notify("task-finished")
                return
            received.append(message["payload"]["input"]["text"])
            await ws.send(np.full(480, 1200, dtype="<i2").tobytes())

    server = await asyncio.start_server(model, "127.0.0.1", 0)
    async with server, websockets.serve(provider, "127.0.0.1", 0) as mock:
        # Redirect only this isolated interpreter. The deployed client always
        # uses the provider's secure endpoint, with no URL override for keys.
        boot = f"""
from realtime import duplex_tts, app
class Loopback(duplex_tts.Qwen):
    def __init__(self, style):
        super().__init__(style)
        self.url = 'ws://127.0.0.1:{mock.sockets[0].getsockname()[1]}'
duplex_tts.Qwen = Loopback
app.main()
"""
        with tempfile.TemporaryDirectory() as tmp:
            port = helpers["free_port"]()
            url = f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}"
            base = f"http://127.0.0.1:{port}"
            env = dict(os.environ, JARVIS_VOICE_PROFILE="streaming", JARVIS_STREAMING_TTS="melo",
                       MINIMIND_TIMING_LOG_PATH=str(Path(tmp)/"timing.jsonl"), MINIMIND_SMART_TURN="0")
            settings = Path(tmp)/"speech.json"
            env["JARVIS_SPEECH_SETTINGS"] = str(settings)
            env.pop("DOUBAO_TTS_API_KEY", None)
            env.pop("DOUBAO_TTS_APP_ID", None)
            env.update(DASHSCOPE_API_KEY="offline-only", DASHSCOPE_WORKSPACE_ID="",
                       JARVIS_ALLOW_CLOUD_TTS="1", JARVIS_TURN_CONTROLLER="0")
            proc = subprocess.Popen(
                [sys.executable, "-B", "-c", boot, "--port", str(port),
                 "--llm-base-url", url, "--llm-model", "synthetic-stream",
                 "--asr-mode", "cloud", "--tts-mode", "cloud", "--enable-tts",
                 "--disable-memory", "--disable-wake-word"],
                cwd=helpers["voice"], env=env, stdout=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            try:
                await asyncio.to_thread(helpers["ready"], proc, base)
                cases = [("今天天气真不错", False, "melo"), ("外面的风很舒服", True, "doubao"),
                         ("你好", False, "qwen-live"), ("公园里的花开了", False, "melo")]
                if len(sys.argv)>1:
                    engine=sys.argv[1]
                    assert engine in ("moss","m5","pocket")
                    cases = [("窗外天气真不错", False, engine), ("轻轻吹来的晚风", True, engine),
                             ("河边的花都开了", False, engine)]
                for prefix, interrupt, engine in cases:
                    settings.write_text(json.dumps({"engine": engine}))
                    release.clear()
                    await exercise(port, release, prefix, interrupt=interrupt,expect_fallback=engine=="doubao")
                    if engine == "qwen-live":
                        assert received == [prefix, TAIL, None], "Expected two deltas on one live task"
                        print("PASS live task received initial text before LLM finished")
            finally:
                release.set()
                proc.terminate()
                proc.wait(10)


if __name__ == "__main__":
    asyncio.run(main())
