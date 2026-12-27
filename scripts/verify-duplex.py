"""Use synthetic phrases only. Real cloud runs require the matching provider key."""
import argparse
import asyncio
import contextlib
import os
from pathlib import Path
import sys
import time

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent / "whispera"))
from realtime.duplex_tts import speech


async def trial(provider, n):
    text = asyncio.Queue()
    phrase = ["今天的天气真好，我们一起出门散散步吧。", "听到这个消息，我真的很开心！", "不着急，慢慢说，我在听。"][n % 3]
    start = time.monotonic()
    elapsed = lambda: round(1000*(time.monotonic()-start))
    heard = None
    async with contextlib.aclosing(speech(provider, ("natural","bright","warm")[n % 3], text)) as stream:
        if provider == "cosy":
            # Feed at least 15 text tokens but stay under the local clause cap.
            for delta in phrase + ("" if n % 3 == 0 else "我也很喜欢。"):
                await text.put(delta)
        else:
            for delta in (phrase[:4],phrase[4:10],phrase[10:]):
                await text.put(delta)
            for s in ("傍晚的时候，", "公园的路灯刚好亮起来。", "我们沿着小河走了一段路。"):
                await text.put(s)
        # Withhold the final input and EOS until non-silent PCM has arrived.
        size = 0
        samples = []
        async for part in stream:
            size += len(part)
            samples.append(part)
            if heard is None and np.any(np.abs(part) > .008):
                heard = elapsed()
                print(provider, "first voiced packet", heard, "ms before closing text", flush=True)
                await text.put("好吗？" if provider == "cosy" else "这段故事到这里就结束了。")
                await text.put(None)
        if heard is None:
            raise RuntimeError("silent stream")
        print(provider, "seconds of PCM", round(size/24000,2), "elapsed", elapsed(), "ms", flush=True)
        if (ROOT/"runtime"/"asr-stream").is_dir():
            from realtime.streaming_voice import StreamingRecognizer
            pcm = np.concatenate(samples)
            audio = np.interp(np.arange(0, size, 1.5), np.arange(size), pcm).astype("f")
            print("Local ASR check", StreamingRecognizer().turn().finish([audio]), flush=True)


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("provider", choices=("cosy","doubao","qwen-live"))
    parser.add_argument("--count",type=int,default=1)
    args = parser.parse_args()
    if (ROOT/".env").exists():
        for line in (ROOT/".env").read_text(encoding="utf-8-sig").splitlines():
            name, _, value = line.partition("=")
            if name.startswith(("DASHSCOPE_", "DOUBAO_TTS_", "QWEN_TTS_")):
                os.environ[name] = value.strip()
    try:
        for n in range(args.count):
            await asyncio.wait_for(trial(args.provider, n), 300 if args.provider=="cosy" else 30)
    except Exception as error:
        status = getattr(getattr(error, "response", None), "status_code", None)
        sys.exit(f"{args.provider} failed: {type(error).__name__} HTTP {status or '-'}")
    finally:
        if args.provider=="cosy":
            from realtime.cosy_client import worker
            await worker.stop()


if __name__ == "__main__":
    asyncio.run(main())
