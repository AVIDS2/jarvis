"""Export only the open desktop sources. Never copy a renderer build or a user profile."""
from pathlib import Path
import subprocess
import sys
import shutil

here = Path(__file__).resolve().parent
source = here.parents[1] / "whispera"
out = Path(sys.argv[1]).resolve()
out.mkdir(parents=True, exist_ok=False)
ui = "electron-app/renderer-react/"
allowed = {
    "electron-app/native-host.cjs", "electron-app/voice-profile.cjs",
    "electron-app/scripts/migrate-ui.cjs", "electron-app/scripts/migrate-ui.html",
    *("electron-app/src-tauri/"+f for f in ("Cargo.toml","Cargo.lock","build.rs","tauri.conf.json","src/main.rs","src/host.js","src/smoke.js")),
    "electron-app/resident.cjs",
    "LICENSE", "model/vad/silero_vad.onnx", "electron-app/main.js", "electron-app/preload.js",
    "electron-app/build/icon.ico", "electron-app/package.json", "electron-app/package-lock.json", "electron-app/scripts/start_react.js",
    "electron-app/personal.cjs", "electron-app/text-stream.cjs", "electron-app/components.cjs", "electron-app/speech-settings.cjs", "electron-app/scripts/test-speech-settings.cjs",
    *(ui + f for f in ("components.json", "index.html", "package.json", "package-lock.json",
                      "tsconfig.json", "tsconfig.app.json", "tsconfig.node.json", "vite.config.ts",
                      "public/pcm-capture.js", "public/favicon.svg", ".oxlintrc.json")),
}
for name in subprocess.check_output(["git","ls-files"],cwd=source,text=True).splitlines():
    if not (name in allowed or (name.startswith(("realtime/","llm-module/src/llm_module/")) and name.endswith(".py"))
            or (name.startswith(ui+"src/") and name.endswith((".tsx",".ts",".css",".mjs")))):
        continue
    target = out/name
    target.parent.mkdir(parents=True,exist_ok=True)
    shutil.copyfile(source/name,target)
shutil.copyfile(here/"scene.js",out/ui/"public/character-scene.js")
(out/"NOTICE").write_text(
    "Based on Whispera (maomao-2001/Whispera), Apache-2.0. Modified by Jarvis contributors for "
    "streaming speech, interruption handling, memory and desktop UI.\n"
    "The visualizer is original to Jarvis. No third-party character engine or geometry included.\n"
    "Silero VAD is distributed under its own MIT license, see SILERO-LICENSE.\n",
    encoding="utf8")
shutil.copyfile(here/"SILERO-LICENSE",out/"SILERO-LICENSE")
