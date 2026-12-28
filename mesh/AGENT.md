# 智能体与扩展

## 电脑在线

桌面版通过 Pi AgentSession 管理会话、工具调用和压缩。模型可以检查工具结果，再决定下一步。打开会话的工具列表可以核对当前可用项。文件编辑、PowerShell、屏幕操作会影响本机，请只给可信设备开放。

| 能力 | 入口或依赖 |
| --- | --- |
| 读写文件、查找、执行命令 | Pi 内置工具与 PowerShell |
| 屏幕截图、查看窗口和操作桌面 | jarvis-screen-control、jarvis-desktop-tools |
| 任务委派、取消和重试 | jarvis-subagents |
| 查看设备、提交示例统计、核验跨端任务 | jarvis-mesh，需要对应设备在线 |
| 音乐和视频控制 | netease-music、youtube-media，需要可用的播放环境 |
| 待机、表情、环境信息 | jarvis-voice-control、jarvis-character-control、jarvis-environment-memory |

## 电脑离线

随身服务仅向已配对并获得对话授权的手机开放。Pi AI 流式推理可查询北京时间，获得记忆授权后还可查看该设备尚未确认的提醒。每次请求最多执行两轮只读工具，最后一轮只生成文字。手机的记忆和提醒写入通过设备页明确操作。随身服务没有桌面命令执行权限。

## 增加功能

1. 桌面功能参照 packages/jarvis-mesh 的 Pi 扩展目录和包声明，在 .pi/settings.json 注册。工具描述写明权限、输入、失败条件和结果。让 Pi 决定何时调用，音频处理留在语音运行时。
2. 执行前在工具内部验证权限和参数。需要确认的动作通过界面确认。检查当前会话工具列表和成功、拒绝、取消三个路径。
3. VPS 使用独立的只读清单 agent-bridge/portable-tools.mjs。新工具需要同时评估数据来源和授权范围。服务重新部署后再用临时设备验证隔离。不要向服务器传递本机插件路径、桌面会话、系统命令或完整用户目录。
