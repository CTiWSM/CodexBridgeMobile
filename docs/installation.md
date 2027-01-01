# Install and recover / 安装与恢复

[English](#windows-and-android) · [简体中文](#中文指南) · [Release files](https://github.com/CTiWSM/CodexBridgeMobile/releases/tag/v1.7.1)

## Windows and Android

### Check both downloads

Download the Windows MSI, Android APK and SHA256SUMS.txt from the same release. From the download directory run the following in PowerShell.

```powershell
Get-FileHash -Algorithm SHA256 -LiteralPath .\CodexBridgeMobile-1.7.1-windows-x64.msi
Get-FileHash -Algorithm SHA256 -LiteralPath .\CodexBridgeMobile-1.7.1-android.apk
```

Compare the full values. A checksum checks downloaded bytes. The Windows installer does not have an Authenticode signature. If you cannot verify its source, stop. If you have Android SDK tools, use `apksigner verify --print-certs` to verify the APK. The v1.7.1 release signer certificate SHA-256 is `f18b936baa7124b488380d5b4260de89163f54a56da42463155ad7430dfc7924`.

### Configure the PC

1. Install on Windows 10/11 x64 with the account that runs Codex. Open the Codex desktop client, sign in and open an existing local project.
2. Launch **Codex Bridge Mobile** in the Start menu. Select a language in the upper right. Set a password with 12–128 characters and at least five distinct characters. Do not reuse another account password.
3. In **Networks** click **Refresh**. Select the rows for up to six local addresses. On LAN the phone and PC must share a reachable IPv4 subnet. Selecting a Tailscale row authorizes that specific Android peer's virtual address. Where multiple Tailscale peers share one PC address, select one.
4. Click **Save & start**. First setup creates a certificate. Changing the approved route set or explicitly renewing the certificate resets pairings. **Allow in firewall** requests Windows elevation for inbound TCP 18463 for the installed program and selected interfaces. Use this button rather than creating a general Python or all-ports rule.
5. Return to **Connect**. Wait for the relevant addresses to appear. Optionally select **Start service when I sign in** under Security. A signed-in Windows session, a running Codex client and a PC that stays awake are necessary.

### Pair the app

Install the APK on Android 11 or newer. Use a current Android System WebView. Windows and Android use separate installation packages. Open **Bridge Mobile**, grant camera permission when you scan, and use the **Android QR** from your own Windows panel. Compare the short certificate fingerprint on both displays before continuing.

Select an available route. Enter the connection password. By default you also confirm the incoming pairing in the Windows panel within 90 seconds. Only approve a request you started. The five-minute QR code works once. A new code invalidates the previous code. Phone login can optionally enable biometrics for all paired routes.

In Security you may turn off Windows approval for future pairings. Anyone who obtains a fresh code and the password could then add a device. Keep the default on shared networks.

### Browser access

The app pins the workstation certificate. Browser users must separately install the public CA exported by that workstation in a trust store used by their browser. Transport the certificate by a trusted local method. Do this only on devices whose trust settings you control. Never transfer the server private key or any state directory. On Windows choose a live endpoint and generate a **Browser QR**. Use the browser you plan to keep using, confirm the correct host, and stop if there is any certificate warning. Pair each browser origin separately. The QR contains a secret in the URL fragment. Never post or forward it.

### Optional remote access

Install [Tailscale](https://tailscale.com/download) on both devices and join the same private network. Check that the intended Android peer appears in Windows. Limit tailnet access to the necessary devices and services, then select the peer in Networks. Use the Android app over the approved address. Android normally allows only one active VPN service per profile. Selecting Tailscale may interrupt another VPN. Bridge Mobile does not switch VPNs automatically.

### Maintenance

- **Upgrading from 1.4/1.5** · Stop the Windows service, close the panel and update both installers in place. Run **Networks → Allow in firewall** once and start the service. Leave the selection unchanged, especially if some routes are offline.
- **New LAN address** · On the same approved physical interface, profile and subnet, Android validates the new address automatically. If multicast is filtered, select **Update LAN address** on the phone, type the Windows panel's IPv4 and verify. Active logins may need unlocking again. No QR, APK rebuild or certificate change is needed.
- **New network or certificate** · Changing the approved route selection or renewing the 365-day certificate resets all pairings. Back up first. Update the rules and the optional browser CA, then enroll again. Browser access still depends on the exact origin and, after an address change, local name resolution.
- **No routes** · Check Wi-Fi, PC sleep, subnet reachability and client isolation. A VPN address change or re-registration requires a fresh selection. The PC must be reachable from the actual phone network.
- **No projects** · Open a project in Windows Codex. Reload the directory. Only existing local directories are eligible.
- **Waiting task** · Open the original conversation on Windows. Check for an outstanding approval or a prior turn. If delivery is uncertain, check the original history and queue before using **Review uncertain submissions**. That action never resends anything.
- **Upgrade** · Close the panel and stop the service first. Install newer packages with the same application IDs and Android signer. This public edition does not read, replace or migrate a different private build.
- **Uninstall** · Revoke devices, disable sign-in startup, remove the dedicated firewall rules, stop the service and close the panel. Remove the app in Windows Settings and on Android. Remove an optional browser CA from devices that trusted it. Local state and attachments remain in `%LOCALAPPDATA%\CodexBridgeMobileCommunity`. Inspect them before deciding what to keep. Previously submitted tasks remain in Codex.

## 中文指南

1. 从同一版本页面下载 MSI、APK 和校验文件。用上方 PowerShell 命令比对完整 SHA-256。MSI 未签名，无法确认来源时请停止安装。
2. 使用运行 Codex 的 Windows 账户安装 MSI。启动并登录 Codex，打开一个本机项目。从开始菜单打开 Codex Bridge Mobile，在右上角选择中文。设置 12 至 128 个字符的独立密码，至少使用 5 种不同字符。
3. 进入「网络」，刷新并选择最多六个不同的本机地址。家庭局域网要允许手机与电脑互访。可选的 Tailscale 要求两个设备已在同一私有网络，电脑端只选择指定的一个 Android 对端。
4. 点击「保存并启动」和「放行防火墙」。管理员确认仅用于本程序在指定网卡和所选局域网子网或单一 Tailscale 对端上的 TCP 18463 入站规则。不要放行整个 Python 或向公网映射此端口。需要登录 Windows 后自动启动服务时，在「安全」中启用。
5. 安装 Android APK，打开 Bridge Mobile，扫描电脑上的 Android 配对码，核对证书指纹。选择可用线路，输入连接密码，默认还需在 90 秒内由电脑确认。配对码限一次使用，5 分钟过期。登录后可启用指纹。选择新 VPN 可能断开同一用户的其他 VPN。
6. 使用浏览器时单独导出公共 CA，经可信渠道传到自己控制的设备。核对并信任该证书后，扫描对应地址的浏览器二维码。不要忽略证书警告。不同来源分别配对，Android App 无需导入系统 CA。
7. 从 1.4 或 1.5 升级时，停止 Windows 服务、关闭面板，原位更新两端，点一次「网络 → 放行防火墙」再启动服务。不要改选网络。同一已批准网卡、网络配置及子网内的 DHCP 换址无需换证、扫码或重打包。未自动发现时，在手机点「更新局域网地址」，填写电脑面板上的 IPv4 并验证。服务重新绑定时可能需要再次解锁。
   改选授权网络或轮换 365 天有效期的证书会撤销全部配对。请备份、更新规则和浏览器使用的公共 CA，再重新登记。浏览器仍按来源单独配对。
8. 遇到投递状态不明，先在 Windows 原对话确认是否已收到，再使用「核对投递」。更新程序前先停服务并关闭面板。卸载前先撤销配对、关闭自启动、移除防火墙规则、停止服务，再卸载程序。附件和数据默认保留在 `%LOCALAPPDATA%\CodexBridgeMobileCommunity`。

## Direct replies

This feature is off by default. Unlock the paired Android app, open Settings and find the Device ID. On Windows choose **Security → Manage direct replies**, match the eight characters, select the phone and confirm. Only one Android pairing can use the Windows form adapter. Disable it from the same panel. Revoking access or resetting the password invalidates this authorization.

Keep Windows unlocked with ChatGPT showing the correct conversation and original question in the foreground. Open the question card and review your answer before submitting. The adapter checks the document, exact prompt and ordered choices, including basic inline code or emphasis. It supports one visible question at a time and a single line of custom text up to 1,000 characters. If the window or controls do not match, answer on the computer. System approvals, command approval dialogs and password fields remain separate. After an uncertain result, refresh and check the answer before doing anything else. A regular chat reply will queue separately.

Android task notifications are optional. Enable them in Settings and approve Android's prompt. A foreground service checks status while enabled and can be stopped from its notification. Titles and answers are omitted. Drafts and the outbox are on-device. Keep copies of important work before clearing app data.

### 直答设置

默认关闭。解锁 Android 应用，在设置页查看设备编号。Windows 面板选择「安全 → 管理原弹窗直答」，核对末尾八位并确认。一次只授权一台手机，可在同一位置关闭。撤销访问或重设密码会使授权失效。

保持 Windows 解锁，ChatGPT 前台显示对应对话和原问题。在手机问答卡片里逐次确认。桌面辅助组件仅支持可唯一匹配的单道题、选项及最长 1,000 字的单行自定义文字。控件或题目有变化时请在电脑上回答。系统授权、命令审批和密码框不在处理范围内。结果待核实时先刷新，普通聊天文字会另行排队。

任务通知需要在手机设置里主动开启并允许系统通知，可从常驻提醒停止。通知不包含对话标题、题目和答案。草稿及发件箱保存在本机，清除应用数据前请备份重要内容。
