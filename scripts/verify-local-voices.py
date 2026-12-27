"""Run each engine in its own fresh process. All phrases and ASR are local."""
import argparse
import json
import os
from pathlib import Path
import re
import statistics
import sys
import time
import wave

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
LAB = ROOT/"runtime/voice-lab"
sys.path.insert(0, str(ROOT.parent/"whispera"))
PHRASES = [
    "今天的天气真好。",
    "听到这个消息，我真的很开心！",
    "不着急，慢慢说，我在听。",
    "下午三点半，提醒我去开会。",
    "请打开 WiFi，检查 USB 设备。",
    "我们沿着小河走了一段路，到了傍晚，公园的路灯刚好亮起来。",
    "好的。",
    "等一下，我想换个话题。",
]


def bench(args, out):
    started = time.perf_counter()
    if args.engine == "melo":
        from realtime.streaming_voice import LocalSpeech
        model = LocalSpeech()
        def synth(text, emit):
            for block in model.stream_tts(text):
                emit(block)
        rate = model.sample_rate()
    else:
        from realtime.local_engines import ENGINES
        model = ENGINES[args.engine](args.threads, **({"voice":args.voice} if args.engine=="moss" else {}))
        synth = model.synthesize
        rate = 24000
    elapsed = lambda: round(1000*(time.perf_counter()-started))
    print("load",elapsed(),flush=True)
    report = []
    for idx, item in enumerate(["你好，很高兴认识你。"]+PHRASES):
        chunks, arrivals, voiced, at = [], [], None, 0
        started = time.perf_counter()
        def emit(pcm):
            nonlocal voiced, at
            x = np.asarray(pcm,dtype=np.float32).reshape(-1)
            assert len(x) and np.isfinite(x).all()
            ms = elapsed()
            if voiced is None and (np.abs(x)>.008).any():
                voiced = ms
            arrivals.append((ms,at))
            at += len(x)
            chunks.append(x.copy())
        synth(item, emit)
        total = elapsed()
        if voiced is None:
            raise ValueError("silence")
        samples = np.concatenate(chunks)
        duration = len(samples)/rate
        # Negative playback slack means the client would have run out of PCM.
        stall = max(0,max(ms-voiced-round(1000*pos/rate) for ms,pos in arrivals))
        row = dict(text=item,first_ms=voiced,elapsed_ms=total,seconds=round(duration,3),
                   chunks=len(chunks),rtf=round(total*.001/duration,3),stall_ms=stall)
        with wave.open(str(out/f"{idx}.wav"),"wb") as f:
            f.setparams((1,2,rate,0,"NONE","NONE"))
            f.writeframes((samples.clip(-1,1)*32767).astype("<i2").tobytes())
        report.append(row)
        (out/"metrics.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
        print(args.engine, idx, voiced, total, row["rtf"], stall, flush=True)


def transcribe(out):
    from realtime.streaming_voice import StreamingRecognizer
    asr = StreamingRecognizer()
    report = json.loads((out/"metrics.json").read_text(encoding="utf-8"))
    def chars(s):
        return re.sub(r"[^a-z0-9\u3400-\u9fff]", "", s.lower().replace("3点", "三点"))
    def distance(a,b):
        row = list(range(len(b)+1))
        for i,c in enumerate(a,1):
            prev,row = row,[i]
            for j,d in enumerate(b,1):
                row.append(min(prev[j]+1,row[-1]+1,prev[j-1]+(c!=d)))
        return row[-1]
    for idx, row in enumerate(report):
        with wave.open(str(out/f"{idx}.wav"),"rb") as f:
            x = np.frombuffer(f.readframes(f.getnframes()),dtype="<i2").astype("f")/32768
            pcm = np.interp(np.arange(0,len(x),f.getframerate()/16000),np.arange(len(x)),x).astype("f")
        row["heard"] = asr.turn().finish([pcm])
        a,b = chars(row["text"]), chars(row["heard"])
        row.update(chars=len(a),errors=distance(a,b))
        print(idx,row["heard"],flush=True)
    (out/"metrics.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    rows=report[1:]
    print(out.name,{k:statistics.median(x[k] for x in rows) for k in ("first_ms","rtf","stall_ms")},
          "ASR edit distance",sum(x["errors"] for x in rows),"/",sum(x["chars"] for x in rows))


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("engine",choices=["moss","m5","pocket","melo"])
    p.add_argument("--asr",action="store_true")
    p.add_argument("--threads",type=int,default=4)
    p.add_argument("--voice",default="Lingyu")
    p.add_argument("--tag",default="")
    p.add_argument("--prefix",action="store_true",help="Regression suite for short Mandarin prefixes")
    args=p.parse_args()
    if args.prefix:
        PHRASES = ["忙了这么久，","天气这么好，","忙了这么久，","我们慢慢来，",
                   "忙了这么久，","今天天气真好","忙了这么久，","别着急，我在听。"]
        if not args.tag:
            args.tag="-prefix"
    out=LAB/"results"/(args.engine+args.tag)
    out.mkdir(parents=True,exist_ok=True)
    os.environ.update(HF_HUB_OFFLINE="1",TRANSFORMERS_OFFLINE="1",TOKENIZERS_PARALLELISM="false")
    if args.asr:
        transcribe(out)
    else:
        bench(args,out)
