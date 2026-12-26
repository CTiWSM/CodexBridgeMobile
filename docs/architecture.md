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

The Android WebView uses a bundled UI at the app-assets origin. It communicates with the native client through origin-targeted message ports. A fixed method list limits API operations. The native HTTPS client checks the certificate pin, validity and hostname. The web interface served directly to browsers uses same-origin HTTPS. There is no generic shell endpoint.

The service obtains metadata from the desktop client and uses [Codex app-server](https://learn.chatgpt.com/docs/app-server) to list conversations and add follow-ups. It never accepts a working directory typed by a remote client. Existing projects are derived from local registered roots and current main conversations. Conversation contents are returned after selection. Tools and hidden reasoning are omitted. A newly created thread may need its first message before the desktop sidebar lists it.

A message UUID binds file staging and final submission. The client checks each chunk and Windows checks it again. Once complete, pictures are submitted as local image inputs. Documents are stored under the selected thread and supplied by local path. The native queue receives one submission ID. A timeout after attempted delivery requires human review. Closing the UI does not cancel an accepted task.

The bridge depends on experimental protocol details. Check compatibility after desktop updates. The operator must retain access to Windows for prompts, firewall updates and recovery.
