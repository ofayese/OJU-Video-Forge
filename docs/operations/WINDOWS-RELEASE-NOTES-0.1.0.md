# OJU Video Forge — Windows Release Notes and Installation Guide

**Classification:** `UNSIGNED_DEVELOPMENT_RELEASE_CANDIDATE`
**Product:** OJU Video Forge
**Application version:** 0.1.0
**Platform:** Windows 11 x64 (also runs on Windows 10 x64)
**Electron:** 42.11.16 · **electron-builder:** 26.18.0
**Date:** 2026-12-07

> This build is **not code-signed**. Windows SmartScreen will warn on first run.
> It is a development release candidate for owner-assisted acceptance, not a
> trusted public release. Do not distribute it as a signed or production build.

## Installer

| Field          | Value                                                                                                                   |
| -------------- | ----------------------------------------------------------------------------------------------------------------------- |
| Filename       | `OJU Video Forge-0.1.0-setup.exe`                                                                                       |
| Bytes          | 111,386,988                                                                                                             |
| SHA-256       | `a43e787c31dbef02ac1fd91008b9891b26ccd6d63d544c245618917760d71b8c` |
| Signature      | **NotSigned** (`Get-AuthenticodeSignature` → NotSigned)                                                                 |
| Install scope  | Per-user (no administrator elevation)                                                                                   |
| Update channel | **Disabled** (no signing certificate, no feed)                                                                          |

The authoritative installer hash is in `SHA256SUMS.txt` next to this file; verify
with `Get-FileHash 'OJU Video Forge-0.1.0-setup.exe' -Algorithm SHA256`.

## What's included

- Native Windows desktop shell (Electron 42) wrapping the OJU Video Forge web app.
- Forge Frame application icon (window, taskbar, Start menu, installer, uninstaller).
- Per-user NSIS installer; Start-menu shortcut; optional desktop shortcut.
- Native open/save dialogs, Windows notifications, backend connection status bar.
- Bearer-token authentication (in-memory; no cookies), project creation, render
  submission, job progress, artifact download and playback.
- `ovf://app` privileged scheme with a same-origin API proxy (strict CSP, no Node
  in the renderer, sandboxed renderer, context isolation).

## Installation (interactive)

1. Verify the installer hash against `SHA256SUMS.txt`.
2. Double-click `OJU Video Forge-0.1.0-setup.exe`.
3. SmartScreen may warn ("Windows protected your PC"); choose **More info → Run
   anyway** _only_ for a hash-verified candidate.
4. Choose **Only for me** (per-user; no elevation). Accept the default location
   `%LOCALAPPDATA%\Programs\OJU Video Forge` or change it.
5. Choose whether to create a desktop shortcut, then **Install**.
6. Leave **Run OJU Video Forge** checked and click **Finish**.

## Installation (silent / unattended)

```powershell
Start-Process -FilePath '.\OJU Video Forge-0.1.0-setup.exe' -ArgumentList '/S' -Wait
```

A silent install creates the Start-menu shortcut and the uninstall registry entry.
It does **not** create the optional desktop shortcut.

## First run and backend connection

1. Launch from the Start menu.
2. Open **File → Settings** (Ctrl+,).
3. Set **Remote backend URL** to your authorized backend origin, e.g.
   `https://video-api.example.com` (HTTPS) or `http://127.0.0.1:8000` (loopback).
4. Click **Test connection**, then **Save**. The status bar shows **Connected**.
5. Sign in, or use **Create account** to register on that backend.

The desktop app connects to an **already-running** backend. It does not install
Docker, Python, Postgres, Redis, FFmpeg, Ollama, or GPU drivers, and does not
manage system services.

## Uninstall

- **Settings → Apps → Installed apps → OJU Video Forge → Uninstall**, or
- Start menu → right-click **OJU Video Forge → Uninstall**.

Uninstall removes the program files, the Start-menu entry, the desktop shortcut,
and the uninstall registry entry. It **preserves** user data under
`%APPDATA%\OJU Video Forge` (config, recent projects, logs) by design, so projects
and settings survive a reinstall. Delete that folder manually to remove all local
state.

## Known limitations

- **Unsigned.** SmartScreen warns; no Authenticode signature is present.
- **No automatic updates.** Updates are disabled until a signing certificate and
  an HTTPS update feed are provisioned and an owner approves the channel.
- **Session does not survive restart** (bearer token is held in renderer memory by
  design, matching the web app).
- **Local mode does not provision dependencies**; it connects to or (opt-in)
  starts an already-installed backend.

## Support / acceptance

Owner-assisted acceptance steps and expected results are in
`docs/operations/WINDOWS-ACCEPTANCE-PROCEDURE.md`.
