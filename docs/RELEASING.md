# Releasing an Update (JARVIS — Mark LVII)

1. Bump the version in `VERSION` (e.g. `0.6.2`) and update `CHANGELOG.md`.
2. Commit and push to `main`:
   ```bash
   git add VERSION CHANGELOG.md
   git commit -m "chore(release): v0.6.2"
   git push origin main
   ```
3. Tag and push the release tag:
   ```bash
   git tag -a v0.6.2 -m "Release v0.6.2"
   git push origin v0.6.2
   ```
4. GitHub Actions (`Windows Release`) builds `Jarvis-Setup-0.6.2.exe`, `Jarvis-Portable-0.6.2.zip`, and `SHA256SUMS.txt`, and publishes them to GitHub Releases.
