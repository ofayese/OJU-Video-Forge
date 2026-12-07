'use strict';

/**
 * OJU Video Forge — Electron main process.
 *
 * Security model (see src/security.js and ADR-OVF-004):
 *  - contextIsolation on, nodeIntegration off, sandbox on.
 *  - The renderer is served from a dedicated, privileged custom scheme
 *    (ovf://app) with a strict CSP; API traffic is proxied same-origin.
 *  - A minimal, allowlisted preload bridge; no direct Node/fs in the renderer.
 *  - Navigation is locked to the app origin; external URLs open in the OS browser.
 *  - No embedded secrets, no TLS bypass, no elevation.
 */

const {
  app, BrowserWindow, ipcMain, dialog, shell, Menu, Notification, session,
} = require('electron');
const path = require('path');
const fs = require('fs');

const {
  APP_ORIGIN, buildContentSecurityPolicy, isInternalNavigation, isSafeExternalUrl,
  IPC_CHANNELS,
} = require('./src/security');
const { activeBaseUrl, checkVersionCompatibility } = require('./src/config');
const { probeBackend, probeAuthSurface } = require('./src/backend');
const { ConfigStore } = require('./src/store');
const { LocalBackendSupervisor } = require('./src/localBackend');
const { resolveUserPaths, resolveRendererRoot, resolveIconPath } = require('./src/paths');
const { registerAppScheme, registerAppProtocol } = require('./src/protocol');
const { buildMenu } = require('./src/menu');
const { registerIpcHandlers: registerIpcHandlersImpl } = require('./src/ipc');

const isDev = !app.isPackaged;
const API_MAJOR_VERSION = 0; // FastAPI app version 0.1.0 (app/api.py)

let mainWindow = null;
let configStore = null;
let userPaths = null;
let backendStatus = { state: 'unknown', report: null, checkedAt: null };
let lastBackendProbe = 0;
// Paths the user selected in a native open dialog this session. Only these may
// be read through the bridge, so the renderer cannot read arbitrary files.
const pickedFiles = new Set();
const MAX_PICKED_FILE_BYTES = 100 * 1024 * 1024;

const supervisor = new LocalBackendSupervisor({ logger: console });

// Register the privileged scheme before app is ready.
registerAppScheme();

function rendererRoot() {
  return resolveRendererRoot({ appLike: app, isPackaged: app.isPackaged });
}

function iconPath() {
  return resolveIconPath({ appLike: app, isPackaged: app.isPackaged });
}

function currentBackendBaseUrl() {
  return activeBaseUrl(configStore.get());
}

function applyContentSecurityPolicy() {
  // One origin for the whole app; the proxy means connect-src 'self' is enough.
  const csp = buildContentSecurityPolicy('');
  session.defaultSession.webRequest.onHeadersReceived((details, callback) => {
    if (!details.url.startsWith(APP_ORIGIN)) {
      callback({ responseHeaders: details.responseHeaders });
      return;
    }
    callback({
      responseHeaders: {
        ...details.responseHeaders,
        'Content-Security-Policy': [csp],
        'X-Content-Type-Options': ['nosniff'],
      },
    });
  });
}

function createWindow() {
  const config = configStore.get();
  mainWindow = new BrowserWindow({
    width: 1440,
    height: 920,
    minWidth: 1024,
    minHeight: 700,
    show: false,
    backgroundColor: '#0b1220',
    title: 'OJU Video Forge',
    icon: fs.existsSync(iconPath()) ? iconPath() : undefined,
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      webSecurity: true,
      allowRunningInsecureContent: false,
      webviewTag: false,
      spellcheck: true,
      devTools: isDev,
    },
  });

  mainWindow.once('ready-to-show', () => {
    mainWindow.show();
    if (config.startMinimized) mainWindow.minimize();
  });

  // Lock top-level navigation to the app origin; send everything else out.
  mainWindow.webContents.on('will-navigate', (event, url) => {
    if (!isInternalNavigation(url)) {
      event.preventDefault();
      if (isSafeExternalUrl(url)) void shell.openExternal(url);
    }
  });
  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    if (isSafeExternalUrl(url)) void shell.openExternal(url);
    return { action: 'deny' };
  });

  // Block renderer attempts to attach a webview or open devtools in production.
  mainWindow.webContents.on('will-attach-webview', (event) => event.preventDefault());

  mainWindow.on('closed', () => { mainWindow = null; });

  mainWindow.loadURL(`${APP_ORIGIN}/index.html`);
}

