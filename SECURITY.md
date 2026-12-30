# Security and privacy

## Decide who may pair

Use this project on a private network with devices you control. The shared conversation list lets every paired, signed-in client discover unarchived main chats and add them, read selected history, create conversations, and send tasks. Codex tasks can use files and tools with the permissions of the underlying session. Removing a conversation from the shared list does not revoke device access.

**If a phone is lost**, use the Windows panel to revoke all devices. Change the Bridge password, remove the missing device from Tailscale if applicable, and review recent tasks and approvals. Disconnecting a phone does not cancel tasks already accepted by Codex.

## LAN discovery and privacy

The service follows a unique lease on the same approved physical adapter, Windows profile and RFC 1918 subnet. Its rule limits TCP 18463 to the installed program, selected interface and subnet. Tailscale retains its single-peer rule. No inbound discovery rule is installed.

LAN observers may see the workstation's .local name, a stable route tag, address and port. DNS-SD carries no password, QR invitation, chat data or device secret. The public tag does not grant access. Android checks the exact pinned certificate, its validity and the enrolled IP subject alternative name. The server checks the actual destination, route, origin, source subnet and original credential.

For networks that drop multicast, the service can repeat the same public announcement to a recently paired source on startup or after a lease change. Windows stores the source and PC IPv4, verification time and a non-login device tag under current-user DPAPI. A hint is eligible for at most 24 hours and only while the original authorization and password epoch remain valid. A reassigned IP could receive this public announcement. It cannot acquire the prior device credentials.

## What is protected

- The listener binds selected private IPv4 interfaces. It checks the network profile, the peer subnet or selected Tailscale source, the HTTPS origin, host and paired credential. Network restrictions do not replace a password.
- QR codes are short-lived enrollment capabilities. Keep them confidential. Windows approval is on by default. For Android compare the fingerprint with the Windows panel before entering the password. The APK trusts the pinned leaf for its own transport. The browser workflow changes the device trust store when you install its optional public CA.
- Windows user-specific data protection wraps local records. The password verifier uses scrypt. The workstation key file is encrypted. CA signing keys are generated in memory. These measures do not protect a compromised Windows account or an unlocked phone.
- Biometric login uses an Android Keystore key and a one-use request tied to the selected endpoint. Re-enroll with the password after a biometric key is invalidated. Fingerprint templates are handled by Android. Do not enroll biometrics belonging to untrusted people on the device.
- Pairing records expire after 90 days. Login sessions have a 15-minute idle and two-hour absolute timeout. The client locks on return after a minute in the background. Drafts and outbox copies can persist on the device after locking. Android uses the Keystore. Browser data is scoped to the site. Review and clear these on a shared device.
- Files are staged in chunks, integrity checked and assigned random disk names. Complete files stay in the Windows user's local application data directory until manually removed. They are ordinary files accessible to that account. Document paths and selected content may be processed by Codex and retained in conversation history. Do not submit private information without authorization.
- No cloud relay is operated by this project. Codex and optional Tailscale make their own external connections. No telemetry endpoint is required by the bridge.

## Direct replies, files and permissions

- Queue management includes pending messages created on the PC. Only pair people you trust to operate those conversations.
- In 1.7, queue previews are limited to matching images uploaded by the requesting device. Other signed-in clients may still see filenames and edit the queue. The local queue check stores request and item identifiers and a queue revision. It does not store the edited text. Copy unsaved text before leaving the editor.
- Android quick downloads in 1.7 create ordinary files in **Downloads / Codex Bridge**. The local index is encrypted and scoped to the pairing. The files remain accessible through Android storage after locking, revoking access or removing an index entry. Delete sensitive copies using the system file manager. Open and share only with apps you trust.
- Completed assistant replies can expose local files by reference. Some image previews load when visible. File checks limit access but cannot identify all sensitive information. Remove sensitive chats from shared use and revoke untrusted devices.
- Direct Windows form replies require a separate, local opt-in for one paired Android device. The Windows helper is limited to the matching foreground ChatGPT question and is checked again before sending. A confirmed answer can steer work and authorize the agent to act within its existing permissions. Review the full prompt before confirming. Use the Windows panel to disable the feature.
- Notifications reveal timing and task status. Desktop settings and form layouts can change after Codex updates. Test a separate conversation before relying on the feature remotely.

## Deployment limits

Do not forward the port from the internet, put the service behind a public reverse proxy, trust an unknown QR, or bypass certificate warnings. Use explicit Tailscale access policies. A private network can still contain untrusted devices.

## Reporting

Use GitHub private vulnerability reporting when enabled. Otherwise open a minimal issue requesting a private contact channel. Do not post exploit details, account data, raw logs, pairing images, credentials, machine addresses, attachments or transcripts in public issues.
