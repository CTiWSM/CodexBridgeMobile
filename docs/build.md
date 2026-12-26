# Build and test

End users can download the installer and APK from [Releases](https://github.com/CTiWSM/CodexBridgeMobile/releases). The instructions below are for maintainers on x64 Windows. Work from the repository root, with all build, key and temporary directories outside the checkout.

## Windows

Use Python 3.12 with Tk support. Unpack the official WiX 3.14.1 binaries in a separate directory. The 1.4.0 tool archive was verified against SHA-256 `6ac824e1642d6f7277d0ed7ea09411a508f6116ba6fae0aa5f2c7daa2ff43d31`.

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
node scripts\demo.cjs
```

The script supplies synthetic responses to both the ordinary web UI and a simulated Android message port. It checks English and Chinese and regenerates the screenshots. It does not pair a phone or contact a Codex account.

## Release checklist

1. Start on a clean Windows profile. Check first launch, installation, shutdown, upgrade and uninstall.
2. Exercise both approval policies with a test account. Reject untrusted pins, expired invitations, replayed signatures and traffic from an unexpected address.
3. Test browser and Android pairing, selecting projects, putting a photo and a document in one queue item, cancel and resume, and locking on background return.
4. Inspect the complete Git tree and history, APK contents, frozen Python archive, extracted MSI payload, web assets and documentation for local paths, credentials, network names and personal information. Compare the Android signer with the prior public release.
5. Publish only the intended packages, source archive and hashes. Keep release keys, raw test data and toolchains off GitHub.

## v1.4.0 verification scope

The Windows unit and integration tests, simulated browser/native UI flows, signature verification, a synthetic QR decode, MSI payload extraction and service startup with an unmatched profile were exercised during packaging. The public edition still needs an independent end-to-end test on a fresh Windows installation and a physical Android device. The new APK has a distinct identity from device-specific builds.
