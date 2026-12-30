<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/readme-hero-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="assets/readme-hero.svg">
    <img src="assets/readme-hero.svg" width="100%" alt="Qilo — A voice agent for Windows and Android">
  </picture>
</p>

<h1 align="center">栖络 Qilo · 跨设备智能助手</h1>

<p align="center">
  <strong>在电脑上开始，带着手机接着聊。</strong><br>
  用文字或语音交代任务，在同一段对话里看进度、确认操作、收取结果。
</p>

<p align="center">
  <a href="https://github.com/AVIDS2/jarvis/releases/latest"><img height="24" alt="Latest release" src="https://img.shields.io/github/v/release/AVIDS2/jarvis?style=for-the-badge&amp;logo=github&amp;color=415be7"></a>
  <a href="https://github.com/AVIDS2/jarvis/releases"><img height="24" alt="Release asset downloads" src="https://img.shields.io/github/downloads/AVIDS2/jarvis/total?style=for-the-badge&amp;color=087e89"></a>
  <a href="LICENSE"><img height="24" alt="MIT license" src="https://img.shields.io/badge/license-MIT-6354cd?style=for-the-badge"></a>
  <a href="https://github.com/AVIDS2/jarvis/stargazers"><img height="24" alt="GitHub stars" src="https://img.shields.io/github/stars/AVIDS2/jarvis?style=for-the-badge&amp;logo=github&amp;color=eeb938"></a>
</p>

<p align="center">
  <a href="https://github.com/AVIDS2/jarvis/releases/download/v0.9.2/Qilo-0.9.2-Android.apk"><strong>下载 Android APK</strong></a> ·
  <a href="https://github.com/AVIDS2/jarvis/releases/download/v0.9.2/Qilo-0.9.2-Windows-x64.exe"><strong>下载 Windows x64</strong></a> ·
  <a href="https://github.com/AVIDS2/jarvis/releases/tag/v0.9.2">全部下载与校验值</a>
</p>

栖络可以在一台 Windows 电脑上独立使用。想用手机时，打开「连接手机」，扫一次码就能在同一 Wi-Fi 下使用电脑的助手。想在电脑关机后继续对话，可以再部署自己的随身服务。

## 0.9.2 更新

Windows 桌面改用 Tauri 和系统 WebView2。基础安装包自带手机网关，文字聊天无需语音模型。修复了部分 Windows 环境读取加密密钥时启动失败、局域网文字消息等待语音服务、手机重连后仍显示断线提示的问题。

**[从安装到录制三端演示](distribution/DEMO.md)** · [服务器部署与配对](mesh/MOBILE.md)

在「设备管理 → 添加设备」可以登记支持 SSH 密钥登录的 Linux 服务器或开发板，查看可用内存和磁盘。此入口仅授权资源查询。随身模式需要另外部署随身服务。公开安装包使用声波环，不含个人角色、密钥和预设服务器。

## 快速开始

### Windows

