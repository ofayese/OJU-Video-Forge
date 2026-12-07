'use strict';

/**
 * Security helpers shared by the main process. Pure functions (no Electron
 * import) so they can be unit tested directly.
 */

/** The custom scheme that serves the packaged renderer over a real origin. */
const APP_SCHEME = 'ovf';
const APP_HOST = 'app';
const APP_ORIGIN = `${APP_SCHEME}://${APP_HOST}`;

/**
 * Strict Content-Security-Policy for the renderer.
 *
 * The renderer loads only its own bundle (served from ovf://app) and talks to
 * the backend over http(s) via `connect-src`. `blob:` is allowed for media
 * object URLs the app creates in memory; it never implies filesystem access.
 * Inline scripts are forbidden; the app ships external bundle files only.
 *
 * @param {string} backendOrigin e.g. "https://video-api.example.com"
 */
function buildContentSecurityPolicy(backendOrigin) {
  const connect = ["'self'", backendOrigin].filter(Boolean).join(' ');
  return [
    "default-src 'self'",
    "script-src 'self'",
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data: blob:",
    "media-src 'self' blob: data:",
    "font-src 'self' data:",
    `connect-src ${connect}`,
    "object-src 'none'",
    "base-uri 'none'",
    "form-action 'self'",
    "frame-ancestors 'none'",
  ].join('; ');
}

/**
 * Decide whether a top-level navigation target is allowed inside the app window.
 * Only the app origin is allowed. Everything else must open externally.
 */
function isInternalNavigation(url) {
  try {
    const parsed = new URL(url);
    return parsed.protocol === `${APP_SCHEME}:` && parsed.host === APP_HOST;
  } catch {
    return false;
  }
}

/**
 * Header names stripped from backend-bound proxied requests. These identify
 * the hop (renderer -> main -> backend), not the end-to-end request, and must
 * never be forwarded: forwarding Host would misroute the backend request and
 * forwarding connection-scoped headers lets a renderer smuggle proxy state.
 */
const HOP_BY_HOP_HEADERS = new Set([
  'host', 'connection', 'keep-alive', 'proxy-authenticate',
  'proxy-authorization', 'te', 'trailer', 'transfer-encoding', 'upgrade',
]);

/**
 * Headers stripped from backend responses before they reach the renderer.
 * The renderer origin is ovf://app; the backend must not be able to set
 * document-level security policy for it, attach cookies, expose links, or
 * force a download through an injected content-disposition/attachment that
 * the desktop app did not initiate itself.
 */
const STRIPPED_RESPONSE_HEADERS = new Set([
  'content-security-policy', 'content-security-policy-report-only',
  'set-cookie', 'clear-site-data', 'link', 'public-key-pins',
  'public-key-pins-report-only', 'cross-origin-opener-policy',
  'cross-origin-embedder-policy', 'cross-origin-resource-policy',
]);

function toHeaderEntries(headers) {
  if (!headers) return [];
  // Fetch Headers (used by the proxy) is not a plain record. Read its
  // normalized header pairs before falling back to iterable pairs/records.
  if (typeof headers.entries === 'function') {
    return [...headers.entries()];
  }
  if (typeof headers[Symbol.iterator] === 'function') {
    return [...headers];
  }
  // Keep support for callers that supply ordinary header objects.
  return Object.entries(headers);
}

function filterRequestHeaders(headers) {
  const filtered = {};
  for (const [name, value] of toHeaderEntries(headers)) {
    const lower = name.toLowerCase();
    if (HOP_BY_HOP_HEADERS.has(lower)) continue;
    // Prevent header-injection via folded values in forwarded metadata.
    filtered[name] = String(value).replace(/[\r\n\0]/g, ' ');
  }
  return filtered;
}

function filterResponseHeaders(headers) {
  const filtered = {};
  for (const [name, value] of toHeaderEntries(headers)) {
    if (STRIPPED_RESPONSE_HEADERS.has(name.toLowerCase())) continue;
    filtered[name] = Array.isArray(value)
      ? value.map((item) => String(item).replace(/[\r\n\0]/g, ' '))
      : String(value).replace(/[\r\n\0]/g, ' ');
  }
  return filtered;
}

/** The maximum body size the desktop proxy will upload to the backend. */
const MAX_PROXY_REQUEST_BYTES = 200 * 1024 * 1024; // 200 MB (media uploads)

/** Only http(s) external URLs may be handed to the OS browser. */
function isSafeExternalUrl(url) {
  try {
    const parsed = new URL(url);
    return parsed.protocol === 'https:' || parsed.protocol === 'http:';
  } catch {
    return false;
  }
}

/** The allowlisted IPC channels. Any other channel is rejected before handling. */
const IPC_CHANNELS = Object.freeze({
  APP_INFO: 'ovf:app-info',
  BACKEND_STATUS: 'ovf:backend-status',
  BACKEND_TEST: 'ovf:backend-test',
  CONFIG_GET: 'ovf:config-get',
  CONFIG_SET: 'ovf:config-set',
  DIALOG_OPEN_FILE: 'ovf:dialog-open-file',
  DIALOG_SAVE_FILE: 'ovf:dialog-save-file',
  READ_PICKED_FILE: 'ovf:read-picked-file',
  OPEN_EXTERNAL: 'ovf:open-external',
  NOTIFY: 'ovf:notify',
  MENU_ACTION: 'ovf:menu-action', // main -> renderer (webContents.send)
  PREFERENCE_CHANGED: 'ovf:preference-changed', // main -> renderer
  RECENT_PROJECTS: 'ovf:recent-projects',
  VERSION_INFO: 'ovf:version-info',
});

const INVOKE_CHANNELS = new Set([
  IPC_CHANNELS.APP_INFO,
  IPC_CHANNELS.BACKEND_STATUS,
  IPC_CHANNELS.BACKEND_TEST,
  IPC_CHANNELS.CONFIG_GET,
  IPC_CHANNELS.CONFIG_SET,
  IPC_CHANNELS.DIALOG_OPEN_FILE,
  IPC_CHANNELS.DIALOG_SAVE_FILE,
  IPC_CHANNELS.READ_PICKED_FILE,
  IPC_CHANNELS.OPEN_EXTERNAL,
  IPC_CHANNELS.NOTIFY,
  IPC_CHANNELS.RECENT_PROJECTS,
  IPC_CHANNELS.VERSION_INFO,
]);

function isAllowedInvokeChannel(channel) {
  return INVOKE_CHANNELS.has(channel);
}

module.exports = {
  APP_SCHEME,
  APP_HOST,
  APP_ORIGIN,
  buildContentSecurityPolicy,
  isInternalNavigation,
  isSafeExternalUrl,
  HOP_BY_HOP_HEADERS,
  STRIPPED_RESPONSE_HEADERS,
  filterRequestHeaders,
  filterResponseHeaders,
  MAX_PROXY_REQUEST_BYTES,
  IPC_CHANNELS,
  INVOKE_CHANNELS,
  isAllowedInvokeChannel,
};
