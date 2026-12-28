# Changelog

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
