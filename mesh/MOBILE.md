# Jarvis 0.4.0 多端部署

## 组件

- Windows 与 Android 共用 Whispera 的 React 灵动岛、对话气泡、角色设置和主题。手机独有的录音、播放、相机、通知及加密连接由 Android 原生代码处理。公开包采用原创声波环。
- X3 运行独立的协调端，存储任务和经授权的共享条目，检查租约与摘要，在获得授权后接续计算。每 10 秒读取芯片温度和可用内存，用最近 12 个采样点做线性回归，估计 30 秒趋势。样本不足时显示采样中。此为 CPU 上的统计估计，不使用摄像头或 BPU。
- VPS 手持端入口只转发加密连接。电脑到 VPS 的 SSH 反向通道绑定物理网卡，失联后重连。原有摘要回执服务独立工作。
- 转写、语音合成和打断判断在 Windows 上运行，DeepSeek 接收文本上下文，手机没有模型密钥。手机远程功能依赖 Windows、网络和 X3 在线。局域网浏览器仍可直接访问 X3。后台通知需允许系统通知并保留服务，系统省电策略可能中止连接。
- ESP32-C3 是可选节点，见 [专用板与共享板](c3/README.md)。

## 首次部署

1. 优先安装 Windows 桌面版。从资源包手动安装时，保持 jarvis 与 whispera 同级。下文命令从 jarvis 目录执行。EXE 用户在 PowerShell 中运行 `cd "$env:LOCALAPPDATA\JarvisVoice\0.4.0\jarvis"`。
2. 在受信网络准备 Linux X3 和已授权的 Debian 12 VPS。电脑须能访问 X3，需具备 Python 3.11、OpenSSH 和已核验的 SSH 主机指纹。VPS 需要有权限管理本项目 systemd 单元的密钥登录，当前脚本按 root 用户部署。地址与凭据不随包提供。
3. 在第一个终端运行 `.\mesh\start.cmd`，按提示填写 X3 的 用户名@私网IPv4、Windows 实际局域网 IPv4 和 VPS 的 用户名@公网IPv4。可选的智能规划需要此进程能读取 DEEPSEEK_API_KEY。首次会通过 SSH 部署本项目的协调端和回执服务，详见 [工作台运维](README.md)。保留终端窗口。如果已有旧工作台在运行，先确认无未完成任务并备份 X3 本项目数据。临时使用共享板时不要自动替换正在运行的旧协调端。新版手机网关可对接已部署的第四周协调端。
4. 在第二个终端运行 `powershell.exe -NoProfile -File .\setup-mobile.ps1 -InstallRelay`。安装移动依赖，在 VPS 建立 jarvis-mobile.socket 和 jarvis-mobile.service，向公网监听 TCP 28443，SSH 反向端口仅绑定回环 28444。服务器须允许 28443 入站，程序不会改系统防火墙。后续可双击 start-mobile.cmd。停止本机网关用 Ctrl+C，退役公网转发用 `.\setup-mobile.ps1 -RemoveRelay`。
5. 在桌面灵动岛的「跨端设备」中打开「设备中心」，或在电脑打开 [本机设备中心](http://127.0.0.1:19446/)。另有 [X3 管理页](https://127.0.0.1:19443/)，后者使用自签证书，先在终端核对 SHA-256 指纹。
6. 安装 Android APK（Android 8 及以上，需更新系统 WebView）。点「连接手机」，扫描电脑签发的二维码或粘贴手动连接串。二维码包含临时授权和服务证书指纹。五分钟有效，单次使用，重签立即废弃旧码。只扫描自己可信电脑上的码，不通过聊天或截图发送。更换手机或遗失设备时立即在设备中心撤销。
7. 默认授权只开放任务。共享记忆和提醒、语音与工具、接续当前会话分别勾选。语音权限允许调用桌面智能体工具，仅给本人设备。接续取生成配对前从灵动岛打开中心时的会话 ID，不批量同步历史记录。对同一会话请轮流发言。进入后台时手机停止录音和播放。配对状态保存在 Android 沙盒，应用禁止系统备份。电脑侧 %LOCALAPPDATA%\JarvisMesh 含凭据和私钥，不要公开。
8. 手机上从设备面板切换到「任务」，点「提交示例统计」，等待「已回执」。经授权后在「记忆」页测试一分钟提醒。测试完成后关闭不需要的连接。

## 板端升级与退出

仅在有权更新且无在途任务的环境进行。Windows 中继和板端协调进程分开停止。先在旧工作台目录执行 `python -B mesh/control.py stop`，待其退出后执行 `python -B mesh/control.py stop-hub`。备份 X3 用户目录 ~/.jarvis-week1/state 后，回到新 jarvis 目录用 mesh/start.cmd 部署。协调端使用低优先级后台进程，独立于 SSH 会话，不默认安装系统启动项。断电后重新运行启动器。X3 当前没有独立供电或网络时，不能假定电脑关机后还能接续。

## 开发与验证

桌面资源包提供完整移动端源码。Windows 上安装 JDK 17，Android SDK platform 35 与 build-tools 35.0.0，在配套 whispera/electron-app/renderer-react 中运行 npm ci 和 npm run build，然后从 jarvis 目录运行 `.\mesh\android\build.ps1`。脚本核对 ZXing 3.5.3 的 SHA-256，签名资料在本机 JarvisMesh 下，需自行保管。不同签名不能覆盖现有安装。ZXing 采用 Apache-2.0，见 [许可证](android/ZXING-LICENSE.txt)。

离线回归在移动依赖已安装时运行 `.\runtime\mobile-env\Scripts\python.exe -B -m unittest discover -s mesh/tests`。不要在生产环境运行 live 系列测试。它们可能提交样例、注销测试手机、短暂停用任务执行器或切换演示站点。