1. 下载 [Windows 安装程序](https://github.com/AVIDS2/jarvis/releases/download/v0.9.2/Qilo-0.9.2-Windows-x64.exe)，选择安装目录。基础包已包含文字对话所需的运行环境。Windows 安装程序未做代码签名，可先与 [SHA256SUMS.txt](https://github.com/AVIDS2/jarvis/releases/download/v0.9.2/SHA256SUMS.txt) 核对。
2. 按提示填写自己的 DeepSeek API 密钥。打开灵动岛，按 **Ctrl + J** 试一句「帮我把这段会议记录整理成三条待办」。对话需要可用的模型服务，调用可能计费。
3. 在「设置 → 模型与语音」切换模型、配置兼容接口。在「设置 → 存储」单独下载本地语音、记忆与文字识别组件，或迁移会话和模型缓存。程序和密钥仍保留在安装目录。

### Android

需要 Android 8.0 或更高版本的 64 位 ARM 或 x86 设备。首次使用需要从电脑配对。安装包没有预置公共服务器、账号或模型密钥。

1. 在电脑打开「连接手机」，也可以在电脑浏览器打开[本机设备中心](http://127.0.0.1:19446/)。
2. 手机与电脑连接同一个可信 Wi-Fi。在电脑上选择局域网地址，确认授权范围，点「生成直连码」。
3. 安装 [栖络 APK](https://github.com/AVIDS2/jarvis/releases/download/v0.9.2/Qilo-0.9.2-Android.apk)，点「扫码配对」。二维码仅限本人使用。配对后先发一句「你好」，再按需开启麦克风和语音组件。

直连期间请保持电脑在线。电脑地址变化后需要重新配对。需要外网访问、共享任务或离开电脑独立使用时，按[随身服务部署说明](mesh/MOBILE.md)配置自有服务器，在电脑生成随身码，授权对话、共享记忆和所需插件后扫码。首次使用建议先试直连。

## 选一种适合你的用法

| 已接入的设备 | 可以试试 | 使用条件 |
| --- | --- | --- |
| 电脑 | 整理文本、查找资料、处理授权的本地文件 | 配置模型。语音和长期记忆按需安装 |
| 电脑与手机 | 用手机发起对话，调用电脑工具 | 同一 Wi-Fi 直连，电脑在线 |
| 加入随身服务 | 在手机上接续会话，创建提醒，查看任务回执 | 自托管服务在线。访问电脑文件仍需要电脑在线 |
| 再加入开发板 | 比较设备资源、运行板端推理、管理指定服务 | 安装[板端组件](mesh/EDGE.md)，按需授权。当前已适配 RDK X3 |

设备列表和任务目标随接入情况变化。没有开发板时，可以照常使用电脑、手机和随身服务。已登记的开发板掉线后会标为离线，避免把待处理任务交给另一台设备。

## 跑一次跨端任务

开启随身模式、共享记忆和跨端插件后，进入「设备管理 → 实时」。

- **采集**　点击「采集」，查看各端上报的可用空间和时间。手机电量与存储需要在手机插件中单独开启。
- **分析**　输入「比较当前设备的剩余空间，推荐一个保存资料的位置，说明依据」。在工作台核对数据来源、执行节点和每一步的回执。
- **执行**　试试「把刚才的结论发到电脑收件箱」。核对任务卡后确认，在电脑的文档目录下查看 `Jarvis Inbox`。离线时先看任务状态，收到完成回执后再检查文件。

服务操作需要单独授权。手机应用操作需要在手机上确认。系统工具有权接触你授权的文件和应用，请只配对自己的设备。对话、检索片段和执行任务所需的信息可能发送到所选模型。开启随身模式或记忆同步前请阅读[数据与撤销说明](mesh/MOBILE.md#日常使用)和[安全说明](SECURITY.md)。

## 升级与开发

原项目使用 Jarvis 名称。为兼容旧版，代码目录、部分数据路径和 Android 应用标识仍沿用旧名。Android 正式版可尝试直接覆盖安装，先保留原应用和配对记录。Windows 建议保留旧目录和配置，在新目录试用，退出旧进程后再启动新版。网关和随身服务请同步更新。

| v0.9.2 资源 | 内容 |
| --- | --- |
| [Resources.zip](https://github.com/AVIDS2/jarvis/releases/download/v0.9.2/Qilo-0.9.2-Resources.zip) | 核心、配套桌面源码及编译后的界面。GitHub 自动生成的源码包只包含单个仓库 |
| [Mesh.zip](https://github.com/AVIDS2/jarvis/releases/download/v0.9.2/Qilo-0.9.2-Mesh.zip) | 网关、随身服务、Android 与板端组件源码 |
| [Browser.zip](https://github.com/AVIDS2/jarvis/releases/download/v0.9.2/Qilo-0.9.2-Browser.zip) | 可选 Chromium 扩展，按域名授权或手动分享选中文字 |

[配套 Whispera](https://github.com/AVIDS2/Whispera/tree/v0.9.2) 提供桌面与语音运行环境。[Pi](https://github.com/earendil-works/pi) 负责会话和工具调用。[Mem0](https://github.com/mem0ai/mem0) 提供可选长期记忆。

[桌面开发](GUIDE.md) · [工作台](mesh/WORKSPACE.md) · [插件与智能体](mesh/AGENT.md) · [发行包构建](distribution/README.md) · [参与贡献](CONTRIBUTING.md)

栖络是独立社区项目。原创集成代码和扩展采用 [MIT 许可](LICENSE)，上游组件遵循[各自的许可证](THIRD_PARTY_NOTICES.md)。感谢 [LINUX DO](https://linux.do/) 社区的反馈。
