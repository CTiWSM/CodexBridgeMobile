# Third-party notices

The custom license in the repository root covers the original project contributions. These dependencies retain their upstream licenses and notices.

| Bundled software | Purpose | Notice |
| --- | --- | --- |
| [ZXing Core 3.5.3](https://github.com/zxing/zxing/tree/zxing-3.5.3) | QR decoder, Android APK | Copyright ZXing authors. [Apache 2.0](notices/Apache-2.0.txt) |
| [DOMPurify](https://github.com/cure53/DOMPurify) | HTML sanitization | [Notice](web/dompurify/LICENSE) |
| [markdown-it](https://github.com/markdown-it/markdown-it) | Markdown | [MIT](web/markdown-it/LICENSE) |
| [KaTeX](https://github.com/KaTeX/KaTeX) | Math rendering and fonts | [MIT](web/katex/LICENSE) |

Windows binaries include a Python runtime, a PyInstaller bootloader and the runtime dependencies recorded in `requirements.lock`. See the notices directory inside the installed Windows package. The PyInstaller bootloader is used under the [PyInstaller bootloader exception](https://pyinstaller.org/en/stable/license.html). APK users can find Apache-2.0.txt in the assets directory. Build tools are acquired separately.

Codex, Tailscale, Windows, Android system services and their associated accounts are external to the distribution. Names identify compatible software only.

## File previews

Windows previews also use [markdown-it-py](https://github.com/executablebooks/markdown-it-py), mdurl, [Pillow](https://github.com/python-pillow/Pillow), [pypdfium2 and PDFium](https://github.com/pypdfium2-team/pypdfium2), defusedxml and [resvg-py](https://github.com/baseplate-admin/resvg-py). The installer collects the distributions’ notices, including the PDFium dependency licenses. The Windows question helper uses the system-provided .NET Framework UI Automation assemblies.