async function refreshBackendStatus({ force = false } = {}) {
  const now = Date.now();
  if (!force && now - lastBackendProbe < 3000 && backendStatus.report) {
    return backendStatus;
  }
  lastBackendProbe = now;
  const baseUrl = currentBackendBaseUrl();
  try {
    const report = await probeBackend(baseUrl);
    const auth = report.reachable ? await probeAuthSurface(baseUrl) : { available: false, reason: report.error };
    const version = report.identity && report.identity.version
      ? checkVersionCompatibility(API_MAJOR_VERSION, report.identity.version)
      : { status: 'warning', message: 'Backend did not report an API version.' };
    backendStatus = {
      state: report.reachable && report.live ? 'online' : 'offline',
      report: { ...report, auth, version },
      baseUrl,
      checkedAt: new Date().toISOString(),
    };
  } catch (error) {
    backendStatus = {
      state: 'offline',
      report: { reachable: false, error: error.message },
      baseUrl,
      checkedAt: new Date().toISOString(),
    };
  }
  if (mainWindow && !mainWindow.isDestroyed()) {
    mainWindow.webContents.send(IPC_CHANNELS.BACKEND_STATUS, backendStatus);
  }
  return backendStatus;
}

function versionInfo() {
  return {
    appVersion: app.getVersion(),
    electron: process.versions.electron,
    chrome: process.versions.chrome,
    node: process.versions.node,
    v8: process.versions.v8,
    platform: process.platform,
    arch: process.arch,
  };
}

function registerIpcHandlers() {
  registerIpcHandlersImpl({
    ipcMain,
    dialog,
    shell,
    Notification,
    configStore,
    app,
    getMainWindow: () => mainWindow,
    currentBackendBaseUrl,
    refreshBackendStatus,
    versionInfo,
    iconPath,
    iconExists: () => fs.existsSync(iconPath()),
    pickedFiles,
    maxPickedFileBytes: MAX_PICKED_FILE_BYTES,
  });
}

function sendMenuAction(action) {
  if (mainWindow && !mainWindow.isDestroyed()) {
    mainWindow.webContents.send(IPC_CHANNELS.MENU_ACTION, action);
  }
}

function installMenu() {
  const menu = buildMenu({
    onOpenSettings: () => sendMenuAction('open-settings'),
    onOpenAbout: () => showAbout(),
    onNewProject: () => sendMenuAction('new-project'),
    onOpenProject: () => sendMenuAction('open-project'),
    onExport: () => sendMenuAction('export'),
    onReload: () => mainWindow && mainWindow.webContents.reload(),
    onToggleDevTools: () => mainWindow && mainWindow.webContents.toggleDevTools(),
    onBackendTest: () => void refreshBackendStatus({ force: true }),
    isDev,
  });
  Menu.setApplicationMenu(menu);
}

function showAbout() {
  const info = versionInfo();
  dialog.showMessageBox(mainWindow, {
    type: 'info',
    title: 'About OJU Video Forge',
    message: 'OJU Video Forge',
    detail: [
      `Version ${info.appVersion}`,
      `Electron ${info.electron} · Chromium ${info.chrome} · Node ${info.node}`,
      `${info.platform} ${info.arch}`,
      '',
      'Local-first video production and AI-assisted training video.',
      'This build is an unsigned development release candidate.',
    ].join('\n'),
    icon: fs.existsSync(iconPath()) ? iconPath() : undefined,
    buttons: ['Close'],
  });
}

function logUnhandled(error) {
  try {
    fs.mkdirSync(userPaths.logsDir, { recursive: true });
    fs.appendFileSync(
      path.join(userPaths.logsDir, 'desktop.log'),
      `${new Date().toISOString()} ${error && error.stack ? error.stack : String(error)}\n`,
    );
  } catch { /* logging must never crash the app */ }
}

process.on('uncaughtException', (error) => {
  logUnhandled(error);
  console.error('[main] uncaughtException', error);
});
process.on('unhandledRejection', (reason) => logUnhandled(reason));

// Single-instance lock: focus the existing window instead of opening a second.
const gotLock = app.requestSingleInstanceLock();
if (!gotLock) {
  app.quit();
} else {
  app.on('second-instance', () => {
    if (mainWindow) {
      if (mainWindow.isMinimized()) mainWindow.restore();
      mainWindow.focus();
    }
  });

  app.whenReady().then(async () => {
    // Mutable data lives under the product name directory (Windows per-user
    // storage), independent of the npm package name.
    app.setPath('userData', path.join(app.getPath('appData'), 'OJU Video Forge'));
    userPaths = resolveUserPaths(app);
    configStore = new ConfigStore(userPaths);

    applyContentSecurityPolicy();
    registerAppProtocol(rendererRoot(), () => currentBackendBaseUrl());
    registerIpcHandlers();
    installMenu();

    // Local mode: optionally start a user-configured backend, then wait briefly.
    const config = configStore.get();
    if (config.mode === 'local' && config.localStartCommand) {
      supervisor.start(config.localStartCommand, { cwd: app.getPath('home') });
    }

    await refreshBackendStatus({ force: true });
    createWindow();

    app.on('activate', () => {
      if (BrowserWindow.getAllWindows().length === 0) createWindow();
    });
  });

  app.on('window-all-closed', () => {
    if (configStore && configStore.get().localStopOnQuit) supervisor.stop();
    if (process.platform !== 'darwin') app.quit();
  });

  app.on('before-quit', () => {
    if (configStore && configStore.get().localStopOnQuit) supervisor.stop();
  });
}

module.exports = {};
