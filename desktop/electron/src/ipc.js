'use strict';

/**
 * IPC handler registration, extracted from main.js so it can be reused by the
 * smoke harness and unit-tested. All handlers are keyed by allowlisted channels
 * from security.js; no generic dispatch exists.
 *
 * @param {object} ctx
 * @param {object} ctx.ipcMain Electron ipcMain
 * @param {object} ctx.dialog Electron dialog
 * @param {object} ctx.shell Electron shell
 * @param {object} ctx.Notification Electron Notification constructor
 * @param {object} ctx.configStore ConfigStore
 * @param {object} ctx.app Electron app
 * @param {() => object} ctx.getMainWindow returns the current BrowserWindow or null
 * @param {() => string} ctx.currentBackendBaseUrl
 * @param {(opts?: object) => Promise<object>} ctx.refreshBackendStatus
 * @param {() => object} ctx.versionInfo
 * @param {() => string} ctx.iconPath
 * @param {() => boolean} ctx.iconExists
 * @param {Set<string>} ctx.pickedFiles
 * @param {number} ctx.maxPickedFileBytes
 */
function registerIpcHandlers(ctx) {
  const {
    ipcMain, dialog, shell, Notification, configStore, app,
    getMainWindow, currentBackendBaseUrl, refreshBackendStatus, versionInfo,
    iconPath, iconExists, pickedFiles, maxPickedFileBytes,
  } = ctx;

  const fs = require('fs');
  const path = require('path');
  const { IPC_CHANNELS, isSafeExternalUrl } = require('./security');
  const { validateBackendUrl } = require('./config');
  const { probeBackend, probeAuthSurface } = require('./backend');

  const window = () => getMainWindow();

  ipcMain.handle(IPC_CHANNELS.APP_INFO, () => ({
    name: 'OJU Video Forge',
    version: app.getVersion(),
    isPackaged: app.isPackaged,
    platform: process.platform,
  }));

  ipcMain.handle(IPC_CHANNELS.VERSION_INFO, () => versionInfo());

  ipcMain.handle(IPC_CHANNELS.BACKEND_STATUS, () => refreshBackendStatus());

  ipcMain.handle(IPC_CHANNELS.BACKEND_TEST, async (_event, payload) => {
    const url = payload && typeof payload.url === 'string' ? payload.url : currentBackendBaseUrl();
    const check = validateBackendUrl(url, { allowInsecureHttp: configStore.get().allowInsecureHttp });
    if (!check.ok) return { ok: false, reason: check.reason };
    const report = await probeBackend(check.url);
    const auth = report.reachable ? await probeAuthSurface(check.url) : { available: false };
    return { ok: report.reachable && report.live, report: { ...report, auth }, url: check.url };
  });

  ipcMain.handle(IPC_CHANNELS.CONFIG_GET, () => configStore.get());

  ipcMain.handle(IPC_CHANNELS.CONFIG_SET, async (_event, patch) => {
    const previous = configStore.get();
    const preferencePatch = patch && typeof patch === 'object' ? { ...patch } : {};
    // Process-launch commands are privileged main-process settings, not renderer preferences.
    delete preferencePatch.localStartCommand;
    const next = configStore.update(preferencePatch);
    if (previous.mode !== next.mode || previous.remoteBaseUrl !== next.remoteBaseUrl
      || previous.localBaseUrl !== next.localBaseUrl) {
      await refreshBackendStatus({ force: true });
    }
    const win = window();
    if (win && !win.isDestroyed()) {
      win.webContents.send(IPC_CHANNELS.PREFERENCE_CHANGED, next);
    }
    return next;
  });

  ipcMain.handle(IPC_CHANNELS.RECENT_PROJECTS, (_event, project) => {
    if (project && typeof project === 'object') {
      return configStore.addRecentProject({ ...project, backend: currentBackendBaseUrl() });
    }
    return configStore.listRecentProjects();
  });

  ipcMain.handle(IPC_CHANNELS.DIALOG_OPEN_FILE, async (_event, options) => {
    const filters = Array.isArray(options && options.filters)
      ? options.filters
      : [{ name: 'Media', extensions: ['mp4', 'mov', 'mkv', 'webm', 'wav', 'mp3'] }];
    const result = await dialog.showOpenDialog(window(), {
      title: (options && options.title) || 'Open media',
      properties: ['openFile'],
      filters,
    });
    if (result.canceled || !result.filePaths.length) return { canceled: true };
    pickedFiles.add(result.filePaths[0]);
    return { canceled: false, filePath: result.filePaths[0] };
  });

  ipcMain.handle(IPC_CHANNELS.DIALOG_SAVE_FILE, async (_event, options) => {
    const result = await dialog.showSaveDialog(window(), {
      title: (options && options.title) || 'Save export',
      defaultPath: options && options.defaultPath,
      filters: Array.isArray(options && options.filters) ? options.filters : undefined,
    });
    if (result.canceled || !result.filePath) return { canceled: true };
    return { canceled: false, filePath: result.filePath };
  });

  ipcMain.handle(IPC_CHANNELS.READ_PICKED_FILE, async (_event, filePath) => {
    if (typeof filePath !== 'string' || !pickedFiles.has(filePath)) {
      return { ok: false, reason: 'Path was not selected in this session.' };
    }
    try {
      const stat = fs.statSync(filePath);
      if (stat.size > maxPickedFileBytes) {
        return { ok: false, reason: 'File is too large to read through the desktop bridge.' };
      }
      const buffer = fs.readFileSync(filePath);
      return { ok: true, name: path.basename(filePath), size: stat.size, data: buffer };
    } catch (error) {
      return { ok: false, reason: `Could not read file: ${error.message}` };
    }
  });

  ipcMain.handle(IPC_CHANNELS.OPEN_EXTERNAL, async (_event, url) => {
    if (!isSafeExternalUrl(url)) return { ok: false, reason: 'Refused non-http(s) URL.' };
    await shell.openExternal(url);
    return { ok: true };
  });

  ipcMain.handle(IPC_CHANNELS.NOTIFY, (_event, payload) => {
    if (!Notification.isSupported()) return { ok: false };
    const notification = new Notification({
      title: (payload && payload.title) || 'OJU Video Forge',
      body: (payload && payload.body) || '',
      icon: iconExists() ? iconPath() : undefined,
    });
    notification.show();
    return { ok: true };
  });
}

module.exports = { registerIpcHandlers };
