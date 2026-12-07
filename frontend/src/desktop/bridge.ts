/**
 * Desktop bridge accessor. The web application must keep working with no
 * Electron present, so every access is guarded: in a browser `window.ovf` is
 * undefined and `desktop` is null.
 */
import type { DesktopBridge } from "./types";

export function getDesktopBridge(): DesktopBridge | null {
  if (typeof window === "undefined") return null;
  const bridge = window.ovf;
  return bridge && bridge.isDesktop ? bridge : null;
}

export function isDesktop(): boolean {
  return getDesktopBridge() !== null;
}
