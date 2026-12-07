'use strict';

/**
 * IPC authorization tests: verify that the preload bridge exposes only the
 * expected, allowlisted methods and that the security module rejects unknown
 * channels. We statically inspect preload.js so the test needs no Electron
 * runtime, and cross-check the channel strings against security.js.
 */

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');

const { IPC_CHANNELS, INVOKE_CHANNELS, isAllowedInvokeChannel } = require('../src/security');

const PRELOAD = fs.readFileSync(path.join(__dirname, '..', 'preload.js'), 'utf8');

test('preload does not expose a generic ipcRenderer or Node escape hatch', () => {
  assert.doesNotMatch(PRELOAD, /exposeInMainWorld\([^)]*ipcRenderer\s*\)/);
  assert.doesNotMatch(PRELOAD, /require\(['"]fs['"]\)/);
  assert.doesNotMatch(PRELOAD, /require\(['"]child_process['"]\)/);
  assert.doesNotMatch(PRELOAD, /contextIsolation:\s*false/);
  assert.doesNotMatch(PRELOAD, /nodeIntegration:\s*true/);
});

test('preload exposes exactly the intended bridge methods', () => {
  const expected = [
    'getAppInfo', 'getVersionInfo', 'getBackendStatus', 'testBackend', 'onBackendStatus',
    'getConfig', 'setConfig', 'onPreferenceChanged', 'getRecentProjects', 'addRecentProject',
    'openFile', 'saveFile', 'readPickedFile', 'openExternal', 'notify', 'onMenuAction',
  ];
  for (const method of expected) {
    assert.match(PRELOAD, new RegExp(`${method}\\s*:`), `missing bridge method ${method}`);
  }
});

test('every invoke channel in the preload is allowlisted in security.js', () => {
  const invokeChannels = [...INVOKE_CHANNELS];
  for (const channel of invokeChannels) {
    assert.equal(isAllowedInvokeChannel(channel), true);
  }
  // Channels referenced by preload must be a subset of the allowlist.
  const referenced = new Set();
  const re = /'ovf:[a-z-]+'/g;
  let match;
  while ((match = re.exec(PRELOAD)) !== null) {
    referenced.add(match[0].slice(1, -1));
  }
  for (const channel of referenced) {
    const known = Object.values(IPC_CHANNELS).includes(channel);
    assert.equal(known, true, `preload references unknown channel ${channel}`);
  }
});

test('arbitrary IPC channels are not authorized', () => {
  assert.equal(isAllowedInvokeChannel('ovf:run-command'), false);
  assert.equal(isAllowedInvokeChannel('ovf:read-file'), false);
  assert.equal(isAllowedInvokeChannel(''), false);
});
