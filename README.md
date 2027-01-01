<p align="center"><img src="docs/images/bridge-mobile.svg" width="100%" alt="Codex Bridge Mobile — Windows and Android"></p>

<p align="center">
  <a href="README.zh-CN.md">简体中文</a> ·
  <a href="https://github.com/CTiWSM/CodexBridgeMobile/releases/latest">Download</a> ·
  <a href="docs/installation.md">Setup</a> ·
  <a href="docs/architecture.md">How it works</a> ·
  <a href="SECURITY.md">Security</a>
</p>

**Continue a Windows Codex conversation from Android.** Check a reply while away from your desk, attach a photo or a document, and queue a follow-up in the original conversation. Windows stays in charge of the project files, tools and approvals.

This independent community project uses the experimental Codex app-server protocol. It is unaffiliated with OpenAI, Microsoft and Tailscale. See the [custom license](LICENSE) before using or distributing it.

**1.7.1** · Add an existing conversation and start typing while it syncs. The compact and full-screen editors enable **Send** together. If loading fails, select **Check again** to refresh the conversation without sending. The [queue editor](#which-screenshot-goes-with-this-edit) also shows which screenshot belongs to a queued instruction.

Upgrade the Windows service and the Android APK together. Save your drafts first. This release connects Android to Windows.

## Download v1.7.1

| Device | Package | Requirements |
| --- | --- | --- |
| Computer | [Windows x64 installer](https://github.com/CTiWSM/CodexBridgeMobile/releases/download/v1.7.1/CodexBridgeMobile-1.7.1-windows-x64.msi) | Windows 10/11 x64 and a running, signed-in Codex desktop client |
| Phone | [Universal Android APK](https://github.com/CTiWSM/CodexBridgeMobile/releases/download/v1.7.1/CodexBridgeMobile-1.7.1-android.apk) | Android 11+ with camera and current Android System WebView |
| Browser | Optional HTTPS client served by the PC | Trust the public CA from your own workstation first |

Check the [release hashes](https://github.com/CTiWSM/CodexBridgeMobile/releases/download/v1.7.1/SHA256SUMS.txt). The Windows installer is **unsigned**. The Android APK is signed with the project's release certificate. No local build tools, ADB or separate OpenAI API key are required for normal use. Codex account limits still apply.

## When the PC address changes

On the same approved Windows adapter, network profile and subnet, Android checks its last verified address and looks for the paired workstation via DNS-SD. The Windows service follows DHCP. No new QR, certificate or APK is required for an address change. When discovery is unavailable, tap **Update LAN address** and enter the IPv4 shown on the Windows panel.

**Upgrade from 1.4 or 1.5** · Save drafts, stop the Windows service and close the panel. Update the MSI and APK in place. In **Networks**, use **Allow in firewall** once to replace legacy single-address rules, then start the service. Keep the network selection unchanged. Do not uninstall the app or renew a valid certificate.

## Features

- **Find and continue work.** Filter unread, running or pending chats, search message text, jump to a turn, pin a chat, rename it on Windows or fork from a completed reply. Tap the status for task history.
- **Work with results.** Preview images, PDF pages and text, open a file in another app or save a copy. Android can share photos, documents and text into an encrypted draft. Review the destination and send explicitly.
- **Manage the queue.** Edit plain text without losing attachments, drag pending items into order, or withdraw one. Reload on conflicts. Automatic delivery checks and a device-scoped outbox reduce repeat submissions.
- **Choose how to send.** Use the full-screen editor, quotes, saved prompts, draft history and configurable confirmation. The model picker uses the host's catalog. Model, effort and speed changes apply to future turns in an eligible idle chat. Fast may use additional credits. Stop and steer require access to the running turn.
- **Answer without queuing.** Question cards keep form answers separate from regular chat. To opt in, match the Device ID in app settings with **Security → Manage direct replies** on Windows. A matching foreground ChatGPT form is required when Desktop owns the task. [Limits and setup](docs/installation.md#direct-replies)

## Which screenshot goes with this edit?

Open the queue and tap **Edit**. Here both images are called `capture.png`. The thumbnails show which one is the south station. Tap either to zoom or swipe between them. Editing the text keeps both attachments in their original order.

<img src="docs/images/en-queued-edit.png" width="290" alt="Queue editor with two different charts named capture.png below the caption">

- **Preview access.** The device that uploaded the images can preview them while the matching item is queued. An image may require a connection to load. Files added on the PC have no Bridge thumbnail.
- **If the connection drops during Save**, keep the editor open. Bridge checks the result on Windows when connectivity returns. You can also tap **Check edit** or reopen the queue after signing in. Bridge never resends an edit automatically. Copy unsaved wording before leaving the editor. If the item has left the queue, check the original chat before sending anything else.
- **Results and downloads.** Bridge rechecks an expired file link against the original reply. Android can save to **Downloads / Codex Bridge**, open or share the copy immediately, or use **Save as**. **Recent downloads** lists up to 40 entries. Removing an entry keeps the file.
- **Reading and writing.** Long-press to select text and use the explicit fork button to branch. The prompt list includes **Clarify before starting**. Equations in tables, aligned expressions and math fences render in place. Unsupported TeX stays readable.

## Pair in four steps

1. Install the MSI and open **Codex Bridge Mobile** from the Start menu. Set a separate connection password.
2. Under **Networks**, select a private IPv4 connection, click **Save & start**, then **Allow in firewall**. Review the Windows elevation request.
3. Install the APK. On Windows, select **Android QR**. On the phone, scan the code, compare the certificate fingerprint and choose an available route.
4. Enter the password on the phone and approve the new device on the PC. Open **My chats → Add chats**, or create a conversation in an existing project.

Keep the computer awake. For use away from the LAN, connect both devices to Tailscale and select the intended Android peer in the Windows panel. Never forward the service port through your router.

## From a phone

<table>
<tr><td width="33%"><img src="docs/images/en-drawer.png" alt="Search and add conversations"></td><td width="33%"><img src="docs/images/en-conversation.png" alt="Review a reply with a table and attachments"></td><td width="33%"><img src="docs/images/en-attachments.png" alt="Choose camera, photos or a file"></td></tr>
<tr><td>Find a project</td><td>Read the reply</td><td>Send a follow-up</td></tr>
</table>

These captures use the actual web interface with synthetic data. [Reproduce the screenshots](docs/build.md#interface-tests).

- **Keep context.** Add or remove existing chats, create a new chat, load earlier messages and check the native queue. Removing an entry leaves the original on Windows.
- **Send mixed attachments.** Photos use local image input. Other files are saved on Windows and referenced by path. Each message can include up to 10 files, 100 MB each and 200 MB in total. Retries resume a partial upload.
- **Choose a connection.** The app checks workstation availability and shows HTTPS response time. Pair once for the selected routes. Android verifies the certificate inside the app.
- **Unlock with a fingerprint.** Optional Android strong biometric authentication uses a Keystore signing key. Password login remains available.
- **Use English or Simplified Chinese.** Follow the system language or change it in the client and Windows panel.

> **Trust boundary** · Every paired client that signs in can browse the main conversation directory, add conversations and submit tasks with your Codex permissions. The shared list is for organization. Removing a chat does not revoke a device. Use **Security → Revoke all devices** if a phone is lost.

## Before you deploy

File access depends on the original Codex workspace and its permissions. A new chat may open on the PC when it receives its first task. A desktop approval prompt still needs a person at the computer. Changing approved networks, renewing a certificate or losing the Android installation key still requires enrollment. Browser pairing remains tied to its own origin.

[Installation and recovery](docs/installation.md) · [Build and test](docs/build.md) · [Changelog](CHANGELOG.md) · [Third-party notices](THIRD_PARTY_NOTICES.md) · [Contributing](CONTRIBUTING.md)

For Windows-to-Ubuntu access over SSH, see the separate [CodexBridge](https://github.com/CTiWSM/CodexBridge) project.

## License

[MIT + NO CLAUDE · Codex Bridge Edition 1.0](LICENSE) is a custom source-available license with additional restrictions. Third-party components retain their own terms.
