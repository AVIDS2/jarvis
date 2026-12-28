<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme-hero-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="assets/readme-hero.svg">
    <img src="assets/readme-hero.svg" width="100%" alt="Jarvis — A voice agent for Windows and Android">
  </picture>
</p>

<h1 align="center">Jarvis · 跨设备语音助手</h1>

<p align="center">
  <strong>手机上交代，电脑上执行，结果回到你手里。</strong><br>
  在路上给电脑派一个编程任务。回到工位，打开新分支，查看改动和检查结果。
</p>

<p align="center">
  <a href="https://github.com/AVIDS2/jarvis/releases/latest"><img height="24" alt="Latest release" src="https://img.shields.io/github/v/release/AVIDS2/jarvis?style=for-the-badge&amp;logo=github&amp;color=415be7"></a>
  <a href="https://github.com/AVIDS2/jarvis/releases"><img height="24" alt="Release asset downloads" src="https://img.shields.io/github/downloads/AVIDS2/jarvis/total?style=for-the-badge&amp;color=087e89"></a>
  <a href="LICENSE"><img height="24" alt="MIT license" src="https://img.shields.io/badge/license-MIT-6354cd?style=for-the-badge"></a>
  <a href="https://github.com/AVIDS2/jarvis/stargazers"><img height="24" alt="GitHub stars" src="https://img.shields.io/github/stars/AVIDS2/jarvis?style=for-the-badge&amp;logo=github&amp;color=eeb938"></a>
</p>

<p align="center">
  <a href="https://github.com/AVIDS2/jarvis/releases/download/v0.8.0/Jarvis-0.8.0-Windows-x64.exe"><strong>下载 Windows x64</strong></a> ·
  <a href="https://github.com/AVIDS2/jarvis/releases/download/v0.8.0/Jarvis-0.8.0-Android.apk"><strong>下载 Android APK</strong></a> ·
  <a href="README.en.md">English</a>
</p>
<p align="center">
  <a href="#快速开始">快速开始</a> · <a href="#试一次跨端提醒">跨端示例</a> · <a href="mesh/WORKSPACE.md">工作台</a> · <a href="mesh/MOBILE.md">配对与部署</a> · <a href="GUIDE.md">开发指南</a> · <a href="https://github.com/AVIDS2/jarvis/releases/tag/v0.8.0">更新日志</a>
</p>

Jarvis 是一款中文优先、可自托管的开源语音助手。Windows 和 Android 共用灵动岛界面。你可以只用电脑和它说话，也可以把手机通知、电脑文件和定时计划放到一起，让它在合适的时候提醒你。

## 试着交给 Jarvis

| 你想做什么 | Jarvis 如何完成 | 需要什么 |
| --- | --- | --- |
| “等一下，改成一句话。” | 播报中可以打断，也可以按住说话，松开发送 | Windows 或已配对的 Android |
| “采样间隔是多少？告诉我文件名和页码。” | 从导入的资料里检索原文，方便回看出处 | 本机知识库，或随身文件库中的文本 PDF |
| “把这段想法发到电脑。” | 确认后将文本存入电脑的 `Documents/Jarvis Inbox` | 跨端插件、电脑网关 |
| “打开地图找城市博物馆。” | 手机显示目标和步骤，确认后交给地图应用 | 已配对的 Android、支持该操作的应用 |
| “修复计价函数，单价 15、数量 3 应返回 45。” | 在独立 Git 分支修改、检查并返回提交，合并由你决定 | 已授权的电脑项目、编程代理 |
| “每周整理一份项目周报。” | 汇总板端记录，电脑上线后接收文本文件 | 已部署独立服务的 RDK X3 |

## 快速开始

### 只用 Windows

