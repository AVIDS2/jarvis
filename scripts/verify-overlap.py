"""Deterministic PCM replay through the actual Silero network and overlap gate."""
from pathlib import Path
from unittest.mock import patch
import sys
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[2]/"whispera"))
from realtime.streaming_voice import LocalSpeech
from realtime.vad_session import RealtimeSession, VADConfig
from realtime.overlap import OverlapGate


def main():
    tts = LocalSpeech()
    vad = RealtimeSession(str(Path(__file__).resolve().parents[2]/"whispera/model/vad/silero_vad.onnx"), VADConfig())

    def voice(text):
        x = np.concatenate(list(tts.stream_tts(text)))
        return np.interp(np.arange(0, len(x), tts.sample_rate()/16000), np.arange(len(x)), x).astype("f")

    rng = np.random.default_rng(123)
    ref = voice("今天的天气很好，我们可以去公园里走一走。")
    user = voice("等一下，我想换个话题。")
    tests = {"click": np.r_[np.zeros(512),.8,np.zeros(3072)], "noise": rng.normal(0,.02,16000),
             "echo": np.r_[np.zeros(1088),ref*.4], "brief": user[:2304],
             "speech": user, "mixture": user+ref[:len(user)]*.15,
             "new_topic": voice("我今天想去看电影。"), "pause": voice("先暂停一下。")}
    for mode in ("auto","full","half"):
        for label, snd in tests.items():
            clock = 100.
            with patch("realtime.overlap.perf_counter", lambda:clock), patch("realtime.vad_session.perf_counter",lambda:clock):
                vad.reset()
                vad.generating = True
                gate = vad.overlap = OverlapGate(mode)
                for i in range(0,len(ref),1600):
                    gate.add_reference(ref[i:i+1600], 16000)
                gate.playback(True)
                audio = np.concatenate([snd,np.zeros(16000)]).astype("f")
                for i in range(0,len(audio)-1023,1024):
                    clock = 100 + (i+1024)/16000
                    if vad.push_chunk(audio[i:i+1024])=="interrupt":
                        break
                print(mode, label, (i+1024)//16 if vad.interrupt else "-")
                if mode=="auto":
                    assert vad.interrupt == (label in ("speech","mixture","new_topic","pause")), label
                if mode=="half":
                    assert not vad.interrupt, label


if __name__ == "__main__":
    main()
