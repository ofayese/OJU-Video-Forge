'use strict';

/**
 * Native application menu. Pure factory taking callbacks so it can be built
 * (and structurally tested) without a running Electron app.
 */

const { Menu } = require('electron');

function buildMenuTemplate(handlers = {}) {
  const isMac = process.platform === 'darwin';
  const h = (fn) => () => { if (typeof fn === 'function') fn(); };

  const template = [];

  if (isMac) {
    template.push({
      label: 'OJU Video Forge',
      submenu: [
        { role: 'about', click: h(handlers.onOpenAbout) },
        { type: 'separator' },
        { role: 'hide' },
        { role: 'hideOthers' },
        { role: 'unhide' },
        { type: 'separator' },
        { role: 'quit' },
      ],
    });
  }

  template.push({
    label: 'File',
    submenu: [
      { label: 'New Project…', accelerator: 'CmdOrCtrl+N', click: h(handlers.onNewProject) },
      { label: 'Open Project…', accelerator: 'CmdOrCtrl+O', click: h(handlers.onOpenProject) },
      { type: 'separator' },
      { label: 'Export…', accelerator: 'CmdOrCtrl+E', click: h(handlers.onExport) },
      { type: 'separator' },
      { label: 'Settings…', accelerator: 'CmdOrCtrl+,', click: h(handlers.onOpenSettings) },
      { type: 'separator' },
      isMac ? { role: 'close' } : { role: 'quit', label: 'Exit' },
    ],
  });

  template.push({
    label: 'Edit',
    submenu: [
      { role: 'undo' }, { role: 'redo' }, { type: 'separator' },
      { role: 'cut' }, { role: 'copy' }, { role: 'paste' }, { role: 'selectAll' },
    ],
  });

  template.push({
    label: 'View',
    submenu: [
      { label: 'Reload', accelerator: 'CmdOrCtrl+R', click: h(handlers.onReload) },
      { role: 'resetZoom' }, { role: 'zoomIn' }, { role: 'zoomOut' },
      { type: 'separator' },
      { role: 'togglefullscreen' },
      ...(handlers.isDev
        ? [{ type: 'separator' }, { label: 'Toggle Developer Tools', accelerator: 'CmdOrCtrl+Shift+I', click: h(handlers.onToggleDevTools) }]
        : []),
    ],
  });

  template.push({
    label: 'Connection',
    submenu: [
      { label: 'Test Backend Connection', click: h(handlers.onBackendTest) },
    ],
  });

  template.push({
    label: 'Help',
    submenu: [
      ...(isMac ? [] : [{ label: 'About OJU Video Forge', click: h(handlers.onOpenAbout) }, { type: 'separator' }]),
      {
        label: 'Documentation',
        click: h(() => {
          // Opened externally; the renderer/main handle external URLs safely.
        }),
      },
    ],
  });

  return template;
}

function buildMenu(handlers) {
  return Menu.buildFromTemplate(buildMenuTemplate(handlers));
}

module.exports = { buildMenu, buildMenuTemplate };
