# 栖络 Qilo 0.9.2 · Windows 与 Android 发行包

Windows x64 基础包包含 Node、Tauri 桌面程序和文字助手。使用系统 WebView2。安装位置可选。手机连接随安装包离线安装，语音、记忆在设置中按需下载。运行模型需要用户自己的服务和密钥。发布包只使用公开声波环，不包含个人配置、私有角色资源、模型缓存或签名密钥。

## 构建

将对应版本的 jarvis 和 whispera 仓库并列放置。使用干净工作树，准备 Rust、MSVC、Windows .NET Framework 编译器、Node 与 npm、Python 和 Android 工具链。在共同的父目录运行以下命令。参见[手机端说明](../mesh/MOBILE.md)准备签名和 Android 依赖。

```powershell
Push-Location whispera/electron-app/renderer-react
npm.cmd ci
npm.cmd run build
npm.cmd run test:contract
Pop-Location
powershell.exe -NoProfile -File jarvis/mesh/android/build.ps1 -Out "$PWD/android"
python jarvis/distribution/build.py release
# 将 bootstrap.ps1 指定的 py311.tgz 和 mobile-wheels.txt 列出的 wheel 放在 mobile-deps 中
python jarvis/distribution/compact.py release node-v24.11.0-win-x64.zip mobile-deps
python jarvis/distribution/package-mobile.py release android/Qilo-0.9.2-Android.apk
```

build.py 以核心仓库 HEAD 和桌面源码清单生成 Resources.zip，并逐文件检验启动器解包结果。compact.py 校验官方 Node 压缩包，加入文字版所需依赖，覆盖先前的在线启动器。最后运行 package-mobile.py 比对 APK 与桌面前端，生成 Mesh.zip、Browser.zip 和 SHA256SUMS.txt。若变更任何产物，必须重新生成校验清单。

## 验收

在独立目录运行安装程序并附加 `--check` 参数可以验证解包。使用独立 Android 测试设备检查覆盖安装、版本和扫码入口。公开发布前复查签名、所有文件摘要以及压缩包中是否出现个人资料。保留旧版安装和数据，切勿直接压缩日常使用的工作目录。
