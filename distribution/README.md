# Qilo for Windows 0.9.0

For the offline text installer, run build.py from a clean pair of checkouts with renderer build dependencies installed. Then run compact.py with the same output directory, the official Node 24.11.0 x64 zip and the Electron 31.7.7 Windows x64 zip. It checks both digests and uses npm ci against the committed lockfile. Distribute Qilo-0.9.0-Windows-x64.exe and Qilo-SHA256.txt together. Initial text setup is offline. Chat still requires a model key and network access.

Choose an empty local directory before extraction. Run Qilo.exe inside it to reopen the app. Use Settings → Storage to add local speech, memory and OCR, or the phone gateway. These optional downloads need network access. Restart Windows after installation or a storage change so prior workers release their data files. Migration preserves the source and checks copied files. Credentials, program files, Python environments and Windows preferences stay in their original locations. A new compact installation does not import another installation automatically.

## Source-only launcher

The Resources zip is the complete source for both the Jarvis integration and the paired voice desktop build. The executable embeds the same zip. Neither contains a personal profile, model cache, Node installation or Python environment. Run Install.ps1 from a trusted checkout or use the launcher. The default storage directory is %LOCALAPPDATA%\JarvisVoice\0.9.0. Protect the .env and runtime directories. This app can execute tools and send conversational context to remote models.

Double-click the launcher for the base installation. Run it once with --local-voice to install optional local voices and the duplex controller with Git and uv. The equivalent PowerShell option is -LocalVoice on Install.ps1. Use --check for extraction only.

To rebuild the executable from the downloaded Resources archive, compile from its parent folder on Windows x64 with the .NET Framework compiler. Adjust the two filenames if needed.

~~~powershell
& "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /platform:x64 /target:winexe /reference:System.Windows.Forms.dll /reference:System.Security.dll /reference:System.Drawing.dll /win32icon:".\whispera\electron-app\build\icon.ico" /optimize /reference:System.IO.Compression.FileSystem.dll /out:Jarvis.exe /resource:Jarvis-0.9.0-Resources.zip,desktop.zip .\jarvis\distribution\Jarvis.cs .\jarvis\distribution\Welcome.cs
.\Jarvis.exe --check
~~~

For maintainers with clean, paired Git worktrees, run `python jarvis/distribution/build.py output/release` from the parent workspace. It uses git archive for Jarvis and an explicit file allowlist for the desktop, substitutes the original visualizer, rejects private material, compiles the bootstrapper and compares every extracted file. Never package a locally built personal desktop folder. Only the open source visualizer belongs in the public distribution.

The launcher is unsigned. Check SHA256SUMS.txt before installing. No system volume changes or background microphone activation are required for setup. The optional hosted memory test uses a disposable, randomly scoped user, calls the paid service and attempts to delete only its own test facts. The local memory live test also calls DeepSeek and stores only synthetic fixtures in an isolated test directory.

### Multi-device release

Build the public React renderer and APK using mesh/MOBILE.md. After running build.py, run `python jarvis/distribution/package-mobile.py output/release jarvis/mesh/android/build/Jarvis-0.9.0-Android.apk`. The script compares every embedded web asset to the desktop build, verifies the public scene, creates the companion archive and regenerates SHA256SUMS.txt. Keep the signing key, all local device credentials, test APKs and user profiles outside these archives.
