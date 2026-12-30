# Architecture

```mermaid
flowchart LR
  A[Android app] -->|Pinned HTTPS| W[Windows service]
  B[Paired browser] -->|Trusted HTTPS| W
  C[Local Windows panel] -->|Approvals and network selection| W
  W -->|Local standard input and output| S[Codex app-server]
  S --> Q[Original conversation queue]
  W --> F[Local attachments]
```

The Windows panel generates a per-installation server certificate and QR invitation. The Android APK contains the UI and no deployment-specific routes, keys or certificates. Its scanner decodes a versioned invitation. The app checks local or Tailscale IPv4 addresses, asks the user to compare the certificate fingerprint and remembers route configuration after successful login. One Android enrollment groups the selected routes. A browser enrollment is limited to a single origin.

On the LAN the original QR address remains the device and biometric identity label. The socket address may change. Windows accepts a unique replacement on the approved adapter, profile and subnet. A route tag identifies a DNS-SD instance. Android receives only on-link hints and validates them against the certificate pin and exact enrolled IP SAN. A moved endpoint carries the actual HTTPS authority and a route tag. The server verifies the listener and origin before mapping to the original label. The tag alone grants no authority. Tailscale and browser enrollment remain separate.

The Android WebView uses a bundled UI at the app-assets origin. It communicates with the native client through origin-targeted message ports. A fixed method list limits API operations. The native HTTPS client checks the certificate pin, validity and hostname. The web interface served directly to browsers uses same-origin HTTPS. There is no generic shell endpoint.

The service obtains metadata from the desktop client and uses [Codex app-server](https://learn.chatgpt.com/docs/app-server) to list conversations and add follow-ups. It never accepts a working directory typed by a remote client. Existing projects are derived from local registered roots and current main conversations. Conversation contents are returned after selection. Tools and hidden reasoning are omitted. A newly created thread may need its first message before the desktop sidebar lists it.

A message UUID binds file staging and final submission. The client checks each chunk and Windows checks it again. Once complete, pictures are submitted as local image inputs. Documents are stored under the selected thread and supplied by local path. The native queue receives one submission ID. A timeout after attempted delivery requires human review. Closing the UI does not cancel an accepted task.

The bridge depends on experimental protocol details. Check compatibility after desktop updates. The operator must retain access to Windows for prompts, firewall updates and recovery.

### Changes in 1.5

The task index tracks selected conversations independently of the current page. Background notification tickets can read status only. The question index reads incremental item pages, associates async questions with answer envelopes and stores submission receipts without answer bodies. The optional Windows UI Automation component accepts a narrowly defined form through local pipes. It does not expose a remote click or keyboard endpoint.

The Android app loads its bundled web assets and uses an origin-bound message port. Previews travel through the pinned workstation client. Original files use a dedicated streaming path with the same host and pin checks. The app stages shared content in its private storage. Neither sharing nor device reconnection automatically sends content.

### Changes in 1.7

**Queue edits.** Windows matches the client message ID, queue item, revision, uploading device and ordered image inputs before serving a preview. It verifies the queue again after decoding a requested image. Inline thumbnail data has a 320 KiB budget before Base64 encoding. The viewer loads additional previews on demand with at most two simultaneous thumbnail requests.

The editor records the request ID, queue item ID and revision in the existing local outbox before submitting a text change. After a disconnect it asks Windows for a read-only receipt and the current queue. Windows compares the intended message digest with the current item, including the original inputs. A missing receipt with an unchanged queue allows an explicit retry. If the result remains uncertain, check the conversation. There is no offline replay of edits.

**File access.** A reply contains a stable reference for matching and a temporary key for reading a file. On key expiry the client looks up the same completed turn once. It requires a unique match for the filename and reference, and checks the original version when available. Windows still checks the session, conversation and file before serving it. The client cannot supply a filesystem path to the download endpoint.

Android quick downloads use the system Downloads collection. A pairing-specific encrypted index retains up to 40 entries. The app displays entries for selected conversations and checks the saved row's owner, location, name and size before launching an Android chooser. Save as uses the system document picker.
