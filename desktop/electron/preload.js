'use strict';

/**
 * Preload bridge. Runs with contextIsolation and sandbox enabled, so this file
 * has NO access to Node's `fs`, `child_process`, or arbitrary require. It exposes
 * a minimal, explicit, allowlisted surface on `window.ovf`.
 *
 * Every method maps to a known IPC channel; the main process validates the
 * payloads. The renderer never gets a generic "invoke(channel, ...)" escape
 * hatch — that is what keeps the bridge auditable.
 */

const { contextBridge, ipcRenderer } = require('electron');

const CH = {
  APP_INFO: 'ovf:app-info',
  VERSION_INFO: 'ovf:version-info',
  BACKEND_STATUS: 'ovf:backend-status',
  BACKEND_TEST: 'ovf:backend-test',
  CONFIG_GET: 'ovf:config-get',
  CONFIG_SET: 'ovf:config-set',
  RECENT_PROJECTS: 'ovf:recent-projects',
  DIALOG_OPEN_FILE: 'ovf:dialog-open-file',
  DIALOG_SAVE_FILE: 'ovf:dialog-save-file',
  READ_PICKED_FILE: 'ovf:read-picked-file',
  OPEN_EXTERNAL: 'ovf:open-external',
  NOTIFY: 'ovf:notify',
  MENU_ACTION: 'ovf:menu-action',
  PREFERENCE_CHANGED: 'ovf:preference-changed',
};

/** Subscribe helper that strips the raw IpcRendererEvent from the callback. */
function subscribe(channel, callback) {
  if (typeof callback !== 'function') return () => { };
  const listener = (_event, payload) => callback(payload);
  ipcRenderer.on(channel, listener);
  return () => ipcRenderer.removeListener(channel, listener);
}

contextBridge.exposeInMainWorld('ovf', {
  isDesktop: true,

  // App/version metadata
  getAppInfo: () => ipcRenderer.invoke(CH.APP_INFO),
  getVersionInfo: () => ipcRenderer.invoke(CH.VERSION_INFO),

  // Backend connection
  getBackendStatus: () => ipcRenderer.invoke(CH.BACKEND_STATUS),
  testBackend: (url) => ipcRenderer.invoke(CH.BACKEND_TEST, { url }),
  onBackendStatus: (cb) => subscribe(CH.BACKEND_STATUS, cb),

  // Configuration / preferences
  getConfig: () => ipcRenderer.invoke(CH.CONFIG_GET),
  setConfig: (patch) => ipcRenderer.invoke(CH.CONFIG_SET, patch),
  onPreferenceChanged: (cb) => subscribe(CH.PREFERENCE_CHANGED, cb),

  // Recent projects
  getRecentProjects: () => ipcRenderer.invoke(CH.RECENT_PROJECTS),
  addRecentProject: (project) => ipcRenderer.invoke(CH.RECENT_PROJECTS, project),

  // Native dialogs
  openFile: (options) => ipcRenderer.invoke(CH.DIALOG_OPEN_FILE, options),
  saveFile: (options) => ipcRenderer.invoke(CH.DIALOG_SAVE_FILE, options),
  readPickedFile: (filePath) => ipcRenderer.invoke(CH.READ_PICKED_FILE, filePath),

  // Shell / OS
  openExternal: (url) => ipcRenderer.invoke(CH.OPEN_EXTERNAL, url),
  notify: (payload) => ipcRenderer.invoke(CH.NOTIFY, payload),

  // Menu-driven actions
  onMenuAction: (cb) => subscribe(CH.MENU_ACTION, cb),
});
