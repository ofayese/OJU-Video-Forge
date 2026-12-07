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
  IPC_CHANNELS,
  INVOKE_CHANNELS,
  isAllowedInvokeChannel,
};
