"""Build Windows release assets from committed Jarvis and clean voice sources."""
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

here = Path(__file__).resolve().parent
root = here.parent
out = Path(sys.argv[1]).resolve()
out.mkdir(parents=True,exist_ok=True)
prefix = "Qilo-0.9.2"
archive = out / (prefix + "-Resources.zip")
exe = out / (prefix + "-Windows-x64.exe")
for repo in (root, root.parent / "whispera"):
    subprocess.run(["git","diff","--quiet","HEAD"],cwd=repo,check=True)
with tempfile.TemporaryDirectory() as staging:
    temp = Path(staging)
    voice = temp / "whispera"
    subprocess.run([sys.executable,str(here/"export-voice.py"),str(voice)],check=True)
    subprocess.run(["git","archive","HEAD","--format=zip","-o",str(temp/"core.zip")],cwd=root,check=True)
    with zipfile.ZipFile(temp/"core.zip") as z:
        z.extractall(temp/"jarvis")
    # Compile once on the build host, using only the public visualizer.
    ui = root.parent / "whispera/electron-app/renderer-react"
    dist = temp/"compiled"
    if (ui/"public/character-scene.js").read_bytes().replace(b"\r\n",b"\n") != (here/"scene.js").read_bytes().replace(b"\r\n",b"\n"):
        raise ValueError("Use a clean public renderer checkout")
    subprocess.run(["node","node_modules/vite/bin/vite.js","build","--outDir",str(dist)],cwd=ui,check=True)
    # Compile exclusively from the sanitized staging tree. Never embed the
    # build machine's private renderer, assets, application data or QA flags.
    desktop = voice/"electron-app/src-tauri"
    shutil.copytree(dist,desktop.parent/"renderer-react/dist")
    cache=Path(os.getenv("QILO_BUILD_CACHE",temp/"target")).resolve()
    env = dict(os.environ, CARGO_TARGET_DIR=str(cache))
    subprocess.run(["cargo","build","--locked","--release"],cwd=desktop,env=env,check=True)
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.write(cache/"release/qilo-desktop.exe","jarvis/runtime/qilo-desktop.exe")
        for file in dist.rglob("*"):
            if not file.is_file():
                continue
            rel = file.relative_to(dist).as_posix()
            if rel not in {"index.html","character-scene.js","icons.svg","favicon.svg","pcm-capture.js"} and not re.fullmatch(r"assets/[^/]+\.(?:css|js|woff2|svg|png|wasm)",rel):
                raise ValueError(rel)
            z.write(file,"whispera/electron-app/renderer-react/dist/"+rel)
        for directory in (temp/"jarvis",voice):
            for file in sorted(directory.rglob("*")):
                if not file.is_file():
                    continue
                if (desktop/"gen") in file.parents or (desktop.parent/"renderer-react/dist") in file.parents:
                    continue
                name = file.relative_to(temp).as_posix()
                data = file.read_bytes()
                if any(part.lower() in {".git","node_modules",".env","runtime","vendor","dist","__pycache__"} for part in file.parts):
                    raise ValueError(name)
                if file.suffix.lower() in {".log",".jsonl",".key",".pem",".pcm",".wav",".pdb",".db",".exe"}:
                    raise ValueError(name)
                if re.search(rb"(?:sk-[A-Za-z0-9_-]{23,}|gh[pousr]_[A-Za-z0-9]{26,}|-----BEGIN [A-Z ]*PRIVATE KEY-----|[A-Z]:[\\/]Users[\\/]Lenovo)",data,re.I):
                    raise ValueError("Private material in "+name)
                z.writestr(name,data)
    with zipfile.ZipFile(archive) as z:
        assert z.testzip() is None
        assert "whispera/llm-module/src/llm_module/llm.py" in z.namelist()
        for member in ("jarvis/mesh/android/Home.java", "whispera/electron-app/personal.cjs",
                       "jarvis/requirements-sense.txt", "jarvis/mesh/knowledge.py", "jarvis/mesh/edge_sense.py",
                       "jarvis/mesh/life.py", "jarvis/mesh/android/AppAction.java","jarvis/mesh/browser/manifest.json", "jarvis/mesh/edge_load.py", "jarvis/mesh/mobile.py",
                       "jarvis/mesh/c3/micropython/wifi_link.py", "whispera/electron-app/speech-settings.cjs", "whispera/realtime/turn_worker.py",
                       "whispera/realtime/local_voice_worker.py", "jarvis/setup-local-voice.ps1",
                       "jarvis/packages/jarvis-mesh/extensions/mesh.ts", "whispera/model/vad/silero_vad.onnx"):
            if member not in z.namelist():
                raise ValueError("Missing required source: " + member)
        assert z.read("whispera/electron-app/renderer-react/public/character-scene.js") == (here/"scene.js").read_bytes()
        print("Checked source files:",len(z.namelist()))
voiceIcon=root.parent/"whispera/electron-app/build/icon.ico"
compiler = Path(os.environ["WINDIR"])/"Microsoft.NET/Framework64/v4.0.30319/csc.exe"
subprocess.run([str(compiler),"/nologo","/platform:x64","/win32icon:"+str(voiceIcon),"/target:winexe","/reference:System.Windows.Forms.dll","/reference:System.Drawing.dll","/reference:System.Security.dll","/optimize",
                "/reference:System.IO.Compression.dll","/reference:System.IO.Compression.FileSystem.dll","/out:"+str(exe),
                "/resource:"+str(archive)+",desktop.zip",str(here/"Jarvis.cs"),str(here/"Welcome.cs"),str(here/"Material.cs")],check=True)
extracted = Path(subprocess.check_output([str(exe),"--check"],text=True).strip())
with zipfile.ZipFile(archive) as z:
    for name in z.namelist():
        if (extracted/name).read_bytes() != z.read(name):
            raise ValueError("Launcher extraction mismatch: "+name)
(out/"SHA256SUMS.txt").write_text("".join(hashlib.sha256(f.read_bytes()).hexdigest()+"  "+f.name+"\n"
                                     for f in [archive,exe]),encoding="ascii")
print("Verified EXE payload at",extracted)
