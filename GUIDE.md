# Jarvis · 桌面安装与开发指南

[返回首页](README.md) · [手机配对与网关](mesh/MOBILE.md) · [工作台](mesh/WORKSPACE.md) · [配置速查](#配置速查) · [常用验收](#常用验收)

## 快速开始

### Windows x64 安装

| 下载 | 用途 |
| --- | --- |
| [Jarvis-0.9.0-Windows-x64.exe](https://github.com/AVIDS2/jarvis/releases/download/v0.9.0/Jarvis-0.9.0-Windows-x64.exe) | 推荐。内嵌下方资源包，首次启动联网安装依赖和模型 |
| [Jarvis-0.9.0-Resources.zip](https://github.com/AVIDS2/jarvis/releases/download/v0.9.0/Jarvis-0.9.0-Resources.zip) | 手动安装，包含 Jarvis 和配套 Whispera 桌面源码。GitHub 自动生成的 Source code 只有集成层 |
| [SHA256SUMS.txt](https://github.com/AVIDS2/jarvis/releases/download/v0.9.0/SHA256SUMS.txt) | 程序未签名。运行前请对照下方命令输出核验相应文件 |

1. 准备 Windows 10/11 x64 和至少 6 GB 可用空间。安装器会下载独立的 Node.js 和 Python。需访问 nodejs.org、npm、PyPI、GitHub 和 Hugging Face。
2. 在下载目录打开 PowerShell，执行下方校验命令。确认一致后双击 EXE，按提示输入自己的 DeepSeek API 密钥，或提前配置 DEEPSEEK_API_KEY 环境变量。基础安装提供 MeloTTS、Pipecat 断句和本地 Mem0。
3. 若要使用 MOSS Nano、M5-TTS、Pocket 中文和 RightNow Duplex，请另装 Git 和 uv，退出旧窗口后用下方第二条命令启动一次。完成后日常双击 EXE 即可。高级包需要额外下载模型、第三方源码和 CPU 版 PyTorch。

~~~powershell
Get-FileHash .\Jarvis-0.9.0-Windows-x64.exe -Algorithm SHA256
.\Jarvis-0.9.0-Windows-x64.exe --local-voice
~~~

**升级和隐私**　从系统托盘退出旧版，备份原目录再启动新版。安装到 %LOCALAPPDATA%\JarvisVoice\0.9.0。旧版目录保留，支持复制并核对旧安装中的模型设置、会话、mem0 和密钥等指定数据。发生冲突请保留两份目录并检查安装日志。新输入的密钥由 Windows 保护，已存在的 .env 仍可能含明文。不要分享 .env 和 runtime。网关与配对请在升级后单独核实。

**数据流**　默认在本机转写语音并合成声音。对话文本、上下文、相关记忆与记忆提取请求会发送到 DeepSeek，并按账户费率计费。可用 JARVIS_MEMORY_DISABLED=1 关闭长期记忆。确认断句后才提交发言，继续说话会作废停顿期间的候选转写。

### 从资源包或源码安装

解压 Resources.zip 到短路径，保留 jarvis 和 whispera 同级目录。也可用下方前两条命令从两个仓库的 main 分支获取源码。已解压资源包的用户直接执行第三条命令。只需基础语音时去掉 -LocalVoice。

~~~powershell
git clone https://github.com/AVIDS2/jarvis.git jarvis
git clone https://github.com/AVIDS2/Whispera.git whispera
powershell.exe -NoProfile -File .\jarvis\distribution\Install.ps1 -LocalVoice
~~~

跨端工作台源码在 jarvis/mesh 内，可按需部署。未部署时可独立使用桌面语音。网易云、YouTube 等扩展有独立的依赖和账号要求。

### 自定义模型和语音接口（开发分支）

在 **设置 → 模型与语音** 选择要更换的服务。三个入口可以单独使用。先填写服务商给出的基础地址（例如 `https://api.example.com/v1`）、模型 ID 和密钥。不要在地址里放密钥。

| 入口 | 服务要求 | 测试内容 |
| --- | --- | --- |
| 对话模型 → 提供商 → 自定义 | 流式 `/chat/completions`，执行任务还需要工具调用 | 简短文本回复，不验证工具能力 |
| 语音识别 | `/audio/transcriptions` 接收 16 kHz 单声道 WAV，返回带 text 字段的 JSON | 一秒静音 |
| 语音合成 | `/audio/speech`，填写音色 ID，返回单声道 PCM16，读取响应标注的采样率（默认 24 kHz） | 合成“你好” |

“测试连接”只检查本次请求。“验证并启用”会再次请求服务，成功后保存。两次请求都可能计费。更换地址需要重新输入密钥。语音页可恢复内置引擎。桌面版从托盘退出后再启动，使用流式语音配置。识别接口在断句后上传录音，合成接口接收朗读文字。与默认设置相比，端到端时延可能增加。

桌面密钥由 Windows 保护。桌面支持 HTTPS 和本机回环 HTTP。手机随身对话需配对并启用语音权限，使用同一开发分支的 VPS 服务。自定义对话密钥按设备保存在 VPS，服务要求公网 HTTPS 域名及默认端口。手机的语音密钥由 Android Keystore 保护，手机直接访问 HTTPS 语音接口，仍需安装本地语音包。选择电脑语音时沿用电脑的语音设置。

### 双向语音与打断

已有流式语音环境的电脑，在 jarvis 目录执行以下命令。需要 Windows、Git、uv 和 Python 3.11。首次安装需要下载模型，后续语音处理不依赖语音服务商。保留 runtime 下已有的 ASR 和 MeloTTS。

~~~powershell
.\setup-local-voice.ps1
.\setup-local-voice.ps1 -VerifyOnly
.\run.ps1
~~~

安装脚本在 runtime/voice-lab 中创建隔离环境，按固定提交下载源码和模型，并核对模型文件。首次安装且没有已保存的选择时，写入 MOSS Nano 和智能判断。已有偏好不会被覆盖。在灵动岛“设置 → 模型与语音 → 声音与打断”切换，下一轮生效。完整退出后重启桌面应用，才能加载新版语音服务与界面。

| 本地引擎 | 适用场景 |
|---|---|
| MOSS Nano | 推荐。流式接收文本并分批解码语音。极短数字、单词等整轮交给本地 Melo，音色有差别 |
| M5-TTS | 可对比音色。Windows 版本缺少完整的上游数字读法处理，本机 CPU 合成速度慢于播放 |
| Pocket 中文 | 6 层蒸馏版。先生成一段声学表示再分块解码，仅建议用于中文测试 |
| MeloTTS | 基础安装的本地语音，也是启动失败时的备用引擎。已出声的内容不自动重播 |
| CosyVoice 3 | 旧实验选项。需另行执行 .\setup-cosy.ps1 -Cpu，本机冷启动较慢 |

- 智能判断用 Pipecat 检测停顿。播放时将麦克风和播放参考交给本地 RightNow Duplex 话轮控制器，结合语音活动、信号强弱、回声和持续时间区分附和与插话。控制器加载失败、超时或结果过旧时，仍可使用声学判断。全双工灵敏度更高，适合戴耳机。轮流说话仍支持手动打断。
- 流式配置默认关闭云端语音，即使旧密钥仍在 .env 里。保留 DeepSeek 处理文本推理和记忆提取，发给模型的内容可能包含上下文与相关记忆。三套新本地合成器使用固定音色，暂不支持情绪指令。
- 离线回归用 runtime/pipecat-env/Scripts/python.exe -B 运行 scripts/verify-streaming-tts.py moss、scripts/verify-overlap.py、scripts/verify-turn-controller.py --fixtures 和 scripts/verify-turn-controller.py --integrated。scripts/voice-roundtrip.py moss 以及追加 --conversation 的版本会把合成问题的转写发给真实 DeepSeek 并产生费用。测试数据保存在独立的 runtime/accept-* 目录。

### 旧版可选项

在 jarvis/.env 中选择以下可选项，重启桥接与桌面程序后生效。

- 显式设置 JARVIS_ALLOW_CLOUD_TTS=1 后才允许启用旧版豆包、千问等网络语音。另设 JARVIS_STREAMING_TTS=qwen 使用 OpenRouter 远程合成，需 OPENROUTER_API_KEY。将待朗读文本传给语音服务。默认本地 melo 为单音色。
- JARVIS_MEMORY_DISABLED=1 停用长期记忆。JARVIS_MEMORY_MODE=hosted 与 MEM0_API_KEY 启用 Mem0 托管版，会把查询和对话发送给 Mem0。两套记忆分开存储，不自动迁移。托管版需要有效的账户写入权限。
- JARVIS_ASR_REFINE=0 可关闭 SenseVoice 复核以降低内存占用。安装时使用 -SkipRefine 可跳过该模型。
- MINIMIND_SMART_TURN=0 使用静音阈值断句。默认使用浏览器回声消除。MINIMIND_ECHO_CANCELLATION_ENABLED=1 可额外启用 Windows 默认音频端点回环参考，按需测试。
- JARVIS_VOICE_PROFILE=mimo 使用独立的小米云配置，需要小米账户额度。该模式会上传语音。

在已安装资源包的 jarvis 目录执行 .\setup-streaming.ps1 可以重新校验并配置运行环境。脚本的 -CloudSpeech 或 -SkipMemory 选项在新安装时跳过相应本机模型。已有的本机标记不会被删除。

#### 小米全云端配置

~~~powershell
if (!(Test-Path .\.env)) { Copy-Item .\.env.example .\.env }
notepad .\.env
~~~

至少需要以下配置。

~~~dotenv
JARVIS_VOICE_PROFILE=mimo
XIAOMI_API_KEY=替换为你自己的密钥
JARVIS_MODEL=mimo-v2.6-flash
JARVIS_ASSISTANT_NAME=Jarvis
JARVIS_PORT=3030
~~~

XIAOMI_API_KEY 只写入本机 .env。 .env 已被 Git 忽略，绝不要把真实密钥提交到仓库、截图或 Issue。MiMo 官方文档：[OpenAI Chat Completions 兼容接口](https://mimo.mi.com/docs/en-US/api/chat/openai-api)。

### 启动

本地开发不需要 Docker，也不需要 Docker Compose。启动脚本会读取 .env，拉起 Pi bridge 和 Whispera Electron 运行链路。

~~~powershell
Remove-Item Env:ELECTRON_RUN_AS_NODE -ErrorAction SilentlyContinue
.\run.ps1
~~~

开发仓库的其他入口需要另外安装对应前端，发行资源包仅提供 React 灵动岛。

~~~powershell
# 旧版 Electron 语音界面
.\run.ps1 -Ui legacy

# 默认 React 灵动岛
.\run.ps1 -Ui react

# pi-web 实验入口；不是默认语音宿主
.\run.ps1 -Ui web
~~~

不要同时启动两个麦克风客户端。Electron 使用单实例锁，重复启动只会唤起已有窗口。

## 它是怎么工作的

~~~text
麦克风 / 文字输入
        │
        ▼
Whispera realtime backend
  VAD · ASR · interruption · TTS · WebSocket
        │
        ▼
Jarvis Pi bridge :3030
  one AgentSession · persistent context · Pi tools · extensions
        │
        ▼
DeepSeek or MiMo API / optional Mem0 / local desktop capabilities
        │
        ▼
streamed text + audio + visual state
~~~

各组件的职责如下。

- Whispera 负责麦克风、PCM、VAD、ASR、TTS、播放和实时 WebSocket。
- Jarvis bridge 是 Jarvis 对话唯一的 Pi AgentSession 所有者。
- Pi 负责工具调用、上下文持久化和官方 compaction。
- Electron renderer 只消费实时事件，不创建第二个 Agent loop。
- React UI 通过现有 preload 和 WebSocket 接入，不把 AI SDK useChat 作为第二条传输链路。

因此，替换 UI 不应该改变语音延迟、打断语义、Agent 会话或工具状态。发现 UI 问题时，请先确认问题发生在 renderer、preload、Whispera 还是 bridge，而不是直接在 UI 层增加等待队列。

## 实时体验与可靠性

- 用户的新发言沿用 Whispera 的实时打断路径，播放会在权威的语音状态变化上停止。
- 一次回合对应一个请求生命周期；content_filter、超时、传输和 TTS 错误都会进入明确终态。
- Provider 内容过滤不会被绕过，也不会被静默重试。
- Pi 的 compaction 由 Pi 官方会话管理负责，Jarvis 不按固定字数私自截断上下文。
- 本地环境记忆只在 Agent 明确调用工具时记录；不会持续监听屏幕或麦克风。

## 可选能力

Pi bridge 默认从 packages/ 加载扩展。

- jarvis-voice-control：云端 TTS 音色和待机/唤醒控制。
- jarvis-character-control：角色表达状态和一次性动作。
- jarvis-screen-control：基于 Windows-MCP 的屏幕观察与明确授权操作。
- jarvis-desktop-tools：剪贴板、URL、应用启动、文件定位和本地提醒。
- jarvis-environment-memory：显式记录、查询和遗忘本地环境事实。
- jarvis-subagents：可追踪的独立后台任务能力。它不是主会话的默认执行路径。
- jarvis-netease-music：通过官方 CLI 控制本机网易云播放器，登录态只保存在本机。
- jarvis-youtube-media：公开 YouTube 搜索、播放、元数据和字幕能力。

涉及屏幕、文件、应用、账号或播放控制的能力，请先阅读对应 package 的 README 和授权规则。

## 常用验收

以下三项会产生 DeepSeek API 费用。使用独立测试会话和合成内容，默认关闭测试之外的个人数据读取。测试前先在当前进程设置 DEEPSEEK_API_KEY。运行目录为 jarvis。

~~~powershell
node agent-bridge/local-memory-live.mjs
node scripts/memory-roundtrip.mjs
.\runtime\pipecat-env\Scripts\python.exe scripts\voice-roundtrip.py
~~~

第一项验证 Mem0 落盘、重启和用户隔离。第二项验证两个不同的 Pi 会话。第三项以真实时间输入合成语音，记录后端首包和有声采样到达时间。它不打开麦克风，也不能代表实际扬声器发声时刻。


先启动本地服务，再运行与当前环境匹配的检查。

~~~powershell
# bridge、扩展、会话和 supervisor 基础验收
node .\scripts\full-foundation-smoke.mjs

# 实时 WebSocket、文本流、MiMo TTS、打断和后续回合
node .\scripts\realtime-smoke.mjs

# Pi visual_state 合同
node --test .\agent-bridge\visual-state.test.mjs

# supervisor 只读/干运行检查
.\scripts\jarvis-supervisor.ps1 -Mode once -DryRun -Json
~~~

单独检查 bridge 可以用下面的命令。

~~~powershell
.\start-bridge.ps1
~~~

## 配置速查

| 变量 | 默认值 | 用途 |
| --- | --- | --- |
| DEEPSEEK_API_KEY | 空 | 默认流式配置的文本推理与记忆提取 |
| JARVIS_STREAMING_MODEL | deepseek-flash | 流式配置的推理模型 |
| JARVIS_ALLOW_CLOUD_TTS | 0 | 允许手动配置云端语音合成 |
| XIAOMI_API_KEY | 空 | MiMo 云模式密钥 |
| MEM0_API_KEY | 空 | Pi bridge 的可选云端长期记忆 |
| JARVIS_MODEL | mimo-v2.6-flash | Pi 使用的模型 ID |
| JARVIS_ASSISTANT_NAME | 未命名角色 | 运行时显示名称 |
| JARVIS_PORT | 3030 | Pi bridge 端口 |
| MINIMIND_LLM_TIMEOUT_SECONDS | 75 | 实时 LLM 请求上限 |
| MINIMIND_MEMORY_ENABLED | 0 | 本地 realtime embedding，默认关闭 |
| MIMO_TTS_VOICE | 茉莉 | MiMo TTS 音色 |

完整模板见 [.env.example](./.env.example)。

## 已知限制

- 桌面支持 Windows 10/11，手机提供 Android APK。iOS 可使用局域网网页，未提供原生 iOS 客户端。
- ASR、TTS 与向量模型需另行下载。资源包包含 Silero VAD 和对应许可证，不包含 Python 环境或本机账号数据。
- React 灵动岛是默认入口，旧版界面通过 -Ui legacy 启动。
- 长期记忆由 Pi 桥接统一管理，语音后端不会重复写入。
- 使用 MiMo、Mem0、Windows-MCP、网易云或 YouTube 等外部服务时，相关账号、网络、服务条款和费用由使用者负责。
- 安装程序需要联网。端到端响应时间取决于 CPU、模型预热、网络和音频设备，无法保证每轮低于一秒。
- 本地支持路径是直接运行 Node.js、Python 和 Electron；仓库内旧的 Docker 文件不代表当前推荐的本地开发方式。

## 贡献方式

欢迎中文社区提交 Issue、改进文档、补充 Windows 设备兼容性记录和贡献扩展。开始前请阅读 [CONTRIBUTING.md](./CONTRIBUTING.md)。

以下贡献尤其有用。

- 不改变实时协议的 UI/可访问性改进。
- 有实测数据的 ASR、TTS、VAD 和打断性能报告。
- 清晰的 provider 错误复现与日志脱敏样例。
- 新的 Pi 扩展，以及明确的权限边界和失败行为。

## 致谢与许可证

Jarvis 的原创集成代码和项目扩展采用 [MIT License](./LICENSE)。本仓库依赖或配套使用的上游项目不因此改变许可证，具体归属见 [THIRD_PARTY_NOTICES.md](./THIRD_PARTY_NOTICES.md)。

- [earendil-works/pi](https://github.com/earendil-works/pi)：MIT，Agent toolkit 与 Pi runtime。
- [AVIDS2/Whispera](https://github.com/AVIDS2/Whispera)：Apache-2.0，实时语音运行时。
- [mem0ai/mem0](https://github.com/mem0ai/mem0)：Apache-2.0，可选长期记忆能力。
- [linux.do](https://linux.do/)：中文开源社区交流与反馈来源。

## 发布与验收

完整的公开版语音和桌面端源码放在每版 Resources 资源包中。构建方式见 [distribution](./distribution/README.md)。默认测量从 VAD 估计的说话结束到服务端发出第一段真实语音，未计入蓝牙设备和实际扬声器延迟。
