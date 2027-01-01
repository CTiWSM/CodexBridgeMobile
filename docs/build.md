# Build and test

End users can download the installer and APK from [Releases](https://github.com/CTiWSM/CodexBridgeMobile/releases). The instructions below are for maintainers on x64 Windows. Work from the repository root, with all build, key and temporary directories outside the checkout.

## Windows

Use Python 3.12 with Tk and the Windows .NET Framework 4.x C# compiler with UI Automation assemblies. The packager builds QuestionWindow.cs and includes the resulting helper in the MSI. Unpack the official WiX 3.14.1 binaries in a separate directory. The original tool archive was verified against SHA-256 `6ac824e1642d6f7277d0ed7ea09411a508f6116ba6fae0aa5f2c7daa2ff43d31`.

```powershell
py -3.12 -m venv ..\cbm-env
..\cbm-env\Scripts\python.exe -m pip install -r requirements.lock
..\cbm-env\Scripts\python.exe -B -m unittest discover -s tests -v
..\cbm-env\Scripts\python.exe -B windows\package.py --work ..\cbm-win --wix ..\wix --out ..\cbm-out
```

The tests use temporary DPAPI records and synthetic chat data. Building the MSI requires an empty work directory. The build collects runtime notices, freezes a windowed control panel and service, then builds a per-user MSI. It does not create a firewall rule, install anything on the build machine or sign the Windows installer.

## Android

Use a JDK 17 distribution and a dedicated PKCS#12 keystore with the alias `bridge`. Create your own signing identity with the same password for the keystore and its key. Type secrets only into local prompts. A privately signed build cannot update the official release in place.

```powershell
keytool -genkeypair -alias bridge -keyalg RSA -keysize 3072 -validity 10000 -storetype PKCS12 -keystore ..\my-release.p12
..\cbm-env\Scripts\python.exe -B android\build.py --tools ..\cbm-tools --jdk $env:JAVA_HOME --out ..\cbm-out --keystore ..\my-release.p12
```

The Python builder fetches pinned Maven artifacts for AAPT2, R8, apksig, the Android 15 compile classpath and ZXing. Verify their hashes in [android/build.py](../android/build.py). The APK contains the web interface and QR decoder. No machine profile, private key, host address or workstation certificate belongs in the APK.

## Interface tests

Install Node.js and Playwright in an **external** tools directory. Point NODE_PATH to its node_modules directory. Use the matching Chromium installation or set CBM_CHROME to a Chrome executable.

```powershell
npm install --prefix ..\cbm-ui playwright
$env:NODE_PATH = (Resolve-Path ..\cbm-ui\node_modules).Path
..\cbm-ui\node_modules\.bin\playwright.cmd install chromium
node tests\queue_review.cjs
node tests\results.cjs
node tests\questions_ui.cjs
node scripts\demo.cjs ..\cbm-screens
```

The tests cover queue previews, interrupted edits, selection, equations, file recovery and question cards. The demo drives the browser and a simulated Android message port with synthetic data in English and Chinese. It writes screenshots to the directory you specify. These checks do not pair a phone or use a Codex account. Exercise the Android Downloads collection, app chooser and offline recovery separately on a device before publishing installers.

## Release checklist

1. Start on a clean Windows profile. Check first launch, installation, shutdown, upgrade and uninstall.
2. Exercise both approval policies with a test account. Reject untrusted pins, expired invitations, replayed signatures and traffic from an unexpected address.
3. Test browser and Android pairing, selecting projects, putting a photo and a document in one queue item, cancel and resume, and locking on background return.
4. Inspect the complete Git tree and history, APK contents, frozen Python archive, extracted MSI payload, web assets and documentation for local paths, credentials, network names and personal information. Compare the Android signer with the prior public release.
5. Publish only the intended packages, source archive and hashes. Keep release keys, raw test data and toolchains off GitHub.

## Verification scope

| English model picker | 中文模型设置 |
|---|---|
| <img src="images/en-model.png" alt="Synthetic model settings" width="305"> | <img src="images/zh-model.png" alt="合成数据的模型设置" width="305"> |

Windows regression tests, synthetic chat and native-channel simulations, signing identity comparison, MSI extraction and isolated service startup cover the release builds. The question helper depends on the foreground UI of the installed desktop client. A fresh-machine installation and end-to-end physical Android test of the public distribution remain separate checks. To run the question simulations with Playwright available, run `node tests/questions_ui.cjs` from the repository root.

## Verify enrollment and delivery

With Playwright for Node.js and Chromium installed, run `node tests/enroll_send.cjs`. Set `CBM_CHROME` for an existing Chrome binary. The tests simulate the Android message channel and a paired browser. All requests are intercepted. They exercise a new enrollment, delayed history, stale list responses, missing attachments, unconfirmed delivery and multiple drafts.
