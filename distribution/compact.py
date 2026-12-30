"""Create the optional offline text installer from verified archives and a clean npm ci."""
from pathlib import Path
import hashlib, os, shutil, subprocess, sys, tempfile, zipfile
here=Path(__file__).resolve().parent
root=here.parent
out=Path(sys.argv[1]).resolve()
exe=out/"Qilo-0.9.2-Windows-x64.exe"
python_hash="4109dfc4a4a76260c8b71343c2557db6405544edf23d890349b605771423d729"
mobile=Path(sys.argv[3])
python=mobile/"py311.tgz"
if hashlib.sha256(python.read_bytes()).hexdigest()!=python_hash:raise ValueError(python)
artifacts=[python]
for line in (here/"mobile-wheels.txt").read_text().splitlines():
    digest,name=line.split()
    wheel=mobile/name
    if hashlib.sha256(wheel.read_bytes()).hexdigest()!=digest:raise ValueError(name)
    artifacts.append(wheel)
compiler=Path(os.environ["WINDIR"])/"Microsoft.NET/Framework64/v4.0.30319/csc.exe"
def compile_app(dest,*options):
    subprocess.run([str(compiler),"/nologo","/platform:x64","/target:winexe","/optimize",
        "/win32icon:"+str(root.parent/"whispera/electron-app/build/icon.ico"),
        *["/reference:System."+name+".dll" for name in ["Windows.Forms","Drawing","Security","IO.Compression","IO.Compression.FileSystem"]],
        "/out:"+str(dest),*options,str(here/"Jarvis.cs"),str(here/"Welcome.cs"),str(here/"Material.cs")],check=True)
def verified(file,digest):
    if hashlib.sha256(file.read_bytes()).hexdigest()!=digest: raise ValueError(file)
    return zipfile.ZipFile(file)
with tempfile.TemporaryDirectory(dir=out) as tmp:
    work=Path(tmp)
    archive=work/"base.zip"
    shutil.copyfile(out/"Qilo-0.9.2-Resources.zip",archive)
    compile_app(work/"Qilo.exe")
    for file in ("package-lock.json","package.json"):
        shutil.copyfile(root/"agent-bridge"/file,work/file)
    subprocess.run(["npm.cmd","ci","--ignore-scripts","--no-audit","--no-fund","--prefer-offline"],cwd=work,check=True)
    with zipfile.ZipFile(archive,"a",compression=zipfile.ZIP_DEFLATED,compresslevel=2) as z:
        z.write(work/"Qilo.exe","Qilo.exe")
        z.writestr("jarvis/runtime/compact-base","1")
        for item in artifacts:
            z.write(item,"jarvis/runtime/tools/"+item.name,compress_type=zipfile.ZIP_STORED)
        with verified(Path(sys.argv[2]),"1054540bce22b54ec7e50ebc078ec5d090700a77657607a58f6a64df21f49fdd") as node:
            for name in node.namelist():
                if name.endswith(("/node.exe","/LICENSE","/README.md")) and name.count("/")==1:
                    z.writestr("jarvis/runtime/tools/"+name,node.read(name))
        for required in ("jarvis/runtime/qilo-desktop.exe","jarvis/mesh/devices.cjs",
                         "whispera/electron-app/native-host.cjs","jarvis/mesh/gateway.py",
                         "whispera/electron-app/renderer-react/src/components/companion/device-picker.tsx"):
            if required not in z.namelist(): raise ValueError("Missing release file: "+required)
        for item in (work/"node_modules").rglob("*"):
            if not item.is_file() or item.is_symlink() or item.name.endswith((".map",".d.ts",".d.mts",".d.cts")):continue
            name=item.relative_to(work).as_posix()
            if name.startswith("node_modules/.bin/") or item.name==".env":continue
            z.write(item,"jarvis/agent-bridge/"+name)
        print("Files",len(z.namelist()),"bytes",sum(f.file_size for f in z.infolist()),"max path",max(map(len,z.namelist())))
    compile_app(exe,"/resource:"+str(archive)+",desktop.zip")
(out/"Qilo-SHA256.txt").write_text(hashlib.sha256(exe.read_bytes()).hexdigest()+"  "+exe.name+"\n",encoding="ascii")
