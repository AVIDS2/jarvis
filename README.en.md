<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme-hero-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="assets/readme-hero.svg">
    <img src="assets/readme-hero.svg" width="100%" alt="Jarvis — A voice agent for Windows and Android">
  </picture>
</p>

<h1 align="center">Jarvis · A voice agent for Windows and Android</h1>

<p align="center">
  <strong>Start a task on your phone. Review the result on your PC.</strong><br>
  Ask Jarvis to fix a function on your way home. Come back to a Git branch and check results.
</p>

<p align="center">
  <a href="https://github.com/AVIDS2/jarvis/releases/latest"><img height="24" alt="Latest release" src="https://img.shields.io/github/v/release/AVIDS2/jarvis?style=for-the-badge&amp;logo=github&amp;color=415be7"></a>
  <a href="https://github.com/AVIDS2/jarvis/releases"><img height="24" alt="Release asset downloads" src="https://img.shields.io/github/downloads/AVIDS2/jarvis/total?style=for-the-badge&amp;color=087e89"></a>
  <a href="LICENSE"><img height="24" alt="MIT license" src="https://img.shields.io/badge/license-MIT-6354cd?style=for-the-badge"></a>
  <a href="https://github.com/AVIDS2/jarvis/stargazers"><img height="24" alt="GitHub stars" src="https://img.shields.io/github/stars/AVIDS2/jarvis?style=for-the-badge&amp;logo=github&amp;color=eeb938"></a>
</p>

<p align="center">
  <a href="https://github.com/AVIDS2/jarvis/releases/download/v0.8.0/Jarvis-0.8.0-Windows-x64.exe"><strong>Download for Windows</strong></a> ·
  <a href="https://github.com/AVIDS2/jarvis/releases/download/v0.8.0/Jarvis-0.8.0-Android.apk"><strong>Android APK</strong></a> ·
  <a href="README.md">简体中文</a>
</p>

Jarvis is an open-source, Chinese-first personal assistant. Use it on a Windows desktop, or connect an Android phone through your own server. Both clients share a compact voice interface with push-to-talk and hands-free conversation.

## What you can do

- **Talk over a reply** to change direction, or hold the voice button and release it to send. Speech recognition and synthesis run on the selected voice device by default.
- **Ask about your documents.** Find passages in imported PDFs and check page references. The desktop index supports OCR and vector search. The portable library uses keyword search.
- **Send a task home.** Authorize a Git project on your PC, then confirm a specific change from your phone. The desktop agent works on a new branch. Review the diff and checks before merging.
- **Open an Android app or prepare a draft.** Verify the target and steps on the phone. Navigation requires opt-in accessibility access and depends on the target app. You complete the send action.
- **Combine signals from different devices.** A phone notification and a new desktop file can trigger a single reminder.

## Run on Windows

1. Prepare Windows 10/11 x64, Node.js 22.19 or newer, Python 3.11 x64 and the `py` launcher. Desktop voice works without a phone, board or VPS.
2. Download the [unsigned online installer](https://github.com/AVIDS2/jarvis/releases/download/v0.8.0/Jarvis-0.8.0-Windows-x64.exe). Compare the output with [SHA256SUMS.txt](https://github.com/AVIDS2/jarvis/releases/download/v0.8.0/SHA256SUMS.txt).

   ```powershell
   Get-FileHash .\Jarvis-0.8.0-Windows-x64.exe -Algorithm SHA256
   ```

3. Run the installer. It downloads dependencies and models. Supply your DeepSeek API key when prompted or set `DEEPSEEK_API_KEY`. The installer saves manually entered keys in a local `.env` file. New version directories do not automatically inherit previous keys, sessions or memories.
4. Open the voice control or press `Ctrl + J` to type. The interface and bundled mobile speech models are designed for Chinese.

## Connect Android

The APK requires a paired gateway. First-time operators should follow the [deployment guide in Chinese](mesh/MOBILE.md) to set up the desktop gateway, relay and portable service. The reference deployment uses Windows, a Debian VPS and an RDK X3. No public server or API credits are bundled.

1. On the PC, open the device center (设备中心). Select portable mode (随身模式) and grant only the permissions you need. Voice and tools, shared memory, plugins and mem0 sync have separate controls.
2. Install the [Android APK](https://github.com/AVIDS2/jarvis/releases/download/v0.8.0/Jarvis-0.8.0-Android.apk) on Android 8+ with arm64-v8a or x86_64. Tap 连接手机 and scan your single-use QR code within five minutes. Keep the code private.
3. Send a text first. For foreground voice, allow microphone access and reserve 600 MB for the initial model download and extraction (about 172 MB over the network).

With the portable service running, you can turn off your PC and still use phone conversations, shared notes and reminders. Desktop tools require the PC to be online. A separately configured X3 can keep project records and generate weekly reports.

## Try a two-device reminder

On the PC, enable event sync for a test directory. On the phone, enable shared memory and add this portable plan before creating either event.

```text
E share=meeting&file=experiment|Prepare meeting notes
```

Add a timeline entry containing `meeting` on the phone. Within an hour, create `experiment.txt` in the desktop directory. The reminder requires both events. You can substitute `notice` for `share` after granting notification access for a specific app.

## Privacy and development

The default reasoning provider, DeepSeek, receives relevant text, context and memory extracts. Authorized tools may send document excerpts or source code. Provider fees may apply. The operator of your VPS can read the portable data stored there. Review [security guidance](SECURITY.md) before granting access to personal devices or repositories.

The [full desktop source bundle](https://github.com/AVIDS2/jarvis/releases/download/v0.8.0/Jarvis-0.8.0-Resources.zip) pairs Jarvis with [Whispera](https://github.com/AVIDS2/Whispera/tree/v0.8.0). The automatic GitHub source archive only includes this repository. [Pi](https://github.com/earendil-works/pi) owns the desktop session and tools. [Mem0](https://github.com/mem0ai/mem0) provides optional long-term memory.

[All downloads](https://github.com/AVIDS2/jarvis/releases/tag/v0.8.0) · [Desktop guide](GUIDE.md) · [Workspace](mesh/WORKSPACE.md) · [Plugins](mesh/AGENT.md) · [Contributing](CONTRIBUTING.md)

Original integrations and extensions are available under the [MIT License](LICENSE). See [third-party notices](THIRD_PARTY_NOTICES.md) for upstream licenses.
