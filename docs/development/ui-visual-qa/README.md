# UI visual QA harness

Headless scripts used during the Milestone 7 desktop UI modernization to verify
the rendered interface instead of assuming it. They drive the running frontend
in Chromium (via the CodeGPT `browser-automation` skill), sign in through the
real form, walk the workspaces and write screenshots.

They are development tooling, not product source, and generate any synthetic
credentials at run time (no literal secret is stored).

## Prerequisites

- A backend on `http://127.0.0.1:8001` (the acceptance/integration stack).
- A Vite dev server that proxies `/v1` and `/health` to that backend, on
  `http://127.0.0.1:5199`. Example `frontend/vite.qa.config.ts`:

  ```ts
  import { defineConfig } from "vite";
  import react from "@vitejs/plugin-react";
  export default defineConfig({
    plugins: [react()],
    server: {
      host: "127.0.0.1",
      port: 5199,
      strictPort: true,
      proxy: {
        "/v1": "http://127.0.0.1:8001",
        "/health": "http://127.0.0.1:8001",
      },
    },
  });
  ```

  Run `cd frontend; npx vite --config vite.qa.config.ts`.

## Run

```bash
node <browser-automation skill>/browser.mjs http://127.0.0.1:5199/ \
  --script docs/development/ui-visual-qa/qa-flow.mjs
```

| Script          | Checks                                                                   | Screenshots                      |
| --------------- | ------------------------------------------------------------------------ | -------------------------------- |
| `qa-flow.mjs`   | sign-in, project create, every workspace, rail collapse, command palette | `01-home` … `14-command-palette` |
| `qa-errors.mjs` | forced 404/500 render named errors with Retry, not empty galleries       | `15/16`                          |
| `qa-narrow.mjs` | accordions, inspector, 1280 px drawer, Ctrl+5 navigation                 | `17/18/19`                       |
| `qa-leave.mjs`  | dirty-draft guard raises the discard dialog; Keep/Discard branches       | `20-unsaved-dialog`              |
| `qa-css.mjs`    | stylesheet/token sanity                                                  | none                             |
| `qa-404.mjs`    | no unexpected 4xx/5xx after load                                         | none                             |

### Installed-bundle checks

These drive the packaged/installed build over `ovf://app` and must wait on genuine
application state (the authenticated rail or a visible alert), never a fixed delay —
a slow-but-successful sign-in must not be misreported as "still on Sign in".

| Script                  | Checks                                                            |
| ----------------------- | ----------------------------------------------------------------- |
| `qa-installed-bundle.mjs` | packaged login view, register→sign-in, shell, every workspace    |
| `qa-installed-nav.mjs`    | nav-rail items and workspace headings, waits for each to change  |
| `qa-installed-debug.mjs`  | register→sign-in outcome via state-wait (shell or alert), not sleep |

Screenshots are written to
`docs/reviews/evidence/2026-12-08-desktop-m7/`.

## Related

- Report: `docs/reviews/DESKTOP-APPLICATION-IMPLEMENTATION-REPORT.md`
  (Milestone 7 section).
- The real Electron shell is verified by launching `desktop/electron` against
  the same backend over `ovf://app`; see the report's "Verification" table.
