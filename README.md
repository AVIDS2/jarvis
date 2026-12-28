<div align="center">

# Jarvis

### 把语音、记忆和行动，放进一个真正可持续的桌面 Agent

面向中文用户的开源实时语音智能体。它能听懂你正在说什么，保持连续上下文，调用 Pi 工具完成任务，并把回应以流式语音及时说出来。

[![License: MIT](https://img.shields.io/badge/license-MIT-111827.svg)](./LICENSE)
[![Platform: Windows](https://img.shields.io/badge/platform-Windows%2010%2F11-2563eb.svg)](#快速开始)
[![Release](https://img.shields.io/badge/Windows-v0.8.0-177864.svg)](https://github.com/AVIDS2/jarvis/releases/tag/v0.8.0)

[下载 Android APK](https://github.com/AVIDS2/jarvis/releases/download/v0.8.0/Jarvis-0.8.0-Android.apk) · [下载 Windows x64](https://github.com/AVIDS2/jarvis/releases/download/v0.8.0/Jarvis-0.8.0-Windows-x64.exe) · [快速开始](#快速开始) · [了解架构](#它是怎么工作的) · [参与贡献](./CONTRIBUTING.md) · [安全说明](./SECURITY.md)

</div>

> Jarvis 是一个由社区驱动的独立开源项目，不隶属于 Xiaomi、Pi、Whispera、Mem0 或任何其他上游项目。MiMo 是可选的外部模型服务，使用时请遵守对应服务条款并自行承担 API 费用。

## 先看它能做什么

在灵动岛上点「开始语音对话」，让 Jarvis 讲一个故事。它说到一半时试着说「等一下，换成一句话总结」。你也可以按 Ctrl + J 改用文字，或按 Ctrl + 逗号切换语音设置。

- **实时语音**：中英流式 ASR 或云端 ASR、流式文本、流式 TTS；讲话时可以打断正在播报的回应。
- **连续上下文**：Pi AgentSession 负责会话持久化和官方上下文压缩，不在 UI 层复制一套聊天状态。
- **任务执行**：通过 Pi 原生工具和项目扩展处理文件、桌面、屏幕、媒体与受限本地动作。
- **状态化角色**：Whispera 将聆听、思考、播报、工具执行和打断状态投影到角色表现层。
- **中文优先**：默认围绕中文语音、中文唤醒词和中英混合技术对话优化，保留原始技术名词。
- **本地优先**：Electron、桥接服务、会话数据和音频控制在本机运行；只有你配置的外部服务会访问云端。
- **可替换 UI**：默认 React 灵动岛与旧版 Electron renderer 分离，UI 迭代不需要重写语音和 Agent 核心。

## 当前状态

v0.8.0 为 Windows x64 提供联网安装程序和完整桌面源码包。新版灵动岛可快速调整音量、选择麦克风、切换打断模式和指针跟随。公开版使用原创声波环，支持窗口外指针方向与主题切换。

| 能力 | 状态 | 说明 |
| --- | --- | --- |
| Pi Agent bridge | 可用 | 单一 Pi AgentSession，持久会话，DeepSeek 或 MiMo |
| Whispera realtime | 可用 | ASR、VAD、打断、文本流、TTS、WebSocket |
| 原生 Electron UI | 兼容入口 | legacy |
| React + shadcn UI | 默认入口 | react，使用配套的 Whispera 灵动岛 |
| 长期记忆 | 可选 | 默认 Mem0 OSS + 本地中文向量库，可切换托管版 |
| 屏幕与桌面工具 | 可选 | 由扩展提供，危险动作需要明确授权和动作后验证 |
| Windows 安装包 | 联网安装 | Windows x64，需要 Node.js 和 Python 3.11 |

## 0.8.0 多端版

- **情境与计划** 支持按天、周、月和多来源条件生成提醒。本机及随身端分开管理。工作台可按需打开来源、查看时间线和撤销检索授权。
- **手机应用操作** 支持打开应用、应用内搜索、指定栏目翻页、网页及地图搜索、倒计时、日历和分享草稿。任务先到手机确认，目标应用需支持相应动作。
- **资料与网页** 增加本机中文向量检索、图片及扫描页 OCR 和[可选浏览器扩展](https://github.com/AVIDS2/jarvis/releases/download/v0.8.0/Jarvis-0.8.0-Browser.zip)。[权限、示例与限制](mesh/WORKSPACE.md)。
- **网关维护** 新版在本机设备中心支持重启。旧版用户需先退出旧版再切换目录，不能同时运行两份网关。

**打开灵动岛的跨端设备 → 工作台**，可添加资料、按原文检索、收发文件、开启每日简报，或给电脑上的项目派发编程任务。编程代理按配对授权，先确认任务，再生成独立 Git 分支。详见[工作台使用与授权](mesh/WORKSPACE.md)。

**按住说话** 在灵动岛右侧上拉箭头的快捷控制里。按住中央语音按钮录音，松开发送，滑出后松手取消。也可切回连续对话。

- Android 前台持续识别和分句朗读均在设备上运行。公开版首次使用需从 GitHub 下载中文模型，支持 arm64-v8a 和 x86_64。对话推理仍需要网络。
- 设备中心单独授权 mem0 同步。手机笔记可供桌面检索，最近 24 条合适的桌面长期记忆可供手机使用。
- 桌面使用 Pi 1.12.0 和 9 个扩展包，工具由会话控制。桌面 Pi 和手机都能创建任务、查看回执。当前源码版提供 34 个可按授权管理的插件，包含多端体检、工作区统计、收件箱、世界时钟、数据分析、专注计时等。详见 [能力与扩展](mesh/AGENT.md)。

[手机与板端部署指南](mesh/MOBILE.md) · [Android APK](https://github.com/AVIDS2/jarvis/releases/download/v0.8.0/Jarvis-0.8.0-Android.apk) · [独立多端配套源码](https://github.com/AVIDS2/jarvis/releases/download/v0.8.0/Jarvis-0.8.0-Mesh.zip)

手机和电脑共用同一套 React 灵动岛。Android 可扫码配对、实时语音、收发文字、接收通知、提交多端任务，在授权后接续电脑会话和访问共享记忆。X3 保存状态、核验结果与接续任务。VPS 默认只作中继和摘要确认。可选的随身服务单独保存密钥，负责手机推理、共享记忆和任务调度。可选 ESP32-C3 提供独立按键与活动输入。

首次使用请先完成桌面安装，再按多端指南配置自有 X3 和 VPS。第一次配对需要电脑网关。开通随身服务后，手机可独立通过 VPS 对话，调用电脑工具或板端任务时对应设备需要在线。安装 APK 不会自动开通公共服务器。旧版与新版的桌面目录分开，跨端配置仍保存在当前 Windows 用户的 JarvisMesh 目录。

### 独立板端与项目助手

X3 可通过 Wi-Fi 主动连接随身服务。配对一次后，电脑关机时可以用手机记录项目进展、查找收藏、记账和生成周报。支持每周定时交付，电脑恢复后接收文本文件。详见 [独立板端与项目助手](mesh/EDGE.md)。

## 快速开始

### Windows x64 安装

| 下载 | 用途 |
| --- | --- |
| [Jarvis-0.8.0-Windows-x64.exe](https://github.com/AVIDS2/jarvis/releases/download/v0.8.0/Jarvis-0.8.0-Windows-x64.exe) | 推荐。内嵌下方资源包，首次启动联网安装依赖和模型 |
| [Jarvis-0.8.0-Resources.zip](https://github.com/AVIDS2/jarvis/releases/download/v0.8.0/Jarvis-0.8.0-Resources.zip) | 手动安装，包含 Jarvis 和配套 Whispera 桌面源码。GitHub 自动生成的 Source code 只有集成层 |
| [SHA256SUMS.txt](https://github.com/AVIDS2/jarvis/releases/download/v0.8.0/SHA256SUMS.txt) | 程序未签名。运行前请对照下方命令输出核验相应文件 |

1. 准备 Windows 10/11 x64、Node.js 22.19 或更新版本、Python 3.11 x64 和 py 启动器。安装需要访问 npm、PyPI、GitHub 和 Hugging Face。
2. 在下载目录打开 PowerShell，执行下方校验命令。确认一致后双击 EXE，按提示输入自己的 DeepSeek API 密钥，或提前配置 DEEPSEEK_API_KEY 环境变量。基础安装提供 MeloTTS、Pipecat 断句和本地 Mem0。
3. 若要使用 MOSS Nano、M5-TTS、Pocket 中文和 RightNow Duplex，请另装 Git 和 uv，退出旧窗口后用下方第二条命令启动一次。完成后日常双击 EXE 即可。高级包需要额外下载模型、第三方源码和 CPU 版 PyTorch。

~~~powershell
Get-FileHash .\Jarvis-0.8.0-Windows-x64.exe -Algorithm SHA256
.\Jarvis-0.8.0-Windows-x64.exe --local-voice
~~~

**升级和隐私**　从系统托盘退出旧版后再启动新版。EXE 安装到 %LOCALAPPDATA%\JarvisVoice\0.8.0，保留旧版目录，不自动迁移密钥、会话或记忆。手动输入的密钥明文保存在本机 jarvis\.env，运行数据保存在 jarvis\runtime。请勿分享这两个位置。桌面智能体能调用本机工具，建议仅在可信电脑运行。

**数据流**　默认在本机转写语音并合成声音。对话文本、上下文、相关记忆与记忆提取请求会发送到 DeepSeek，并按账户费率计费。可用 JARVIS_MEMORY_DISABLED=1 关闭长期记忆。确认断句后才提交发言，继续说话会作废停顿期间的候选转写。

### 从资源包或源码安装

解压 Resources.zip 到短路径，保留 jarvis 和 whispera 同级目录。也可用下方前两条命令从两个仓库的 main 分支获取源码。已解压资源包的用户直接执行第三条命令。只需基础语音时去掉 -LocalVoice。

~~~powershell
git clone https://github.com/AVIDS2/jarvis.git jarvis
git clone https://github.com/AVIDS2/Whispera.git whispera
powershell.exe -NoProfile -File .\jarvis\distribution\Install.ps1 -LocalVoice
~~~

跨端工作台源码在 jarvis/mesh 内，可按需部署。未部署时可独立使用桌面语音。网易云、YouTube 等扩展有独立的依赖和账号要求。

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

至少配置：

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

关键边界：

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

扩展在 packages/ 下按能力拆分，默认由 Pi bridge 加载：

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


先启动本地服务，再运行与当前环境匹配的检查：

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

如果只想检查 bridge：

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

特别欢迎：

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
