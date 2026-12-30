"""Download fixed CPU models into runtime/voice-lab. No credentials required."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import subprocess
import time
import sys

LAB = Path(__file__).resolve().parents[1] / "runtime/voice-lab"
SOURCES = {
    "moss": ("OpenMOSS-Team/MOSS-TTS-Nano-100M-ONNX", "1a901c370ea95b087bb36ed0b6e227c51c9801ef"),
    "codec": ("OpenMOSS-Team/MOSS-Audio-Tokenizer-Nano-ONNX", "ceff0d0749bfb3fa2d61149794ec6feef0d1e1ae"),
    "m5": ("ASLP-lab/M5-TTS-50M-ONNX", "6a009494173b36257c1dc8611625956de08b27f3"),
    "mimi": ("kyutai/pocket-tts-without-voice-cloning", "d29db7978e464fb90cb3359ee0c69a273b9142cc"),
    "pocket": ("Lautriv/pocket-tts-zh", "6e39b8c8f5ab73d2c47ac036149817fd56fa88ad"),
    "turn": ("RightNowAI/duplex-v0", "578bf707da5541e36c93994861966920c0b52aae"),
}
CHUNK = 8 * 1024**2

def fetch_part(job):
    url, tmp, a, b, multi = job
    if tmp.is_file() and tmp.stat().st_size == b-a:
        return tmp
    for i in range(5):
        args = ["curl.exe", "-fLs", "--connect-timeout", "10", "--max-time", "85"]
        if multi:
            args += ["--range", f"{a}-{b-1}"]
        r = subprocess.run(args + [url + ("?download=true" if i%2 else ""), "-o", str(tmp)])
        if not r.returncode and tmp.stat().st_size == b-a:
            return tmp
        time.sleep(i+1)
    raise OSError(f"download failed {tmp.name}")

def valid(file, item):
    if not file.is_file() or file.stat().st_size != item["size"]:
        return False
    with file.open("rb") as f:
        if item.get("lfs"):
            return hashlib.file_digest(f, "sha256").hexdigest() == item["lfs"]["sha256"]
        return hashlib.sha1(f"blob {item['size']}\0".encode()+f.read()).hexdigest() == item["blobId"]

def get(repo, rev, item, pool, verify):
    name, size = item["rfilename"], item["size"]
    target = LAB / repo.split("/")[-1] / name
    if not target.resolve().is_relative_to(LAB.resolve()):
        raise ValueError(name)
    if valid(target,item):
        return
    if verify:
        raise ValueError(f"missing or invalid: {target}")
    target.parent.mkdir(parents=True,exist_ok=True)
    url = f"https://huggingface.co/{repo}/resolve/{rev}/{name}"
    jobs = [(url, target.with_name(target.name+f".part{a}"), a, min(size,a+CHUNK), size>CHUNK)
            for a in range(0,size,CHUNK)]
    parts = list(pool.map(fetch_part, jobs))
    merged = target.with_name(target.name+".staging")
    with merged.open("wb") as f:
        for part in parts:
            f.write(part.read_bytes())
    for part in parts:
        part.unlink()
    if not valid(merged,item):
        raise ValueError(f"invalid checksum {name}")
    merged.replace(target)
    print("Verified", name, flush=True)

def main():
    p = argparse.ArgumentParser()
    p.add_argument("groups",nargs="+",choices=list(SOURCES))
    p.add_argument("--jobs",type=int,default=6)
    p.add_argument("--verify",action="store_true")
    p.add_argument("--full-turn",action="store_true")
    p.add_argument("--large",action="store_true",help="Include the optional 24-layer Pocket checkpoint")
    args = p.parse_args()
    LAB.mkdir(exist_ok=True,parents=True)
    errors = []
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        for group in args.groups:
            repo,rev = SOURCES[group]
            skip_weights = False
            if group == "turn" and not args.full_turn:
                sys.path.insert(0, str(LAB.parents[2]/"whispera/realtime"))
                from turn_pack import verified, REVISION
                skip_weights = rev == REVISION and verified(LAB/"duplex-v0")
            meta = LAB/(repo.split("/")[-1]+".json")
            if not args.verify and (not meta.exists() or json.loads(meta.read_text(encoding="utf-8-sig")).get("sha") != rev):
                subprocess.run(["curl.exe","-fsSL","--retry","3",f"https://huggingface.co/api/models/{repo}/revision/{rev}?blobs=true","-o",str(meta)],check=True)
            data = json.loads(meta.read_text(encoding="utf-8-sig"))
            if data["sha"] != rev or data["id"].lower()!=repo.lower():
                raise ValueError("unexpected model revision")
            for item in sorted(data["siblings"],key=lambda i:i["size"]):
                name=item["rfilename"]
                if skip_weights and name in {"checkpoints/encoder.safetensors","checkpoints/controller.safetensors"}:
                    continue
                if group=="mimi" and name != "languages/english/model.safetensors":
                    continue
                if group=="turn" and not name.startswith(("controller/","checkpoints/","duplex/","serving/server.py","README","LICENSE","NOTICE","tools/bench_controller")):
                    continue
                if name.startswith(".") or (group=="pocket" and name.startswith("weights/v2_24") and not args.large):
                    continue
                try:
                    get(repo,rev,item,pool,args.verify)
                except (OSError,ValueError) as e:
                    print(str(e),flush=True)
                    errors.append(name)
    if errors:
        raise SystemExit(str(errors))

if __name__=="__main__":
    main()
