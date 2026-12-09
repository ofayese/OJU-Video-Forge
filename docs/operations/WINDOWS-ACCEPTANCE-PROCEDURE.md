# Windows 11 Owner-Assisted Acceptance Procedure — OJU Video Forge 0.1.0

> **Current build (2026-12-08).** The candidate named below is the historical
> Milestone 6 artifact; that exact `setup.exe` is no longer present on this host.
> The current development installer is the Milestone 7 build:
> `desktop/electron/release/OJU Video Forge-0.1.0-setup.exe`,
> SHA-256 `67DC6D9CCE823429F5991B05F93453550A7943515A9FD4AD4B3D6CCD2B00B348`,
> unsigned, 111,410,326 bytes. Verify whichever artifact you actually install with
> `Get-FileHash` and `Get-AuthenticodeSignature` before proceeding — never trust a
> hash copied from a document. See `docs/reviews/DESKTOP-APPLICATION-IMPLEMENTATION-REPORT.md`
> ("Installed-build verification", 2026-12-08) for the current state.

**Candidate (historical, Milestone 6):** `OJU Video Forge-0.1.0-setup.exe`
**Classification:** `UNSIGNED_DEVELOPMENT_RELEASE_CANDIDATE`
**SHA-256 (M6 artifact):** `a43e787c31dbef02ac1fd91008b9891b26ccd6d63d544c245618917760d71b8c`
**Prepared:** 2026-12-07 · **Executed:** ☐ (does not exist until a human records results)

Use this on a **disposable** Windows 11 x64 machine or test profile with an
authorized backend you control. Do not run it against shared or production data.
Record PASS/FAIL for every step; do not mark a step complete until the observed
result is written down.

> Verification of already-automated items (hash, signature, per-user install,
> Start-menu entry, uninstall data retention) as observed by the agent on ERE is
> in `docs/reviews/DESKTOP-APPLICATION-IMPLEMENTATION-REPORT.md`, Milestone 6.
> The steps below are the **interactive** checks an automated agent cannot
> prove (visual rendering, real OS dialogs, notifications, playback, DPI).

## A. Install the unsigned candidate safely

1. Confirm the hash:
   `Get-FileHash 'OJU Video Forge-0.1.0-setup.exe' -Algorithm SHA256` → must equal
   `a43e787c31dbef02ac1fd91008b9891b26ccd6d63d544c245618917760d71b8c`.
   **Expected:** hashes match. ☐ PASS / ☐ FAIL
2. Confirm unsigned status: `Get-AuthenticodeSignature 'OJU Video Forge-0.1.0-setup.exe'`
   **Expected:** `NotSigned`. ☐ PASS / ☐ FAIL
3. Run the installer. Choose **Only for me**. **Expected:** no UAC elevation prompt.
   ☐ PASS / ☐ FAIL
4. Complete setup. **Expected:** program under `%LOCALAPPDATA%\Programs\OJU Video Forge`,
   Start-menu entry "OJU Video Forge", optional desktop shortcut if checked.
   ☐ PASS / ☐ FAIL

## B. Launch and branding

5. Launch from the Start menu. **Expected:** window opens, title "OJU Video Forge",
   Forge Frame icon in the title bar and taskbar. ☐ PASS / ☐ FAIL
6. Resize, minimize, maximize, restore. **Expected:** layout reflows, no clipping.
   ☐ PASS / ☐ FAIL
7. Switch OS light/dark mode. **Expected:** readable in both. ☐ PASS / ☐ FAIL
8. Move to a second monitor / set 125–200 % scaling. **Expected:** crisp, no blur.
   ☐ PASS / ☐ FAIL

## C. Connect to an authorized backend

9. **File → Settings** (Ctrl+,). Set **Remote backend URL** to your authorized
   backend (`https://…` or loopback `http://127.0.0.1:8000`). **Expected:** the URL
   validates; plaintext non-loopback HTTP is refused unless "allow insecure HTTP"
   is enabled. ☐ PASS / ☐ FAIL
10. **Test connection → Save.** **Expected:** status bar shows **Connected** and the
    backend URL. ☐ PASS / ☐ FAIL

## D. Authenticate

11. **Create account** (or sign in). **Expected:** registration succeeds and you are
    signed in; your username shows in the workspace. ☐ PASS / ☐ FAIL
12. **Sign out**, then **sign in** again. **Expected:** both succeed.
    ☐ PASS / ☐ FAIL

## E. Create a project and render

13. Create a project "Acceptance <date>". **Expected:** listed as Active.
    ☐ PASS / ☐ FAIL
14. Upload a short video clip, or submit a preview render. **Expected:** a job is
    queued. ☐ PASS / ☐ FAIL
15. Watch job progress. **Expected:** status advances to `awaiting_review` (or
    `approved`). ☐ PASS / ☐ FAIL
16. Download the artifact. **Expected:** an `.mp4` is saved; `ffprobe` reports
    h264 and a sane duration. ☐ PASS / ☐ FAIL
17. Play the artifact in the app. **Expected:** video plays; audio if present.
    ☐ PASS / ☐ FAIL

## F. Restart, upgrade, uninstall, data retention

18. Close the app, relaunch. **Expected:** settings/backend URL persist; sign in
    again (session is intentionally not persisted). ☐ PASS / ☐ FAIL
19. Re-run the installer over the existing install (same version). **Expected:**
    install completes; your project and settings remain. ☐ PASS / ☐ FAIL
20. Uninstall via **Settings → Apps**. **Expected:** program files, Start-menu
    entry, shortcut, and uninstall registry entry are removed. ☐ PASS / ☐ FAIL
21. Check `%APPDATA%\OJU Video Forge`. **Expected:** still present (config, recent
    projects). ☐ PASS / ☐ FAIL
22. Reinstall and relaunch. **Expected:** previous settings and project list are
    still there. ☐ PASS / ☐ FAIL

## G. Network interruption

23. With the app connected, stop the backend (or disconnect the network).
    **Expected:** status bar shows Disconnected; no crash; no silent data loss.
    ☐ PASS / ☐ FAIL
24. Restart the backend and click **Recheck**. **Expected:** reconnects to Connected.
    ☐ PASS / ☐ FAIL

## Recording

| Step    | Result | Notes / evidence |
| ------- | ------ | ---------------- |
| A1–A4   |        |                  |
| B5–B8   |        |                  |
| C9–C10  |        |                  |
| D11–D12 |        |                  |
| E13–E17 |        |                  |
| F18–F22 |        |                  |
| G23–G24 |        |                  |

**Owner decision after acceptance:** if every interactive step is PASS and a
signing certificate is provisioned, the candidate can be promoted; otherwise it
stays `DESKTOP_RELEASE_CANDIDATE_PARTIAL`. This procedure is **not completed** until
the table above is filled in by a human.