1. 准备 Windows 10/11 x64、Node.js 22.19+、Python 3.11 x64 和 Python 启动器 `py`。桌面语音可独立运行，无需手机、开发板或 VPS。
2. 下载 [Windows 安装程序](https://github.com/AVIDS2/jarvis/releases/download/v0.8.0/Jarvis-0.8.0-Windows-x64.exe)。程序未签名，请用 PowerShell 核对 [SHA256SUMS.txt](https://github.com/AVIDS2/jarvis/releases/download/v0.8.0/SHA256SUMS.txt) 后运行。

   ```powershell
   Get-FileHash .\Jarvis-0.8.0-Windows-x64.exe -Algorithm SHA256
   ```

3. 首次启动联网安装依赖和语音模型。按提示填入自己的 DeepSeek API 密钥，或提前设置 `DEEPSEEK_API_KEY`。升级前先看[数据保存与迁移说明](GUIDE.md#windows-x64-安装)。
4. 点灵动岛开始语音对话。想手动控制录音时，点右侧上拉箭头，选择「按住说话」。按住中央按钮录音，松开发送，滑出后松手取消。也可以按 `Ctrl + J` 输入文字。

### 加入 Android

> **APK 需要配对。** 已有随身服务的用户直接扫码。首次自托管请先按[多端部署指南](mesh/MOBILE.md#首次部署)配置电脑网关、中继和随身服务。安装包不附带公共服务器或推理额度。

1. 在电脑的「跨端设备 → 设备中心」勾选「随身模式」和需要的权限，再生成一次性二维码。语音与工具、共享记忆、跨端插件、mem0 同步分别授权。
2. 在 Android 8+ 的 64 位 ARM 或 x86 设备安装 [APK](https://github.com/AVIDS2/jarvis/releases/download/v0.8.0/Jarvis-0.8.0-Android.apk)，点「连接手机」，五分钟内扫码。请勿转发二维码。
3. 先发一条文字消息，再开启麦克风。首次语音需下载约 172 MB 模型，建议预留 600 MB 空间。切到后台会停止录音和朗读。

**电脑关机后**，已配对的手机仍能通过自有 VPS 对话、查随身记忆、接收提醒。电脑文件和编程任务需要电脑上线。X3 可以独立生成周报，ESP32-C3 仅用于可选的硬件输入。

更新后找不到重启按钮？请查看[重启本机网关](mesh/MOBILE.md#重启本机网关)。退出灵动岛不会重启网关。

## 试一次跨端提醒

想在组会通知和实验记录都到齐时收到提醒？先用手动线索测试，全程无需读取私人通知。

1. 在电脑工作台选择一个测试目录，开启新增记录同步。在已授权共享记忆的手机上添加并启用这条随身计划。

   ```text
   E share=组会&file=实验|整理组会材料
   ```

2. 在手机时间线添加“组会”线索。此时只满足一个条件。
3. 一小时内在电脑测试目录新建 `实验记录.txt`。两个条件同时满足后，手机收到“整理组会材料”提醒。

需要接收真实通知时，只授权目标应用，把 `share` 改成 `notice`。更多示例见[情境与计划](mesh/WORKSPACE.md#情境与计划)。

## 数据去哪了

| 位置 | 处理内容 |
| --- | --- |
| 电脑和手机 | 默认由当前语音设备转写和合成。切换到电脑语音时，手机录音会传给电脑。本机资料库支持 OCR 和向量检索。 |
| 自有 VPS | 随身服务保存配对数据、随身记忆和上传的文件。服务器管理员可以读取这些数据。随身文件库支持关键词检索。 |
| 模型服务商 | 默认使用 DeepSeek 推理。对话、相关记忆、授权检索片段或任务所需源码可能发送给模型并产生费用。 |
| 目标应用 | 打开、搜索、跳转前需在手机确认。部分导航需另开无障碍权限。打开分享页后，仍由你选择接收人并发送。 |

桌面长期记忆可关闭。开启双向 mem0 同步会把部分电脑记忆交给 VPS 和所选模型。请先阅读[授权与撤销](mesh/MOBILE.md#日常使用)和[安全说明](SECURITY.md)。设备丢失时，请在电脑设备中心撤销授权。

## 下载与开发

| v0.8.0 资源 | 用途 |
| --- | --- |
| [Resources.zip](https://github.com/AVIDS2/jarvis/releases/download/v0.8.0/Jarvis-0.8.0-Resources.zip) | 完整桌面源码，含 Jarvis 和配套 Whispera。GitHub 自动生成的 Source code 只含本仓库。 |
| [Mesh.zip](https://github.com/AVIDS2/jarvis/releases/download/v0.8.0/Jarvis-0.8.0-Mesh.zip) | 多端配套源码，含网关、随身服务和板端组件 |
| [Browser.zip](https://github.com/AVIDS2/jarvis/releases/download/v0.8.0/Jarvis-0.8.0-Browser.zip) | 可选 Chromium 扩展，按域名授权或手动分享选中文字 |

[Whispera](https://github.com/AVIDS2/Whispera/tree/v0.8.0) 处理实时音频和灵动岛。[Pi](https://github.com/earendil-works/pi) 管理桌面会话和工具。[Mem0](https://github.com/mem0ai/mem0) 提供可选长期记忆。跨端任务通过设备授权分发，结果回到任务页。

[桌面开发与语音验收](GUIDE.md) · [插件与智能体](mesh/AGENT.md) · [独立板端](mesh/EDGE.md) · [构建发行包](distribution/README.md) · [参与贡献](CONTRIBUTING.md)

Jarvis 是独立社区项目。原创集成代码和扩展采用 [MIT 许可](LICENSE)，上游组件遵循[各自的许可证](THIRD_PARTY_NOTICES.md)。感谢 [LINUX DO](https://linux.do/) 社区的反馈。
