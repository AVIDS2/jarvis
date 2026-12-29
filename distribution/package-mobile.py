"""Stage a tested APK next to the Windows build. Never accept an unrelated renderer."""
import hashlib
from pathlib import Path
import sys
import zipfile

root = Path(__file__).resolve().parents[1]
out = Path(sys.argv[1]).resolve()
apk = Path(sys.argv[2]).resolve()
prefix = 'Jarvis-0.9.0'
resources = out / (prefix+'-Resources.zip')
exe = out / (prefix+'-Windows-x64.exe')
mesh = out / (prefix+'-Mesh.zip')
phone = out / (prefix+'-Android.apk')
dist = root.parent/'whispera/electron-app/renderer-react/dist'
with zipfile.ZipFile(apk) as z:
    if z.read('silero_vad.onnx')!=(root.parent/'whispera/model/vad/silero_vad.onnx').read_bytes():
        raise ValueError("Unexpected voice detector")
    if any(n.endswith(('.tar.bz2','.onnx','.p12','.pem','.profile')) for n in z.namelist() if n!='silero_vad.onnx'):
        raise ValueError("Unexpected private asset")
    for abi in ('arm64-v8a','x86_64'):
        for lib in ('libonnxruntime.so','libsherpa-onnx-jni.so'):
            if not z.getinfo('lib/'+abi+'/'+lib).file_size: raise ValueError("Missing speech runtime")
    if z.testzip() or 'classes.dex' not in z.namelist():
        raise ValueError("Invalid APK")
    expected = {'assets/'+p.relative_to(dist).as_posix():p for p in dist.rglob('*') if p.is_file()}
    expected['assets/native-pi.js']=root/'mesh/native-pi.js'
    if set(expected) != {n for n in z.namelist() if n.startswith('assets/')}:
        raise ValueError("Unexpected Android assets")
    for name,path in expected.items():
        source=path.read_bytes()
        if name=='assets/index.html':
            source=source.decode('utf-8-sig').replace('</head>','<script src="./native-pi.js"></script></head>').encode()
        if 'vendor/' in name or z.read(name)!=source:
            raise ValueError("Non-public asset or desktop mismatch: "+name)
    if z.read('assets/character-scene.js').replace(b'\r\n',b'\n')!=(root/'distribution/scene.js').read_bytes().replace(b'\r\n',b'\n'):
        raise ValueError("Unexpected visualizer")
with zipfile.ZipFile(resources) as src, zipfile.ZipFile(mesh,'w',zipfile.ZIP_DEFLATED) as z:
    for name in src.namelist():
        if name.startswith('jarvis/mesh/') or name in ('jarvis/distribution/migrate.py','jarvis/Deploy-Phone.ps1','jarvis/distribution/SILERO-LICENSE','jarvis/auto-mobile.ps1','jarvis/agent-bridge/model-hub.mjs','jarvis/agent-bridge/portable-tools.mjs','jarvis/setup-mobile.ps1','jarvis/start-mobile.cmd','jarvis/LICENSE','jarvis/THIRD_PARTY_NOTICES.md'):
            z.writestr(name,src.read(name))
with zipfile.ZipFile(mesh) as z:
    if z.testzip() or not all('jarvis/'+f in z.namelist() for f in (
            'distribution/SILERO-LICENSE','mesh/federation.py','mesh/initiative.py','mesh/native-pi.js','mesh/pi-host.cjs','mesh/pi_worker.py','mesh/kernel.py','mesh/fleet.py','mesh/system_ops.py','mesh/system_metrics.py','mesh/install_ops.sh','mesh/qilo-x3.socket','mesh/qilo-x3@.service','mesh/x3_accel.py','mesh/code_agent.py','mesh/library_store.py','mesh/android/Drive.java','mesh/WORKSPACE.md','mesh/terminal.py','mesh/install_edge.py','mesh/edge_worker.py','mesh/android/Home.java','mesh/android/VoiceModels.java','mesh/memory_sync.py',
            'agent-bridge/model-hub.mjs','agent-bridge/portable-tools.mjs','auto-mobile.ps1')):
        raise ValueError("Incomplete mesh source")
browser=out/(prefix+'-Browser.zip')
with zipfile.ZipFile(resources) as src,zipfile.ZipFile(browser,'w',zipfile.ZIP_DEFLATED) as z:
    for name in ("manifest.json","panel.html","worker.js","panel.js"):
        z.writestr(name,src.read("jarvis/mesh/browser/"+name))
phone.write_bytes(apk.read_bytes())
(out/'SHA256SUMS.txt').write_text(''.join(hashlib.sha256(p.read_bytes()).hexdigest()+'  '+p.name+'\n'
    for p in (exe,phone,resources,mesh,browser)),encoding='ascii')
print('Verified all APK assets against the desktop build and checked both archives.')
