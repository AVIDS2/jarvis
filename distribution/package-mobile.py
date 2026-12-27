"""Stage a tested APK next to the Windows build. Never accept an unrelated renderer."""
import hashlib
from pathlib import Path
import sys
import zipfile

root = Path(__file__).resolve().parents[1]
out = Path(sys.argv[1]).resolve()
apk = Path(sys.argv[2]).resolve()
prefix = 'Jarvis-0.4.0'
resources = out / (prefix+'-Resources.zip')
exe = out / (prefix+'-Windows-x64.exe')
mesh = out / (prefix+'-Mesh.zip')
phone = out / (prefix+'-Android.apk')
dist = root.parent/'whispera/electron-app/renderer-react/dist'
with zipfile.ZipFile(apk) as z:
    if z.testzip() or 'classes.dex' not in z.namelist():
        raise ValueError("Invalid APK")
    expected = {'assets/'+p.relative_to(dist).as_posix():p for p in dist.rglob('*') if p.is_file()}
    if set(expected) != {n for n in z.namelist() if n.startswith('assets/')}:
        raise ValueError("Unexpected Android assets")
    for name,path in expected.items():
        if 'vendor/' in name or z.read(name)!=path.read_bytes():
            raise ValueError("Non-public asset or desktop mismatch: "+name)
    if z.read('assets/character-scene.js').replace(b'\r\n',b'\n')!=(root/'distribution/scene.js').read_bytes().replace(b'\r\n',b'\n'):
        raise ValueError("Unexpected visualizer")
with zipfile.ZipFile(resources) as src, zipfile.ZipFile(mesh,'w',zipfile.ZIP_DEFLATED) as z:
    for name in src.namelist():
        if name.startswith('jarvis/mesh/') or name in ('jarvis/setup-mobile.ps1','jarvis/start-mobile.cmd','jarvis/LICENSE','jarvis/THIRD_PARTY_NOTICES.md'):
            z.writestr(name,src.read(name))
with zipfile.ZipFile(mesh) as z:
    if z.testzip() or 'jarvis/mesh/android/Home.java' not in z.namelist():
        raise ValueError("Incomplete mesh source")
phone.write_bytes(apk.read_bytes())
(out/'SHA256SUMS.txt').write_text(''.join(hashlib.sha256(p.read_bytes()).hexdigest()+'  '+p.name+'\n'
    for p in (exe,phone,resources,mesh)),encoding='ascii')
print('Verified all APK assets against the desktop build and checked both archives.')
