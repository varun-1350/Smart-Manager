# Smart Manager release review

## Beta preparation update

The findings below describe the previous 0.8.2 build. Version 1.0.0-beta.1 includes the reviewed source files, MIT license, dependency notices, semver 6.3.2 and versioned outputs. The public snapshot starts with a new Git root. Keep the original repository and its history private.

For an internal candidate, run `scripts/build.ps1 -Portable`. For a public build, also supply `-PublicRelease -SigningThumbprint <thumbprint> -TimestampServer <provider-url>`. Use a trusted signing identity available in the Windows certificate store. Distribute the versioned outputs and matching checksums with LICENSE and THIRD_PARTY_NOTICES.txt.

Run `scripts/check_windows_release.ps1 -Exe <path> -RequireSignature` against each signed executable on fresh Windows 10 and 11 standard-user machines. Record the JSON output and perform the interactive checks in item 6. Signature and clean-machine validation remain open.

## Original findings

16 December 2026 · Windows x64 · working tree based on `7f9cf835` · VERSION 0.8.2

**Hold public release.** The working build is suitable for private testing. The current commit does not reproduce the working build. This review did not publish, stage or modify application code.

## Evidence

| Check | Result |
|---|---|
| Isolated source snapshot, Python 3.12 verification environment, npm ci, Vite and PyInstaller | Build succeeded. Both fresh Windows packages passed self-check in 6.1 and 8.0 seconds including checks |
| Backend and packaging tests | 1,024 passed |
| Frontend tests | 78 passed |
| Sandbox | 1,000 passed across 100 scripted patterns with ten data variants. This does not measure unrestricted language accuracy |
| Intent evaluation, 160 phrases | With context, 147 correct actions, 12 correct refusals, 1 clarification. Without context, 138 correct actions, 12 correct refusals, 10 clarifications. No wrong accepted actions in that set |
| Live WebView2, source desktop with production frontend | File properties, ZIP approval, extraction approval, recovered text and mixed folder sizes passed in disposable directories. Outputs were absent before approval |
| Existing Windows-ZIP downloads | Both SHA-256 files matched. All 776 ZIP entries passed CRC checks. Extracted app and portable EXE passed separate self-checks in 7.6 and 8.4 seconds |
| Package inspection | No matching app history, journals, backups, developer environment, phrases or key files in the ZIP filename checks. No tested local username or project path strings in selected text assets. This was not a comprehensive secret scan |
| Dependencies | pip check passed for installed requirements. npm audit found zero production advisories and one moderate development advisory in semver 6.3.1 |

## Release decisions

1. **Block public source release until the source is complete.** Before this report there were 105 working-tree changes including 30 untracked paths. Required files include `backend/nlp/file_commands.py`, `backend/tools/filesystem/archives.py`, `frontend/src/RevealButton.jsx` and `requirements-windows.lock`. Review and include the intended changes. Verify a clean checkout of the proposed tag using `scripts/build.ps1 -Portable`.
2. **Review repository contents and history before making Git public.** Git tracks 13,069 environment files, 39 Python bytecode files outside that environment and `data/phrases.txt`. Some bytecode contains local machine paths. Review local data, credentials and history. The existing `scripts/untrack_venv.ps1` previews by default. Removing a file from the index does not remove it from history.
3. **Resolve distribution documentation.** README claims MIT and links to a missing root LICENSE. Confirm the intended license and copyright holder, add the correct text and check third-party notices for both packaged formats. Correct the README claim that undo never unlinks files. Undo can remove unchanged generated files.
4. **Give the candidate a unique version.** Ten local ZIPs shared the filename SmartManager-0.8.2.zip with different hashes. CHANGELOG already lists 0.8.2 and has Unreleased features. Choose the next version, update VERSION, release notes and download names together. Publish checksums for exactly the final artifacts. Neither current EXE has an Authenticode signature. Consider signing before generating hashes.
5. **Update build dependency.** In an isolated frontend copy, `npm update semver --ignore-scripts` changed only the semver lock entry to 6.3.2. The audit cleared, 78 frontend tests passed and Vite produced the same JS filename. Apply the reviewed lockfile change before the final build. The working lockfile remains unchanged by this review.
6. **Test the final downloads on clean Windows 10 and 11 standard-user profiles.** Include WebView2 availability, first launch, paths with spaces, denied access, cancel, undo after restart, upgrades and recovery from interruption. The live UI test used the source desktop on this machine. Packaged self-checks do not exercise the native GUI. Python compatibility checks do not constitute a vulnerability audit.

## Existing artifact identifiers

These hashes identify the tested files in `dist/Windows-ZIP` only.

| File | SHA-256 |
|---|---|
| SmartManager-Portable.exe | `62d6804e39ee01356f2239a175d7c48fe43746c8f50db32613f72c7386a28414` |
| SmartManager-0.8.2.zip | `850f5d919fdab8ceb1125197629b8e422ff0694212447ea40a8bcae5c722284f` |
