"""Probe the real speech controller using only local synthetic fixtures."""
import argparse
from pathlib import Path
import sys
import time
import asyncio
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent/"whispera"))
OUT = ROOT/"runtime/voice-lab/results/turn"
PHRASES = ["今天天气不错，我们去旁边的公园散散步，顺路买点水果。", "嗯。", "对。", "嗯嗯。",
           "等一下，我想换个话题。", "我有个问题。", "先暂停一下。", "我想知道明天的天气。"]


def fixtures():
    from realtime.streaming_voice import LocalSpeech
    tts = LocalSpeech()
    OUT.mkdir(exist_ok=True,parents=True)
    for i, text in enumerate(PHRASES):
        x = np.concatenate(list(tts.stream_tts(text)))
        pcm = np.interp(np.arange(0,len(x),tts.sample_rate()/16000),np.arange(len(x)),x).astype("f")
        np.save(OUT/f"{i}.npy", pcm, allow_pickle=False)


def cases():
    ref,*clips=[np.load(OUT/f"{i}.npy",allow_pickle=False) for i in range(len(PHRASES))]
    start = 16000
    for label,snd in zip(PHRASES[1:]+["echo","mixed","silence"],
                         clips+[ref[start-1024:start+16500]*.4,clips[3]+ref[start:start+len(clips[3])]*.15,
                                np.zeros(16000,"f")]):
        mic = np.r_[np.zeros(start,"f"),snd[:22000],np.zeros(7000,"f")]
        yield label, mic, np.resize(ref, len(mic))


def probe(fp32):
    from realtime.turn_worker import load, FRAME
    started = time.monotonic()
    model = load(quantize=not fp32)
    print("FP32" if fp32 else "INT8","ready",round(time.monotonic()-started,2),flush=True)
    timings = []
    for label,mic,ref in cases():
        session = model.new_session()
        steps=[]
        for i in range(0,len(mic)-FRAME+1,FRAME):
            t = time.monotonic()
            p = model.step(session,mic[i:i+FRAME],ref[i:i+FRAME])
            timings.append(1000*(time.monotonic()-t))
            assert np.isfinite(p).all()
            ms = (i+FRAME)//16-1000
            if 0 <= ms < 900:
                steps.append((ms,round(float(p[2]),2),round(float(p[3]),2)))
        print(label," ".join(f"{a}:{b}/{c}" for a,b,c in steps if b>.02 or c>.02) or "-",flush=True)
    print("ms per 80ms step, p50/p95",np.round(np.percentile(timings,[50,95]),2))


async def integrated(acoustic=False):
    from realtime.vad_session import RealtimeSession, VADConfig
    from realtime.overlap import OverlapGate
    from realtime.turn_judge import TurnJudge
    vad=RealtimeSession(str(ROOT.parent/"whispera/model/vad/silero_vad.onnx"), VADConfig())
    judge=None if acoustic else TurnJudge()
    errors=[]
    stops=backs=0
    try:
        if judge:
            await asyncio.wait_for(judge.ready.wait(),50)
        for label,mic,ref in cases():
            vad.reset()
            vad.generating=True
            gate=vad.overlap=OverlapGate()
            gate.judge=judge
            for j in range(0,len(ref),1600):
                gate.add_reference(ref[j:j+1600],16000)
            gate.playback(True)
            start=time.monotonic()
            delay=None
            for j in range(0,len(mic)-1023,1024):
                await asyncio.sleep(max(0,start+(j+1024)/16000-time.monotonic()))
                if vad.push_chunk(mic[j:j+1024])=="interrupt":
                    delay=(j+1024)//16-1000
                    break
            expect=label in PHRASES[4:]+["mixed"]
            if (delay is not None)!=expect:
                errors.append(label)
            stops+=gate.stops
            backs+=gate.backs
            print(label,delay,"ms",gate.stops,gate.backs,flush=True)
            gate.playback(False)
        if judge:
            print("controller steps",judge.count,"queue drops",judge.dropped,"accelerated",stops,"held",backs)
            assert judge.count and not judge.dropped
        assert not errors,errors
    finally:
        if judge:
            await judge.close()


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--fixtures",action="store_true")
    p.add_argument("--integrated",action="store_true")
    p.add_argument("--acoustic",action="store_true")
    p.add_argument("--fp32",action="store_true")
    args=p.parse_args()
    if args.integrated or args.acoustic:
        asyncio.run(integrated(args.acoustic))
    elif args.fixtures:
        fixtures()
    else:
        probe(args.fp32)
