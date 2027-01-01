<p align="center"><img src="docs/images/bridge-mobile.svg" width="100%" alt="Codex Bridge Mobile"></p>

<p align="center">
  <a href="README.md">English</a> ·
  <a href="https://github.com/CTiWSM/CodexBridgeMobile/releases/latest">下载最新版</a> ·
  <a href="docs/installation.md">安装与恢复</a> ·
  <a href="docs/architecture.md">架构</a> ·
  <a href="SECURITY.md">安全说明</a>
</p>

**离开电脑也能用手机继续 Windows 上的 Codex 对话。** 在 Android 上查看进度、补充照片和文件，或把下一条指令加入原生队列。项目文件和工具留在 Windows，原对话的权限继续生效。

本项目由社区独立维护，与 OpenAI、Microsoft 和 Tailscale 无隶属关系。使用了实验性的 Codex app-server 接口。使用和分发前请阅读[自定义许可协议](LICENSE)。

**1.7.1** · 纳入对话后可以先输入。同步完成时，普通输入框和全屏编辑器的发送按钮会一起启用。读取失败时点「重新检查」只刷新状态，不会代发。还可在[编辑排队指令时核对截图](#这条排队指令配的是哪张截图)。

请先保存草稿，同时更新 Windows 服务和 Android 安装包。此版本用于 Android 连接 Windows。

## 下载 v1.7.1

| 设备 | 安装包 | 使用条件 |
| --- | --- | --- |
| 电脑 | [Windows x64 安装程序](https://github.com/CTiWSM/CodexBridgeMobile/releases/download/v1.7.1/CodexBridgeMobile-1.7.1-windows-x64.msi) | Windows 10/11 x64，Codex 桌面客户端已启动并登录 |
| 手机 | [Android 通用安装包](https://github.com/CTiWSM/CodexBridgeMobile/releases/download/v1.7.1/CodexBridgeMobile-1.7.1-android.apk) | Android 11 及以上、相机和更新后的系统 WebView |
| 浏览器 | 使用电脑提供的 HTTPS 网页 | 可选，需单独信任自己电脑导出的公共 CA |

请先核对[文件校验值](https://github.com/CTiWSM/CodexBridgeMobile/releases/download/v1.7.1/SHA256SUMS.txt)。Windows 安装包**未签名**，Android 安装包使用项目独立的发布证书签名。正常使用无需自行安装 Python、配置开发环境、开启 USB 调试或提供额外的 OpenAI API 密钥。原有 Codex 账号的用量限制仍然生效。

## 电脑的局域网地址变了怎么办

只要获准的网卡、Windows 网络配置和子网不变，Windows 服务会自动跟随新地址。Android 先检查已验证的地址，再通过 DNS-SD 查找原工作站。无需重新扫码、换证或重打 APK。如果路由器限制多播，请点手机上的「更新局域网地址」，填写 Windows 面板显示的当前 IPv4。

**从 1.4 或 1.5 升级**　保存草稿，停止 Windows 服务并关闭面板。原位覆盖安装 MSI 和 APK。在「网络」中点一次「放行防火墙」，将旧的单地址规则更新为所选子网规则，然后启动服务。保留原网络选择，无需卸载或换证。

## 主要功能

- **快速找回上下文**。按最近回复排序，筛选未读、执行中和待回答，搜索消息并定位原文。可以置顶、同步重命名，或从已完成的回复创建分支。点顶部状态查看任务记录。
- **在手机上查看结果**。预览图片、PDF 和文本，保存原件或交给其他应用。可从 Android 系统分享文字、照片和文件到加密草稿，确认目标对话后再发送。
- **管理原生队列**。编辑排队文字并保留附件，拖动排序或撤回。队列发生变化时先核对。投递跟踪和加密发件箱用于避免断线后重复提交。
- **更方便的编辑与发送**。全屏编辑、引用、常用提示词、历史草稿和可选的发送确认。模型、推理强度和速度来自当前工作站，修改影响可写空闲对话的后续任务。Fast 可能消耗更多额度。停止和追加需要当前连接拥有任务执行权。
- **直接回答异步提问**。普通消息与问答分开处理。如需开启，请在 Windows「安全 → 管理原弹窗直答」核对手机设置里的设备编号。桌面端持有执行权时，对应 ChatGPT 原弹窗需位于前台。[配置和限制](docs/installation.md#direct-replies)

## 这条排队指令配的是哪张截图

打开消息队列，点「编辑」。示例中的两张图都叫 `capture.png`，从缩略图上就能分辨南站和北站。点开可放大、左右切换。修改文字会保留原附件和顺序。

<img src="docs/images/zh-queued-edit.png" width="290" alt="排队指令下方展示两张同名但内容不同的截图">

- **预览范围。** 只有上传这些图片的设备可以在队列中预览对应图片。尚未加载的图片需要联网。电脑端直接添加的附件不提供 Bridge 缩略图。
- **点保存时断网。** 保持编辑框打开，恢复连接后会向 Windows 核对结果。也可以点「核对修改」，或重新登录后打开队列查询。应用不会自动重发修改。离开编辑框前，请先复制尚未确认保存的文字。如果消息已离开队列，请先在原对话里核实。
- **查看和下载文件。** 临时链接过期后，应用会回到原回复核对文件。Android 可直接保存到「下载 / Codex Bridge」，随后立即打开或分享，也可选择「另存为」。「最近下载」最多列出 40 项，移除记录会保留文件。
- **阅读与输入。** 长按正文选字，点击分支按钮创建分支。提示词列表增加「先确认需求再开始」。支持表格内公式、多行对齐公式和数学代码块，无法渲染的公式保留原文。

## 首次连接

1. 安装 MSI，在开始菜单打开 **Codex Bridge Mobile**。设置独立的连接密码。
2. 打开「网络」，选择允许连接的局域网地址。点击「保存并启动」，再点「放行防火墙」，核对 Windows 管理员提示。
3. 手机安装 APK。在 Windows 端点击「Android 扫码」，用手机应用扫描二维码。核对电脑和手机显示的证书指纹，选择可用线路。
4. 在手机上输入连接密码，在电脑上确认新设备。打开「我的对话」，可纳入已有对话，或在已有项目中新建对话。

日常使用需保持电脑开机并联网。异地访问时，可在两台设备连接 Tailscale 后，在 Windows 面板中指定需要访问的 Android 设备。不要在路由器上将服务端口映射到公网。

## 界面与操作

<table>
<tr><td width="33%"><img src="docs/images/zh-drawer.png" alt="共享对话目录"></td><td width="33%"><img src="docs/images/zh-conversation.png" alt="带附件与表格的对话"></td><td width="33%"><img src="docs/images/zh-attachments.png" alt="拍照、相册及文件"></td></tr>
<tr><td>查找项目</td><td>查看回复</td><td>发送附件</td></tr>
</table>

截图来自真实网页界面，使用虚构项目和示例对话。[重新生成截图](docs/build.md#interface-tests)。

- **共用对话名单**。多选纳入、搜索、移除和新建。可加载较早消息，查看阶段更新和原生队列。
- **混合附件**。图片通过原生图片输入发送，普通文件保存到 Windows 后通过路径引用。每条最多 10 个附件，单个 100 MB，合计 200 MB。传输中断后支持手动重试续传。
- **多条线路**。自动检测已配置的网络和 HTTPS 响应时间。Android 在应用内验证服务器证书。
- **指纹登录**。可选用 Android 强生物认证和系统密钥库签名，也可随时改用连接密码。
- **中英文界面**。支持跟随系统语言和手动切换。

> **授权范围**　已配对且通过登录的设备可以检索未归档主对话，自行纳入并下达任务。移除对话会保留电脑原件，无法阻止已经配对的设备再次纳入。手机丢失时，请立即在 Windows「安全」中撤销配对。

普通文件能否读取取决于原项目的权限。首次派发任务可能在 Windows 上打开对应的对话页。电脑端的批准请求仍需本人处理。改选授权网络、更换证书或丢失手机安装密钥仍需重新配对。浏览器配对仍按来源区分。

[安装与恢复](docs/installation.md) · [构建和测试](docs/build.md) · [版本记录](CHANGELOG.md) · [第三方许可](THIRD_PARTY_NOTICES.md)

如需从 Windows 通过 SSH 控制 Ubuntu 上的 Codex，请参阅姊妹项目 [CodexBridge](https://github.com/CTiWSM/CodexBridge)。

本项目采用 [MIT + NO CLAUDE · Codex Bridge Edition 1.0](LICENSE) 自定义源码许可，包含额外使用限制。第三方组件保留各自的许可条款。
