# Third-Party Notices

Jarvis is an integration project. The MIT license in LICENSE applies to
original Jarvis code and project extensions in this repository; it does not
relicense upstream projects, npm packages, model weights, or external
services.

| Component | Role | License / terms | Source |
| --- | --- | --- | --- |
| Jarvis original code | Bridge, launcher, project extensions | MIT | This repository |
| Pi | AgentSession, Pi AI, coding-agent runtime | MIT | https://github.com/earendil-works/pi |
| Whispera | Realtime microphone, VAD, ASR, TTS and Electron runtime | Apache-2.0 | https://github.com/AVIDS2/Whispera |
| Pipecat / Smart Turn v3.2 | Local end-of-turn detection | BSD-2-Clause | https://github.com/pipecat-ai/pipecat |
| sherpa-onnx | Streaming ASR runtime | Apache-2.0, separate model terms apply | https://github.com/k2-fsa/sherpa-onnx |
| DeepSeek / OpenRouter | Optional external chat and synthesis services | Provider terms and billing | https://api-docs.deepseek.com/ / https://openrouter.ai/ |
| mem0 / mem0ai | Optional long-term memory integration | Apache-2.0 and package terms | https://github.com/mem0ai/mem0 |
| Kiranism dashboard starter | React/shadcn preview source used by the paired renderer | MIT | https://github.com/Kiranism/next-shadcn-dashboard-starter |
| shadcn/ui and Base UI packages | UI primitives used by the paired renderer | Follow each package and copied source notice | https://ui.shadcn.com/ |
| MiMo API | Optional external model, ASR and TTS service | Xiaomi/MiMo service terms | https://mimo.mi.com/docs/en-US/api/chat/openai-api |
| Windows-MCP | Optional screen capability provider | Follow its upstream license and terms | https://github.com/520mianMian/windows-mcp |
| @music163/ncm-cli | Optional local NetEase Cloud Music control | Follow the package and NetEase service terms | https://developer.music.163.com/st/developer/document?docId=2327e302009c437eb02af48f63d6e514 |

## Dependency licenses

The agent-bridge/package-lock.json records package metadata for the npm
dependency tree. When redistributing a packaged application, preserve the
required notices from all bundled dependencies and consult their current
license files. Do not assume that the repository-level MIT notice changes the
license of a dependency.

## Models and service accounts

Model weights, voice assets, API keys, account credentials, and runtime data
are not part of the source release. Each model or service has its own usage
and redistribution terms. Do not commit downloaded weights, .env files,
browser cookies, music credentials, or local Pi session data.

## Windows desktop resources

The separate Resources archive contains the modified Apache-2.0 Whispera desktop and voice sources with the Apache license and NOTICE. Silero VAD includes its MIT license. The visualizer in distribution/scene.js is original Jarvis code. The personal study character engine is excluded.

The installer downloads [MeloTTS](https://github.com/myshell-ai/MeloTTS) (MIT), [SenseVoice](https://github.com/FunAudioLLM/SenseVoice) under its own model terms and the bilingual ASR model via [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx), [BGE small zh](https://huggingface.co/BAAI/bge-small-zh-v1.5) (MIT), FastEmbed, Qdrant, Electron and other dependencies. Each retains its own license. These model archives, personal data and dependency trees are not embedded in the launcher.

### Android voice runtime

The 64-bit Android build uses [Sherpa ONNX](https://github.com/k2-fsa/sherpa-onnx) 1.12.23, [Kotlin](https://github.com/JetBrains/kotlin) 2.1.21 and the bzip2 reader from [Apache Ant](https://ant.apache.org/) 1.10.15 under Apache-2.0. See [license](mesh/android/ZXING-LICENSE.txt). ONNX Runtime is distributed under the [MIT license](mesh/android/ORT-LICENSE.txt). The public APK fetches Chinese Zipformer and AISHELL-3 VITS models directly from [upstream](https://github.com/k2-fsa/sherpa-onnx/releases) on request. Review model and dataset terms for your application.

## Provider icons

Embedded SVGs from @lobehub/icons-static-svg 1.107.0 (https://github.com/lobehub/lobe-icons). Provider trademarks belong to their respective owners.

MIT License

Copyright (c) 2023 LobeHub

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
