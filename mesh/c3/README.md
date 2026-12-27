# ESP32-C3 独立感知节点

本次交付采用 **MicroPython + USB 串口 + Windows 网关**。节点通过电脑已有的配对连接把事件交给 X3。固件里没有 Wi-Fi 密码、模型密钥或工作台令牌。不扫描串口，不接管 X3 的任何设备。Windows 不在线时，C3 不会自行连到 X3。

## 实物准备

1. 使用 Jarvis 专属、型号与引脚已确认的 C3。现有板若有其他用途，保留原有固件和接线。程序针对可通过 USB 串口进入 MicroPython 标准输入输出的开发板。
2. 根据实际板子原理图核对 [main.py](micropython/main.py) 中的 GPIO。参考配置为 GPIO4 外接常开按键到 GND，使用内部上拉。可选 GPIO5 接兼容的 3.3 V 高电平有效数字活动传感器，GPIO6 接带限流的 LED。若未接活动传感器，低电平只能表示未观察到活动。不能据此推断房间无人。
3. 在已经装有 MicroPython 且专用的板上，把 [controller.py](micropython/controller.py) 和 [main.py](micropython/main.py) 保存至设备根目录。用源码可避免字节码版本不匹配。若设备已有 main.py，先保留原内容。包中的 .mpy 仅作交叉编译证据。无需在 X3 安装任何依赖。
4. 关闭该设备的其他串口终端。在工作区运行以下命令，端口按实际 Windows 设备替换。当前工作区也可直接用 output/embedded-tools/Scripts/python.exe 运行网关，该环境已有 pySerial。

```powershell
python -m pip install pyserial==3.5
python -B mesh/c3_gateway.py --port COM12
```

5. 保持灵动岛前台。收到握手后灯常亮，断开后闪烁。短按打开当前聊天面板，长按至少 900 ms 后松开可停止当前朗读。不会唤醒麦克风、授予权限、取消任务或清除记录。只保留最近一个未消费按键，超过 5 秒失效。离线 11 秒后，控制台标记未连接。按 Ctrl+C 退出网关。

## 协议与复测

115200 波特，单行 ASCII，格式为 `J4 启动随机号 单调序号 事件 活动位`。启动号是 8 位小写十六进制，序号从 1 开始。事件包括 beat、sense、resume、stop。网关仅在 X3 接收后返回一个 +。握手不能替代用户身份认证。仅连接可信专用 USB 设备。

运行 `python -B -m unittest discover -s mesh/tests -p test_ambient.py -v`。程序按 5 ms 节拍模拟按键抖动、短按、长按、断联和活动变化，并用网关和协调器的实际解析路径测试 100 次按键与重复帧。实物上线后仍需验证 GPIO、电平、实际触发率、连续快速点击及断电恢复。

首选路径仅依赖 MicroPython。工作区另有 Arduino 试验源码，PlatformIO 工具链下载未完成，不作为本次验收和交付路径。

## 0.4.0 专用板无线接入

专用 4 MB C3 准备支持 TLS 和 getpeercert 的 MicroPython，核对 GPIO 后再使用。先完成 Windows 移动网关安装。仅在可信私网中使用，电脑与 C3 要在同一可达网络。以下命令从 jarvis 目录执行。

1. 用 `.\runtime\mobile-env\Scripts\python.exe mesh/sensor_wifi.py 本机私网IPv4 --provision` 交互输入 Wi-Fi 名和密码。会生成一个只用于此板的配置文件。此操作也会轮换原有专用板令牌。
2. 通过可信 USB 连接把 %LOCALAPPDATA%\JarvisMesh\wifi.local.json 和 c3/micropython 下三个 Python 文件放在专用板根目录，重启。配置文件包含明文无线密码，勿上传、分享或用于其他板。
3. 同样命令去掉 --provision 即可监听本机指定局域网地址 TCP 19447。C3 上电后自动连网、核验网关指纹、注册心跳。断开会自动重试。没有配置文件时走 USB。未在本次共用板写入或实测无线固件。
4. 传感器是可选数字输入，只报告高低电平与近期变化，不能识别传感器型号、人数或身份。

## 0.4.0 共享板只读接入

已有 20 字节小端 AA55 01 触发协议的控制板无需刷机。将 edge.py、agent.py、stats.py 放在 X3 独立目录，在已部署协调端的用户下、取得串口独占授权且没有其他程序使用时，执行 `python3 -B edge.py --port /dev/ttyACM0 --seconds 20 --publish`，替换实际端口。需要 pySerial。读取时申请独占锁，退出恢复串口参数。不发送控制字，不写 Flash。仅用通过校验且序号前进的帧更新在线心跳，不把周期测试触发解释为人员活动。不要与另一应用同时读取。
