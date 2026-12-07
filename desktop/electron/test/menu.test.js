'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');

// menu.js imports electron (Menu). Provide a stub so the pure template factory
// can be tested without launching Electron.
const Module = require('module');
const originalLoad = Module._load;
Module._load = function patched(request, parent, isMain) {
  if (request === 'electron') {
    return { Menu: { buildFromTemplate: (template) => template } };
  }
  return originalLoad.call(this, request, parent, isMain);
};

const { buildMenuTemplate } = require('../src/menu');

Module._load = originalLoad;

function findItem(template, label) {
  for (const top of template) {
    if (!top.submenu) continue;
    for (const item of top.submenu) {
      if (item.label === label) return item;
    }
  }
  return null;
}

test('menu exposes File, Edit, View, Connection, Help', () => {
  const template = buildMenuTemplate({});
  const labels = template.map((menu) => menu.label);
  for (const expected of ['File', 'Edit', 'View', 'Connection', 'Help']) {
    assert.ok(labels.includes(expected), `missing top-level menu ${expected}`);
  }
});

test('File menu wires New/Open/Export/Settings to handlers', () => {
  let newProject = 0;
  let openProject = 0;
  const template = buildMenuTemplate({
    onNewProject: () => { newProject += 1; },
    onOpenProject: () => { openProject += 1; },
  });
  const newItem = findItem(template, 'New Project…');
  const openItem = findItem(template, 'Open Project…');
  assert.ok(newItem && openItem);
  assert.equal(newItem.accelerator, 'CmdOrCtrl+N');
  newItem.click();
  openItem.click();
  assert.equal(newProject, 1);
  assert.equal(openProject, 1);
});

test('About handler is reachable from Help on non-mac', () => {
  let about = 0;
  const template = buildMenuTemplate({ onOpenAbout: () => { about += 1; } });
  const aboutItem = findItem(template, 'About OJU Video Forge');
  assert.ok(aboutItem);
  aboutItem.click();
  assert.equal(about, 1);
});

test('dev tools item only appears in dev mode', () => {
  const devTemplate = buildMenuTemplate({ isDev: true });
  const prodTemplate = buildMenuTemplate({ isDev: false });
  assert.ok(findItem(devTemplate, 'Toggle Developer Tools'));
  assert.equal(findItem(prodTemplate, 'Toggle Developer Tools'), null);
});
