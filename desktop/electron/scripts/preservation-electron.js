'use strict';

/**
 * Uninstall-preservation harness: writes a marker into the app's user config
 * through the real IPC bridge, so an uninstall can be proven to preserve it.
 * Run with the app UNINSTALLED afterwards to complete the check.
 */

const { app, BrowserWindow, session, ipcMain, dialog, shell, Notification } = require('electron');
const path = require('path');
const fs = require('fs');

const { APP_ORIGIN, buildContentSecurityPolicy } = require('../src/security');
const { registerAppScheme, registerAppProtocol } = require('../src/protocol');
const { ConfigStore } = require('../src/store');
const { resolveUserPaths } = require('../src/paths');
const { activeBaseUrl } = require('../src/config');
const { probeBackend, probeAuthSurface } = require('../src/backend');
const { registerIpcHandlers } = require('../src/ipc');

const RENDERER = path.join(__dirname, '..', 'renderer');

registerAppScheme();

app.whenReady().then(async () => {
  app.setPath('userData', path.join(app.getPath('appData'), 'OJU Video Forge'));
  const userPaths = resolveUserPaths(app);
  const configStore = new ConfigStore(userPaths);
  const mainRef = { win: null };
  const currentBackendBaseUrl = () => activeBaseUrl(configStore.get());
  async function refreshBackendStatus() {
    const report = await probeBackend(currentBackendBaseUrl());
    return { state: report.reachable && report.live ? 'online' : 'offline', report, baseUrl: currentBackendBaseUrl(), checkedAt: new Date().toISOString() };
  }
  registerIpcHandlers({
    ipcMain, dialog, shell, Notification, configStore, app,
    getMainWindow: () => mainRef.win,
    currentBackendBaseUrl, refreshBackendStatus,
    versionInfo: () => ({}),
    iconPath: () => path.join(__dirname, '..', 'assets', 'icon.ico'),
    iconExists: () => true,
    pickedFiles: new Set(),
    maxPickedFileBytes: 100 * 1024 * 1024,
  });

  const csp = buildContentSecurityPolicy('');
  session.defaultSession.webRequest.onHeadersReceived((details, callback) => {
    if (!details.url.startsWith(APP_ORIGIN)) return callback({ responseHeaders: details.responseHeaders });
    callback({ responseHeaders: { ...details.responseHeaders, 'Content-Security-Policy': [csp] } });
  });
  registerAppProtocol(RENDERER, () => '');

  const win = new BrowserWindow({
    show: false,
    webPreferences: { preload: path.join(__dirname, '..', 'preload.js'), contextIsolation: true, nodeIntegration: false, sandbox: true },
  });
  mainRef.win = win;
  await win.loadURL(`${APP_ORIGIN}/index.html`);

  const MARKER = process.env.OVF_MARKER || `preserved-${Date.now()}`;
  const result = await win.webContents.executeJavaScript(
    `window.ovf.setConfig({ remoteBaseUrl: 'http://127.0.0.1:8000', localStartCommand: ${JSON.stringify(MARKER)} }).then(c => c.localStartCommand)`,
  );
  console.log(`PRESERVATION MARKER written: ${result}`);
  console.log(`EXPECTED: ${MARKER}`);
  app.exit(0);
}).catch((error) => { console.error(error); app.exit(1); });
