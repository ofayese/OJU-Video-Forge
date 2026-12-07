# ADR-OVF-004: Windows Desktop Application Framework Selection

**Status:** Proposed
**Date:** 2026-12-06

## Context

OJU Video Forge needs a Windows desktop application that reuses the existing React/Vite frontend and FastAPI backend.

## Decision

Use **Electron** as the desktop framework.

## Rationale

- Rust toolchain (required for Tauri 2) is not available in the build environment; MSVC build tools are absent.
- Node.js 26 and npm 12 are available, making Electron immediately buildable.
- Electron reuses the existing Vite frontend with minimal changes.
- Backend runs as a managed child process (packaged Python or remote connection).
- Electron's IPC provides secure, scoped API surface.

## Consequences

- Larger bundle size than Tauri (~100MB+ vs ~10MB).
- Higher memory footprint.
- WebView2 not required (Electron bundles Chromium).
- Code signing and auto-update architecture still requires certificates (not available; left disabled).

## Alternatives Considered

- Tauri 2: Preferred but blocked by missing Rust/MSVC toolchain.
- Native Windows (WinUI/WPF): Would require rewriting frontend; rejected.
- PWA: Insufficient for native installer/lifecycle requirements.
