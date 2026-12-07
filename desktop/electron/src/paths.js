'use strict';

/**
 * Resolves filesystem locations for the desktop app. Pure-ish module: it takes
 * an injected `app`-like object (with getPath) so it can be tested with a stub.
 *
 * Mutable user data (config, recent projects, logs) lives under the per-user
 * Electron `userData` directory, which on Windows is
 *   %APPDATA%\OJU Video Forge
 * The app never writes to Program Files and never requires elevation.
 */

const path = require('path');

function resolveUserPaths(appLike) {
  const userData = appLike.getPath('userData');
  return {
    userData,
    configFile: path.join(userData, 'config.json'),
    recentProjectsFile: path.join(userData, 'recent-projects.json'),
    logsDir: path.join(userData, 'logs'),
  };
}

/**
 * The renderer bundle root. In a packaged app it is inside app.asar under
 * `renderer/`; in development it is the checked-out frontend build.
 */
function resolveRendererRoot({ appLike, isPackaged }) {
  if (isPackaged) {
    return path.join(appLike.getAppPath(), 'renderer');
  }
  // development: desktop/electron/src -> repo root -> frontend/dist
  return path.join(__dirname, '..', '..', '..', 'frontend', 'dist');
}

/** The packaged icon location used for BrowserWindow and notifications. */
function resolveIconPath({ appLike, isPackaged }) {
  if (isPackaged) {
    return path.join(appLike.getAppPath(), 'assets', 'icon.ico');
  }
  return path.join(__dirname, '..', 'assets', 'icon.ico');
}

module.exports = { resolveUserPaths, resolveRendererRoot, resolveIconPath };
