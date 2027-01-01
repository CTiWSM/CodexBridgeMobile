# Changelog

## 1.7.1

- Open newly enrolled conversations from the accepted list immediately. Ignore older list replies after a change.
- Keep Send synchronized between the normal and full-screen editors. Retry a failed read without submitting, and protect the existing draft if confirmation becomes stale.
- Keep missing attachments and unresolved prior deliveries blocked. Add 13 isolated Android channel and browser scenarios.
- Includes the 1.7.0 changes below. Update the Android app and Windows service together.

## 1.7.0 (previously on main)

Build the Windows service and Android app together to use this version. The connection remains Android to Windows. The existing enrollment and certificate checks still apply.

- See image thumbnails in the queue and caption editor on the uploading device. Zoom or swipe between pictures with the same filename. Edits preserve the original files and their order.
- Recheck a lost edit acknowledgement on Windows using the original request ID. A separate status explains when the queue changed, the task left the queue or a manual retry is possible. Reconnecting never submits an edit.
- Select reply text with a long press. Fork from the reply button. Insert the new English or Chinese clarification prompt without sending it.
- Render inline and display math, aligned equations, Markdown tables and TeX fences. Preserve code, prices and unsupported expressions.
- Resolve more Windows links and check an expired file handle once against the original reply. Report changed or missing files separately.
- Save HTML with its original extension. Open or share an Android download immediately or from recent downloads. Use Save as to pick another destination.

## 1.6.0

- Windows follows a DHCP lease change on an approved physical profile and subnet. Android discovers the same pinned workstation or accepts a verified manual address.
- Preserved original QR route labels, device keys, fingerprints and expiry. Tailscale stays pinned to the configured node and virtual address.
- Upgrade both packages in place and run **Allow in firewall** once. LAN rules apply to the selected adapter, program, private subnet and TCP 18463. The optional browser uses its own origin.

## 1.5.0

- Added reply sorting, status filters, search, pins, rename, forks and task receipts.
- Added native queue editing, reordering and withdrawal with conflict checks, model controls on eligible idle chats, and owner-aware stop and steer actions.
- Added output previews and downloads, fullscreen editing, quotes, saved prompts, encrypted drafts and outbox, Android sharing and opt-in notifications.
- Added asynchronous question cards and optional device-specific Windows foreground replies. The Windows panel controls access.
- Upgrade the MSI and APK together. The public signing identities and data directory are unchanged.

## 1.4.0

First public distribution of Codex Bridge Mobile.

- Per-user Windows installer and a single Android package for all workstations.
- QR enrollment with a five-minute invitation, password verification and optional Windows approval, enabled by default.
- Private IPv4 LAN and optional device-specific Tailscale routes.
- Fingerprint login with a password fallback and per-device revocation through the Windows panel's revoke-all action.
- Shared conversation list, project selection, native queuing, progress updates and mixed uploads.
- English and Simplified Chinese interfaces and documentation.

This distribution has a separate application ID, Windows data directory and signing identity. Private builds do not migrate automatically.
