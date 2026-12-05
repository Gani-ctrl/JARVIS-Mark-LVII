# JARVIS Signing & Cross-Platform Distribution Security

## 1. Windows Publisher Verification & Code Signing

### Why Windows Shows "Unknown Publisher"
1. **Unsigned Executable / Installer**: PyInstaller's `Jarvis.exe` and Inno Setup's installer have no Authenticode signature until signed with a trusted CA-issued certificate.
2. **SmartScreen Reputation**: Even a newly signed OV (Organization Validation) binary may trigger SmartScreen until the certificate builds download reputation.
3. **Smart App Control**: Blocks unsigned or low-reputation binaries on clean Windows 11 installs.

### Recommended Strategy (India-Compatible)
- **Commercial OV Code Signing Certificate** (DigiCert, Sectigo, or GlobalSign) with hardware token / cloud HSM, OR **Microsoft Store MSIX** distribution (Microsoft signs MSIX packages on submission).
- **Never** use self-signed certificates for public distribution.
- **Never** purchase a certificate or subscription without explicit owner approval.

### Signing Pipeline (`.github/workflows/windows-release.yml`)
1. Compile `dist\Jarvis\Jarvis.exe` with PyInstaller.
2. Sign inner binaries (`Jarvis.exe`) with `signtool.exe sign /fd SHA256 /tr http://timestamp.digicert.com /td SHA256`.
3. Verify inner signature: `signtool.exe verify /pa /v dist\Jarvis\Jarvis.exe`.
4. Build Inno Setup installer, then sign and timestamp the installer executable.
5. Verify installer signature. Do **not** modify any binary after signing.

---

## 2. macOS Distribution Security
- **Developer ID Application** certificate from Apple Developer Program.
- **Hardened Runtime** (`--options runtime` in `codesign`).
- **Notarization**: Submit `.dmg` or `.zip` via `xcrun notarytool submit --wait`.
- **Stapling**: `xcrun stapler staple Jarvis.dmg`.
- **Verification**: `spctl --assess --type execute --verbose Jarvis.app`.
- Store Apple certificates (`MACOS_CERT_P12_B64`, `APPLE_ID`, `APPLE_APP_PASSWORD`, `APPLE_TEAM_ID`) strictly in GitHub Actions secrets.

---

## 3. Linux Distribution Security
- **Integrity**: Publish `SHA256SUMS` alongside `.deb` / `AppImage` artifacts.
- **GPG Signing**: Sign `SHA256SUMS` (`gpg --detach-sign --armor SHA256SUMS`).
- **Runtime Dependencies**: Document and declare `libportaudio2`, `libgl1`, `libegl1`, `libxkbcommon-x11-0` in package metadata.
- **Clean Uninstallation**: Remove application files under `/opt/jarvis` or `/usr/local/bin` while preserving user config unless `--purge` is requested.
