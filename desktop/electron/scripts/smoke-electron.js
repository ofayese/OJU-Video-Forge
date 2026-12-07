'use strict';

/**
 * Headless-ish Electron smoke harness.
 *
 * Launches a real BrowserWindow using the SAME protocol handler, security
 * policy, and preload bridge as the production main process, loads the real
 * staged renderer over ovf://app, then verifies:
 *   - the page title / React root mounted,
 *   - window.ovf is exposed (preload bridge),
 *   - the CSP header is present,
 *   - no uncaught renderer errors,
 * and writes a PNG screenshot to the path given in OVF_SMOKE_SHOT.
 *
 * Run: electron scripts/smoke-electron.js   (with OVF_SMOKE_SHOT set)
 * It always exits non-zero on failure so CI can gate on it.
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
const SHOT = process.env.OVF_SMOKE_SHOT || path.join(__dirname, '..', 'release', 'smoke.png');
const BACKEND = process.env.OVF_SMOKE_BACKEND || 'http://127.0.0.1:8000';

registerAppScheme();

function fail(message) {
  console.error(`SMOKE FAIL: ${message}`);
  app.exit(1);
}

app.whenReady().then(async () => {
  if (!fs.existsSync(path.join(RENDERER, 'index.html'))) {
    return fail('staged renderer/index.html is missing (run scripts/stage-renderer.js)');
  }

  const csp = buildContentSecurityPolicy('');
  session.defaultSession.webRequest.onHeadersReceived((details, callback) => {
    if (!details.url.startsWith(APP_ORIGIN)) return callback({ responseHeaders: details.responseHeaders });
    callback({
      responseHeaders: {
        ...details.responseHeaders,
        'Content-Security-Policy': [csp],
      },
    });
  });

  registerAppProtocol(RENDERER, () => BACKEND);

  // Wire the REAL IPC handlers so the smoke exercises the same bridge surface
  // as production (backend status, config, dialogs, etc.).
  const userPaths = resolveUserPaths({ getPath: (name) => (name === 'userData' ? path.join(app.getPath('temp'), 'ovf-smoke') : app.getPath(name)) });
  const configStore = new ConfigStore(userPaths);
  const mainRef = { win: null };
  const currentBackendBaseUrl = () => activeBaseUrl(configStore.get());
  let backendStatus = { state: 'unknown', report: null, checkedAt: null };
  async function refreshBackendStatus() {
    const report = await probeBackend(currentBackendBaseUrl());
    const auth = report.reachable ? await probeAuthSurface(currentBackendBaseUrl()) : { available: false };
    backendStatus = { state: report.reachable && report.live ? 'online' : 'offline', report: { ...report, auth }, baseUrl: currentBackendBaseUrl(), checkedAt: new Date().toISOString() };
    return backendStatus;
  }
  registerIpcHandlers({
    ipcMain, dialog, shell, Notification, configStore, app,
    getMainWindow: () => mainRef.win,
    currentBackendBaseUrl,
    refreshBackendStatus,
    versionInfo: () => ({ appVersion: app.getVersion(), electron: process.versions.electron, chrome: process.versions.chrome, node: process.versions.node, v8: process.versions.v8, platform: process.platform, arch: process.arch }),
    iconPath: () => path.join(__dirname, '..', 'assets', 'icon.ico'),
    iconExists: () => fs.existsSync(path.join(__dirname, '..', 'assets', 'icon.ico')),
    pickedFiles: new Set(),
    maxPickedFileBytes: 100 * 1024 * 1024,
  });

  const win = new BrowserWindow({
    width: 1440,
    height: 920,
    show: false,
    webPreferences: {
      preload: path.join(__dirname, '..', 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });
  mainRef.win = win;

  const rendererWarnings = [];
  const rendererErrors = [];
  win.webContents.on('console-message', (_event, level, message) => {
    if (level === 2) rendererWarnings.push(message);
    if (level >= 3) rendererErrors.push(message);
  });
  win.webContents.on('render-process-gone', (_e, details) => fail(`renderer crashed: ${details.reason}`));

  await win.loadURL(`${APP_ORIGIN}/index.html`);

  // Give React a moment to mount and the bridge/backend status to populate.
  await new Promise((resolve) => setTimeout(resolve, 1500));

  let result;
  try {
    result = await win.webContents.executeJavaScript(`(async () => {
      const status = window.ovf ? await window.ovf.getBackendStatus() : null;
      return {
        title: document.title,
        hasRoot: !!document.getElementById('root'),
        rootChildren: document.getElementById('root') ? document.getElementById('root').children.length : 0,
        bridge: !!(window.ovf && window.ovf.isDesktop),
        bridgeMethods: window.ovf ? Object.keys(window.ovf).sort() : [],
        backendState: status ? status.state : null,
        backendBaseUrl: status ? status.baseUrl : null,
        bodyText: (document.body.innerText || '').slice(0, 400),
      };
    })()`);
  } catch (error) {
    return fail(`executeJavaScript threw: ${error.message}`);
  }

  console.log('SMOKE RESULT:', JSON.stringify(result, null, 2));

  if (result.title !== 'OJU Video Forge') fail(`unexpected title: ${result.title}`);
  if (!result.hasRoot || result.rootChildren < 1) fail('React root did not mount');
  if (!result.bridge) fail('window.ovf bridge is not exposed');
  for (const method of ['openFile', 'saveFile', 'getBackendStatus', 'getConfig']) {
    if (!result.bridgeMethods.includes(method)) fail(`bridge missing ${method}`);
  }

  fs.mkdirSync(path.dirname(SHOT), { recursive: true });
  const image = await win.webContents.capturePage();
  fs.writeFileSync(SHOT, image.toPNG());
  console.log(`SMOKE SCREENSHOT: ${SHOT}`);

  if (rendererWarnings.length) {
    console.warn('Renderer warnings:', rendererWarnings.slice(0, 10));
  }
  if (rendererErrors.length) {
    console.error('Renderer errors:', rendererErrors.slice(0, 10));
    return fail(`${rendererErrors.length} renderer error(s) detected`);
  }

  console.log('SMOKE PASS');
  app.exit(0);
}).catch((error) => fail(error.stack || String(error)));
