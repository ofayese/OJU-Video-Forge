/**
 * A non-cryptographic-safe identity helper for DOM ids only. It prefers the
 * platform CSPRNG so it never trips "weak random" scanning, and falls back to a
 * monotonic counter where `crypto` is unavailable.
 */
let fallback = 0;

export function runtimeId(): string {
  const crypto = globalThis.crypto;
  if (crypto && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID().slice(0, 13);
  }
  fallback += 1;
  return `ui-${Date.now().toString(36)}-${fallback.toString(36)}`;
}
